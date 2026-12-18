"""Fixed worker-side script for North Star project control. Sent over Arc, run with python3 -I -B.

North Star appends one line, ``main(json.loads(<literal>))``. Arguments are data from the
validated project config or the owner's form: they are parsed, never executed. Every path stays
inside the project's home folder on the worker or ~/.gwstack-runner/logins.

Works for any project laid out like ~/pdf-run: a launcher script (run.sh), runner.yaml, a state
folder written by gwstack_runner.py and the product checkout with its .engine folder.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time

RATE = re.compile(r'rate[ _-]?limit|\b429\b|usage limit|overloaded|too many requests', re.I)
ANSI = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07|\r')
EXTRA_PATH = ['~/.local/bin', '~/.npm-global/bin', '~/bin', '/usr/local/bin', '/usr/bin', '/bin']
LOGINS = {
    'gh': ['gh', 'auth', 'login', '--hostname', 'github.com', '--git-protocol', 'https', '--web'],
    'claude': ['claude', 'auth', 'login', '--claudeai'],
    'codex': ['codex', 'login', '--device-auth'],
}


def env_path():
    parts = [os.path.expanduser(p) for p in EXTRA_PATH]
    return os.pathsep.join(dict.fromkeys(os.environ.get('PATH', '').split(os.pathsep) + parts))


def which(name):
    return shutil.which(name, path=env_path())


def spawn(cmd, **kw):
    """Start a detached process. One name so tests can replace it without touching subprocess."""
    return subprocess.Popen(cmd, **kw)


def run(cmd, timeout=20, cwd=None):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd,
                           stdin=subprocess.DEVNULL, env=dict(os.environ, PATH=env_path(), NO_COLOR='1'))
        return p.returncode, (p.stdout or '') + (p.stderr or '')
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, str(exc)


def home_dir(home):
    path = os.path.realpath(os.path.expanduser(home))
    if not re.fullmatch(r'~/[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*', home) or '..' in home.split('/'):
        raise ValueError('home')
    return path


def read_json(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def yaml_value(text, key):
    match = re.search(r'(?m)^' + key + r':[ \t]*["\']?([^"\'#\n]+?)["\']?[ \t]*(#.*)?$', text or '')
    return match.group(1).strip() if match else ''


def layout(home):
    """Find the runner config, state folder and product checkout under the project home."""
    root = home_dir(home)
    try:
        with open(os.path.join(root, 'runner.yaml'), encoding='utf-8') as fh:
            cfg = fh.read()
    except OSError:
        cfg = ''
    state = yaml_value(cfg, 'state_dir')
    repo = yaml_value(cfg, 'repo')
    state = os.path.realpath(os.path.expanduser(state)) if state else os.path.join(root, 'state')
    repo = os.path.realpath(os.path.expanduser(repo)) if repo else ''
    if not repo or not os.path.isdir(repo):
        repo = ''
        try:
            for name in sorted(os.listdir(root)):
                candidate = os.path.join(root, name)
                if os.path.isdir(os.path.join(candidate, '.git')) and os.path.isdir(os.path.join(candidate, '.engine')):
                    repo = candidate
                    break
        except OSError:
            pass
    return dict(root=root, cfg=cfg, state=state, repo=repo, provider=yaml_value(cfg, 'provider') or 'claude')


def processes(root):
    code, out = run(['pgrep', '-af', 'gwstack_runner.py'])
    if code not in (0, 1):
        return []
    rows = [line for line in out.splitlines() if 'pgrep' not in line and 'python' in line]
    # Only count runners working in this project's home, so two projects on one machine stay separate.
    mine = []
    for line in rows:
        pid = line.split(None, 1)[0]
        try:
            cwd = os.path.realpath(os.readlink('/proc/' + pid + '/cwd'))
        except (OSError, ValueError):
            cwd = ''
        if root in line or cwd == root or cwd.startswith(root + os.sep):
            mine.append(line)
    return mine


def tail(path, size=200000):
    try:
        with open(path, 'rb') as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - size))
            return fh.read().decode('utf8', 'replace')
    except OSError:
        return ''


def latest_log(root):
    folder = os.path.join(root, 'logs')
    try:
        logs = [os.path.join(folder, f) for f in os.listdir(folder)]
    except OSError:
        return ''
    logs = [p for p in logs if os.path.isfile(p)]
    return max(logs, key=os.path.getmtime) if logs else ''


def max_agents(repo, state):
    try:
        with open(os.path.join(state, 'max_agents'), encoding='utf-8') as fh:
            value = int(fh.read().strip())
            if 1 <= value <= 12:
                return value, True
    except (OSError, ValueError):
        pass
    try:
        with open(os.path.join(repo, '.engine', 'config.yaml'), encoding='utf-8') as fh:
            text = fh.read()
        match = re.search(r'(?m)^swarm:[ \t]*\n(?:[ \t]+.*\n)*?[ \t]+max_agents:[ \t]*(\d+)', text)
        return (int(match.group(1)) if match else 6), False
    except OSError:
        return 6, False


def supports_override(root):
    """The worker's engine honors state/max_agents only from the version that added it."""
    for path in (os.path.join(root, 'engine', 'scripts', 'gwstack_queue.py'),
                 os.path.join(root, 'engine-bundle', 'scripts', 'gwstack_queue.py')):
        try:
            with open(path, encoding='utf-8') as fh:
                return 'GWSTACK_MAX_AGENTS_FILE' in fh.read()
        except OSError:
            continue
    return False


def ticket_counts(tickets):
    counts = {}
    for t in tickets:
        counts[t.get('state') or 'todo'] = counts.get(t.get('state') or 'todo', 0) + 1
    return counts


def status(home, **_):
    where = layout(home)
    root, state, repo = where['root'], where['state'], where['repo']
    procs = processes(root)
    log = latest_log(root)
    text = tail(log) if log else ''
    lines = text.splitlines()
    hits = [line for line in lines if RATE.search(line)]
    engine_status = read_json(os.path.join(repo, '.engine', 'status.json')) if repo else None
    engine_status = engine_status if isinstance(engine_status, dict) else {}
    tickets = [t for t in engine_status.get('tickets') or [] if isinstance(t, dict)]
    agents = [dict((k, a.get(k)) for k in ('id', 'role', 'department', 'ticket', 'model', 'state', 'note',
                                            'started_at', 'updated_at'))
              for a in engine_status.get('agents') or [] if isinstance(a, dict)]
    start = read_json(os.path.join(state, 'run-start.json')) or {}
    counts = ticket_counts(tickets)
    done = counts.get('done', 0) + counts.get('cancelled', 0)
    eta = None
    if procs and isinstance(start.get('at'), (int, float)) and isinstance(start.get('done'), int):
        finished = done - start['done']
        remaining = len(tickets) - done
        elapsed = time.time() - start['at']
        if finished > 0 and remaining > 0 and elapsed > 0:
            eta = round(elapsed / finished * remaining)
    head = ''
    if repo:
        code, out = run(['git', '-C', repo, 'log', '-1', '--format=%H %s'])
        head = out.strip() if code == 0 else ''
    cap, override = max_agents(repo, state) if repo else (6, False)
    holds = {}
    for name in ('review-hold.json', 'sweep-hold.json'):
        data = read_json(os.path.join(state, name))
        if isinstance(data, dict):
            holds[name[:-5]] = {k: str(data.get(k, ''))[:400] for k in ('branch', 'head', 'summary') if k in data}
    pending = []
    try:
        with open(os.path.join(state, 'pending-decisions.jsonl'), encoding='utf-8') as fh:
            pending = [json.loads(line) for line in fh if line.strip()][-50:]
    except (OSError, ValueError):
        pending = []
    # plan.md is what the runner reads next, so its row wins over a status.json written before an answer.
    plan = {row['id']: row for row in plan_rows(repo)} if repo else {}
    parked = [dict(id=str(t.get('id')), title=str(t.get('title') or '')[:200]) for t in tickets
              if t.get('state') == 'parked' and plan.get(str(t.get('id')), {}).get('state', 'parked') == 'parked']
    for row in plan.values():
        if row['state'] == 'parked' and not any(p['id'] == row['id'] for p in parked):
            parked.append(dict(id=row['id'], title=row.get('title', '')))
    report = read_json(os.path.join(repo, '.engine', 'report.json')) if repo else None
    needs_owner = str((report or {}).get('needs_owner') or '')[:1500] if isinstance(report, dict) else ''
    return dict(running=bool(procs), paused=os.path.exists(os.path.join(state, 'paused')),
                ship=read_json(os.path.join(state, 'ship.json')), run=engine_status.get('run') or {},
                agents=agents, tickets=counts, total=len(tickets), done=done, eta=eta,
                started=start.get('at'), log=os.path.basename(log), tail=text[-1500:],
                rateLimits=dict(count=len(hits), last=hits[-1][-240:] if hits else ''),
                concurrency=cap, override=override, liveConcurrency=supports_override(root),
                holds=holds, parked=parked[:50], pending=pending, needsOwner=needs_owner,
                head=head, repo=bool(repo), checked=time.time())


def plan_rows(repo):
    try:
        with open(os.path.join(repo, '.engine', 'plan.md'), encoding='utf-8') as fh:
            text = fh.read()
    except OSError:
        return []
    rows = []
    for line in text.splitlines():
        if not line.startswith('|') or re.match(r'^\|\s*:?-', line) or re.match(r'^\|\s*id\s*\|', line, re.I):
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells) > 4:
            rows.append(dict(id=cells[0], title=cells[1][:200], state=cells[4]))
    return rows


def apply_decision(repo, ticket, answer, at):
    """Record the answer under '## Owner decisions' and move a parked row back to todo."""
    path = os.path.join(repo, '.engine', 'plan.md')
    with open(path, encoding='utf-8') as fh:
        lines = fh.read().split('\n')
    changed = False
    for i, line in enumerate(lines):
        if not line.startswith('|'):
            continue
        cells = line.split('|')
        inner = [c.strip() for c in cells[1:-1]]
        if len(inner) > 4 and ticket in inner and inner[4] == 'parked':
            cells[5] = cells[5].replace('parked', 'todo')
            lines[i] = '|'.join(cells)
            changed = True
    entry = '- ' + ticket + ' (' + time.strftime('%Y-%m-%d', time.gmtime(at)) + '): ' + ' '.join(answer.split())
    try:
        index = next(i for i, line in enumerate(lines) if line.strip() == '## Owner decisions')
        insert = index + 1
        while insert < len(lines) and lines[insert].startswith('- '):
            insert += 1
        lines.insert(insert, entry)
    except StopIteration:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ['', '## Owner decisions', '', entry, '']
    with open(path + '.tmp', 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines))
    os.replace(path + '.tmp', path)
    return changed


def flush_decisions(where):
    path = os.path.join(where['state'], 'pending-decisions.jsonl')
    try:
        with open(path, encoding='utf-8') as fh:
            rows = [json.loads(line) for line in fh if line.strip()]
    except (OSError, ValueError):
        return 0
    for row in rows:
        apply_decision(where['repo'], row['ticket'], row['answer'], row['at'])
    os.replace(path, path + '.applied-' + str(int(time.time())))
    return len(rows)


def decide(home, ticket, answer, **_):
    where = layout(home)
    if not where['repo'] or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,40}', ticket):
        return dict(ok=False, reason='repo')
    row = dict(ticket=ticket, answer=answer, at=time.time())
    os.makedirs(where['state'], exist_ok=True)
    with open(os.path.join(where['state'], 'pending-decisions.jsonl'), 'a', encoding='utf-8') as fh:
        fh.write(json.dumps(row) + '\n')
    # A running build owns the checkout. Apply on the next Start instead of editing under it.
    if processes(where['root']):
        return dict(ok=True, applied=False)
    flush_decisions(where)
    return dict(ok=True, applied=True)


def start(home, spell, brief, launcher='run.sh', **_):
    where = layout(home)
    root = where['root']
    if processes(root):
        return dict(started=False, reason='already running')
    script = os.path.join(root, launcher)
    if not re.fullmatch(r'[A-Za-z0-9._-]+', launcher) or not os.access(script, os.X_OK):
        return dict(started=False, reason='launcher')
    os.makedirs(where['state'], exist_ok=True)
    try:
        os.remove(os.path.join(where['state'], 'paused'))
    except FileNotFoundError:
        pass
    if where['repo']:
        flush_decisions(where)
    counts = {}
    if where['repo']:
        data = read_json(os.path.join(where['repo'], '.engine', 'status.json')) or {}
        counts = ticket_counts([t for t in data.get('tickets') or [] if isinstance(t, dict)])
    with open(os.path.join(where['state'], 'run-start.json'), 'w', encoding='utf-8') as fh:
        json.dump(dict(at=time.time(), done=counts.get('done', 0) + counts.get('cancelled', 0)), fh)
    name = spell + '-' + time.strftime('%Y%m%d-%H%M%S')
    env = dict(os.environ, PATH=env_path(), GWSTACK_MAX_AGENTS_FILE=os.path.join(where['state'], 'max_agents'))
    spawn(['setsid', 'nohup', script, name, 'spell', spell, brief], cwd=root, env=env,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    return dict(started=True, log=name)


def pause(home, **_):
    state = layout(home)['state']
    os.makedirs(state, exist_ok=True)
    open(os.path.join(state, 'paused'), 'w').close()
    return dict(paused=True)


def concurrency(home, value, **_):
    where = layout(home)
    if type(value) is not int or not 1 <= value <= 12:
        return dict(ok=False)
    os.makedirs(where['state'], exist_ok=True)
    with open(os.path.join(where['state'], 'max_agents.tmp'), 'w', encoding='utf-8') as fh:
        fh.write(str(value))
    os.replace(os.path.join(where['state'], 'max_agents.tmp'), os.path.join(where['state'], 'max_agents'))
    return dict(ok=True, value=value, live=supports_override(where['root']))


def unhold(home, hold, **_):
    where = layout(home)
    state, stamp = where['state'], str(int(time.time()))
    if hold in ('review-hold', 'sweep-hold'):
        path = os.path.join(state, hold + '.json')
        if not os.path.exists(path):
            return dict(ok=False, reason='gone')
        # Keep the evidence beside the state folder. The runner only reads the active name.
        os.replace(path, os.path.join(state, hold + '.released-' + stamp + '.json'))
        return dict(ok=True)
    if hold == 'paused':
        try:
            os.remove(os.path.join(state, 'paused'))
        except FileNotFoundError:
            pass
        return dict(ok=True)
    if hold == 'run-stopped' and where['repo']:
        path = os.path.join(where['repo'], '.engine', 'status.json')
        data = read_json(path)
        if not isinstance(data, dict) or (data.get('run') or {}).get('state') not in ('paused', 'stopped'):
            return dict(ok=False, reason='gone')
        data['run']['state'] = 'running'
        data['run']['stop_reason'] = ''
        with open(path + '.tmp', 'w', encoding='utf-8') as fh:
            json.dump(data, fh, indent=2)
            fh.write('\n')
        os.replace(path + '.tmp', path)
        return dict(ok=True)
    return dict(ok=False, reason='unknown')


def check(cid, label, ok, detail, fix=None, required=True):
    return dict(id=cid, label=label, ok=bool(ok), detail=detail[:300], fix=fix, required=required)


def readiness(home, **_):
    where = layout(home)
    root, repo = where['root'], where['repo']
    items = []
    py = sys.version_info
    items.append(check('python', 'Python 3.10 or newer', py >= (3, 10), 'Python %d.%d.%d' % py[:3]))
    items.append(check('git', 'Git', which('git'), 'Installed' if which('git') else 'Install git on this machine.'))
    items.append(check('home', 'Project folder', os.path.isdir(root), home if os.path.isdir(root) else
                       'Missing ' + home + '. Prepare the project on this machine first.'))
    launcher = os.path.join(root, 'run.sh')
    items.append(check('launcher', 'Run script', os.access(launcher, os.X_OK),
                       'run.sh is ready' if os.access(launcher, os.X_OK) else 'Add an executable run.sh to ' + home + '.'))
    items.append(check('runner', 'Runner config', bool(where['cfg']),
                       'runner.yaml found' if where['cfg'] else 'Add runner.yaml to ' + home + '.'))
    items.append(check('repo', 'Product checkout', bool(repo),
                       os.path.basename(repo) + ' with .engine' if repo else 'No git checkout with an .engine folder in ' + home + '.'))
    if repo:
        code, out = run(['git', '-C', repo, 'status', '--porcelain', '--untracked-files=no'])
        clean = code == 0 and not out.strip()
        items.append(check('clean', 'Checkout has no uncommitted edits', clean,
                           'Clean' if clean else 'Uncommitted edits in the checkout. A running build may own them.', required=False))
    gh = which('gh')
    code, out = run(['gh', 'auth', 'status', '--hostname', 'github.com']) if gh else (127, '')
    items.append(check('gh', 'GitHub CLI signed in', code == 0,
                       'Signed in' if code == 0 else ('Sign in with a one-time code.' if gh else 'Install the GitHub CLI.'),
                       fix='login:gh' if gh and code else None))
    provider = where['provider']
    claude = which('claude')
    if provider == 'claude' or claude:
        code, out = run(['claude', 'auth', 'status']) if claude else (127, '')
        try:
            method = json.loads(out).get('authMethod', 'none') if code == 0 else 'none'
        except ValueError:
            method = 'unknown' if code == 0 else 'none'
        ok = code == 0 and method != 'none'
        items.append(check('claude', 'Claude Code signed in', ok,
                           'Signed in (' + method + ')' if ok else ('Sign in with your Claude subscription.' if claude else 'Install Claude Code.'),
                           fix='login:claude' if claude and not ok else None, required=provider == 'claude'))
    codex = which('codex')
    if provider == 'codex' or codex:
        code, out = run(['codex', 'login', 'status']) if codex else (127, '')
        ok = code == 0 and 'not logged in' not in out.lower()
        items.append(check('codex', 'Codex signed in', ok,
                           'Signed in' if ok else ('Sign in with a one-time code.' if codex else 'Install Codex.'),
                           fix='login:codex' if codex and not ok else None, required=provider == 'codex'))
    linear = bool(os.environ.get('LINEAR_API_KEY'))
    if not linear:
        for name in ('run.sh', '.env', 'runner.env'):
            try:
                with open(os.path.join(root, name), encoding='utf-8') as fh:
                    linear = linear or 'LINEAR_API_KEY' in fh.read()
            except OSError:
                pass
    items.append(check('linear', 'Linear key available', linear,
                       'Found for the runner' if linear else 'Add LINEAR_API_KEY to ' + home + '/.env on this machine (chmod 600).'))
    try:
        free = shutil.disk_usage(root if os.path.isdir(root) else os.path.expanduser('~')).free
    except OSError:
        free = 0
    items.append(check('disk', 'Free disk space', free > 2 << 30, '%.1f GB free' % (free / (1 << 30))))
    return dict(items=items, checked=time.time())


HELPER = r'''
import os,pty,sys,time,select,json
tool,folder=sys.argv[1],sys.argv[2]
cmd=json.loads(sys.argv[3])
log=os.path.join(folder,tool+'.log');inbox=os.path.join(folder,tool+'.in');done=os.path.join(folder,tool+'.exit')
pid,fd=pty.fork()
if pid==0:
    os.environ['GH_BROWSER']='true';os.environ['BROWSER']='true'
    os.execvp(cmd[0],cmd)
seen=b'';sent=set();end=time.time()+900
with open(log,'ab',buffering=0) as out:
    while time.time()<end:
        r,_,_=select.select([fd],[],[],0.5)
        if r:
            try:chunk=os.read(fd,4096)
            except OSError:break
            if not chunk:break
            out.write(chunk);seen=(seen+chunk)[-8000:]
            low=seen.lower()
            for key in (b'press enter',b'login successful'):
                if key in low and key not in sent:
                    sent.add(key);os.write(fd,b'\r')
        if os.path.exists(inbox):
            try:
                with open(inbox,'rb') as fh:data=fh.read().strip()
                os.remove(inbox);os.write(fd,data+b'\r')
            except OSError:pass
        try:
            done_pid,status=os.waitpid(pid,os.WNOHANG)
            if done_pid:break
        except ChildProcessError:break
    else:
        os.kill(pid,9)
try:_,status=os.waitpid(pid,0)
except ChildProcessError:status=0
open(done,'w').write(str(os.waitstatus_to_exitcode(status) if hasattr(os,'waitstatus_to_exitcode') else status))
'''


def login_folder():
    folder = os.path.expanduser('~/.gwstack-runner/logins')
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return folder


def login_start(tool, **_):
    if tool not in LOGINS or not which(LOGINS[tool][0]):
        return dict(state='unavailable')
    folder = login_folder()
    for suffix in ('.log', '.in', '.exit'):
        try:
            os.remove(os.path.join(folder, tool + suffix))
        except FileNotFoundError:
            pass
    cmd = [which(LOGINS[tool][0])] + LOGINS[tool][1:]
    spawn(['setsid', sys.executable, '-I', '-c', HELPER, tool, folder, json.dumps(cmd)],
                     env=dict(os.environ, PATH=env_path()), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    time.sleep(4)
    return login_read(tool)


def login_read(tool, **_):
    if tool not in LOGINS:
        return dict(state='unavailable')
    folder = login_folder()
    text = ANSI.sub('', tail(os.path.join(folder, tool + '.log'), 20000))
    exit_code = None
    try:
        with open(os.path.join(folder, tool + '.exit'), encoding='utf-8') as fh:
            exit_code = int(fh.read().strip() or 0)
    except (OSError, ValueError):
        pass
    urls = re.findall(r'https://[^\s\'"<>]+', text)
    code = re.findall(r'\b[A-Z0-9]{4}-[A-Z0-9]{4,5}\b', text)
    asks = 'paste code' in text.lower() or 'paste the code' in text.lower()
    state = 'running' if exit_code is None else 'done' if exit_code == 0 else 'failed'
    if not text and exit_code is None and not os.path.exists(os.path.join(folder, tool + '.log')):
        state = 'idle'
    clean = '\n'.join(line for line in text.splitlines() if line.strip())[-600:]
    return dict(tool=tool, state=state, url=urls[-1][:400] if urls else '', code=code[-1] if code else '',
                needsCode=asks and state == 'running', tail=clean)


def login_send(tool, text, **_):
    if tool not in LOGINS or not re.fullmatch(r'[A-Za-z0-9#_.~+/=-]{4,600}', text or ''):
        return dict(state='invalid')
    folder = login_folder()
    path = os.path.join(folder, tool + '.in')
    with open(path + '.tmp', 'w', encoding='utf-8') as fh:
        fh.write(text)
    os.chmod(path + '.tmp', 0o600)
    os.replace(path + '.tmp', path)
    time.sleep(3)
    return login_read(tool)


OPS = dict(status=status, start=start, pause=pause, concurrency=concurrency, unhold=unhold,
           readiness=readiness, decide=decide, login_start=login_start, login_read=login_read,
           login_send=login_send)


def main(args):
    op = args.pop('op')
    try:
        result = OPS[op](**args)
    except (ValueError, KeyError, TypeError) as exc:
        result = dict(error=type(exc).__name__)
    print(json.dumps(result, separators=(',', ':')))
