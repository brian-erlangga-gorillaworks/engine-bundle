"""Explicit, pinned checkout setup. Never creates a build grant."""
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
import uuid

import desk_dispatch
import desk_fleet
from desk_project import Hold, binding, require, validate_project


def invoke(project, host, digest=None):
    from desk_stage_notes import _file_query
    import desk_pdf_setup as pdf
    if (project,host)==(pdf.PDF,pdf.HOST):
        try:
            candidate=pdf.registration(digest)
            if candidate and not digest:
                return candidate
        except (pdf.Block, KeyError, ValueError, OSError) as exc:
            return dict(state='held',reason=str(exc) if isinstance(exc,pdf.Block) else 'Recheck the installation record.')
    helper = Path(__file__).with_name('desk_project_stage.py')
    if not helper.is_file():
        raise Hold('The worker package installer is unavailable on this dashboard.')
    cmd = [sys.executable, '-I', '-B', str(helper), 'stage' if digest else 'status',
           '--project', project, '--host', host]
    if digest:
        cmd.extend(['--digest', digest])
    env = {k:v for k,v in os.environ.items()
           if not k.upper().startswith(('OPENAI_', 'ANTHROPIC_', 'LINEAR_', 'CODEX_', 'GH_', 'GITHUB_'))}
    reply = _file_query(cmd, '', env, 1200 if digest else 30)
    if len(reply.stdout) > 8192:
        raise ValueError()
    info = json.loads(reply.stdout)
    state = info['state']
    if (state not in ('missing','held','available','installed')
            or reply.returncode != int(state in ('missing','held'))):
        raise ValueError()
    return info


def package(info):
    fields = {k:info[k] for k in ('digest','revision','repository','branch')}
    for key, pattern in [('digest', '[a-f0-9]{64}'), ('revision','[a-f0-9]{40}'),
                         ('repository', r'[\w.-]+/[\w.-]+'), ('branch',r'[\w./-]{1,180}')]:
        require(re.fullmatch(pattern, fields[key]), 'Incomplete package. Request a verified release.')
    if type(info.get('bytes')) is int and info['bytes'] > 0:
        fields['bytes'] = info['bytes']
    return fields


def blocked(info):
    reason = info.get('reason')
    holds = info.get('holds')
    codes = holds if isinstance(holds,list) and all(isinstance(k,str) and re.fullmatch('[a-z_]{1,32}',k) for k in holds) else []
    return dict(state=info['state'], holds=codes, reason=reason if isinstance(reason,str) and 0 < len(reason) <= 600
                else 'A verified package is required for this assignment.')


class WorkerSetup:
    def __init__(self, client=invoke):
        self.client = client
        self.offers = {}
        self.jobs = {}

    def decorate(self, builds, value):
        if not value.get('machines'):
            return value
        project = value['project']
        with builds.lock:
            job = self.jobs.get(project)
            if job and job['state'] in ('preparing','uncertain'):
                return dict(value, host=job['host'], state=job['state'], reason=job['reason'],
                            checks=[], tickets=[], setup=True)
            rows = []
            for row in value['machines']:
                try:
                    binding(builds.root, project, row['host'])
                    rows.append(row)
                except (OSError, ValueError, KeyError, TypeError):
                    rows.append(dict(row, needsSetup=True))
            return dict(value, machines=rows)

    def action(self, builds, packet):
        project, host, op = (packet.get(k) for k in ('project','host','op'))
        validate_project(project)
        if (host not in desk_fleet.HOSTS or op not in ('status','stage')
                or set(packet) != {'project','host','op'} | ({'digest'} if op=='stage' else set())
                or op=='stage' and not re.fullmatch('[a-f0-9]{64}', str(packet['digest']))):
            raise ValueError()
        try:
            return dict(self.request(builds, project, host, packet.get('digest')), project=project, host=host)
        except Hold as exc:
            return dict(project=project, host=host, state='held', reason=str(exc))
        except Exception:
            return dict(project=project, host=host, state='held', reason='Refresh setup to confirm the package status.')

    def request(self, builds, project, host, digest):
        rev, _ = builds.machines(project)
        key = (project, host)
        with builds.lock:
            row = builds.assignment(project, host, rev)
            current = self.jobs.get(project)
            if current and current['state'] in ('preparing','uncertain'):
                require(host == current['host'], 'Another machine has this project reserved.')
                return current
            require(row['paused'] and not builds.claimed(host), 'Wait for the machine to return to standby.')
            require(builds.view(project)['state'] in ('idle','unconfigured','held'),
                    'Finish the current operation before setup.')
            if not digest and (builds.root/project/(host+'.json')).is_file():
                binding(builds.root, project, host)
                return dict(state='installed')
            if digest:
                offer = self.offers.pop(key, None)
                require(offer and offer['rev']==rev and offer['expires'] > time.monotonic()
                        and offer['package']['digest']==digest, 'Setup changed. Check the package again.')
                item = offer['package']
                job = desk_dispatch.Work('setup-'+uuid.uuid4().hex, item['repository'], item['revision'], ('.engine',))
                claim = builds.runs.claims.acquire(host, job, {job}, set())
                require(claim, 'This machine or repository is occupied.')
                self.jobs[project] = dict(host=host, state='preparing', reason='Installing the verified checkout. No build is running.')
                try:
                    builds.assignment(project, host, rev)
                    builds.offers.pop(project, None)
                    builds.views.pop(project, None)
                    threading.Thread(target=self.install, args=(builds, project, host, rev, item, job, claim),
                                     daemon=True).start()
                except Exception:
                    builds.runs.claims.release(job.key, claim)
                    self.jobs.pop(project, None)
                    raise
                return self.jobs[project]
        # Local package inspection never holds up other dashboard reads.
        info = self.client(project, host)
        with builds.lock:
            builds.assignment(project, host, rev)
            require(not builds.claimed(host), 'Machine is occupied. Refresh setup.')
            if info['state'] in ('missing','held'):
                self.offers.pop(key, None)
                return blocked(info)
            if info['state']=='installed':
                binding(builds.root, project, host)
                return dict(state='installed')
            require(info['state']=='available', 'Check package status again.')
            item = package(info)
            self.offers[key] = dict(rev=rev, package=item, expires=time.monotonic()+300)
            previous = self.jobs.get(project, {})
            return dict(item, state='available', reason=previous.get('reason','') if previous.get('host')==host else '')

    def install(self, builds, project, host, rev, item, job, claim):
        result = dict(state='uncertain', reason='Setup was not confirmed. Keep the machine reserved until the checkout is reconciled.')
        try:
            builds.assignment(project, host, rev)
        except Exception:
            if builds.runs.claims.release(job.key, claim):
                result = dict(state='held',reason='Assignment changed. Check the package again.')
            with builds.lock:
                self.jobs[project] = dict(result,host=host)
            return
        try:
            info = self.client(project, host, item['digest'])
            if info['state']=='installed':
                if info.get('digest')!=item['digest']:
                    raise ValueError()
                saved = binding(builds.root, project, host)
                if (saved['head'], saved['repository'], saved['branch']) != (item['revision'], item['repository'], item['branch']):
                    raise ValueError()
                outcome = dict(state='installed')
            elif info['state'] in ('held','missing'):
                outcome = blocked(info)
            else:
                raise ValueError()
            if builds.runs.claims.release(job.key, claim):
                result = outcome
        except Exception:
            # Lost acknowledgements must never release the claim or replay the transfer.
            pass
        with builds.lock:
            self.jobs[project] = dict(result, host=host)
