"""Fixed Linux worker endpoint sent over Arc stdin by the local operator."""
import asyncio
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import sys
import time
import uuid


def require(ok):
    if not ok:
        raise ValueError("Project preflight held")


def fingerprint(root):
    # Same file set as gwstack_desk.engine_digest, checked before importing worker modules.
    value = hashlib.sha256()
    for pattern in ("runner/gwstack*.py", "scripts/gwstack*.py", "skills/**/*.md",
                    "codex/skills/**/*.md", "codex/skills/**/*.py", "evals/checks/*",
                    "templates/engine/config.yaml", "ENGINE.md"):
        for path in sorted(root.glob(pattern), key=lambda p: p.relative_to(root).as_posix()):
            if path.is_file():
                require(path.resolve() == path)
                value.update(path.relative_to(root).as_posix().encode() + b'\0')
                value.update(hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).digest())
    return value.hexdigest()


def inspect(record):
    project = record['project']
    require(str(uuid.UUID(project)) == project and socket.gethostname() == record['host'])
    home = Path.home()
    root = home / '.local/share/runner-desk'
    stage = root / 'projects' / project
    config, engine = stage/'runner.yaml', stage/'engine'
    require(all(p.resolve() == p and p.exists() for p in (stage, config, engine, stage/'repo', stage/'state')))
    require(fingerprint(engine) == record['engine'])
    slot = record['slot']
    require(re.fullmatch('primary|[0-9a-f]{32}', slot))
    # The tools profile is an existing login, separate from every product and grant.
    tools = root / 'notes-tools'
    profile = tools / ('codex-home' if slot == 'primary' else 'codex-' + slot)
    require(profile.is_dir() and profile.resolve() == profile)
    os.environ.clear()
    os.environ.update(HOME=str(home), PATH='/usr/local/bin:/usr/bin:/bin', LANG='C.UTF-8',
                      CODEX_HOME=str(profile), NODE_PATH=str(stage/'runtime/node_modules'),
                      PLAYWRIGHT_BROWSERS_PATH=str(stage/'browsers'))
    sys.path.insert(0, str(engine/'runner'))
    import gwstack_worker as worker
    r = worker.r
    cfg = r.load_config(config)
    require(Path(cfg['repo']) == stage/'repo' and Path(cfg['state_dir']) == stage/'state'
            and Path(cfg['engine']) == engine and Path(cfg['codex']['cli']) == tools/'node_modules/.bin/codex'
            and cfg['desk'] == dict(slot=slot, project=project, repository=record['repository'])
            and cfg['provider'] == 'codex' and cfg['delivery']['enabled'] is False
            and cfg['delivery']['autonomous'] is False and not cfg['delivery'].get('publish_tickets')
            and cfg['loop'].get('verification') == 'feature'
            and cfg['codex'].get('ticket_checks'))
    rolling = cfg['codex'].get('rolling_queue') is True
    # Reject a worker that lacks an ownership reservation present at staging.
    claims = worker.r.owners.load(cfg['repo'])
    require(worker.digest(claims) == record['ownership'])
    spec = worker.describe(cfg)
    require(all(record[k] == spec[k] for k in ('host','slot','project','repository','branch',
                                              'head','base','engine','config','scope')))
    require(not r.paused(cfg) and not r.check_config(cfg))
    for target in spec['targets'].values():
        r.codex.subscription.authorize(cfg,'codex',target)
    r.check_acceptance(cfg)
    r.codex.preflight(cfg,'ship')
    remaining = min(r.allowance(cfg,'run'), r.budget_left(cfg))
    require(remaining >= 4 and not r.capacity_problem(cfg, remaining))
    plan = (stage/'repo/.engine/plan.md').read_text(encoding='utf-8-sig')
    rows = r.gwstack.plan_tickets(plan, strict=True, include_tracker=True)
    require(rows and (rolling or all(t['state'] in ('ready','todo','done','cancelled') for t in rows)))
    pending = [t for t in rows if t['state'] in ('ready','todo')
               and (not rolling or t['id'] in cfg['codex']['ticket_checks'])]
    require(pending and all(t['id'] in cfg['codex']['ticket_checks'] for t in pending))
    tickets = [t['tracker_id'] for t in pending]
    require(len(set(tickets)) == len(tickets) and all(tickets))
    selected = r.parallel.select(cfg, remaining)
    ids = {t['id']: t['tracker_id'] for t in pending}
    require(selected)
    return worker, config, dict(state='ready', execution=spec, tickets=tickets,
                                initial=[ids[key] for key,_ in selected], ids=ids)


def request(record, operation, grant):
    require(operation in ('check','run'))
    worker, config, probe = inspect(record)
    approval = config.with_name('approved.json')
    require(not approval.is_symlink())
    if approval.exists():
        require(json.loads(approval.read_text())['active'] is False)
    if operation == 'check':
        require(grant is None)
        return probe
    worker.validate(grant, time.time())
    require(grant['execution'] == probe['execution'] and set(grant) == {'execution','run','active','approval','expires'})
    key = worker.digest(grant)
    cfg = worker.r.load_config(config)
    with worker.r.project_lock(cfg):
        if approval.exists():
            require(json.loads(approval.read_text())['active'] is False)
        worker.r.atomic_json(approval, grant)
    def confirm(ticket, head, phase):
        rows = worker.r.gwstack.plan_tickets((Path(cfg['repo'])/'.engine/plan.md').read_text(encoding='utf-8-sig'),
                                             strict=True)
        require(worker.digest(worker.r.owners.load(cfg['repo'])) == record['ownership'])
        ids = probe['ids']
        event = dict(grant=key, ticket=ids[ticket], head=head, phase=phase,
                     completed=[ids[t['id']] for t in rows if t['state']=='done' and t['id'] in ids])
        print(json.dumps(dict(event=event)), file=sys.__stdout__, flush=True)
        if sys.stdin.readline(128).strip() != worker.digest(event):
            raise worker.r.ship.Stop("Tracker confirmation missing.")
    try:
        receipt = asyncio.run(worker.run(config, key, admit_unit=confirm))
    finally:
        with worker.r.project_lock(cfg):
            current = json.loads(approval.read_text())
            if worker.digest(current) == key:
                worker.r.atomic_json(approval, dict(grant, active=False))
    require(json.loads(approval.read_text()) == dict(grant, active=False))
    return dict(receipt, closed=True)


def main(record, operation, grant):
    try:
        with redirect_stdout(io.StringIO()):
            result = request(record, operation, grant)
    except Exception:
        result = dict(state='held')
    print(json.dumps(result, allow_nan=False))

# Entry point for installed worker
if __name__ == '__main__':
    main(*json.loads(sys.stdin.readline(131072)))
