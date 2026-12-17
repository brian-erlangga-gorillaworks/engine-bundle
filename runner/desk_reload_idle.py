"""One-shot Windows UI service reload, scoped to a specific running task and its final receipt."""
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
DATA=Path.home()/'.gwstack-runner/desk'
PS=r"""
$ErrorActionPreference='Stop'
$task=Get-ScheduledTask -TaskName 'Runner Desk Notes' -TaskPath '\'
$action=$task.Actions[0]
if($task.State -ne 'Running' -or $task.Actions.Count -ne 1 -or
   $action.WorkingDirectory -ne (Get-Location).Path -or $action.Execute -ne $env:NORTHSTAR_PYTHON -or
   $action.Arguments -ne '-B runner/runner_desk.py --notes-worker --port 8797' -or
   (Get-NetTCPConnection -LocalPort 8797 -State Listen).OwningProcess -ne [int]$env:NORTHSTAR_PID){exit 2}
Stop-ScheduledTask -InputObject $task
for($i=0;$i -lt 40;$i++){
    if((Get-ScheduledTask -TaskName 'Runner Desk Notes' -TaskPath '\').State -eq 'Ready'){break}
    Start-Sleep -Milliseconds 250
}
Start-ScheduledTask -InputObject $task
"""

def snapshot():
    request=urllib.request.Request('http://127.0.0.1:8797/api/runs',headers={'X-Desk':'read'})
    with urllib.request.urlopen(request,timeout=5) as response:
        return json.load(response)

def idle(status, run):
    b=status['build']
    i=b.get('info') or {}
    history=i.get('history') or []
    return (not status.get('occupied') and not status.get('busy') and not b.get('job')
            and not b.get('operation') and not b.get('uncertain') and not b.get('notice')
            and i.get('paused') is True and i.get('active') is None and bool(history)
            and history[0].get('run')==run and history[0].get('state') in ('held','qa-ready'))

def main(pid,run):
    if os.name!='nt' or not re.fullmatch('[0-9a-f]{32}',run) or not pid.isdecimal():
        raise ValueError('Expected a Windows service PID and run ID')
    status_file=DATA/('reload-'+run+'.log')
    database=DATA/'pilot.db'
    def log(message):
        status_file.write_text(time.strftime('%Y-%m-%d %H:%M:%S ')+message)
    log('Waiting for the final worker receipt')
    end=time.monotonic()+26*3600
    while time.monotonic()<end:
        try:
            status=snapshot()
            if status['build'].get('job') and status['build']['job']['run']!=run:
                return log('Skipped because another run started')
            if idle(status,run) and database.is_file():
                with sqlite3.connect(database.as_uri()+'?mode=rw',uri=True,timeout=1) as db:
                    # Fence new machine claims until the old server is gone.
                    db.execute('BEGIN IMMEDIATE')
                    if (not db.execute('SELECT 1 FROM claims LIMIT 1').fetchone()
                            and not db.execute("SELECT 1 FROM build_state WHERE name='lease' AND data!='null'").fetchone()
                            and all(json.loads(p.read_text())['active'] is False for p in (DATA/'approved-runs').glob('*/approved.json'))
                            and idle(snapshot(),run)):
                        result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',PS],
                                  cwd=ROOT,env=dict(os.environ,NORTHSTAR_PID=pid,NORTHSTAR_PYTHON=sys.executable),
                                  creationflags=subprocess.CREATE_NO_WINDOW,capture_output=True,timeout=60)
                        if result.returncode:
                            return log('Reload skipped or failed ('+str(result.returncode)+')')
                        db.rollback()
                        for _ in range(15):
                            try:
                                if snapshot()['enabled']:
                                    return log('Reloaded after receipt and confirmed local service')
                            except OSError:
                                time.sleep(1)
                        return log('Reload requested but could not confirm the service')
        except (OSError,sqlite3.Error,KeyError,ValueError):
            pass
        time.sleep(15)
    log('Expired without an idle confirmation')

if __name__=='__main__':
    main(*sys.argv[1:])
