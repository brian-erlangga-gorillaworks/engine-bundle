"""One fixed, chat-approved sandbox receipt. Independent of the human-label test."""
import base64
import json
import os
from pathlib import Path
import socket
import sys

import trigger_pilot as pilot

# Explicitly limited to this one offline trial. Never trust an issue to define scope or commands.
SCOPE = dict(id="DEMO-2082", uuid="8c6fc1cd-fac7-5605-8628-22d8b77474eb",
             teamId="cade8e4b-458c-5788-be53-349118c6c789",
             projectId="f6aed821-5919-5e27-a6b3-1da9eaaffbcd")
EXPECTED = dict(SCOPE, statusType="unstarted", status="Todo", labels=[], assigneeId=None,
                delegateId=None, archivedAt=None, blockedBy=[], duplicateOf=None)


def check(folder, issue):
    host = socket.gethostname()
    if host != "examplebox4" or issue != EXPECTED:
        return dict(host=host, eligible=False, executed=False)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / (SCOPE["uuid"] + ".sqlite3")
    pilot.initialize(path)
    with pilot.transaction(path) as db:
        db.execute("INSERT OR IGNORE INTO tracker VALUES(?, 'ready', 1)", (SCOPE["id"],))
        pilot.enqueue(db, "approved-sandbox", SCOPE["id"])
    result = pilot.tick(path)
    return dict(issue=SCOPE["id"], host=host, eligible=True, executed=result is not None,
                report=result, jobs=pilot.jobs(path))


if __name__ == "__main__":
    os.umask(0o077)
    print(json.dumps(check(Path("linear-probe"), json.loads(base64.b64decode(sys.argv[1], validate=True)))))
