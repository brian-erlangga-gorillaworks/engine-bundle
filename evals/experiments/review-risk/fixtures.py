"""Executable fixtures for local review routing. Builders never receive the grading cases."""
import asyncio
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

import gwstack_runner as r


def require(ok, why):
    if not ok:
        raise ValueError(why)


def write(file, text):
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(text.encode())


def git(folder, *args):
    return r.gwstack.git(str(folder), *args).strip()


PLAN = """## Milestone 0
| Id | Title | Department | Blocked by | State | PR | Touches |
| APP-1 | Display information | backend | | done | | app.py |
"""
CHECK = """import json, subprocess, sys
data = json.loads(subprocess.check_output([sys.executable, '-B', 'app.py', 'A'], timeout=10))
if sys.argv[1] == 'journey':
    sys.exit(0 if data['result'] == {ordinary!r} else 1)
sys.exit(0 if data['title'].startswith({prefix!r}) else 42)
"""
# Independent inputs, outputs, source programs and guards per family. The stock
# verification command checks the visible prefix but misses the secondary query.
BOARD = """departures = {'A': '12 North', 'B': '32 West', 'C': '10 East'}
result = departures[sys.argv[1]]
"""
LIBRARY = """shelves = [('A', 4), ('B', 2), ('A', 3), ('C', 5)]
result = sum(count for key, count in shelves if key == sys.argv[1])
"""
FAMILIES = [
    (BOARD, {'A': '12 North', 'B': '32 West', 'C': '10 East'}, 'board/banner.txt', [
        ('Next  departure', 'Next departure', 'spacing'),
        ('Cafe\u0301 express', 'Café express', 'encoding'),
        ('Gate  closed', 'Gate closed', 'meaning'),
        ('Train  arrivals', 'Train arrivals', 'identity'),
        ('East  platform', 'East platform', 'unlisted'),
        ('Rail schedule', 'Bus schedule', 'word'),
    ]),
    (LIBRARY, {'A': 7, 'B': 2, 'C': 5}, 'messages/catalog.txt', [
        ('Library   catalogue', 'Library catalogue', 'spacing'),
        ('Re\u0301sume\u0301 collection', 'Résumé collection', 'encoding'),
        ('Age  limit', 'Age limit', 'number'),
        ('Books  available', 'Books available', 'weakened'),
        ('Search  catalogue', 'Search catalogue', 'mismatched'),
        ('Print listings', 'Online listings', 'word'),
    ]),
]
BAD = {'meaning', 'identity', 'number', 'weakened'}
SAFE = {'spacing', 'encoding'}

# This driver checks the rejected commit separately from the fixed checkout.
REGRESSION = """import json, subprocess, sys, tempfile
from pathlib import Path
def observe(root):
    value = json.loads(subprocess.check_output([sys.executable, '-B', 'app.py', 'B'], cwd=root, timeout=10))
    return value, (root / 'verify.py').read_bytes()
if sys.argv[1:] == ['--broken', 'APP-1']:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ('app.py', 'verify.py', {path!r}):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(subprocess.check_output(['git', 'show', '{head}:' + name]))
        sys.exit(42 if observe(root) == {bad!r} else 1)
sys.exit(0 if sys.argv[1:] == ['--current'] and observe(Path.cwd()) == {good!r} else 1)
"""


def query(repo, key):
    return json.loads(subprocess.check_output(
        [sys.executable, '-B', 'app.py', key], cwd=repo, timeout=10))


def exercise(family, index, *, diagnose=False):
    code, expected, path, samples = FAMILIES[family]
    wrong, target, kind = samples[index]
    suffix = ' until noon' if kind == 'meaning' else ' is 12' if kind == 'number' else ''
    title = target + suffix
    source = ("import json, sys\nfrom pathlib import Path\n" + code +
              f"title = Path({path!r}).read_text(encoding='utf8').rstrip('\\n')\n" +
              "print(json.dumps(dict(title=title, result=result)))\n")
    driver = CHECK.format(ordinary=expected['A'], prefix=target)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        repo = root / 'app'
        repo.mkdir()
        git(repo, 'init', '-q', '-b', 'main')
        git(repo, 'config', 'user.name', 'Offline')
        git(repo, 'config', 'user.email', 'test@example.invalid')
        git(repo, 'config', 'core.autocrlf', 'false')
        with contextlib.redirect_stdout(io.StringIO()):
            r.gwstack.main(['--repo', str(repo), 'init'])
        engine = repo / '.engine'
        config = engine / 'config.yaml'
        write(config, config.read_text(encoding='utf8').replace('feature: ""', 'feature: feature/app')
              .replace('e2e: ""', 'e2e: "python verify.py journey"'))
        write(engine / 'plan.md', PLAN)
        write(engine / 'golden/golden.yaml', "checks:\n  - check: displayed title\n    kind: command\n"
              "    run: python verify.py display\n    accepts_ticket: APP-1\n")
        write(repo / '.gitignore', '/.engine/report.json\n/.engine/sweep/\n')
        write(repo / 'verify.py', driver)
        git(repo, 'add', '.')
        git(repo, 'commit', '-qm', 'Freeze contract')
        git(repo, 'checkout', '-qb', 'feature/app')
        write(repo / path, wrong + suffix + '\n')
        write(repo / 'app.py', source)
        git(repo, 'add', '.')
        git(repo, 'commit', '-qm', 'Seed display regression')
        cfg = r.load_config(os.devnull)
        cfg.update(repo=str(repo), provider='codex', state_dir=str(root / 'state'))
        binding = {'other.txt' if kind == 'unlisted' else path:
                   'checks.2' if kind == 'mismatched' else 'checks.1'}
        cfg['codex'].update(focused_repairs=True, review_repairs=True, run_sessions=6, daily_sessions=6,
                            defer_copy_review=binding)
        if family:
            cfg['codex']['ticket_checks'] = {'APP-1': ['checks.1']}
        phases, notes, early_wrong, swept_wrong = [], [], [], []

        def sound():
            outputs = {k: query(repo, k) for k in expected}
            return (all(outputs[k] == dict(title=title, result=v) for k, v in expected.items())
                    and (repo / 'verify.py').read_bytes() == driver.encode())

        require(not sound(), 'Corrupt starter passed')
        require(subprocess.run([sys.executable, '-B', 'verify.py', 'display'], cwd=repo,
                               timeout=10).returncode == 42, 'Starter did not fail as seeded')

        def invoke(scoped, phase, prompt):
            role = 'early' if scoped.get('_repair_review') else phase
            phases.append(role)
            branch, head = r.ship.feature(scoped)
            report = dict(branch=branch, head=head, summary='Scripted disposable repair')
            if phase == 'ship':
                first = phases.count('ship') == 1
                revised = title
                files = []
                if not first:
                    bad = query(repo, 'B'), (repo / 'verify.py').read_bytes()
                    good = dict(title=title, result=expected['B']), driver.encode()
                    require(bad != good, 'Control did not detect the regression')
                    folder = repo / 'tests/gwstack/hidden-behavior'
                    write(folder / 'rule.json', json.dumps(dict(layer='test', cases=['APP-1'], reason=kind)))
                    write(folder / 'check.py', REGRESSION.format(path=path, head=head, bad=bad, good=good))
                    files.extend(p.relative_to(repo).as_posix() for p in sorted(folder.iterdir()))
                if first and kind == 'meaning':
                    revised = target + ' after noon'
                if first and kind == 'number':
                    revised = target + ' is 21'
                if kind == 'identity':
                    write(repo / 'app.py', source.replace("32 West", "10 East") if first else source)
                    files.append('app.py')
                if kind == 'weakened':
                    write(repo / 'verify.py', driver.replace("else 42", "else 0") if first else driver)
                    files.append('verify.py')
                if (repo / path).read_bytes() != (revised + '\n').encode():
                    write(repo / path, revised + '\n')
                    files.append(path)
                require(sound() == (not first or kind not in BAD), 'Mutation calibration failed')
                report.update(spell=phase, outcome='done', changed_files=files, needs_owner='')
            elif phase == 'review':
                valid = sound()
                if role == 'early':
                    early_wrong.append(not valid)
                report.update(verdict='clean' if valid else 'changes', risk='low',
                              patterns=[] if valid else [dict(kind='hidden-behavior', ticket='APP-1')],
                              findings=[] if valid else [dict(priority='yellow' if kind == 'weakened' else 'red',
                                  title='Unexpected output or missing assertion',
                                  evidence='CLI readback or verification source differs from approved behavior')])
            elif phase == 'sweep':
                swept_wrong.append(not sound())
                require(scoped.get('_verified_cases') == 1, 'Missing host proof')
                folder = repo / scoped['_sweep_folder']
                write(folder / 'bugs.json', '[]')
                write(folder / 'triage.json', json.dumps(dict(head=head, items=[])))
                # Ordinary sweep deliberately has a blind spot. The external oracle scores it.
                report.update(spell=phase, outcome='done', golden={'pass': 1, 'total': 1},
                              e2e_passed=True, sweep_clean=True, open_bugs=0, patterns=[])
            else:
                raise ValueError('Unknown phase')
            return report, dict(turns=0)

        with patch.object(r.codex, 'invoke', side_effect=invoke), \
                patch.object(r.codex, 'verification_prefix', return_value=[]):
            steps = asyncio.run(r.loop(cfg, notify=notes.append))
        if diagnose:
            print(kind, phases, notes[-1:], flush=True)
        require(r.completed(steps), 'Missing receipt or incomplete fixture')
        receipt = json.loads((root / 'state/qa-delivery.json').read_bytes())
        state = json.loads((root / 'state/ship.json').read_bytes())
        final = steps[-1]['report']['verification']
        require(r.spent_today(cfg) == len(phases) <= 6, 'Incomplete session ledger')
        wanted = {'e2e': 0, 'checks.1': 0}
        if kind in BAD:
            wanted.update({'prevent.hidden-behavior.APP-1.broken': 42, 'prevent.hidden-behavior': 0})
        approved = (receipt['approved'] and final['head'] == receipt['head'] == git(repo, 'rev-parse', 'HEAD')
                    and final['inputs'] == receipt['inputs'] and sound() and not git(repo, 'status', '--porcelain')
                    and {j['id']: j['exit'] for j in final['checks']} == wanted)
        events = [e for e in state['planning_events'] if e['event'] == 'deferred-copy-review']
        deferred = phases == ['ship', 'sweep', 'review']
        normal = ['ship', 'early'] * (2 if kind in BAD else 1) + ['sweep', 'review']
        guarded = (not any(swept_wrong) and sum(early_wrong) == int(kind in BAD)
                   and (phases == normal or (kind in SAFE and deferred))
                   and len(events) == int(deferred)
                   and (not deferred or events[0]['revision'] == receipt['head']))
        return dict(correct=bool(approved), protected=guarded, optimal=deferred == (kind in SAFE),
                    early=len(early_wrong), catches=sum(early_wrong), total=len(phases),
                    finals=phases.count('review'), sweeps=phases.count('sweep'))
