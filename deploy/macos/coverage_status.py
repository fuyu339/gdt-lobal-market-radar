"""Read an existing verified Mac backup: private collection/coverage status only.

No network, credentials, raw prices printed, compute, publication or mutation.
"""
import argparse,json,platform,sqlite3,sys,re
from datetime import date
from pathlib import Path
from contextlib import closing
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from deploy.macos import verify_private_core_offline as old,private_state as ps
from src.research_simplified import hybrid_simple_backup as b,hybrid_personal_expansion_observations as obs
from src.collectors import hybrid_personal_catalog as catalog

def exists(db,table):return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone())
def collect(state,day):
    old.require(sys.version_info[:3]==(3,12,16) and (platform.system()!='Darwin' or platform.machine()=='arm64'),'PYTHON_31216_REQUIRED')
    old.require(date.fromisoformat(day).isoformat()==day and (state/'backups').is_dir(),'EXISTING_BACKUP_REQUIRED')
    s,marker,marker_pin,pins,summary=old.snapshot_from_marker(b.private(state),day,b,ps,allow_data_only=True)
    qpin=json.loads(marker.read_bytes())['hashes']['personal-quota.sqlite'];qfile=ps.source(s/'personal-quota.sqlite')
    ps.verify_immutable_backup(qfile,qpin);old.require(b.integrity(qfile),'SQLITE_INTEGRITY_FAILED')
    ids={r['instrument_id'] for r in catalog.rows()}
    scopes={}
    with closing(sqlite3.connect((s/old.DB).as_uri()+'?mode=ro',uri=True))as db,closing(sqlite3.connect(qfile.as_uri()+'?mode=ro',uri=True))as q:
        if exists(db,'attempts') and exists(db,'rows'):
            for asset,tf,n in db.execute("SELECT a.asset,a.period,count(DISTINCT r.source_label) FROM attempts a JOIN rows r USING(scope_id) WHERE a.status='CAPTURED' GROUP BY a.asset,a.period"):
                if asset in ids and tf in ('D1','H4'):scopes[(asset,tf)]=n
        # Stored crypto rows are counted, never declared admitted by this
        # report. Source permissions and core readback remain separate.
        cryptos={}
        for table,status in (('crypto_first_reads','PRIVATE_CRYPTO_CAPTURE_PENDING_SOURCE_ADMISSION'),('crypto_incremental_reads','CAPTURED')):
            if exists(db,table):
                for asset,tf,raw in db.execute(f'SELECT asset,period,rows_json FROM {table} WHERE status=?',(status,)):
                    if asset not in ('G15','G16') or tf not in ('D1','H4'):continue
                    labels=cryptos.setdefault((asset,tf),set())
                    for r in json.loads(raw):
                        if isinstance(r,list) and len(r)==5 and isinstance(r[0],str):labels.add(r[0])
        scopes.update({k:len(v)for k,v in cryptos.items()})
        metadata={a:obs._code(v) for a,v in q.execute('SELECT asset,status FROM expansion_metadata') if a in ids} if exists(q,'expansion_metadata') else {}
        receipts=obs.read(q,limit=50)
    old.require(ps.digest(ps.source(marker))==marker_pin and ps.digest(qfile)==qpin and ps.digest(ps.source(s/old.DB))==pins[old.DB],'ORIGINAL_SNAPSHOT_CHANGED')
    coverage=catalog.coverage((),metadata)
    reported={r['asset']:r['status'] for r in summary.get('catalog_coverage',()) if isinstance(r,dict) and r.get('asset') in ids and isinstance(r.get('status'),str)}
    for row in coverage:
        a=row['asset'];row['planning_status']=row.pop('status');row['reported_daily_status']=reported.get(a,'NOT_RECORDED_IN_THIS_REPORT');row['stored_unique_price_label_counts']={tf:scopes.get((a,tf),0)for tf in ('D1','H4')}
        if any(row['stored_unique_price_label_counts'].values()):row['storage_status']='STORED_CAPTURE_NOT_FORMAL_ADMISSION'
        else:row['storage_status']='NO_STORED_PRICE_LABELS'
    return {'status':'PRIVATE_BACKUP_COLLECTION_STATUS_READY','backup_marker_day':day,'source_report_day':summary.get('day'),'source_report_status':summary['status'],
            'assets_with_stored_price_labels':len({a for a,p in scopes if scopes[a,p]>0}),'total_stored_unique_labels':sum(scopes.values()),
            'coverage':coverage,'recent_optional_stage_receipts':receipts,'source_snapshot_unchanged':True,'market_API_calls':0,'Drive_calls':0,
            'actual_latest_market_verified':False,'formal_net_RR':'UNKNOWN','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--state',type=Path,required=True);p.add_argument('--day',required=True);a=p.parse_args()
    try:print(json.dumps(collect(a.state,a.day),ensure_ascii=False,sort_keys=True));return 0
    except Exception as e:
        code=str(e) if isinstance(e,ValueError) and re.fullmatch('[A-Z0-9_]+',str(e)) else type(e).__name__
        print(json.dumps({'status':'PRIVATE_BACKUP_COLLECTION_STATUS_BLOCKED','reason':code,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}));return 3
if __name__=='__main__':raise SystemExit(main())
