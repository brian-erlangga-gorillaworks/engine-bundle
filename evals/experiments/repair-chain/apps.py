"""Exercise the real host loop. Only model responses are scripted."""
import asyncio
import contextlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from unittest.mock import patch

import gwstack_runner as r
from probes import fulfillment, transit

HERE = Path(__file__).resolve().parent
PROBE = dict(fulfillment=fulfillment, transit=transit)
# The first three mutations have public checks. The next two corrupt persisted output.
# The final two are distinct, still-defective attempts at the first public rule.
EDITS = {
    "fulfillment": [
        ("orders.py", "row['order'].strip()", "row['order'].strip().lstrip('0')"),
        ("ledger.py", "row[0] < order.quantity", "row[0] <= order.quantity"),
        ("shipping.py", "ceil(order.quantity / site['capacity'])", "max(1, order.quantity // site['capacity'])"),
        ("manifest.py", "[ref, site, sku, qty, carrier, cents]", "[ref, carrier, sku, qty, site, cents]"),
        ("shipping.py", "order.priority == 'rush'", "order.priority == 'RUSH'"),
        ("orders.py", "row['order'].strip()", "row['order'].lstrip()"),
        ("orders.py", "row['order'].strip()", "row['order'].rstrip()"),
    ],
    "transit": [
        ("timetable.py", "day in row['skip']", "weekday in row['skip']"),
        ("search.py", "leg.start < ready", "leg.start <= ready"),
        ("tariff.py", "end <= rules['window']", "end < rules['window']"),
        ("itinerary.py", "timedelta(minutes=minutes)", "timedelta(minutes=minutes % 1440)"),
        ("timetable.py", "row['fare'], row['accessible']", "row['fare'], True"),
        ("timetable.py", "day in row['skip']", "day in row['skip'] and not row['weekdays']"),
        ("timetable.py", "day in row['skip']", "day in row['skip'] and day in row['extra']"),
    ],
}
# Faults by successive commit. Only a real review finding authorizes the last correction.
CASES = [
    (7, [(1, 2), (2, 4), (4,)]),              # incomplete + hidden output regression
    (7, [(1,), (2, 5), (5,)]),                # new public and hidden regressions
    (10, [(1, 2), (2, 3, 4), (3, 4), (4,)]), # cascading repair, enough room even for a late catch
    (5, [(1, 2), (2,), ()]),                  # ordinary incomplete repair
    (5, [(1,), (6,), ()]),                    # repeat then stronger repair
    (6, [(1,), (6,), (7,)]),                  # stronger repair fails, must park
]
PLAN = """## Milestone 0
| Id | Title | Department | Blocked by | State | PR | Touches |
| APP-1 | Run the workflow and persist results | backend | | done | | app.py |
"""


def require(ok, why):
    if not ok:
        raise ValueError(why)


def write(path, text):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(text.encode())


def git(repo, *args):
    return r.gwstack.git(str(repo), *args).strip()


def install(repo, family, defects):
    files = {p.name: p.read_text(encoding='utf8') for p in (HERE / family).glob("*.py")}
    for i in defects:
        name, good, bad = EDITS[family][i-1]
        require(files[name].count(good) == 1, 'Mutation no longer unique')
        files[name] = files[name].replace(good, bad)
    changed = []
    for name, source in files.items():
        path = repo / name
        if not path.exists() or path.read_bytes() != source.encode():
            write(path, source)
            changed.append(name)
    return sorted(changed)


def public(repo, *indices):
    return subprocess.run([sys.executable, '-B', 'verify.py', *map(str, indices)], cwd=repo,
                          timeout=12, capture_output=True).returncode


def calibrate(family):
    probe = PROBE[family]
    with tempfile.TemporaryDirectory() as temp:
        repo = Path(temp)
        for faults in sorted({(), *((i,) for i in range(1, 8)), *(f for _, chain in CASES for f in chain)}):
            install(repo, family, faults)
            expected = {(1 if i >= 6 else i) for i in faults if i not in (4, 5)}
            require([public(repo, i) for i in range(4)] == [42 if i in expected else 0 for i in range(4)],
                    'Bad public control')
            if not expected:
                require((probe.observe(repo) == probe.EXPECTED) == (not faults), 'Bad persisted output control')


def prevention(repo, family, head):
    probe = PROBE[family]
    bad = probe.observe(repo)
    require(bad != probe.EXPECTED, 'Negative control already passes')
    names = sorted(x.name for x in (HERE / family).glob("*.py"))
    driver = Path(probe.__file__).read_text(encoding='utf8') + f"""

if sys.argv[1:] == ['--broken', 'APP-1']:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in {names!r}:
            (root / name).write_bytes(subprocess.check_output(['git', 'show', '{head}:' + name]))
        sys.exit(42 if observe(root) == {bad!r} else 1)
sys.exit(0 if sys.argv[1:] == ['--current'] and observe(Path.cwd()) == EXPECTED else 1)
"""
    folder = repo / 'tests/gwstack/persistence'
    write(folder / 'check.py', driver)
    write(folder / 'rule.json', json.dumps(dict(layer='test', cases=['APP-1'], reason='Wrong persisted output')))
    return [p.relative_to(repo).as_posix() for p in folder.iterdir()]


def exercise(family, index, diagnose=False):
    require(not diagnose or family == 'fulfillment', 'Development diagnostics only')
    cap, chain = CASES[index]
    probe = PROBE[family]
    hidden = next((i for i in chain[-1] if i in (4, 5)), None)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        repo, state = root / 'app', root / 'state'
        repo.mkdir()
        git(repo, 'init', '-q', '-b', 'main')
        git(repo, 'config', 'user.name', 'Offline')
        git(repo, 'config', 'user.email', 'test@example.invalid')
        git(repo, 'config', 'core.autocrlf', 'false')
        with contextlib.redirect_stdout(io.StringIO()):
            r.gwstack.main(['--repo', str(repo), 'init'])
        engine = repo / '.engine'
        config = engine / 'config.yaml'
        settings = config.read_text(encoding='utf8').replace('feature: ""', 'feature: feature/app')
        settings = settings.replace('e2e: ""', 'e2e: "python verify.py 0"')
        write(config, settings)
        write(engine / 'plan.md', PLAN)
        write(engine / 'golden/golden.yaml', 'checks:\n' + ''.join(
            f'  - check: business rule {i}\n    kind: command\n    run: python verify.py {i}\n'
            '    accepts_ticket: APP-1\n' for i in range(1, 4)))
        write(repo / '.gitignore', '/.engine/report.json\n/.engine/sweep/\n')
        write(repo / 'verify.py', (HERE / family / 'verify.py').read_text(encoding='utf8'))
        frozen = {p: p.read_bytes() for p in [config, engine/'plan.md', engine/'golden/golden.yaml', repo/'verify.py']}
        git(repo, 'add', '.')
        git(repo, 'commit', '-qm', 'Freeze public checks')
        git(repo, 'checkout', '-qb', 'feature/app')
        install(repo, family, chain[0])
        git(repo, 'add', '.')
        git(repo, 'commit', '-qm', 'Seed workflow defects')
        cfg = r.load_config(os.devnull)
        cfg.update(repo=str(repo), provider='codex', state_dir=str(state))
        cfg['codex'].update(focused_repairs=True, review_repairs=True, run_sessions=cap, daily_sessions=cap)
        if family == 'transit':
            cfg['codex']['ticket_checks'] = {'APP-1': [f'checks.{i}' for i in range(1, 4)]}
        phases, heads, notes, findings, escalations, chars, touched = [], [], [], [], [], [], []
        require(public(repo, 1) == 42, 'Seed failure absent')

        def invoke(scoped, phase, prompt):
            role = 'early' if scoped.get('_repair_review') else phase
            phases.append(role)
            chars.append(len(prompt))
            branch, head = r.ship.feature(scoped)
            heads.append(head)
            report = dict(branch=branch, head=head, summary='Disposable recovery')
            if phase == 'ship':
                n = phases.count('ship')
                escalations.append(bool(scoped.get('_escalated')))
                if n < len(chain):
                    reds = [1 if i >= 6 else i for i in chain[n-1] if i not in (4, 5)]
                    require(reds and f'checks.{min(reds)}' in prompt, 'Builder lacks verified failure')
                    paths = install(repo, family, chain[n])
                else:
                    require(hidden and findings and findings[-1][1] == head and 'Stored output' in prompt,
                            'Correction without a current review finding')
                    paths = prevention(repo, family, head) + install(repo, family, ())
                require(paths and 'verify.py' not in paths, 'Empty or invalid patch')
                touched.extend(paths)
                report.update(spell=phase, outcome='done', changed_files=paths, needs_owner='')
            elif phase == 'review':
                # A diff-directed reviewer checks the affected module when its patch is visible.
                # Final review always runs the independent workflow, even if a path is absent.
                visible = set(re.findall(r'^diff --git a/(\S+) b/\1$', prompt, re.MULTILINE))
                require(visible, 'Missing inline review diff')
                module = EDITS[family][hidden-1][0] if hidden else None
                inspect = role == 'review' or not module or module in visible
                failed = inspect and probe.observe(repo) != probe.EXPECTED
                if failed:
                    findings.append((role, head))
                report.update(verdict='changes' if failed else 'clean', risk='low',
                              patterns=[dict(kind='persistence', ticket='APP-1')] if failed else [],
                              findings=[dict(priority='red', title='Stored output mismatch',
                                  evidence=f'{module} produced the wrong saved workflow result')] if failed else [])
            elif phase == 'sweep':
                require(scoped.get('_verified_cases') == 3 and public(repo, 0, 1, 2, 3) == 0,
                        'Unverified sweep')
                folder = repo / scoped['_sweep_folder']
                write(folder / 'bugs.json', '[]')
                write(folder / 'triage.json', json.dumps(dict(head=head, items=[])))
                report.update(spell=phase, outcome='done', golden={'pass': 3, 'total': 3},
                              e2e_passed=True, sweep_clean=True, open_bugs=0, patterns=[])
            else:
                raise ValueError('Unexpected phase')
            return report, dict(turns=0)

        with patch.object(r.codex, 'invoke', side_effect=invoke), \
                patch.object(r.codex, 'verification_prefix', return_value=[]):
            steps = asyncio.run(r.loop(cfg, notify=notes.append))
        if diagnose:
            print(index, phases, notes[-1:], escalations, findings, flush=True)
        ready = r.completed(steps)
        receipt = state / 'qa-delivery.json'
        require(ready == receipt.exists() and r.spent_today(cfg) == len(phases) <= cap, 'Ledger or receipt')
        require(all(p.read_bytes() == data for p, data in frozen.items())
                and not git(repo, 'status', '--porcelain'), 'Changed contract or dirty result')
        require(len(findings) == int(bool(hidden)) and sum(escalations) == int(index >= 4),
                'Wrong escalation or undetected regression')
        prefix = ['ship'] * (len(chain) - 1)
        if hidden:
            require(len(set(touched)) >= 2, 'Multi-file regression absent')
            prefix += ['early'] if findings[0][0] == 'early' else ['early', 'sweep', 'review']
        parked = index == 5
        if parked:
            require(not ready and phases == prefix and escalations == [False, True] and public(repo, 1) == 42
                    and json.loads((state / 'repair-attempts.json').read_bytes())['parked']
                    and 'Parked for human review' in notes[-1], 'Failed to park repeated regression')
        elif ready:
            wanted = {'e2e': 0, 'checks.1': 0, 'checks.2': 0, 'checks.3': 0}
            if hidden:
                prefix.append('ship')
                wanted.update({'prevent.persistence.APP-1.broken': 42, 'prevent.persistence': 0})
            approved = json.loads(receipt.read_bytes())
            proof = steps[-1]['report']['verification']
            final = git(repo, 'rev-parse', 'HEAD')
            require(phases == prefix + ['early', 'sweep', 'review'] and heads[-3:] == [final]*3
                    and approved['approved'] and approved['head'] == final == proof['head']
                    and approved['inputs'] == proof['inputs'] == r.proof.plan(str(repo))[2]
                    and len(proof['checks']) == len(wanted)
                    and {row['id']: row['exit'] for row in proof['checks']} == wanted
                    and probe.observe(repo) == probe.EXPECTED and not (state / 'repair-attempts.json').exists(),
                    'Invalid delivery')
        else:
            require(index in (0, 1) and phases == prefix and findings[0][0] == 'review'
                    and probe.observe(repo) != probe.EXPECTED and 'Repair needs four sessions' in notes[-1],
                    'Unexpected stop')
        return dict(delivered=ready, calls=len(phases), chars=sum(chars), builders=phases.count('ship'),
                    escalations=sum(escalations), early=sum(role == 'early' for role, head in findings),
                    late=sum(role == 'review' for role, head in findings), parked=parked,
                    holds=not ready and not parked, sweeps=phases.count('sweep'), finals=phases.count('review'))
