"""Regression cases for the North Star sweep report (2026-12-17). Run by test_north_star_report.py.

Each case reproduces a reported bug on synthetic data and asserts the fixed behaviour. Runs in its own
process because it replaces the release modules (stage, limits, tracker) with fakes. An audit hook refuses
subprocesses, sockets and any database outside the temp folder.
"""
from pathlib import Path
from types import SimpleNamespace as NS, ModuleType
from contextlib import closing
import sys, tempfile, os, sqlite3, json, time

base = Path(tempfile.mkdtemp(prefix='north-star-report-')).resolve()
src = Path(__file__).resolve().parents[2] / 'runner'
keep = {k: os.environ[k] for k in ('SYSTEMROOT', 'PATH') if k in os.environ}
os.environ.clear()
os.environ.update(USERPROFILE=str(base), HOME=str(base), TEMP=str(base), TMP=str(base), **keep)
tempfile.tempdir = str(base)


def block(event, args):
    if event.startswith(('subprocess.', 'socket.', 'os.system', 'os.startfile')):
        raise AssertionError('external action')
    if event == 'sqlite3.connect' and not Path(args[0]).resolve().is_relative_to(base):
        raise AssertionError('not a synthetic database')


sys.addaudithook(block)
sys.path.insert(0, str(src))


def fake(name, **fields):
    module = ModuleType(name)
    module.__dict__.update(fields)
    sys.modules[name] = module
    return module


a, b = 'minisforum4', 'minisforum1'
notes = 'notes-synthetic'
scope = 'project/' + notes
other = 'team/demo'
target = dict(model='gpt-6.2-sol', effort='high')
plan = dict(version=1, starter='a' * 40, project=notes, team='MAR', tasks={'P1': ['MAR-1']}, needs={'P1': []},
            rollup={}, checks={'P1': ['test']}, jobs=['test'])
stage = fake('desk_stage_notes', HOST=a, START='a' * 40, ROOT='test', ENGINE='1' * 40, FEATURE=True, PLAN=plan,
             PLAN_PIN='b' * 64, FINGERPRINT='c' * 64, BASE='b' * 40)
fake('desk_limits', routing=NS(BALANCED={}, route_targets=lambda x: dict(ship=target)), NOTES_KEY='model',
     notes_key=lambda h: 'model-' + h, assigned_model=lambda _: target, notes_pref=lambda _: {"builders": "auto"})
fake('desk_tracker', MARS='demo', NOTES=notes)
fake('desk_process', BACKGROUND_FLAGS=0)
fake('desk_metrics', Metrics=object)
for n in ['desk_notes_health', 'desk_offline', 'desk_continuation']:
    fake(n)
import desk_fleet as fleet, desk_dispatch as dispatcher, desk_progress as prog, desk_notes_route as route  # noqa: E402
import desk_build as build, desk_notes_setup as setup  # noqa: E402


def runner(host=a, slot='primary'):
    return dict(host=host, scope=scope, profile=1, slot=slot, paused=True, **target)


def fail(fn, exc, msg):
    try:
        fn()
    except exc as e:
        assert str(e) == msg, (str(e), msg)
        return msg
    raise AssertionError('unexpected acceptance')


def save(reg, rows):
    return reg.save(reg.read()['rev'], rows, {scope, other})


def show(name):
    print('ok ' + name)


with tempfile.TemporaryDirectory(dir=base) as tmp:
    db = Path(tmp) / 'pilot.db'
    reg = fleet.Registry(db)
    claims = dispatcher.Claims(db)
    wk = build.Builds(reg, NS(file=db, claims=claims, enabled=True))
    ui = setup.Setups(NS(registry=reg, runs=wk.runs, builds=wk))

    # Bug 3: a running assignment (unpaused, unchanged) must not lock edits to other machines.
    run = '2' * 32
    slot = reg.add_account(a, 1, 'Secondary')['id']
    row = runner()
    save(reg, [row])
    job = dispatcher.Work('feature-' + run, 'pilot/notes-search', stage.START, ('unit',))
    token = claims.acquire(a, job, {job}, set())
    lease = dict(run=run, host=a, head=stage.START, token=token, slot=slot, assigned='primary', target=target)
    reg.set_active(lease, True)
    active = reg.read()['machines'][0]
    assert active['slot'] == slot and active['paused'] is False
    new = dict(host=b, scope=other, profile=0, paused=True)
    save(reg, [active, new])
    fail(lambda: save(reg, [dict(active, effort='low'), new]), ValueError, 'Unsupported preference')
    fail(lambda: save(reg, [new]), RuntimeError, 'Machine busy')
    reg.set_active(lease, False, restored='primary')
    assert claims.release(job.key, token)
    show('active-row-does-not-lock-other-machines')

    # Bug 2: guidance typed for machine A is refused once the assignment moved to machine B.
    save(reg, [runner()])
    opened = dict(host=a, rev=reg.read()['rev'])
    save(reg, [runner(b)])
    wk.put(route.key(b), route.binding(b))
    current = ui.current()
    assert current.host == b
    fail(lambda: current.action(dict(op='guidance', project=notes, revision=0, text='Machine A only')),
         build.Blocked, 'invalid')
    fail(lambda: current.action(dict(op='guidance', project=notes, revision=0, text='Machine A only', **opened)),
         build.Blocked, 'changed')
    assert not current.get('notes-guidance')
    show('stale-steering-refused-on-other-machine')

    # Bugs 4 and 5: an offline notice or a reassigned slot must not show Resume as available.
    save(reg, [runner()])
    run = '4' * 32
    grant = dict(active=False, run=run, approval='synthetic',
                 execution=dict(slot='primary', project=notes, host=a, engine=stage.FINGERPRINT, head=stage.START),
                 linear_progress=dict(approved=True, approval='synthetic',
                                      plan=dict(project=notes, team='MAR', tasks=plan['tasks'], parents=[], rollup={},
                                                versions={'MAR-1': ['v1', 'v2']}, blocked='blocked')))
    digest = prog.digest(dict(grant, active=True))
    info = dict(engine=stage.ENGINE, starter=stage.START, slot='primary', head=stage.START, active=None, paused=True,
                phase='stopped', reason='paused', dirty=0, activity={'agents': []}, ticketReviews=[],
                history=[dict(run=run, state='held', reason='paused', sessions=1)], digest='d' * 64,
                checked=int(time.time()))
    wk.put('snapshot', info)
    wk.event('start', dict(run=run))
    wk.event('pause', dict(run=run))
    wk.event('receipt', dict(run=run, state='held', grant=digest, sessions=1))
    folder = Path(tmp) / 'approved-runs' / run
    folder.mkdir(parents=True)
    (folder / 'approved.json').write_text(json.dumps(grant))
    journal = dict(run=run, grant=digest, terminal=True, events=[
        dict(seq=1, stage='unit-build', tasks=['P1'], head=stage.START, writes=['MAR-1']),
        dict(seq=2, stage='held', reason='build', tasks=['P1'], head=stage.START, writes=['MAR-1'],
             comments={'MAR-1': 'fixture'})])

    def flush():
        (folder / ('linear-' + run + '.json')).write_text(json.dumps(journal))

    flush()
    for _ in range(24):
        wk.event('other', dict(run='5' * 32))
    v = wk.view()
    assert v['resumable'] and v['checkpointValid'] and v['resumeBlock'] is None, v['resumeBlock']
    wk.put('notice', 'offline')
    v = wk.view()
    assert not v['resumable'] and v['checkpointValid'] and v['resumeBlock'] == 'offline-notice'
    wk.put('notice', None)
    show('offline-notice-blocks-resume')
    save(reg, [runner(slot=slot)])
    v = wk.view()
    assert not v['resumable'] and v['checkpointValid'] and v['resumeBlock'] == 'handoff-required'
    fail(lambda: wk.action(dict(op='plan', project=notes)), build.Blocked, 'handoff-required')
    show('reassigned-slot-asks-for-handoff')
    save(reg, [dict(runner(b))])
    v = wk.view()
    assert not v['resumable'] and v['resumeBlock'] == 'assignment'
    save(reg, [runner()])
    assert wk.view()['resumable']
    show('unassigned-machine-blocks-resume')

    # Bug 5: a closed tracker with a missing pause comment is a reconcile error, not a pending wait.
    journal['events'][-1]['comments'] = {}
    flush()
    v = wk.view()
    assert v['tracker']['state'] == 'closed' and not v['resumable'] and v['checkpointError'] == 'reconcile'
    show('missing-pause-comment-needs-reconcile')

    # Bug 6: with no assignment the route check refuses instead of falling back to the default host.
    save(reg, [])
    with closing(sqlite3.connect(db)) as conn:
        state = route.describe(conn)
    assert state['targets'] == [] and route.has_other_target(state)
    show('empty-assignment-refused')
print('all cases passed')
