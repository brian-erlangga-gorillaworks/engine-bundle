"""Local Runner Desk. Read-only Linear, optional fixed Notes verifier over Arc."""
import argparse
import sqlite3
import threading
from contextlib import closing, nullcontext
from desk_captures import Captures
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
from desk_qa_preview import registered, VerifiedPreview
from desk_draft_preview import DraftPreview
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from pathlib import Path
import uuid
import webbrowser

import desk_dispatch as dispatch
import desk_build
import desk_reviewer
import desk_limits
import desk_notes_route
import desk_notes_setup
import desk_project
import desk_worker_setup
import desk_pdf_setup
import desk_pdf_actions
import desk_full_prepare
import desk_owner
import desk_pdf_loop
import desk_pdf_run
import desk_pdf_environment
import desk_control
import desk_guard_decision
import desk_pr_status
import desk_delivery_readiness as readiness
import desk_fleet as fleet
import desk_catalog as catalog
import desk_notes_health as pilot
import subprocess
from desk_launch import Launcher, Setup
import desk_tracker as tracker
from desk_handoff import Delivery, pdf_check, account_status, sign_in
from desk_runs import Runs

BOARD = Path(__file__).resolve().parents[1] / 'board' / 'runners'
MOCKS = {
    tracker.NOTES: [('Approved v1',Path('C:/Projects/notes-search-pilot/.engine/mocks/notes-search/v1/proof/search-1440.png')),
                    ('Phone',Path('C:/Projects/notes-search-pilot/.engine/mocks/notes-search/v1/proof/search-390.png'))]
}


PDF_ROOT = Path.home()/'.codex/worktrees/pdf-ui/FBO/.engine'


def pdf_frames(root):
    """Read only the approved mock listed first in the engine's pinned context."""
    def safe(path,limit):
        return path.resolve()==path and path.is_file() and path.stat().st_size<=limit
    try:
        context=root/'context.json'
        if not safe(context,1024*1024):
            return []
        cfg=json.loads(context.read_text(encoding='utf-8-sig'))
        source=cfg['sources']['mock'][0]
        match=re.fullmatch(r'\.engine/mocks/pdf-timesheet-import/(v[1-9][0-9]*)/index\.html',source)
        if cfg.get('approved') is not True or not match:
            return []
        index=root.parent/source
        version=match[1]
        if not safe(index,2097152) or hashlib.sha256(index.read_bytes()).hexdigest()!=cfg['hashes'][source]:
            return []
        frames=[]
        for name,label in [('match','Match'),('matched','Matched'),('compose','Email'),('thread','Thread')]:
            for width,device in [(1440,'Desktop'),(390,'Phone')]:
                proof=index.parent/'proof'/f'{name}-{width}.png'
                if safe(proof,8388608):
                    title=device if name=='match' else label+(' · phone' if width==390 else '')
                    frames.append((version,title,proof))
        return frames
    except (OSError,TypeError,KeyError,IndexError,ValueError,AttributeError):
        return []


PROJECTS = {
    tracker.PDF: PDF_ROOT,
    tracker.NOTES: Path("C:/Projects/notes-search-pilot/.engine"),
}


def review_data(key):
    """Only expose known, non-sensitive fields of a mapped project snapshot."""
    root = PROJECTS.get(key)
    if not root:
        return {}
    result = {}
    try:
        cfg = (root / 'config.yaml').read_text(encoding='utf-8-sig')
        level = re.search(r"(?m)^trust:[ \t]*(?:#.*)?\n(?:[ \t]+#.*\n)*[ \t]+level:[ \t]+(new|proven)\b",cfg)
        if level:
            result['trust'] = level.group(1)
        state = json.loads((root / 'status.json').read_text(encoding='utf-8-sig'))
        if key == tracker.PDF and 'pdf-timesheet-import-2a9e63068661' in state['run']['linear_project']:
            qa = state['local_qa']
            fields = {'M001': ('controls_passed','interruptions_passed','state'),
                      'M002': ('state','strict_state'), 'G4': ('state','ticket','checked','exact_files','handled','local_fallback','open')}
            snapshot = {k:{f:qa[k].get(f) for f in keys} for k,keys in fields.items()}
            current = qa['M002']['current_verification']
            snapshot.update({k:current.get(k) for k in ('verified','continuous_import_verified','draft_pr','head','at')})
            result['qa'] = snapshot
    except (KeyError, OSError, TypeError, ValueError, AttributeError):
        pass
    return result


class Desk:
    def __init__(self, db, verify=False):
        self.cache = tracker.Cache()
        self.runs = Runs(db, verify)
        self.registry = fleet.Registry(db)
        self.worker_setup = desk_worker_setup.WorkerSetup()
        self.pdf_setup = desk_pdf_setup.Actions()
        self.pdf_actions = desk_pdf_actions.Repairs()
        self.preparation = desk_full_prepare.Preparation()
        self.scope_reviews = desk_owner.OwnerReview(Path(db).with_name('owner-decisions.sqlite3'))
        self.pr_status = desk_pr_status.Status()
        self.environment = desk_pdf_environment.Environment(Path(db).parent)
        import desk_pdf_claude
        self.environment.state.update(desk_pdf_claude.latest())
        self.pdf_loop = desk_pdf_loop.Loop(Path(db).with_name('pdf-browser-rounds.sqlite3'))
        self.project_builds = desk_project.ProjectBuilds(self.registry, self.runs)
        self.pdf_run = desk_pdf_run.Run()
        # Data for the Build & tests lifecycle of any configured project: preflight, confirm, holds,
        # decisions and live run. See docs/north-star-control-api.md.
        self.control = desk_control.Control(desk_control.Projects(Path(db).with_name('projects.json')),
                                            fleet=self.fleet_view)
        self.builds = desk_build.Builds(self.registry,self.runs)
        self.notes_setups=desk_notes_setup.Setups(self)
        self.delivery = Delivery(self.registry,self.runs)
        # A slow project document read must not serialize the independent issue query.
        self.catalog_reads = ThreadPoolExecutor(max_workers=2,thread_name_prefix='catalog')
        self.verified_preview = VerifiedPreview()
        self.draft_preview = DraftPreview()
        self.launcher = Launcher()
        self.seen = set()
        self.captures = Captures()
        self.fleet_lock = threading.Lock()
        self.reader = self.version = self.fleet_data = None

    def close_reader(self):
        with self.fleet_lock:
            if self.reader is not None:
                self.reader.close()
                self.reader = self.version = self.fleet_data = None

    def fleet_view(self):
        # Never cache external profile files or use cached data to authorize a write.
        if self.registry.share:
            return self.registry.read()
        with self.fleet_lock:
            if self.reader is None:
                self.reader = sqlite3.connect(self.registry.path.resolve().as_uri()+'?mode=ro',
                                             uri=True,check_same_thread=False)
            with self.reader as db:
                db.execute('BEGIN')
                version = db.execute('PRAGMA data_version').fetchone()[0]
                if version != self.version:
                    self.fleet_data = self.registry.read(db)
                    self.version = version
                return self.fleet_data

    def workspace(self):
        return self.cache.get('workspace', tracker.workspace, 180)

    def projects(self, team):
        if not any(t['id']==team for t in self.workspace().get('teams',[])):
            raise ValueError()
        return self.cache.get('projects/'+team, lambda:tracker.projects(team), 120)

    def selected_project(self,key):
        if (not isinstance(key,str) or str(uuid.UUID(key))!=key or key==tracker.NOTES
                or 'project/'+key not in self.seen):
            raise ValueError()
        return key

    def project_action(self,packet):
        key=self.selected_project(packet.get('project'))
        op=packet.get('op')
        if key==readiness.PDF and op in ('run-limits','run-limits-set'):
            if op=='run-limits' and set(packet)!={'op','project'} or op=='run-limits-set' and set(packet)!={'op','project','limits'}:
                raise ValueError()
            try:
                return dict(project=key,limits=self.pdf_run.limits(packet.get('limits')))
            except ValueError:
                raise
            except Exception:
                return dict(project=key,limits=None,error='minisforum4 did not answer. Try again.')
        if key==readiness.PDF and op in ('run-start','run-pause','run-status'):
            # Owner-approved full run on minisforum4 (2026-12-18). Fixed scripts only, see desk_pdf_run.
            if set(packet)!={'op','project'}:
                raise ValueError()
            try:
                return dict(project=key,run={'run-start':self.pdf_run.start,'run-pause':self.pdf_run.pause,
                                             'run-status':lambda:self.pdf_run.view(fresh=True)}[op]())
            except Exception:
                return dict(project=key,run=dict(state='unknown',reason='minisforum4 did not confirm. Check status.'))
        keys={'op','project','host'}
        if op=='start':
            keys.add('token')
            if not isinstance(packet.get('token'),str) or not packet['token'].strip():
                raise ValueError()
        if op not in ('check','start') or set(packet)!=keys or packet.get('host') not in fleet.HOSTS:
            raise ValueError()
        try:
            if key==readiness.PDF or self.preparation.registered(key):
                view=self.project_builds.view(key)
                if self.preparation.registered(key):
                    return self.preparation.report(key,view)
                return view if view.get('fullRunRequired') else readiness.report(view)
            return self.worker_setup.decorate(self.project_builds, self.project_builds.action(packet))
        except Exception:
            # A missing response to start is never proof that nothing launched.
            return dict(error='uncertain' if op=='start' else 'unavailable')

    def read(self, path):
        if path.startswith('project-build/'):
            key=self.selected_project(path.partition('/')[2])
            try:
                view=self.project_builds.view(key)
                if self.preparation.registered(key):
                    report=self.preparation.report(key,view)
                    if key==desk_owner.PROJECT:
                        report['verification']=self.pdf_loop.view()
                        report['environment']=self.environment.view()
                        report['pulls']=self.pr_status.view()
                        report['run']=self.pdf_run.peek() or dict(host='minisforum4',state='unknown',reason='Reading minisforum4… refresh in a few seconds.')
                        if (report["state"]=="uncertain" and report["environment"].get("busy")
                                and report["environment"].get("phase") in ("check-claude","test-claude")):
                            report.update(state="checking",reason="Claude check in progress. PDF Import is paused.")
                    return report
                if key==readiness.PDF:
                    report=readiness.report(view)
                    report['repairs']=self.pdf_actions.public()
                    return report
                return self.worker_setup.decorate(self.project_builds,view)
            except Exception:
                return dict(error='unavailable')
        if path == 'runs':
            with closing(sqlite3.connect(self.registry.path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
                db.execute('BEGIN')
                summary=self.runs.inspect(db)
                deliveries=self.delivery.history(db)
                route=self.notes_setups.view(db)
                build=self.notes_setups.worker(route['release']).view(db,include_identity=True)
                build['host']=route['release']
                build['previewAvailable']=bool(registered(db,build.pop('_identity'),self.registry.path.parent))
            return dict(summary,deliveries=deliveries,build=build,notesRoute=route,pdfRun=self.pdf_run.peek())
        if path in ('limits/'+tracker.PDF,'limits/'+tracker.NOTES):
            try:
                return desk_limits.settings(self.notes_setups.current(),path[7:])
            except (ValueError,OSError,KeyError,sqlite3.Error):
                return dict(error='unavailable')
        if path=='pdf-usage':
            try:
                return desk_limits.routing.local_usage(desk_limits.HOME,PDF_ROOT.parent)
            except (ValueError,TypeError,KeyError,OSError,AttributeError):
                return dict(error='unavailable')
        if path.startswith('control/'):
            return self.control.view(self.selected_project(path.partition('/')[2]))
        if path=='diagnostics':
            return self.builds.metrics.view()
        if path == 'workspace':
            return self.workspace()
        if path == 'fleet':
            return self.fleet_view()
        if path == 'arc':
            return self.cache.get(path, fleet.arc, 300)
        if path.startswith('demo/'):
            return dispatch.preview(int(path.split('/')[1]))
        mode, key = path.split('/')
        key = str(uuid.UUID(key))
        if mode == 'projects':
            projects = self.projects(key)
            self.seen.update('project/'+p['id'] for p in projects.get('projects',[]))
            return projects
        if mode == 'team' and any(t['id']==key for t in self.workspace().get('teams',[])):
            pass
        elif mode == 'project' and path in self.seen:
            pass
        elif mode == 'resources' and 'project/'+key in self.seen:
            return self.cache.get(path, lambda:tracker.resources(key), 180)
        elif mode == 'issue' and path in self.seen:
            return self.cache.get(path, lambda:tracker.detail(key))
        else:
            raise ValueError()
        resources=self.catalog_reads.submit(self.catalog,key) if mode=='project' else None
        data = self.cache.get(path,lambda:tracker.summary(mode,key))
        self.seen.update('issue/'+r['uuid'] for r in data.get('issues',[]))
        self.seen.update('project/'+r['project']['id'] for r in data.get('issues',[]) if r['project'])
        info = resources.result() if resources else {}
        previews = [dict(title=item['title'],url=item['url'],path=f'/shared/{key}/{i}')
                    for i,item in enumerate(info.get('images',[]))]
        if mode=='project' and key==tracker.PDF:
            previews=[dict(title=title,version=v,path=f'/preview/{key}/{v}/{file.name}')
                      for v,title,file in pdf_frames(PDF_ROOT)]
        if not previews:
            previews = [dict(title=label,path=f'/preview/{key}/{idx}') for idx,(label,file)
                        in enumerate(MOCKS.get(key,[])) if mode=='project' and file.is_file()]
        return dict(data,review=review_data(key) if mode=='project' else {},previews=previews,
                    catalog={k:v for k,v in info.items() if k!='images'})

    def catalog(self,key):
        return self.cache.get('catalog/'+key,lambda:catalog.catalog(key),180)

    def save(self, packet):
        allowed = {'team/'+t['id'] for t in self.workspace().get('teams',[])}
        allowed.update(k for k in self.seen.copy() if k.startswith('project/'))
        allowed.update(m['scope'] for m in self.registry.read()['machines'])
        return self.registry.save(packet['rev'],packet['machines'],allowed)


class Handler(BaseHTTPRequestHandler):
    def log_message(self,format,*args):
        # Desk can run as a per-user background app without a console or stderr.
        return

    files = {'/': ('index.html', 'text/html'), '/desk.css': ('desk.css', 'text/css'),
             '/review': ('review.html','text/html'), '/review.css': ('review.css','text/css'),
             '/review.js': ('review.js','text/javascript'),
             '/review.md': ('../../docs/runner-feature-review.md','text/plain'),
             '/desk-orbit.js': ('desk-orbit.js', 'text/javascript'),
             '/desk-build.js': ('desk-build.js', 'text/javascript'),
             '/desk.js': ('desk.js', 'text/javascript')}

    def allowed(self):
        host = '127.0.0.1:' + str(self.server.server_port)
        return (self.headers.get('Host') == host and
                self.headers.get('Sec-Fetch-Site') not in {'cross-site','same-site'} and
                self.headers.get('Origin','http://'+host) == 'http://'+host)

    def respond(self, value, status=200, mime='application/json', sandbox=False):
        body = value if isinstance(value,bytes) else json.dumps(value,separators=(',',':')).encode()
        # Only a client holding the identical local status may skip the response.
        tag = None
        if status==200 and self.command=='GET' and self.path=='/api/runs':
            tag = 'W/"'+hashlib.sha256(body).hexdigest()+'"'
            if self.headers.get('If-None-Match')==tag:
                self.send_response(304)
                self.send_header('ETag',tag)
                self.send_header('Cache-Control','no-store')
                self.send_header('Vary','Accept-Encoding, X-North-Star-Captures')
                self.end_headers()
                return
        compress = (self.command=='GET' and len(body)>4096 and mime in
                    ('application/json','text/javascript','text/css','text/html')
                    and 'gzip' in [v.strip() for v in self.headers.get('Accept-Encoding','').split(',')])
        if compress:
            body=gzip.compress(body,compresslevel=1)
        self.send_response(status)
        if tag:
            self.send_header('ETag',tag)
        if compress:
            self.send_header('Content-Encoding','gzip')
        self.send_header('Vary','Accept-Encoding, X-North-Star-Captures')
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        policy = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        if sandbox:
            policy = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
                      "style-src 'unsafe-inline'; img-src data: blob:; font-src data:; "
                      "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
        self.send_header('Content-Security-Policy', policy)
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError,ConnectionAbortedError,ConnectionResetError):
            # Navigation or a canceled read can close the socket mid-response.
            self.close_connection = True

    def do_GET(self):
        if self.allowed() and self.path.startswith(('/shared/','/prototype/')):
            try:
                _,kind,key,ref = self.path.split('/')
                desk = self.server.desk
                if 'project/'+key not in desk.seen or self.headers.get('Sec-Fetch-Site')!='same-origin':
                    raise ValueError()
                info = desk.catalog(key)
                if kind=='shared':
                    raw,mime = catalog.image(info['images'][int(ref)]['source'])
                    return self.respond(raw,mime=mime)
                if any(i['team']==ref for i in info['defaults']) and self.headers.get('Sec-Fetch-Dest')=='iframe':
                    return self.respond(catalog.prototype(ref),mime='text/html',sandbox=True)
            except (IndexError,KeyError,ValueError,OSError,Setup):
                pass
            return self.respond(b'Preview unavailable. Check your access or open the original.',404,'text/plain')
        if self.allowed() and self.path.startswith('/preview/'):
            if self.path.startswith(f'/preview/{tracker.PDF}/') and 'project/'+tracker.PDF in self.server.desk.seen:
                for v,_,file in pdf_frames(PDF_ROOT):
                    if self.path==f'/preview/{tracker.PDF}/{v}/{file.name}':
                        try:
                            raw=file.read_bytes()
                            if raw.startswith(b'\x89PNG\r\n\x1a\n') and len(raw)<=8388608:
                                return self.respond(raw,mime='image/png')
                        except OSError:
                            pass
            for key, images in MOCKS.items():
                for idx,(_,file) in enumerate(images):
                    if self.path==f'/preview/{key}/{idx}' and 'project/'+key in self.server.desk.seen and file.is_file():
                        return self.respond(file.read_bytes(),mime='image/png')
            return self.respond({},404)
        if self.path in self.files and self.headers.get('Host')=='127.0.0.1:'+str(self.server.server_port):
            path, mime = self.files[self.path]
            return self.respond((BOARD / path).read_bytes(),mime=mime)
        if not self.allowed() or self.headers.get('X-Desk')!='read' or not self.path.startswith('/api/'):
            return self.respond({},403)
        try:
            desk=self.server.desk
            path=self.path[5:]
            if path.startswith('capture/'):
                digest=path[8:]
                raw=desk.captures.get(digest) if re.fullmatch('[a-f0-9]{64}',digest) else None
                return self.respond(raw,mime='image/png') if raw else self.respond({},404)
            with (desk.builds.metrics.measure(path) if path in ('runs','fleet') else nullcontext()):
                data=desk.read(path)
                if path=='runs' and self.headers.get('X-North-Star-Captures')=='digest':
                    desk.captures.separate(data['build']['info'])
                self.respond(data)
        except (ValueError, KeyError):
            self.respond({},404)

    def do_POST(self):
        if (not self.allowed() or self.headers.get('X-Desk')!='draft' or self.path not in ('/api/owner-review','/api/notes-setup','/api/pdf-repairs','/api/project-prepare','/api/project-setup','/api/project-build','/api/limits','/api/fleet','/api/verify','/api/app-check','/api/reserve','/api/deliver','/api/local','/api/sign-in-status','/api/account','/api/sign-in','/api/launch','/api/notes-health','/api/build','/api/control')
                or self.headers.get('Content-Type')!='application/json'):
            return self.respond({},403)
        try:
            size = int(self.headers.get('Content-Length','0'))
            if not 0<size<8192:
                raise ValueError()
            packet = json.loads(self.rfile.read(size))
            if not isinstance(packet,dict):
                raise ValueError()
            if self.path=='/api/owner-review':
                desk=self.server.desk
                if not self.headers.get('Origin') or not desk.runs.enabled:
                    return self.respond(dict(error='owner'))
                windows=desk_reviewer.local_owner(self)
                if not windows or desk.selected_project(packet.get('project'))!=desk_owner.PROJECT:
                    return self.respond(dict(error='owner'))
                if packet=={'op':'refresh-prs','project':desk_owner.PROJECT}:
                    return self.respond(desk.pr_status.view(refresh=True))
                if packet.get('op')=='publish-guard':
                    return self.respond(desk_guard_decision.publish(desk.scope_reviews,packet,windows))
                if packet.get('op') in ('environment','test-copy','check-claude','test-claude') and set(packet)=={'project','op'}:
                    if not desk.preparation.registered(desk_owner.PROJECT):
                        return self.respond(dict(error='unregistered'))
                    with desk.pdf_loop.lock:
                        raw=desk.project_builds.view(desk_owner.PROJECT)
                        if (raw.get('state') not in ('held','idle','unconfigured')
                                or [m.get('host') for m in raw.get('machines',[])]!=[desk_pdf_environment.HOST]
                                or desk.pdf_loop.view().get('status')=='running'):
                            return self.respond(dict(error='busy'))
                        if packet["op"] in ("check-claude","test-claude"):
                            import desk_pdf_claude
                            try:
                                desk_pdf_claude.assignment()
                            except (OSError,ValueError,RuntimeError):
                                return self.respond(dict(error="assignment"))
                        return self.respond(desk.environment.start(packet['op']))
                if packet=={'project':desk_owner.PROJECT,'op':'verify'}:
                    if (not desk.preparation.registered(desk_owner.PROJECT)
                            or desk.project_builds.view(desk_owner.PROJECT).get('state') in ('running','preparing','uncertain','checking')):
                        return self.respond(dict(error='busy'))
                    if desk.pr_status.view()['items'].get('3679',{}).get('state')!='open':
                        return self.respond(dict(error='revision'))
                    with desk.pdf_loop.lock:
                        if desk.environment.view().get('busy'):
                            return self.respond(dict(error='busy'))
                        return self.respond(desk.pdf_loop.start())
                return self.respond(desk.scope_reviews.action(packet,windows))
            if self.path=='/api/control':
                desk=self.server.desk
                if not self.headers.get('Origin') or not desk_reviewer.local_owner(self):
                    return self.respond(dict(error='owner'))
                desk.selected_project(packet.get('project'))
                try:
                    return self.respond(desk.control.action(packet))
                except desk_control.Invalid as exc:
                    return self.respond(dict(error=str(exc)))
                except Exception:
                    # A missing answer to start is never proof that nothing launched.
                    return self.respond(dict(error='uncertain' if packet.get('op')=='start' else 'unreachable'))
            if self.path in ('/api/notes-setup','/api/pdf-repairs','/api/project-prepare','/api/project-setup','/api/project-build','/api/limits'):
                if (not self.headers.get('Origin') or not self.server.desk.runs.enabled
                        or not desk_reviewer.local_owner(self)):
                    return self.respond(dict(error='owner'))
                if self.path=='/api/notes-setup':
                    if packet.get('op') in ('remove-offline','check-offline'):
                        try:
                            return self.respond(self.server.desk.notes_setups.offline_action(packet))
                        except Exception:
                            return self.respond(dict(error='unconfirmed'))
                    if packet.get('op')=='profile-confirm':
                        try:
                            return self.respond(self.server.desk.notes_setups.confirm_profile(packet))
                        except Exception:
                            return self.respond(dict(error='unconfirmed'))
                    if packet.get('op')=='confirm-subscription':
                        try:
                            return self.respond(self.server.desk.notes_setups.confirm_subscription(packet))
                        except Exception:
                            return self.respond(dict(error='refresh'))
                    if packet.get('op')=='move':
                        try:
                            return self.respond(self.server.desk.notes_setups.move(packet))
                        except Exception:
                            return self.respond(dict(error='refresh'))
                    return self.respond(self.server.desk.notes_setups.start(packet))
                if self.path in ('/api/project-prepare','/api/project-setup','/api/pdf-repairs'):
                    desk=self.server.desk
                    key=desk.selected_project(packet.get('project'))
                    if desk.preparation.registered(key):
                        if self.path=='/api/project-prepare' and packet.get('op')=='prepare':
                            return self.respond(desk.preparation.start(key,packet))
                        return self.respond(dict(error='delivery-hold'))
                if self.path=='/api/pdf-repairs':
                    desk=self.server.desk
                    desk.selected_project(readiness.PDF)
                    return self.respond(desk.pdf_actions.action(packet))
                if self.path in ('/api/project-setup','/api/project-prepare') and packet.get('project')==readiness.PDF:
                    self.server.desk.selected_project(readiness.PDF)
                    return self.respond(dict(project=readiness.PDF,state='held',error='delivery-hold',
                                             reason='Full delivery is not qualified. No changes were made.'))
                if self.path=='/api/project-prepare':
                    desk=self.server.desk
                    desk.selected_project(packet.get('project'))
                    return self.respond(desk.pdf_setup.action(desk.project_builds,packet))
                if self.path=='/api/project-setup':
                    desk=self.server.desk
                    desk.selected_project(packet.get('project'))
                    return self.respond(desk.worker_setup.action(desk.project_builds, packet))
                if self.path=='/api/project-build':
                    return self.respond(self.server.desk.project_action(packet))
                try:
                    return self.respond(desk_limits.settings(self.server.desk.notes_setups.current(),packet.get('project'),packet))
                except ValueError as exc:
                    return self.respond(dict(error=str(exc) if str(exc) in ('changed','busy','invalid','controls','routing','budget') else 'unavailable'))
                except (KeyError,OSError,sqlite3.Error):
                    return self.respond(dict(error='unavailable'))
            if (self.path in ('/api/notes-health','/api/build','/api/local') and
                    packet.get('project')==tracker.NOTES and
                    not (self.path=='/api/build' and packet.get('op') in ('pause','stop','reconcile'))):
                with closing(sqlite3.connect(self.server.desk.registry.path)) as db:
                    route=desk_notes_route.describe(db)
                    if desk_notes_route.has_other_target(route):
                        return self.respond(dict(error='assignment',state='unavailable'))
            if self.path == '/api/build':
                if not self.headers.get('Origin'):
                    return self.respond({},403)
                try:
                    if packet.get('op')=='approve-qa':
                        reviewer=desk_reviewer.reviewer(self,packet.get('project'))
                        result=self.server.desk.notes_setups.current().action(packet,reviewer=reviewer)
                    else:
                        result=self.server.desk.notes_setups.current().action(packet)
                except desk_build.Blocked as exc:
                    result=dict(error=str(exc))
                except Exception:
                    result=dict(error='offline')
                return self.respond(result)
            if self.path == '/api/notes-health':
                desk=self.server.desk
                if not desk.runs.enabled or packet!={'project':tracker.NOTES}:
                    raise ValueError()
                job=dispatch.Work('notes-health','notes',pilot.START,('health',))
                selected=desk.notes_setups.current().host
                token=desk.runs.claims.acquire(selected,job,{job},set())
                if not token:
                    return self.respond({},409)
                try:
                    return self.respond(desk.notes_setups.health(selected))
                except (OSError,subprocess.SubprocessError,RuntimeError,ValueError,KeyError):
                    return self.respond({},503)
                finally:
                    desk.runs.claims.release(job.key,token)
            if self.path == '/api/launch':
                desk = self.server.desk
                if 'project/'+packet['project'] not in desk.seen:
                    raise ValueError()
                try:
                    return self.respond(desk.launcher.action(**packet))
                except Setup:
                    return self.respond({},409)
            if self.path == '/api/account':
                if set(packet)=={'host','profile','slot'}:
                    return self.respond(self.server.desk.registry.publish(**packet))
                if set(packet)!={'host','profile','label'}:
                    raise ValueError()
                return self.respond(self.server.desk.registry.add_account(**packet))
            if self.path in ('/api/sign-in-status','/api/sign-in'):
                desk=self.server.desk
                keys={'host','profile','slot'}
                if not desk.runs.enabled or set(packet)!=(keys if self.path.endswith('status') else keys|{'install'}):
                    raise ValueError()
                if (packet['host']!=desk_pdf_environment.HOST or not self.headers.get('Origin')
                        or not desk_reviewer.local_owner(self)):
                    return self.respond(dict(error='owner'),403)
                desk.registry.validate_slot(packet['host'],packet['profile'],packet['slot'])
                if self.path.endswith('status'):
                    return self.respond(desk.registry.record(**packet,**account_status(**packet)))
                return self.respond(sign_in(desk,**packet))
            if self.path == '/api/deliver':
                return self.respond(self.server.desk.delivery.launch(packet))
            if self.path == '/api/local':
                if packet=={'project':tracker.PDF}:
                    return self.respond(dict(services=pdf_check()))
                if packet.get('project')==tracker.NOTES and self.headers.get('Origin'):
                    desk=self.server.desk
                    if set(packet)=={'project','mode','host','head'} and packet['mode']=='draft':
                        if not desk.runs.enabled or not desk_reviewer.local_owner(self):
                            return self.respond(dict(state='unavailable'))
                        def target():
                            with closing(sqlite3.connect(desk.registry.path)) as db:
                                db.execute('BEGIN')
                                route=desk_notes_route.describe(db)
                                if (len(route['targets'])!=1 or not route['targets'][0]['release']
                                        or route['release']!=packet['host'] or route['targets'][0]['host']!=packet['host']):
                                    return None
                                worker=desk.notes_setups.worker(route['release'])
                                info=worker.view(db).get('info') or {}
                                if (info.get('head')!=packet['head'] or info.get('starter')!=desk_build.stage.START
                                        or info.get('engine')!=desk_build.stage.ENGINE):
                                    return None
                                return worker
                        worker=target()
                        if not worker:
                            return self.respond(dict(state='changed'))
                        try:
                            preview=desk.draft_preview.start(worker,packet['head'])
                            return self.respond(preview if target() is worker else dict(state='changed'))
                        except desk_build.Blocked as exc:
                            return self.respond(dict(state='changed' if str(exc)=='changed' else 'unavailable'))
                        except Exception:
                            return self.respond(dict(state='unavailable'))
                    if set(packet)!={'project','run','head'}:
                        return self.respond(dict(state='unavailable'))
                    with closing(sqlite3.connect(desk.registry.path)) as db:
                        db.execute('BEGIN')
                        b=desk.notes_setups.worker(desk_notes_route.describe(db)['release']).view(db,include_identity=True)
                        artifact=registered(db,b.pop('_identity'),desk.registry.path.parent)
                    info=b['info']
                    if (not info.get('verified') or b['job'] or b['uncertain'] or b['operation']
                            or packet['head']!=info['head'] or packet['run']!=info['history'][0]['run']):
                        return self.respond(dict(state='changed'))
                    try:
                        if not artifact:raise ValueError()
                        return self.respond(desk.verified_preview.start(packet['run'],packet['head'],artifact))
                    except (ValueError,KeyError,OSError,subprocess.SubprocessError):
                        return self.respond(dict(state='unavailable'))
                raise ValueError()
            if self.path == '/api/reserve':
                return self.respond(self.server.desk.runs.reserve(packet['host'],packet['start']))
            if self.path in ('/api/verify','/api/app-check'):
                if not isinstance(packet,dict) or set(packet)!={'run'} or not isinstance(packet['run'],str):
                    return self.respond({},400)
                return self.respond(self.server.desk.runs.submit(packet['run'], self.path=='/api/app-check'))
            self.respond(self.server.desk.save(packet))
        except RuntimeError:
            self.respond({},409)
        except (ValueError, KeyError, TypeError):
            self.respond({},400)


def interactive_priority():
    # A scheduled GUI service may start below normal and starve under concurrent builds.
    # Only normalize this process. Leave explicit high, idle and external task settings alone.
    if sys.platform != 'win32':
        return
    import ctypes
    try:
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        current=kernel.GetCurrentProcess
        current.restype=ctypes.c_void_p
        priority=kernel.GetPriorityClass
        priority.argtypes=[ctypes.c_void_p]
        priority.restype=ctypes.c_uint32
        change=kernel.SetPriorityClass
        change.argtypes=[ctypes.c_void_p,ctypes.c_uint32]
        handle=current()
        if priority(handle)==subprocess.BELOW_NORMAL_PRIORITY_CLASS:
            change(handle,subprocess.NORMAL_PRIORITY_CLASS)
    except (OSError,AttributeError):
        pass  # Serving requests is still possible at the inherited priority.


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8794)
    parser.add_argument('--open', action='store_true')
    parser.add_argument('--notes-worker', action='store_true', help='Enable the fixed Notes handoff test and app checks')
    parser.add_argument('--db',type=Path,default=Path.home()/'.gwstack-runner'/'desk'/'pilot.db')
    args = parser.parse_args()
    if args.notes_worker:
        interactive_priority()
    with ThreadingHTTPServer(('127.0.0.1', args.port), Handler) as server:
        server.desk = Desk(args.db,args.notes_worker)
        url = f'http://127.0.0.1:{server.server_port}/'
        if sys.stdout is not None:
            print(url, flush=True)
        if args.open:
            webbrowser.open(url)
        server.serve_forever()
