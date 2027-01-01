"""Offline retention migration rehearsal. No remote write/delete or production hook.

V1 roots and receipts remain untouched. New split roots reuse already verified
content-addressed chunks; each root can be reconstructed independently.
"""
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from collections import defaultdict
import json, re
from . import hybrid_simple_backup as b

ROOT = b.PREFIX + 'split-root-v2-'
CAPACITY_TARGET = 10_000_000_000
DBS = ['current-product.sqlite', 'personal-quota.sqlite', 'daily-runs.sqlite']
SCHEMA = 'GDT_SPLIT_ROOT_V2_PREVIEW'

def _day(s):
    d = date.fromisoformat(s)
    b.need(d.isoformat() == s, 'RETENTION_DAY')
    return d

def _manifest(store, name):
    raw = store.get(name)
    m = json.loads(raw)
    b.need(m.get('schema') == 'GDT_SIMPLE_BACKUP_V1' and
           name == b.PREFIX+'manifest-'+m['created']+'-'+b.sha(raw) and
           b.STAMP.fullmatch(m['created']) and m.get('databases') == DBS and
           m.get('database') == DBS[0] and all(x in m['files'] for x in DBS),
           'RETENTION_SOURCE')
    return m

def _specs(m):
    b.need(isinstance(m['files'],dict) and m['files'],'RETENTION_FILES')
    for name, spec in m['files'].items():
        b.need(Path(name).name == name and name not in ('.','..') and
               re.fullmatch(r'[A-Za-z0-9_.-]+',name),'RETENTION_FILE_SCOPE')
        b.need(type(spec['bytes']) is int and spec['bytes'] >= 0 and
               b.HEX.fullmatch(spec['sha256']) and
               spec.get('chunk_prefix', b.PREFIX+'chunk-') in
               (b.PREFIX+'chunk-',b.PREFIX+'recovery-chunk-'),'RETENTION_SPEC')
        b.need(all(b.HEX.fullmatch(k) and type(n) is int and 0<n<=b.CHUNK
                   for k,n in spec['segments']) and
               sum(n for _,n in spec['segments'])==spec['bytes'],'RETENTION_SEGMENTS')

def _root_name(root):
    return ROOT+root['kind']+'-'+root['day']+'-'+root['created']+'-'+b.sha(b.canonical(root))

def _load_root(store,name):
    raw=store.get(name); root=json.loads(raw)
    b.need(root.get('schema')==SCHEMA and root.get('kind') in ('db','report') and
           b.STAMP.fullmatch(root['created']) and name==_root_name(root) and
           raw==b.canonical(root) and
           re.fullmatch(re.escape(b.PREFIX)+r'manifest-[0-9]{8}T[0-9]{12}Z-[0-9a-f]{64}',root['source']),
           'RETENTION_ROOT')
    _day(root['day']);_specs(root)
    b.need(set(root['files'])==set(DBS) if root['kind']=='db' else
           not(set(root['files'])&set(DBS)),'RETENTION_ROOT_KIND')
    return root

def _verify_payload(store, root, work):
    from .hybrid_personal_daily import restore_v2_from_snapshot
    from .hybrid_private_daily_view import PRIVATE_MARK, SUFFIX, MAX_BYTES
    _specs(root)
    work=b.private(work)
    for name in root['files']: b.reconstruct(store,root,name,work/name)
    if root['kind']=='db':
        b.need(set(root['files'])==set(DBS) and all(b.integrity(work/x) for x in DBS),'RETENTION_DB')
        return
    summary=list(work.glob('*.run-summary.json')); pins=list(work.glob('*-v2-pin.json'))
    views=list(work.glob('*'+SUFFIX))
    b.need(len(summary)==len(pins)==len(views)==1,'RETENTION_REPORT_SET')
    result=json.loads(summary[0].read_bytes()); pin=json.loads(pins[0].read_bytes())
    b.need(result.get('day')==root['day'] and result.get('status')=='PRIVATE_REPORT_READY' and
           result.get('M5')=='LOCKED' and result.get('publication')=='BLOCKED_PRIVATE_ONLY' and
           result.get('report',{}).get('private_report_receipt_sha256')==pin.get('source_receipt_sha256'),
           'RETENTION_REPORT_PROVENANCE')
    view=views[0].read_bytes()
    b.need(0<len(view)<=MAX_BYTES and view.decode().splitlines()[0]==PRIVATE_MARK+' '+root['day'] and
           '完整私人日报回执SHA256：'+pin['source_receipt_sha256'] in view.decode().splitlines(),'RETENTION_VIEW')
    b.need(type(pin.get('segment_count')) is int and 1<=pin['segment_count']<=512,'RETENTION_SEGMENT_COUNT')
    allowed={summary[0].name,pins[0].name,views[0].name,'manifest.json',
             *(f'{i:04d}.seg' for i in range(pin['segment_count']))}
    b.need(set(root['files'])==allowed,'RETENTION_REPORT_EXTRA')
    restore_v2_from_snapshot(work,work.parent/'logical-v2')

def stage_preview(store, source_name, day, *, scratch):
    """Only LocalStore: independent recovery before publishing any split root."""
    b.need(type(store) is b.LocalStore,'RETENTION_LOCAL_FIXTURE_ONLY')
    _day(day);m=_manifest(store,source_name);_specs(m)
    roots=[{'schema':SCHEMA,'kind':kind,'day':day,'created':m['created'],'source':source_name,
            'files':{k:v for k,v in m['files'].items() if (k in DBS)==(kind=='db')}}
           for kind in ('db','report')]
    with TemporaryDirectory(dir=b.private(Path(scratch))) as tmp:
        for root in roots:_verify_payload(store, root, Path(tmp)/root['kind'])
    names=[]
    for root in roots:
        name=_root_name(root);store.put(name,b.canonical(root)); b.need(_load_root(store,name)==root,'RETENTION_ROOT_READBACK')
        names.append(name)
    return tuple(names)

def restore_preview(store, name, *, destination):
    """Restore to a fresh private directory using only the selected split root."""
    b.need(type(store) is b.LocalStore,'RETENTION_LOCAL_FIXTURE_ONLY')
    dst=Path(destination)
    b.need(not dst.exists() and not (dst.parent/'logical-v2').exists(),'RETENTION_NEW_DESTINATION')
    root=_load_root(store,name);_verify_payload(store,root,dst)
    return {'kind':root['kind'],'day':root['day'],'status':'SPLIT_PREVIEW_VERIFIED'}

def plan_preview(store, *, as_of, scratch):
    """Fully read back each split root. Expiry is advisory; never nominate deletes.

    All original manifests, receipts and orphan / unknown objects stay protected.
    Calendar bins use latest verified representative of the given period.
    """
    b.need(type(store) is b.LocalStore,'RETENTION_LOCAL_FIXTURE_ONLY');today=_day(as_of)
    names=store.names(b.PREFIX)
    roots=[]
    for name in store.names(ROOT):
        r=_load_root(store,name)
        b.need(_day(r['day'])<=today,'RETENTION_FUTURE')
        with TemporaryDirectory(dir=b.private(Path(scratch))) as tmp:
            _verify_payload(store,r,Path(tmp)/r['kind'])
        roots.append((name,r))
    recent=today-timedelta(days=11);db_days=sorted({r['day'] for _,r in roots if r['kind']=='db'},reverse=True)[:7]
    kept=set(); bins={}; db_latest={}; report_latest={}
    for name,r in roots:
        d=_day(r['day'])
        if r['kind']=='db':
            if r['day'] in db_days and (r['day'] not in db_latest or (r['created'],name)>db_latest[r['day']]):
                db_latest[r['day']]=(r['created'],name)
            continue
        if d>=recent and (r['day'] not in report_latest or (r['created'],name)>report_latest[r['day']]):
            report_latest[r['day']]=(r['created'],name)
        nmonth=today.year*12+today.month-(d.year*12+d.month)
        weeks=((today-timedelta(days=today.weekday()))-(d-timedelta(days=d.weekday()))).days//7
        for k,valid in ((('week',d.isocalendar()[:2]),0<=weeks<12),
                        (('month',d.year,d.month),0<=nmonth<12),
                        (('year',d.year),0<=today.year-d.year<10)):
            if valid and (k not in bins or (r['day'],r['created'],name)>bins[k][0]):
                bins[k]=((r['day'],r['created'],name),name)
    kept.update(v[1] for v in bins.values())
    kept.update(v[1] for v in db_latest.values());kept.update(v[1] for v in report_latest.values())
    b.need(names==store.names(b.PREFIX),'RETENTION_INVENTORY_CHANGED')
    return {'status':'DRY_RUN_NO_DELETE','capacity_soft_target_bytes':CAPACITY_TARGET,
            'local_scoped_unique_bytes':sum(b.source(store.root/n).stat().st_size for n in names),
            'retained_split_roots':sorted(kept),'outside_policy_split_roots':sorted({n for n,_ in roots}-kept),
            'protected_objects':len(names),'delete_candidates':[]}
