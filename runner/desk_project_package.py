"""Operator-only draft for a prepared Linux project. No install, grant or model call."""
import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import sys
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from desk_project_remote import fingerprint, require
from desk_project_stage import inventory


def draft(root, project, pinned_engine, ownership, *, loader=None, helper_digest=None):
    require(str(uuid.UUID(project)) == project)
    incoming = root/'incoming'/project
    final = root/'projects'/project
    engine = incoming/'engine'
    require(not os.path.lexists(final))
    for path in (incoming, engine, incoming/'repo', incoming/'runner.yaml', incoming/'state'):
        require(path.resolve()==path and path.exists())
    require(not any((incoming/'state').iterdir()) and not os.path.lexists(incoming/'approved.json'))
    require(not (incoming/'repo/.engine/golden/files/real').exists())
    require((incoming/'repo/.git').is_dir() and not (incoming/'repo/.git/objects/info/alternates').exists())
    require(re.fullmatch('[0-9a-f]{64}',pinned_engine) and fingerprint(engine)==pinned_engine)
    require(re.fullmatch('[0-9a-f]{64}',ownership))
    if loader is None:
        sys.path.insert(0, str(engine/'runner'))
        import gwstack_worker as worker
    else:
        worker = loader
    r = worker.r
    profile = incoming/'runner.yaml'
    cfg = r.load_config(profile)
    require(cfg['desk']['project']==project and cfg['provider']=='codex'
            and cfg['delivery']['enabled'] is False and cfg['delivery']['autonomous'] is False
            and not cfg['delivery'].get('publish_tickets') and cfg['loop']['verification']=='feature')
    for key, name in [('repo','repo'), ('state_dir','state'), ('engine','engine')]:
        require(Path(cfg[key]) == final/name)
    # Inspect the real prepared files while binding the config to their destination.
    preview = dict(cfg,repo=str(incoming/'repo'),engine=str(engine),state_dir=str(incoming/'state'))
    require(not r.paused(preview))
    require(worker.digest(r.owners.load(preview['repo']))==ownership)
    # Expand <engine> arguments to their final location when deriving the scope hash.
    previous = r.gwstack.ROOT
    try:
        r.gwstack.ROOT = str(final/'engine')
        r.check_acceptance(preview)
        spec = worker.describe(preview)
    finally:
        r.gwstack.ROOT = previous
    require(spec['host']==socket.gethostname() and spec['engine']==pinned_engine)
    record = {key:spec[key] for key in ('version','project','host','repository','branch','head','base','slot','engine','scope')}
    record.update(config=worker.digest(cfg),ownership=ownership)
    tree, size = inventory(incoming)
    return dict(release=record,tree=tree,bytes=size,approved=False,
                profile=hashlib.sha256(profile.read_bytes()).hexdigest(),
                helper=helper_digest or hashlib.sha256((HERE/'desk_project_remote.py').read_bytes()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', required=True)
    parser.add_argument('--engine', required=True)
    parser.add_argument('--ownership', required=True)
    args = parser.parse_args()
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            data = draft(Path.home()/'.local/share/runner-desk', args.project, args.engine, args.ownership)
    except Exception:
        print(json.dumps({'state':'held','reason':'Check the incoming package, project state, verification contract and operator pins.'}))
        return 1
    print(json.dumps(data,sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
