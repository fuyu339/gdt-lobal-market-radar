"""Recompute a private local backup; never collect or publish."""
import argparse,json,os,platform,re,socket,sys,tempfile,time,shutil
from datetime import date
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from deploy.macos import private_state as ps,verify_private_core_offline as old
from src.collectors.hybrid_personal_collector import ALLOWED
from src.collectors.hybrid_personal_expansion_rights import ASSETS as EXPANSION
from src.research_simplified import hybrid_personal_core as core,hybrid_simple_backup as backup

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--state',required=True,type=Path);p.add_argument('--day',required=True);a=p.parse_args(argv)
    started=time.monotonic(); attempts=0
    def denied(*args,**kwargs):
        nonlocal attempts
        attempts+=1
        raise OSError('OFFLINE_BACKUP_REPORT_NO_NETWORK')
    try:
        old.require(sys.version_info[:3]==(3,12,16) and (platform.system()!='Darwin' or platform.machine()=='arm64'),'PYTHON_31216_REQUIRED')
        from importlib.metadata import version
        for line in (ROOT/'requirements.lock').read_text().splitlines():
            if line and not line.startswith('#'):
                name,wanted=line.split('==',1)
                old.require(version(name)==wanted,'LOCKED_DEPENDENCIES_REQUIRED')
        old.require(date.fromisoformat(a.day).isoformat()==a.day,'DAY_FORMAT')
        old.require(a.state.is_dir() and ROOT not in (a.state,*a.state.parents),'PRIVATE_EXISTING_STATE_REQUIRED')
        state=backup.private(a.state);old.require((state/'backups').is_dir(),'BACKUP_REQUIRED')
        s,marker,pin,hashes,prev=old.snapshot_from_marker(state,a.day,backup,ps,allow_data_only=True)
        # Immutable work copy: concurrent marker rotation must not change the source.
        outroot=backup.private(state/'offline-backup-reports');runroot=Path(tempfile.mkdtemp(prefix=a.day+'-',dir=outroot))
        with tempfile.TemporaryDirectory(prefix='.source-',dir=runroot) as tmp:
            source=Path(tmp);dst=source/old.DB;shutil.copyfile(ps.source(s/old.DB),dst);dst.chmod(0o600);ps.verify_immutable_backup(dst,hashes[old.DB]);old.require(backup.integrity(dst),'SQLITE_INTEGRITY_FAILED')
            with patch.object(socket.socket,'connect',denied),patch.object(socket.socket,'connect_ex',denied),patch.object(socket,'create_connection',denied),patch.object(socket,'getaddrinfo',denied):
                r=core.run(source,ALLOWED,runroot/'report')
            ps.verify_immutable_backup(dst,hashes[old.DB])
        old.require(attempts==0,'NETWORK_ACCESS_ATTEMPTED')
        old.require(r['status']=='PRIVATE_PERSONAL_REPORT_WRITTEN' and r['M5']=='LOCKED' and r['publication']=='BLOCKED_PRIVATE_ONLY','CORE_RUN_NOT_READY')
        old.require(ps.digest(ps.source(marker))==pin and all(ps.digest(ps.source(s/k))==v for k,v in hashes.items()),'ORIGINAL_SNAPSHOT_CHANGED')
        result={'status':'MAC_OFFLINE_BACKUP_REPORT_READY','source_mode':'BACKUP_FALLBACK_NOT_LIVE','snapshot_marker_day':a.day,'snapshot_report_day':prev.get('day'),'source_status':prev['status'],'actual_scopes':len(r['scopes']),'required_scopes':2*len(ALLOWED),'errors_count':len(r['errors']),'coverage_status':'PARTIAL' if r['errors'] or len(r['scopes'])!=2*len(ALLOWED) else 'BASE_12_SCOPES_COMPLETE','expansion':'NOT_RUN_NO_LOCAL_GRANT','expansion_assets_not_run':sorted(EXPANSION),'actual_latest_market_verified':False,'broker_context':'OWNER_BROKER_CONTEXT_NOT_COPIED','formal_net_RR':r['formal_net_RR'],'private_report_file_count':r['private_report_file_count'],'source_snapshot_unchanged':True,'market_API_calls':0,'Drive_calls':0,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','private_report_path':str(runroot/'report'/'paired-report.zh.html'),'execution_seconds':time.monotonic()-started}
        backup.write(runroot/'offline-receipt.json',backup.canonical(result));print(json.dumps(result,sort_keys=True));return 0
    except Exception as e:
        reason=str(e) if isinstance(e,ValueError) and re.fullmatch('[A-Z0-9_]+',str(e)) else type(e).__name__
        print(json.dumps({'status':'MAC_OFFLINE_BACKUP_REPORT_BLOCKED','reason':reason,'network_attempts':attempts,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','execution_seconds':time.monotonic()-started}));return 3
if __name__=='__main__':raise SystemExit(main())
