"""Adapter for Desk's trusted single-host Arc transport and staged Linux pilot layout."""
import json
import re

import gwstack_worker as worker

# Only Desk's fixed Arc function supplies Python on stdin. No shell fragments from a job.
REMOTE = r"""
import asyncio, json, os, socket, sys
from pathlib import Path
if socket.gethostname() != host:
    raise ValueError("Wrong worker")
root = Path.home() / '.local/share/runner-desk'
stage = root / folder
pilot = stage / 'pilot'
tools = root / 'notes-tools'
profile = tools / ('codex-home' if slot == 'primary' else 'codex-' + slot)
engine = pilot / 'engine'
config = pilot / 'runner.yaml'
if not (engine / 'runner/gwstack_worker.py').is_file():
    print(json.dumps(dict(state='update-worker', host=host)))
    sys.exit(0)
os.environ.clear()
os.environ.update(HOME=str(Path.home()), PATH='/usr/local/bin:/usr/bin:/bin', LANG='C.UTF-8',
                  CODEX_HOME=str(profile), NODE_PATH=str(stage / 'runtime/node_modules'),
                  PLAYWRIGHT_BROWSERS_PATH=str(stage / 'browsers'))
sys.path.insert(0, str(engine / 'runner'))
import gwstack_worker as w
cfg = w.r.load_config(config)
if (Path(cfg['engine']) != engine or Path(cfg['repo']) != pilot / 'notes'
        or Path(cfg['state_dir']) != pilot / 'state' or cfg['desk']['slot'] != slot
        or Path(cfg['codex']['cli']) != tools / 'node_modules/.bin/codex'):
    raise ValueError("Wrong staged worker")
spec = w.describe(cfg)
if spec['engine'] != expected:
    print(json.dumps(dict(state='update-worker', host=host)))
    sys.exit(0)
if grant is None:
    def passes(fn, *args):
        try:
            fn(*args)
            return True
        except Exception:
            return False
    c = w.r.codex
    print(json.dumps(dict(state='inspection', host=host, execution=spec,
        paused=w.r.paused(cfg),
        login=passes(c.require_chatgpt, c.cli(cfg), cfg['repo'], c.environment(cfg, 'check')),
        controls=all(passes(c.subscription.authorize, cfg, 'codex', t) for t in spec['targets'].values()),
        sandbox=passes(c.probe_sandbox, cfg, spec['head']))))
else:
    print(json.dumps(asyncio.run(w.run(config, grant))))
"""


class Notes:
    """Use the existing staged pilot only. Never install, activate or approve a run."""
    def __init__(self, stage, slot="primary"):
        worker.require(re.fullmatch(r"[A-Za-z0-9-]+", stage.HOST)
                       and re.fullmatch(r"[A-Za-z0-9_-]+", stage.ROOT)
                       and (slot == "primary" or re.fullmatch("[0-9a-f]{32}", slot)),
                       "Invalid operator assignment.")
        self.host, self.folder, self.slot = stage.HOST, stage.ROOT, slot
        self.arc = stage.arc

    def _exchange(self, grant):
        values = (self.host, self.folder, self.slot, worker.desk.engine_digest(), grant)
        packet = "host,folder,slot,expected,grant=" + repr(values) + "\n" + REMOTE
        return json.loads(self.arc(packet, timeout=120 if grant is None else worker.RECEIPT_TIMEOUT))

    def inspect(self):
        result = self._exchange(None)
        worker.require(result["host"] == self.host and result["state"] in ("inspection", "update-worker"),
                       "Invalid inspection.")
        return result

    def dispatch(self, registry, desk_dispatch, claims, read, *, resource_group=None, journal=None):
        connected = "linear_progress" in read()
        if connected:
            worker.require(resource_group and journal, "Supply the Desk resource group and journal.")
        def send(host, key, grant=None, current=None):
            worker.require(host == self.host and read()["execution"]["slot"] == self.slot,
                           "Wrong staged machine or account.")
            worker.require((grant is not None) == connected, "Progress approval changed.")
            if connected:
                import gwstack_stream
                return gwstack_stream.launch(self, key, grant, current, resource_group, journal)
            return self._exchange(key)

        probe = self.inspect()
        worker.require(probe["state"] == "inspection" and probe["paused"] is False
                       and all(probe[k] is True for k in ("login", "controls", "sandbox"))
                       and worker.digest(probe["execution"]) == worker.digest(read()["execution"]),
                       "Reconcile the worker before pickup.")
        return worker.dispatch(registry, desk_dispatch, claims, read, send)
