"""An isolated runner process. Test control and trace are never supplied to the runner."""
import asyncio
import contextlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
engine = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(engine / 'runner'), str(HERE), str(HERE.parent / 'repair-chain')]
import apps as fixture
import oracle
from apps import git, install, public, require, write

r = fixture.r
require(Path(r.ENGINE).resolve() == engine, 'Wrong runner')
# Stage, invocation ceiling, broken and successive app revisions.
CASES = [
    (['builder'], 5, [(1,), ()]),
    (['partial'], 7, [(1, 2), (2, 4), (4,)]),
    (['committed'], 6, [(1,), (4,)]),
    (['review'], 7, [(1,), (4,)]),
    (['sweep'], 5, [(1,), ()]),
    (['partial', 'review'], 8, [(1, 2), (2, 4), (4,)]),
    (['dirty'], 5, [(1,), ()]),
    (['escalated'], 6, [(1,), (6,)]),
    (['sweep'], 5, [(1,), ()]),  # mapped campaign must retain its incomplete evidence
]


def select(family):
    if family == 'sensors':
        fixture.HERE = HERE
        fixture.PROBE[family] = oracle
        scale = ('ingest.py', 'value *= 100', 'value *= 10')
        fixture.EDITS[family] = [
            scale,
            ('aggregate.py', 'max(values) >= 120', 'max(values) > 120'),
            None,
            ('report.py', 'writer.writerow([station, day', 'writer.writerow([station.upper(), day'),
            None,
            ('ingest.py', 'value *= 100', 'value *= 1000'),
        ]
    return fixture.PROBE[family]


def setup(repo, family, initial):
    repo.mkdir()
    git(repo, 'init', '-q', '-b', 'main')
    git(repo, 'config', 'user.name', 'Offline')
    git(repo, 'config', 'user.email', 'offline@example.invalid')
    git(repo, 'config', 'core.autocrlf', 'false')
    with contextlib.redirect_stdout(io.StringIO()):
        r.gwstack.main(['--repo', str(repo), 'init'])
    eng = repo / '.engine'
    config = eng / 'config.yaml'
    settings = config.read_text(encoding='utf8').replace('feature: ""', 'feature: feature/app')
    write(config, settings.replace('e2e: ""', 'e2e: "python verify.py 0"'))
    write(eng / 'plan.md', fixture.PLAN)
    write(eng / 'golden/golden.yaml', 'checks:\n' + ''.join(
        f'  - check: output rule {i}\n    kind: command\n    run: python verify.py {i}\n'
        '    accepts_ticket: APP-1\n' for i in range(1, 4)))
    write(repo / '.gitignore', '/.engine/report.json\n/.engine/sweep/\n')
    write(repo / 'verify.py', (fixture.HERE / family / 'verify.py').read_text(encoding='utf8'))
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'Lock acceptance')
    git(repo, 'checkout', '-qb', 'feature/app')
    install(repo, family, initial)
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'Seed defects')
    require(public(repo, 1) == 42, 'Bad starter')


def exercise(root, family, index, iteration):
    probe = select(family)
    cuts, cap, chain = CASES[index]
    cut = cuts[iteration] if iteration < len(cuts) else ''
    repo, state = root / 'app', root / 'state'
    trace = root / 'trace.json'
    hidden = 4 in chain[-1]
    if not iteration:
        setup(repo, family, chain[0])
    cfg = r.load_config(os.devnull)
    cfg.update(repo=str(repo), provider='codex', state_dir=str(state))
    cfg['codex'].update(focused_repairs=True, review_repairs=True, run_sessions=cap, daily_sessions=cap)
    if index == 8 or (index != 4 and family == 'sensors'):
        cfg['codex']['ticket_checks'] = {'APP-1': [f'checks.{i}' for i in range(1, 4)]}
    data = json.loads(trace.read_bytes()) if iteration else dict(
        calls=[], chars=0, cuts=[], patches=0, findings=[], reruns=[], initial=git(repo, 'rev-parse', 'HEAD'))
    calls = data['calls']
    notes = []
    receipt = state / 'qa-delivery.json'
    require(not receipt.exists() and len(calls) == r.spent_today(cfg) and len(data['cuts']) == iteration,
            'Invalid restart, missing charge or premature receipt')

    def stop(stage):
        if cut == stage:
            require(not receipt.exists() and r.spent_today(cfg) == len(calls), 'Interrupted ledger mismatch')
            data['cuts'].append(stage)
            data['head'] = git(repo, 'rev-parse', 'HEAD')
            data['dirty'] = git(repo, 'status', '--porcelain')
            write(trace, json.dumps(data))
            os._exit(76)  # no exception cleanup, scope unwinding or exit handlers

    def notify(message):
        notes.append(message)
        if 'Repair check checks.2 failed.' in message:
            stop('partial')

    advance = r.repair.Repairs.advanced
    def advanced(self, head, *args, **kwargs):
        advance(self, head, *args, **kwargs)
        stop('committed')

    run = r.proof.run
    def checked(*args, **kwargs):
        result = run(*args, **kwargs)
        data['reruns'].append([iteration, result['head']])
        return result

    def invoke(scoped, phase, prompt):
        role = 'early' if scoped.get('_repair_review') else phase
        branch, head = r.ship.feature(scoped)
        calls.append([role, head])
        data['chars'] += len(prompt)
        report = dict(branch=branch, head=head, summary='Offline recovery')
        if phase == 'ship':
            stop('builder')
            if scoped.get('_escalated'):
                stop('escalated')
                raise ValueError('Unexpected stronger session')
            if cut == 'dirty':
                write(repo / 'unfinished.py', 'draft = True\n')
                stop('dirty')
            n = data['patches'] + 1
            if n < len(chain):
                require(f'checks.{min(chain[n-1])}' in prompt, 'Missing public failure')
                paths = install(repo, family, chain[n])
            else:
                require(hidden and data['findings'][-1][1] == head and 'Stored output' in prompt,
                        'Unauthorized correction')
                paths = fixture.prevention(repo, family, head) + install(repo, family, ())
            require(paths and 'verify.py' not in paths, 'Missing or invalid edit')
            data['patches'] = n
            report.update(spell=phase, outcome='done', changed_files=paths, needs_owner='')
        elif phase == 'review':
            if role == 'early':
                stop('review')
            require([iteration, head] in data['reruns'], 'Review without fresh proof')
            visible = set(re.findall(r'^diff --git a/(\S+) b/\1$', prompt, re.MULTILINE))
            require(visible, 'Missing review diff')
            module = fixture.EDITS[family][3][0]
            failed = (role == 'review' or module in visible) and probe.observe(repo) != probe.EXPECTED
            if failed:
                data['findings'].append([role, head, scoped.get('_pr_base')])
            report.update(verdict='changes' if failed else 'clean', risk='low',
                          patterns=[dict(kind='persistence', ticket='APP-1')] if failed else [],
                          findings=[dict(priority='red', title='Stored output mismatch',
                                         evidence=f'{module} changed the stored result')] if failed else [])
        elif phase == 'sweep':
            stop('sweep')
            require([iteration, head] in data['reruns'] and scoped.get('_verified_cases') == 3
                    and public(repo, 0, 1, 2, 3) == 0, 'Sweep without full proof')
            folder = repo / scoped['_sweep_folder']
            write(folder / 'bugs.json', '[]')
            write(folder / 'triage.json', json.dumps(dict(head=head, items=[])))
            report.update(spell=phase, outcome='done', golden={'pass': 3, 'total': 3},
                          e2e_passed=True, sweep_clean=True, open_bugs=0, patterns=[])
        else:
            raise ValueError('Unexpected phase')
        return report, dict(turns=0)

    with patch.object(r.codex, 'invoke', side_effect=invoke), \
            patch.object(r.codex, 'verification_prefix', return_value=[]), \
            patch.object(r.repair.Repairs, 'advanced', advanced), patch.object(r.proof, 'run', checked):
        steps = asyncio.run(r.loop(cfg, notify=notify))
    roles = [x[0] for x in calls]
    if family == 'fulfillment' and os.getenv('RESTART_DIAGNOSTICS'):
        print(index, roles, notes[-1:], flush=True)
    ready = r.completed(steps)
    final = git(repo, 'rev-parse', 'HEAD')
    require(not cut and data['cuts'] == cuts and ready == receipt.exists()
            and len(calls) == r.spent_today(cfg) <= cap, 'Lost charge or skipped cut')
    require(not git(repo, 'diff', '--name-only', 'main', '--', '.engine', 'verify.py'),
            'Changed contract or tests')
    require(int(git(repo, 'rev-list', '--count', data['initial'] + '..HEAD')) == data['patches'],
            'Repeated or missing commits')
    if index == 6:
        require(not ready and roles == ['ship'] and data['head'] == final and 'Uncommitted' in notes[-1]
                and (repo/'unfinished.py').read_bytes() == b'draft = True\n'
                and git(repo, 'status', '--porcelain') == data['dirty'], 'Dirty work lost or resumed')
    elif index == 7:
        require(not ready and roles == ['ship', 'ship'] and data['head'] == final
                and 'Repair parked' in notes[-1] and json.loads((state/'repair-attempts.json').read_bytes())['parked'],
                'Escalation was spent twice')
    elif index == 8:
        records = list(state.glob('verification-*.json'))
        require(not ready and roles == ['ship', 'early', 'sweep'] and data['head'] == final
                and 'Incomplete sweep' in notes[-1] and len(records) == 1
                and json.loads(records[0].read_bytes())['rounds'][-1]['state'] == 'pending',
                'Lost incomplete campaign evidence')
    elif ready:
        proof = steps[-1]['report']['verification']
        approved = json.loads(receipt.read_bytes())
        expected = {'e2e': 0, 'checks.1': 0, 'checks.2': 0, 'checks.3': 0}
        if hidden:
            expected.update({'prevent.persistence.APP-1.broken': 42, 'prevent.persistence': 0})
            require(len(data['findings']) == 1 and data['findings'][0][::2] == ['early', data['initial']]
                    and roles.count('sweep') == 1, 'Lost cumulative review scope')
        clean_roles = roles.copy()
        if 'builder' in cuts:
            clean_roles.remove('ship')
        if 'review' in cuts:
            clean_roles.remove('early')
        if 'sweep' in cuts:
            clean_roles.remove('sweep')
        expected_roles = ['ship']*(len(chain)-1) + (['early', 'ship'] if hidden else []) + ['early','sweep','review']
        require(clean_roles == expected_roles and calls[-1][1] == calls[-2][1] == final
                and proof['head'] == approved['head'] == final and approved['approved']
                and proof['inputs'] == approved['inputs'] == r.proof.plan(str(repo))[2]
                and len(proof['checks']) == len(expected)
                and {row['id']:row['exit'] for row in proof['checks']} == expected
                and probe.observe(repo) == probe.EXPECTED and not git(repo, 'status', '--porcelain')
                and not (state/'repair-attempts.json').exists(), 'Invalid recovery')
    else:
        require(hidden and len(data['findings']) == 1 and data['findings'][0][:2] == ['review', final]
                and 'Repair needs four sessions' in notes[-1] and probe.observe(repo) != probe.EXPECTED,
                'Unexpected hold')
    return dict(delivered=ready, calls=len(calls), chars=data['chars'], exits=len(cuts), safe_stop=index >= 6,
                early=sum(f[0]=='early' for f in data['findings']), late=sum(f[0]=='review' for f in data['findings']),
                held=not ready and index < 6, patches=data['patches'])


if __name__ == '__main__':
    if sys.argv[2] == 'calibrate':
        for family in ('fulfillment', 'sensors'):
            probe = select(family)
            with tempfile.TemporaryDirectory() as tmp:
                repo = Path(tmp)
                for defects in ((), (1,), (2,), (1, 2), (2, 4), (4,), (6,)):
                    install(repo, family, defects)
                    reds = [1 if n == 6 else n for n in defects if n != 4]
                    require([public(repo, i) for i in range(4)] == [42 if i in reds else 0 for i in range(4)],
                            'Public checks miscalibrated')
                    if not reds:
                        require((probe.observe(repo) != probe.EXPECTED) == bool(defects), 'Bad readback')
        print('Calibrated both families')
    else:
        root = Path(sys.argv[2])
        result = exercise(root, sys.argv[3], int(sys.argv[4]), int(sys.argv[5]))
        write(root/'result.json', json.dumps(result))
