"""Same-day compatibility view for an already committed old V2 report only.

No capture, core strategy, replacement main manifest, or archive mutation.
A small immutable supplement is committed after verifying the original V2
report; a subsequent retry uses that supplement, not the large source again.
"""
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import tempfile,io,json
from . import hybrid_simple_backup as backup
from . import hybrid_phase_segmented_archive_v2 as seg
from . import hybrid_private_daily_view as view

SCHEMA='GDT_PRIVATE_LEGACY_DAILY_VIEW_SUPPLEMENT_V1'
MARKER='当日旧版已备份日报，非新候选重算'
SOURCE_LIMIT=16*1024*1024
ADELAIDE=ZoneInfo('Australia/Adelaide')
DATA='current-product.sqlite'
DBS=[DATA,'personal-quota.sqlite','daily-runs.sqlite']

def _small(store,manifest,key,target,limit):
    spec=manifest['files'][key]
    backup.need(0<spec['bytes']<=limit,'LEGACY_VIEW_SOURCE_FILE_SIZE')
    backup.reconstruct(store,manifest,key,target)
    return backup.source(target).read_bytes()

def _date(s):
    t=datetime.fromisoformat(str(s).replace('Z','+00:00'))
    backup.need(t.tzinfo is not None,'LEGACY_VIEW_CLOCK')
    return t.astimezone(ADELAIDE).date().isoformat(),t

def _manifest_name_matches(name,manifest):
    return (manifest.get('schema')=='GDT_SIMPLE_BACKUP_V1' and backup.STAMP.fullmatch(manifest.get('created',''))
            and name==backup.PREFIX+'manifest-'+manifest['created']+'-'+backup.sha(backup.canonical(manifest)))

def _report_keys(manifest,day):
    backup.need(manifest.get('database')==DATA and manifest.get('databases')==DBS and not manifest.get('recovered_from'),
                'LEGACY_VIEW_HEALTHY_MAIN_MANIFEST_REQUIRED')
    files=manifest['files']
    summaries=[k for k in files if k.endswith('.run-summary.json')]
    pins=[k for k in files if k.endswith('-v2-pin.json')]
    backup.need(len(summaries)==len(pins)==1,'LEGACY_VIEW_ORIGINAL_REPORT_FILES_REQUIRED')
    s,p=summaries[0],pins[0]
    base=s.removesuffix('.run-summary.json')
    backup.need(base.startswith(day+'-') and Path(s).name==s and p==base+'-v2-pin.json','LEGACY_VIEW_ORIGINAL_DATE_OR_REPORT_SCOPE')
    return s,p

def _small_source(store,manifest,day,scratch):
    s,p=_report_keys(manifest,day)
    sr=_small(store,manifest,s,scratch/'summary.json',SOURCE_LIMIT)
    pr=_small(store,manifest,p,scratch/'pin.json',seg.SEGMENT)
    summary=seg.safe._load(sr);pin=seg.safe._load(pr)
    backup.need((summary.get('day'),summary.get('status'),summary.get('M5'),summary.get('publication'))==
                (day,'PRIVATE_REPORT_READY','LOCKED','BLOCKED_PRIVATE_ONLY'),'LEGACY_VIEW_RUN_SUMMARY_NOT_READY')
    backup.need('daily_view' not in summary,'LEGACY_VIEW_NEW_REPORT_MISSING_COMPACT_VIEW_NOT_LEGACY')
    report=summary.get('report')or{}
    backup.need(report.get('status')=='PRIVATE_PERSONAL_REPORT_WRITTEN' and
                pin.get('schema')=='GDT_PERSONAL_DAILY_V2_BACKUP_PIN' and
                pin.get('source_receipt_sha256')==report.get('private_report_receipt_sha256')
                and type(pin.get('segment_count'))is int and 1<=pin['segment_count']<=seg.MAX_COUNT
                and backup.HEX.fullmatch(pin.get('source_receipt_sha256',''))
                and backup.HEX.fullmatch(pin.get('manifest_sha256','')),'LEGACY_VIEW_ORIGINAL_V2_PIN_MISMATCH')
    analysis_raw=(report.get('runtime_metrics')or{}).get('analysis_cutoff_utc')
    analysis=None
    if analysis_raw is not None:
        date,analysis=_date(analysis_raw)
        backup.need(date==day,'LEGACY_VIEW_ORIGINAL_ANALYSIS_NOT_SAME_DAY')
    return summary,pin,analysis,s,p

def _stream_selected_report(archive,pin,*,synthetic):
    """After full V2 verification, stream exact selected old B row details.

    The original writer sorts JSON keys, so boards precede pair_rows.
    Unsupported framing/order is not inferred. Keep only at most twenty
    already-selected candidate rows, never load a huge full report in RAM.
    """
    m=seg._manifest(archive,pin['manifest_sha256'],pin['source_receipt_sha256'],synthetic)
    f=next(x for x in m['files'] if x['file']=='paired-report.json')
    metadata=bytearray();selected=None;rows=[];seen=set()
    with io.BufferedReader(seg._Reader(seg._stream(archive,f)))as stream:
        for raw,row in seg._units(stream):
            if row is None:
                if raw in (seg.START,seg.EMPTY):
                    backup.need(selected is None,'LEGACY_VIEW_DUPLICATE_SELECTED_SCOPE')
                    prefix=seg.safe._load(bytes(metadata)+b'  "pair_rows": []\n}\n')
                    boards=prefix['boards']['new']
                    selected={(x['asset'],x['candidate_id']) for pool in ('global','etf') for x in boards[pool]}
                    backup.need(len(selected)<=20,'LEGACY_VIEW_SELECTED_SCOPE_SIZE')
                    raw=seg.EMPTY
                elif raw==seg.CLOSE and metadata.endswith(seg.EMPTY):continue
                metadata.extend(raw);backup.need(len(metadata)<=seg.META,'LEGACY_VIEW_REPORT_METADATA_SIZE')
            else:
                backup.need(selected is not None,'LEGACY_VIEW_SELECTED_SCOPE_UNKNOWN')
                key=(row['asset'],row['candidate_id'])
                if key in selected:
                    backup.need(key not in seen,'LEGACY_VIEW_SELECTED_DUPLICATE')
                    seen.add(key);rows.append(row)
    backup.need(selected is not None and seen==selected,'LEGACY_VIEW_SELECTED_ROWS_MISSING')
    report=seg.safe._load(bytes(metadata));report['pair_rows']=rows
    return report

def _build_supplement(store,name,manifest,day,scratch,*,synthetic):
    summary,pin,analysis,s,p=_small_source(store,manifest,day,scratch)
    archive=scratch/'archive';archive.mkdir(mode=0o700)
    required=('manifest.json',*(f'{i:04d}.seg' for i in range(pin['segment_count'])))
    for k in required:
        backup.need(0<manifest['files'][k]['bytes']<=seg.SEGMENT,'LEGACY_VIEW_SEGMENT_SCOPE')
        backup.reconstruct(store,manifest,k,archive/k)
    # Original full exact manifest, receipt, every logical file, candidate
    # identity, scores and ranking are independently verified first.
    verified=seg.verify(archive,manifest_sha256=pin['manifest_sha256'],
                        source_receipt_sha256=pin['source_receipt_sha256'],synthetic=synthetic)
    backup.need(verified['production']==('NOT_RUN' if synthetic else 'PRIVATE_ARCHIVE_VERIFIED_ONLY'),
                'LEGACY_VIEW_ORIGINAL_ARCHIVE_UNVERIFIED')
    report=_stream_selected_report(archive,pin,synthetic=synthetic)
    generated,generated_at=_date(report['generated_at_utc'])
    backup.need(generated==day and not (report.get('report_source')or{}).get('mode')=='MAC_OFFLINE_BACKUP_REFERENCE',
                'LEGACY_VIEW_ORIGINAL_REPORT_NOT_CURRENT_DAY')
    raw=view.render(report,analysis_at=analysis or generated_at,report_receipt_sha256=pin['source_receipt_sha256'],
                    synthetic=synthetic,report_day=day)
    if analysis is None:
        # ba0 archives contain only the exact report generated-at clock,
        # not a distinct analysis clock. Do not relabel it as analysis.
        raw=raw.replace('Adelaide分析时点：'.encode(),'Adelaide原日报生成时点（旧版独立分析时点未记录）：'.encode(),1)
    first,rest=raw.split(b'\n',1);raw=first+b'\n'+MARKER.encode()+b'\n'+rest
    backup.need(0<len(raw)<=view.MAX_BYTES,'LEGACY_VIEW_SUPPLEMENT_SIZE')
    payload={'schema':SCHEMA,'day':day,'original_manifest':name,'original_summary_file':s,'original_pin_file':p,
             'summary_sha256':manifest['files'][s]['sha256'],'pin_sha256':manifest['files'][p]['sha256'],
             'v2_manifest_sha256':pin['manifest_sha256'],'source_receipt_sha256':pin['source_receipt_sha256'],
             'view_sha256':backup.sha(raw),'view_bytes':len(raw),'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
    return payload,raw

def _receipt_name(day,synthetic):return backup.PREFIX+('fixture-' if synthetic else '')+'legacy-daily-view-'+day+'-receipt.json'
def _chunk_name(sha):return backup.PREFIX+'legacy-view-chunk-'+sha

def _receipt_read(store,raw,manifest,day):
    r=seg.safe._load(raw)
    p={k:v for k,v in r.items()if k!='receipt_sha256'}
    backup.need(r.get('receipt_sha256')==backup.sha(backup.canonical(p)) and p.get('schema')==SCHEMA and
                p.get('day')==day and p.get('M5')=='LOCKED' and p.get('publication')=='BLOCKED_PRIVATE_ONLY',
                'LEGACY_VIEW_SUPPLEMENT_RECEIPT_HASH_SCOPE')
    s,k=_report_keys(manifest,day)
    backup.need((s,k)==(p['original_summary_file'],p['original_pin_file']) and
                manifest['files'][s]['sha256']==p['summary_sha256'] and manifest['files'][k]['sha256']==p['pin_sha256'],
                'LEGACY_VIEW_CURRENT_BACKUP_REPORT_CHANGED')
    backup.need(isinstance(p['original_manifest'],str) and p['original_manifest'].startswith(backup.PREFIX+'manifest-'),
                'LEGACY_VIEW_ORIGINAL_MANIFEST_NAME')
    original_raw=store.get(p['original_manifest']);original=seg.safe._load(original_raw)
    backup.need(_manifest_name_matches(p['original_manifest'],original) and
                original['files'][s]['sha256']==p['summary_sha256'] and original['files'][k]['sha256']==p['pin_sha256'],
                'LEGACY_VIEW_ORIGINAL_MANIFEST_UNVERIFIED')
    # The original pin is only a small ordinary backup object; recheck
    # exact original V2 / report identity on retry without touching segments.
    spec=original['files'][k]
    backup.need(0<spec['bytes']<=seg.SEGMENT and spec['segments']==[[spec['sha256'],spec['bytes']]],
                'LEGACY_VIEW_ORIGINAL_PIN_SMALL_SCOPE')
    prefix=spec.get('chunk_prefix',backup.PREFIX+'chunk-')
    backup.need(prefix in (backup.PREFIX+'chunk-',backup.PREFIX+'recovery-chunk-'),'LEGACY_VIEW_ORIGINAL_PIN_CHUNK_SCOPE')
    pin_raw=store.get(prefix+spec['sha256'])
    backup.need(len(pin_raw)==spec['bytes'] and backup.sha(pin_raw)==p['pin_sha256'],'LEGACY_VIEW_ORIGINAL_PIN_READBACK')
    actual_pin=seg.safe._load(pin_raw)
    backup.need(actual_pin.get('manifest_sha256')==p['v2_manifest_sha256'] and
                actual_pin.get('source_receipt_sha256')==p['source_receipt_sha256'],'LEGACY_VIEW_ORIGINAL_V2_RECEIPT_MISMATCH')
    backup.need(backup.HEX.fullmatch(p['view_sha256']) and type(p['view_bytes'])is int and 0<p['view_bytes']<=view.MAX_BYTES,
                'LEGACY_VIEW_SUPPLEMENT_SCOPE')
    data=store.get(_chunk_name(p['view_sha256']))
    backup.need(len(data)==p['view_bytes'] and backup.sha(data)==p['view_sha256'],'LEGACY_VIEW_SUPPLEMENT_READBACK')
    return p,data

def publish_legacy_same_day_view(store,name,manifest,day,*,synthetic=False):
    """Restore exact committed old report once, or retry its small supplement."""
    if synthetic:backup.need(type(store)is backup.LocalStore,'LEGACY_VIEW_SYNTHETIC_STORE_ONLY')
    else:backup.need(day==datetime.now(ADELAIDE).date().isoformat(),'LEGACY_VIEW_NOT_CURRENT_ADELAIDE_DAY')
    backup.need(_manifest_name_matches(name,manifest),'LEGACY_VIEW_MAIN_MANIFEST_PIN')
    receipt_name=_receipt_name(day,synthetic)
    names=store.names(receipt_name)
    direct=backup.PREFIX+('fixture-' if synthetic else '')+'daily-view-'+day+'.zh.txt'
    if not names and store.names(direct):
        return {'status':'PRIVATE_LEGACY_DAILY_VIEW_EXISTING_UNVERIFIED_BACKUP_PRESERVED'}
    if names:
        backup.need(names==[receipt_name],'LEGACY_VIEW_RECEIPT_AMBIGUOUS')
        p,raw=_receipt_read(store,store.get(receipt_name),manifest,day)
    else:
        with tempfile.TemporaryDirectory(prefix='gdt-legacy-view-') as temp:
            scratch=backup.private(Path(temp))
            p,raw=_build_supplement(store,name,manifest,day,scratch,synthetic=synthetic)
        # Commit immutable small content and receipt before attempting direct
        # view. A failed direct write cannot require large archive replay.
        store.put(_chunk_name(p['view_sha256']),raw)
        receipt=backup.canonical({**p,'receipt_sha256':backup.sha(backup.canonical(p))})
        store.put(receipt_name,receipt)
        backup.need(store.get(receipt_name)==receipt and store.get(_chunk_name(p['view_sha256']))==raw,
                    'LEGACY_VIEW_SUPPLEMENT_READBACK')
    mark=view.FIXTURE_MARK if synthetic else view.PRIVATE_MARK
    lines=raw.decode('utf-8').splitlines()
    backup.need(lines[:2]==[mark+' '+day,MARKER],'LEGACY_VIEW_DATE_OR_COMPATIBILITY_MARK')
    store.put_text(direct,raw)
    backup.need(store.get(direct)==raw,'LEGACY_VIEW_DIRECT_READBACK')
    from .hybrid_daily_view_readback import record
    receipt=record(store,day,direct,raw,supplement_name=receipt_name,synthetic=synthetic)
    return {'status':'SYNTHETIC_LEGACY_DAILY_VIEW_ONLY' if synthetic else 'PRIVATE_LEGACY_DAILY_VIEW_READY',
            'name':direct,'sha256':p['view_sha256'],'bytes':p['view_bytes'],**receipt}
