"""Read-only full-run gate. A scoped ticket return cannot grant delivery authority."""
import hashlib
import json
from pathlib import Path
import re

PDF='61338758-fba1-4b8b-a7a1-ccdb324de6a1'
FILE=Path(__file__).with_name('desk_pdf_inventory.json')
PIN='b1112323c572c63d6edc682a7cf7a26664a5ac2ec360322176cd9770f2cb03c3'


def report(view):
    # No full delivery adapter is qualified in this candidate. Do not forward any
    # partial execution capability, including a previously issued portable offer.
    if view.get('project')!=PDF:
        return view
    packet=dict(project=PDF,machines=view.get('machines',[]),state='held',checks=[],tickets=[],
                fullRunRequired=True,deliveryReady=False,qa_ready=False,
                reason='Full GitHub and Linear delivery is not qualified.')
    try:
        raw=FILE.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=PIN:
            raise ValueError()
        packet['inventory']=json.loads(raw)
    except (OSError,ValueError):
        return dict(packet,reason='Plan snapshot unavailable. Rebuild the verified inventory.')
    if view.get('state') in ('running','checking','uncertain'):
        packet.update(state=view['state'],reason=view.get('reason','Confirm the previous run.'))
    if view.get('state')=='returned':
        row=view.get('verifiedReturn') or {}
        ids=row.get('tickets')
        known={r['id'] for r in packet['inventory']['open'] if r['group']=='eligible'}
        if (row.get('qa_ready') is False and row.get('run')==view.get('run') and
                re.fullmatch('[0-9a-f]{32}',str(row.get('run'))) and
                row.get('head')==view.get('revision') and re.fullmatch('[0-9a-f]{40}',str(row.get('head')))
                and re.fullmatch('[0-9a-f]{64}',str(row.get('proof'))) and
                type(ids) is list and ids and all(type(i) is str for i in ids)
                and len(ids)==len(set(ids)) and set(ids)<=known):
            packet.update(state='returned',returned=dict(tickets=ids,revision=row['head'],run=row['run']))
        else:
            packet.update(state='uncertain',reason='The returned ticket receipt needs reconciliation.')
    return packet
