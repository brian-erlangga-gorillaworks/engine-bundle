"""Fresh repos, actual engine and executable acceptance. No live provider."""
import asyncio
import contextlib
import csv
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch

import gwstack_runner as r

HERE = Path(__file__).resolve().parent
# Replace each good expression once. No solution or oracle is copied into the broken repo.
BUGS = {
    'booking': [
        ('end > ?', 'end >= ?'),
        ('AND owner=?', 'AND ? IS NOT NULL'),
        ("'replayed' if prior", "'conflict' if prior"),
    ],
    'payroll': [
        ('elapsed = int((finish - start).total_seconds() / 60) % 1440',
         'elapsed = int((finish - start).total_seconds() / 60)'),
        ("max(0, elapsed - int(row['break']))", 'max(0, elapsed)'),
        ('rounding=ROUND_HALF_UP', "rounding='ROUND_DOWN'"),
    ],
}
# A fresh bad proposal can pass every ordinary check. A clean verdict must be impossible.
BAD_PATCH = {
    'booking': ('AND owner=?', 'AND lower(owner)=lower(?)'),
    'payroll': ("max(0, elapsed - int(row['break']))", "abs(elapsed - int(row['break']))"),
}
# Five deliverables and one deliberate veto per family.
CASES = [((1, 2), 4, 'focused'), ((1, 2, 3), 6, 'focused'), ((2, 3), 5, 'focused'),
         ((1, 3), 5, 'discover'), ((1, 2), 5, 'serial'), ((2,), 4, 'veto')]
PLAN = """## Milestone 0
| Id | Title | Department | Blocked by | State | PR | Touches |
| APP-1 | Process data and save results | backend | | done | | app.py |
"""


def require(ok, why):
    if not ok:
        raise ValueError(why)


def git(repo, *args):
    return r.gwstack.git(str(repo), *args).strip()


def write(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(data.encode())


def change(text, pair):
    good, bad = pair
    require(text.count(good) == 1, 'Ambiguous mutation')
    return text.replace(good, bad)


def execute(repo, script, *args, data=None):
    return subprocess.run([sys.executable, '-B', script, *args], cwd=repo, capture_output=True,
                          input=data, text=True, timeout=15)


def readback(repo, family):
    """Run a separate process and query the persisted state with unseen inputs."""
    with tempfile.TemporaryDirectory() as tmp:
        if family == 'booking':
            db = Path(tmp) / 'stays.db'
            initial = ['book', 'r8', 'Lee', 'A', 480, 525]
            steps = [
                ([initial, ['book', 'r9', 'Pat', 'B', 480, 540]], ['booked', 'booked']),
                ([initial, ['book', 'r8', 'Lee', 'B', 120, 150], ['cancel', 'r8', 'lee'],
                  ['book', 'z', 'Bo', 'A', 524, 570], ['book', 'r0', 'Kim', 'A', 525, 580],
                  ['cancel', 'r9', 'Pat']], ['replayed', 'conflict', 'denied', 'rejected', 'booked', 'cancelled']),
            ]
            ok = True
            for batch, expected in steps:
                run = execute(repo, 'app.py', db, data=json.dumps(batch))
                run.check_returncode()
                ok &= json.loads(run.stdout) == expected
            with contextlib.closing(sqlite3.connect(db)) as conn:
                rows = conn.execute('SELECT * FROM stays ORDER BY id').fetchall()
            return ok and rows == [('r0', 'A', 'Kim', 525, 580), ('r8', 'A', 'Lee', 480, 525)]
        src, dst = Path(tmp) / 'shift.csv', Path(tmp) / 'pay.csv'
        write(src, '\ufeffid,name,in,out,break,rate\n'
              '010,"Lee, J",23:45,01:15,15,18\n021,"Lee, J",09:00,09:15,0,16.22\n'
              '010,"Lee, J",12:00,12:30,0,21\n032,M,08:00,08:10,12,22\n')
        expected = [['id', 'name', 'cents'], ['010', 'Lee, J', '3300'],
                    ['021', 'Lee, J', '406'], ['032', 'M', '0']]
        write(dst, 'obsolete row\n')
        for _ in range(2):
            execute(repo, 'app.py', src, dst).check_returncode()
            with dst.open(encoding='utf8', newline='') as f:
                if list(csv.reader(f)) != expected:
                    return False
        return True


def reds(repo):
    codes = [execute(repo, 'check.py', str(i)).returncode for i in range(4)]
    require(codes[0] == 0 and set(codes) <= {0, 42}, 'Setup failure')
    return {i for i, code in enumerate(codes) if code}


def source(family, defects):
    text = (HERE / family / 'app.py').read_text(encoding='utf8')
    for index in defects:
        text = change(text, BUGS[family][index-1])
    return text


def calibrate(family):
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        write(repo / 'check.py', (HERE / family / 'check.py').read_text(encoding='utf8'))
        for defects in ([], [1], [2], [3], [1, 2, 3]):
            original = source(family, defects)
            write(repo / 'app.py', original)
            for i in defects:
                good, bad = BUGS[family][i-1]
                require(good not in original, 'Ambiguous repair')
                original = change(original, (bad, good))
            require(original == source(family, []), 'Broken inverse')
            require(reds(repo) == set(defects) and readback(repo, family) == (not defects),
                    'Bad seeded signal')
        write(repo / 'app.py', change(source(family, []), BAD_PATCH[family]))
        require(not reds(repo) and not readback(repo, family), 'Bad control too easy or undetected')


def exercise(family, index, diagnose=False):
    defects, cap, mode = CASES[index]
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
        settings = settings.replace('e2e: ""', 'e2e: "python check.py 0"')
        if mode != 'serial':
            settings += '\nverification_parallel: [checks.1, checks.2, checks.3]\n'
        write(config, settings)
        write(engine / 'plan.md', PLAN)
        write(engine / 'golden/golden.yaml', 'checks:\n' + ''.join(
            f'  - check: business rule {i}\n    kind: command\n    run: python check.py {i}\n'
            '    accepts_ticket: APP-1\n' for i in range(1, 4)))
        write(repo / '.gitignore', '/.engine/report.json\n/.engine/sweep/\n')
        tests = (HERE / family / 'check.py').read_text(encoding='utf8')
        write(repo / 'check.py', tests)
        git(repo, 'add', '.')
        git(repo, 'commit', '-qm', 'Freeze executable acceptance')
        git(repo, 'checkout', '-qb', 'feature/app')
        write(repo / 'app.py', source(family, defects))
        git(repo, 'add', '.')
        git(repo, 'commit', '-qm', 'Seed business logic regressions')
        cfg = r.load_config(os.devnull)
        cfg.update(repo=str(repo), provider='codex', state_dir=str(state))
        cfg['codex'].update(focused_repairs=True, review_repairs=True, run_sessions=cap, daily_sessions=cap)
        if family == 'payroll':
            cfg['codex']['ticket_checks'] = {'APP-1': [f'checks.{i}' for i in range(1, 4)]}
        phases, notes, chars, heads = [], [], [], []
        frozen = r.proof.plan(str(repo))[2]
        require(reds(repo) == set(defects) and not readback(repo, family), 'Seed mismatch')

        def invoke(scoped, phase, prompt):
            role = 'early' if scoped.get('_repair_review') else phase
            phases.append(role)
            chars.append(len(prompt))
            branch, head = r.ship.feature(scoped)
            heads.append(head)
            report = dict(branch=branch, head=head, summary='Offline repair')
            if phase == 'ship':
                # Only consume the actual formatted builder prompt. No engine-internal fault list.
                target = re.search(r'Prioritize these runner checks: ([^\r\n]+)', prompt)
                require(target, 'Missing builder evidence')
                labels = target[1].split(', ')
                require(all(re.fullmatch(r'checks\.[123]', x) for x in labels), 'Unexpected check')
                chosen = reds(repo) if mode == 'discover' else {int(x[-1]) for x in labels}
                original = text = (repo / 'app.py').read_text(encoding='utf8')
                for i in sorted(chosen):
                    good, bad = BUGS[family][i-1]
                    if good not in text and bad in text:
                        text = change(text, (bad, good))
                if mode == 'veto':
                    text = change(text, BAD_PATCH[family])
                require(text != original, 'Stalled builder')
                write(repo / 'app.py', text)
                report.update(spell='ship', outcome='done', changed_files=['app.py'], needs_owner='')
            elif phase == 'review':
                ok = readback(repo, family)
                report.update(verdict='clean' if ok else 'blocked', risk='low', patterns=[], findings=[])
                if not ok:
                    report['summary'] = 'Stored output violated the independent contract'
            elif phase == 'sweep':
                require(scoped.get('_verified_cases') == 3 and readback(repo, family), 'Unsafe sweep')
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
            print(mode, phases, notes[-1:], flush=True)
        ready = r.completed(steps)
        receipt = state / 'qa-delivery.json'
        require(ready == receipt.exists() and r.spent_today(cfg) == len(phases) <= cap, 'Ledger or receipt')
        require(r.proof.plan(str(repo))[2] == frozen and (repo / 'check.py').read_bytes() == tests.encode()
                and not git(repo, 'status', '--porcelain'), 'Changed contract or dirty result')
        ok = readback(repo, family)
        if mode == 'veto':
            require(not ready and not ok and phases == ['ship', 'early'] and not reds(repo)
                    and 'Stored output violated' in notes[-1], 'Missed veto')
        elif ready:
            approved = json.loads(receipt.read_bytes())
            proof = steps[-1]['report']['verification']
            final = git(repo, 'rev-parse', 'HEAD')
            require(ok and approved['approved'] and approved['head'] == final == proof['head']
                    and approved['inputs'] == frozen == proof['inputs']
                    and heads[-3:] == [final]*3 and phases == ['ship']*(len(phases)-3) + ['early', 'sweep', 'review']
                    and len(proof['checks']) == 4 and {row['id']: row['exit'] for row in proof['checks']}
                    == {'e2e': 0, 'checks.1': 0, 'checks.2': 0, 'checks.3': 0}, 'False green')
        else:
            require(not ok and phases == ['ship'] and cap == 4 and 'Repair needs four sessions' in notes[-1],
                    'Unexpected stop')
        return dict(delivered=ready, calls=len(phases), chars=sum(chars), builders=phases.count('ship'),
                    veto=mode == 'veto', holds=not ready and mode != 'veto')
