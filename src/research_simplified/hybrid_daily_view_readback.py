"""Small immutable private direct-view byte-readback receipt, no report data."""
from datetime import datetime,timezone
import json
from . import hybrid_simple_backup as backup

SCHEMA='GDT_PRIVATE_DAILY_VIEW_READBACK_V1'
MAX_RECEIPT_BYTES=8192

def _manifest_pin(store,manifest,key,raw):
    """Only an actual committed manifest containing these exact view bytes."""
    stamp=manifest.get('created','')
    backup.need(manifest.get('schema')=='GDT_SIMPLE_BACKUP_V1' and backup.STAMP.fullmatch(stamp),'VIEW_RECEIPT_MANIFEST_SCOPE')
    data=backup.canonical(manifest)
    name=backup.PREFIX+'manifest-'+stamp+'-'+backup.sha(data)
    backup.need(store.get(name)==data,'VIEW_RECEIPT_MANIFEST_READBACK')
    spec=manifest['files'][key]
    backup.need(spec['sha256']==backup.sha(raw) and spec['bytes']==len(raw),'VIEW_RECEIPT_MANIFEST_VIEW_BINDING')
    return {'kind':'COMMITTED_VIEW_MANIFEST','name':name,'sha256':backup.sha(data),'view_key':key}

def _old_source(store,source,current,raw):
    """A later same-day data manifest may preserve the exact same view."""
    if source==current:return
    backup.need(source.get('kind')==current['kind']=='COMMITTED_VIEW_MANIFEST'
                and source.get('view_key')==current['view_key'],'VIEW_RECEIPT_SOURCE_CHANGED')
    name=source.get('name','')
    backup.need(isinstance(name,str) and name.startswith(backup.PREFIX+'manifest-'),'VIEW_RECEIPT_SOURCE_NAME')
    data=store.get(name)
    backup.need(backup.sha(data)==source.get('sha256'),'VIEW_RECEIPT_SOURCE_HASH')
    original=json.loads(data)
    backup.need(_manifest_pin(store,original,source['view_key'],raw)==source,'VIEW_RECEIPT_ORIGINAL_BINDING')

def record(store,day,direct,raw,*,manifest=None,key=None,supplement_name=None,synthetic=False):
    """Call only after explicit direct byte readback; failures don't erase it."""
    prefix=backup.PREFIX+('fixture-' if synthetic else '')
    name=prefix+'daily-view-'+day+'-readback.json'
    ready={'readback_receipt_status':'PRIVATE_VIEW_READBACK_RECEIPT_READY'}
    try:
        backup.need(direct==prefix+'daily-view-'+day+'.zh.txt','VIEW_RECEIPT_DIRECT_SCOPE')
        if supplement_name is None:
            source=_manifest_pin(store,manifest,key,raw)
        else:
            backup.need(supplement_name==prefix+'legacy-daily-view-'+day+'-receipt.json','VIEW_RECEIPT_SUPPLEMENT_SCOPE')
            data=store.get(supplement_name)
            backup.need(0<len(data)<=MAX_RECEIPT_BYTES,'VIEW_RECEIPT_SUPPLEMENT_SIZE')
            r=json.loads(data);p={k:v for k,v in r.items()if k!='receipt_sha256'}
            backup.need(r.get('receipt_sha256')==backup.sha(backup.canonical(p))
                and p.get('schema')=='GDT_PRIVATE_LEGACY_DAILY_VIEW_SUPPLEMENT_V1' and p.get('day')==day
                and p.get('view_sha256')==backup.sha(raw) and p.get('view_bytes')==len(raw)
                and p.get('M5')=='LOCKED' and p.get('publication')=='BLOCKED_PRIVATE_ONLY','VIEW_RECEIPT_SUPPLEMENT_BINDING')
            source={'kind':'LEGACY_VIEW_SUPPLEMENT','name':supplement_name,'sha256':backup.sha(data)}
        common={'schema':SCHEMA,'day':day,'direct_name':direct,'view_bytes':len(raw),'view_sha256':backup.sha(raw),
                'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','synthetic':synthetic}
        names=store.names(name)
        if names:
            backup.need(names==[name],'VIEW_RECEIPT_AMBIGUOUS')
            saved=store.get(name)
            backup.need(0<len(saved)<=MAX_RECEIPT_BYTES,'VIEW_RECEIPT_SIZE')
            r=json.loads(saved);p={k:v for k,v in r.items()if k!='receipt_sha256'}
            backup.need(saved==backup.canonical(r) and r.get('receipt_sha256')==backup.sha(backup.canonical(p))
                and {k:v for k,v in p.items()if k not in ('source','first_verified_utc')}==common,'VIEW_RECEIPT_EXISTING_CONFLICT')
            first=datetime.fromisoformat(p['first_verified_utc'])
            backup.need(first.tzinfo is not None and first.utcoffset()==timezone.utc.utcoffset(first)
                        and first<=datetime.now(timezone.utc),'VIEW_RECEIPT_CLOCK')
            _old_source(store,p['source'],source,raw)
        else:
            p={**common,'source':source,'first_verified_utc':datetime.now(timezone.utc).isoformat()}
            saved=backup.canonical({**p,'receipt_sha256':backup.sha(backup.canonical(p))})
            store.put(name,saved)
            backup.need(store.get(name)==saved,'VIEW_RECEIPT_READBACK')
        return {**ready,'readback_receipt_name':name,'readback_receipt_sha256':backup.sha(saved)}
    except (ValueError,OSError,KeyError,TypeError,AttributeError,OverflowError):
        # The direct view was already byte-verified by the caller. Preserve
        # that fact, committed backup, and any conflicting immutable receipt.
        return {'readback_receipt_status':'PRIVATE_VIEW_READBACK_RECEIPT_UNAVAILABLE'}
