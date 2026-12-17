"""Read-only, paginated Linear views. No model, GitHub or write access."""
from collections import Counter
from datetime import datetime, timezone
from http.client import HTTPSConnection
import json
import hashlib
from pathlib import Path
from statistics import median
from math import ceil
import os
import re
import threading
import time
from urllib.parse import urlsplit

MARS = 'cade8e4b-458c-5788-be53-349118c6c789'
PDF = '5ff656b1-09d0-5228-9a14-821a177454d9'
NOTES = 'f6aed821-5919-5e27-a6b3-1da9eaaffbcd'
PROBES = {'9d8bac2b-36b6-5814-b6a8-341799d97b82', '8c6fc1cd-fac7-5605-8628-22d8b77474eb'}
CLOSED = {'completed', 'canceled', 'duplicate'}
PAGE = 'pageInfo { hasNextPage endCursor }'
ISSUES = """
query Desk($filter: IssueFilter!, $after: String) {
  issues(first:80, filter:$filter, after:$after, includeArchived:false) {
    pageInfo { hasNextPage endCursor }
    nodes { id identifier title url priority createdAt startedAt completedAt team{id name} project{id name}
      state{name type} assignee{id name}
      labels(first:25){nodes{name} pageInfo{hasNextPage}}
    }
  }
}"""
DETAIL = """
query Detail($id:String!) {
  issue(id:$id){ id url description
    comments(first:8,orderBy:updatedAt){nodes{body}}
    attachments(first:40){nodes{title url}}
    documents(first:25){nodes{title url}}
  }
}"""
RESOURCES = """
query Resources($id:String!) {
  project(id:$id){ id name url
    documents(first:50){ nodes{title url}}
    externalLinks(first:50){nodes{label url}}
  }
}"""


def query(doc, **variables):
    client = HTTPSConnection("api.linear.app", timeout=16)
    try:
        client.request("POST", "/graphql", json.dumps(dict(query=doc, variables=variables)),
                       {"Authorization": os.environ["LINEAR_API_KEY"], "Content-Type": "application/json"})
        response = client.getresponse()
        data = json.loads(response.read())
        if response.status != 200 or data.get("errors"):
            raise ValueError("Linear read failed")
        return data["data"]
    finally:
        client.close()


def pages(read):
    after = None
    seen = set()
    for _ in range(100):
        page = read(after)
        for node in page["nodes"]:
            if node["id"] in seen:
                raise ValueError("Duplicate page entry")
            seen.add(node["id"])
            yield node
        info = page["pageInfo"]
        if not info["hasNextPage"]:
            return
        cursor = info["endCursor"]
        if not cursor or cursor == after:
            raise ValueError("Missing cursor")
        after = cursor
    raise ValueError("Partial result")


def workspace():
    viewer = query("{ viewer { id name } }")["viewer"]
    teams = list(pages(lambda after: query("query($after:String){teams(first:50,after:$after){"
                       + PAGE + " nodes{id name key icon color}}}", after=after)["teams"]))
    return dict(viewer=viewer, teams=teams)


def projects(team):
    doc = ("query($id:String!,$after:String){team(id:$id){projects(first:50,after:$after,"
           "includeArchived:false){" + PAGE + " nodes{id name url icon color status{name}}}}}")
    return dict(projects=list(pages(lambda after: query(doc, id=team, after=after)["team"]["projects"])))


def classify(issue):
    labels = {x['name'].strip().lower() for x in issue["labels"]["nodes"]}
    if issue["labels"]["pageInfo"]["hasNextPage"]:
        raise ValueError("Label set incomplete")
    status = issue["state"]["name"]
    kind = issue["state"]["type"]
    high = bool(labels & {'high-risk','critical-pr','critical','prod-touch'})
    review = 'review' in status.lower()
    action = ''
    if kind not in CLOSED:
        if high and (review or 'needs-human-review' in labels):
            action = 'Human merge'
        elif 'needs-human-review' in labels:
            action = 'Human review'
        elif labels & {'needs owner','needs-owner','needs-human','needs human'}:
            action = 'Decision'
        elif 'agent-blocked' in labels or 'blocked' in status.lower():
            action = 'Blocked'
    return dict(id=issue['identifier'], uuid=issue['id'], title=issue['title'], status=status,
                kind=kind, tagged='agent-ready' in labels,
                ready='agent-ready' in labels and not action and kind=='unstarted', high=high, action=action,
                bug=bool(labels & {'bug','defect','regression'}), review=review,
                url=issue.get('url'), priority=issue.get('priority',0), team=issue.get('team'),
                project=issue.get('project'), assignee=issue.get('assignee'))


def statistics(rows):
    """Creation history is a proxy for growth. Count completed cycles only."""
    births = Counter()
    finishes = Counter()
    cycles = []
    for row in rows:
        births[row['createdAt'][:10]] += 1
        if row['state']['type']!='completed' or not row.get('completedAt'):
            continue
        finishes[row['completedAt'][:10]] += 1
        if row.get('startedAt'):
            span = datetime.fromisoformat(row['completedAt']) - datetime.fromisoformat(row['startedAt'])
            if span.total_seconds() >= 0:
                cycles.append(dict(id=row['identifier'],title=row['title'],url=row['url'],
                                   done=row['completedAt'], seconds=round(span.total_seconds())))
    durations = sorted(c['seconds'] for c in cycles)
    return dict(days=[dict(date=d,added=births[d],finished=finishes[d]) for d in sorted(births.keys()|finishes.keys())],
                median=median(durations) if durations else None,
                p90=durations[ceil(len(durations)*.9)-1] if durations else None,
                cycles=sorted(cycles,key=lambda c:c['done'],reverse=True))


def summarize(rows):
    result, probes, history = [], [], []
    counts = Counter()
    stale = 0
    for row in rows:
        item = classify(row)
        if item['uuid'] in PROBES:
            probes.append(item)
            continue
        counts[item['status']] += 1
        if row.get('createdAt'):
            history.append(row)
        if item["kind"] in CLOSED:
            stale += item['tagged']
        else:
            result.append(item)
    result.sort(key=lambda i: (0 if i['action']=='Human merge' else 1,
                               i['priority'] or 5, 0 if i['kind']=='started' else 1, i['id']))
    return dict(counts=counts, total=sum(counts.values()), stale=stale, issues=result, probes=probes, stats=statistics(history))


def summary(scope, target):
    where = {scope:dict(id=dict(eq=target))}
    if scope == 'team':
        where['state'] = dict(type=dict(nin=sorted(CLOSED)))
    def read(after):
        return query(ISSUES, filter=where, after=after)['issues']
    return summarize(pages(read))


def links(items):
    result = {}
    for item in items:
        url = item.get('url') or ''
        try:
            parsed = urlsplit(url)
            if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
                continue
        except ValueError:
            continue
        pr = (re.fullmatch(r'/[^/]+/[^/]+/pull/(\d+)/?', parsed.path)
              if parsed.hostname == 'github.com' else None)
        label = item.get('label') or item.get('title') or parsed.hostname
        result[url] = dict(title=('PR #'+pr[1]) if pr else label[:110], url=url, pr=bool(pr))
    return sorted(result.values(), key=lambda item: not item['pr'])


def resources(project):
    p = query(RESOURCES, id=project)['project']
    return dict(links=links(p['documents']['nodes'] + p['externalLinks']['nodes']), url=p['url'])


def excerpts(text):
    """Prefer a specific request. Never manufacture a decision from a generic goal."""
    cleaned = re.sub(r'<issue [^>]*?label="([^"]+)"[^>]*/>', r'\1', text)
    cleaned = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', cleaned)
    cleaned = re.sub(r'[\x60*]', '', cleaned.split('>>>')[0])
    candidates = []
    heading = ''
    for line in cleaned.splitlines():
        line = re.sub(r'^\s*(?:[-+]\s*)?(?:\[ \]\s*)?', '', line).strip()
        if not line or line.startswith('[x]') or 'https://' in line:
            continue
        if line.startswith('#'):
            heading=line.strip('# ').lower()
            continue
        matched = re.match(r'(?i)^(?:owner hands|question for (?:the )?owner|decision needed|owner action|needs owner|human decision|blocking question|human action|required decision|action needed)\s*[:·-]\s*(.+)',line)
        if matched:
            candidates.append((0,matched[1]))
        elif heading in {'decision needed','question for owner','owner action','human action','open questions','blocking question','needs owner'}:
            candidates.append((1,line))
        elif re.search(r'(?i)\bneeds [\w -]{1,40} to (choose|approve|confirm|decide)\b',line):
            candidates.append((2,re.split(r'(?i)(?=needs [\w -]{1,40} to (?:choose|approve|confirm|decide)\b)',line)[-1]))
        elif re.search(r'(?i)^(ask the owner|confirm with|[\w -]{1,50}\b(?:owner|operator) (?:confirm|chooses?|picks?|decides?|must|approves?)\b)',line):
            candidates.append((3,line))
        elif line.endswith('?') and len(line)<260:
            candidates.append((4,line))
        elif heading=='who does it':
            candidates.append((5,line))
    return sorted(candidates,key=lambda c:c[0])


def detail(issue):
    i = query(DETAIL, id=issue)['issue']
    body = i.get('description') or ''
    comments = [item['body'] for item in i.get('comments',{}).get('nodes',[])]
    requests = [(score,line,source) for source,text in [('Ticket',body)]+[('Comment',c) for c in comments]
                for score,line in excerpts(text) if source=='Ticket' or score<=1]
    prompt = None
    if requests:
        _,line,source=min(requests,key=lambda c:c[0])
        prompt=dict(source=source, text=line[:360].rsplit(' ',1)[0]+'…' if len(line)>360 else line)
    prs = [dict(url=url) for url in re.findall(r'https://github\.com/[\w.-]+/[\w.-]+/pull/\d+\b', body)]
    evidence = links(i['documents']['nodes']+i['attachments']['nodes']+prs)
    brief = None
    try:
        file = Path.home()/'.gwstack-runner'/'desk'/'pdf-briefs-v1.json'
        item = json.loads(file.read_text()).get(i['id'])
        if item and item['sha']==hashlib.sha256(body.encode()).hexdigest():
            brief = dict(title=item['title'],action=item['action'])
    except (OSError,KeyError,ValueError,TypeError):
        pass
    return dict(links=evidence, prompt=prompt,brief=brief)


class Cache:
    """Per-resource cache. Never return upstream errors or credentials."""
    def __init__(self):
        self.records = {}
        self.lock = threading.Lock()
        self.locks = {}

    def get(self, key, read, ttl=90):
        with self.lock:
            gate = self.locks.setdefault(key, threading.Lock())
        with gate:
            until, value = self.records.get(key, (0, {}))
            if time.monotonic() >= until:
                try:
                    value = dict(read(), at=datetime.now(timezone.utc).isoformat())
                except Exception:
                    value = dict(value, error=True)
                    ttl = 120
                self.records[key] = (time.monotonic()+ttl, value)
            return value
