"""Resolve shared project resources through each viewer's own Linear and GitHub access."""
import hashlib
import json
import os
import re
from http.client import HTTPSConnection
from pathlib import Path

import desk_tracker as tracker
from desk_launch import github, repository

TEAMS = json.loads((Path(__file__).resolve().parents[1]/'board/runners/teams.json').read_text())
DOC = """query($id:String!){project(id:$id){
  description teams(first:25){nodes{id}}
  documents(first:25){nodes{title content url}}
  externalLinks(first:50){nodes{label url}}
}}"""
DESIGN = re.compile(r'mock|prototype|design|wireframe', re.I)
IMAGE = re.compile(r'!\[([^\]]*)\]\(https://uploads.linear.app(/[0-9a-f/-]+)\)')


def catalog(key):
    p = tracker.query(DOC,id=key)['project']
    repos, images, links, defaults, labels = [], [], [], [], {}
    for team in p['teams']['nodes']:
        if team['id'] in TEAMS:
            defaults.append(dict(team=team['id'],**TEAMS[team['id']]))
    candidates = re.findall(r'https://github\.com/[\w-]+/[\w.-]+(?=[\s)/]|$)',p['description'] or '')
    for item in p['externalLinks']['nodes']:
        url = item['url']
        if DESIGN.search(item.get('label') or ''):
            links.append(url)
            labels[url]=item['label'][:120]
        elif url.startswith('https://github.com/'):
            candidates.append(url)
    for url in candidates:
        try:
            repo = repository(url)
            if repo not in repos:
                repos.append(repo)
        except ValueError:
            continue
    for d in p['documents']['nodes']:
        if DESIGN.search(d['title']):
            for caption, path in IMAGE.findall(d['content'] or ''):
                if len(images)<10:
                    images.append(dict(title=caption or d['title'],url=d['url'],source=path))
    return dict(repos=repos,images=images,designs=links,designLabels=labels,defaults=defaults)


def image(path):
    if not re.fullmatch(r'/[0-9a-f/-]+',path):
        raise ValueError()
    client = HTTPSConnection('uploads.linear.app',timeout=10)
    try:
        client.request('GET',path,headers={'Authorization':os.environ['LINEAR_API_KEY']})
        response = client.getresponse()
        mime = response.getheader('Content-Type','').split(';')[0]
        if response.status==200 and mime in ('image/png','image/jpeg','image/webp'):
            raw = response.read(8*1024*1024+1)
            if len(raw)<=8*1024*1024:
                return raw,mime
        raise ValueError()
    finally:
        client.close()


def prototype(team):
    p = TEAMS[team]['prototype']
    raw = github(p['repo'],'git/blobs/'+p['blob'],'-H','Accept: application/vnd.github.raw+json')
    if hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=p['blob']:
        raise ValueError()
    return raw
