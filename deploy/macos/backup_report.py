"""Recompute a private local backup; never collect or publish."""
import argparse,json,os,platform,re,socket,sys,tempfile,time,shutil
from datetime import date,datetime,timezone
from contextlib import closing
import sqlite3
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from deploy.macos import private_state as ps,verify_private_core_offline as old
from src.collectors.hybrid_personal_collector import ALLOWED
from src.collectors import hybrid_personal_expansion_rights as rights,hybrid_personal_crypto as crypto
EXPANSION={**rights.ASSETS,**crypto.ASSETS}
from src.research_simplified import hybrid_personal_core as core,hybrid_simple_backup as backup

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--state',required=True,type=Path);p.add_argument('--day',required=True);a=p.parse_args(argv)
    started=time.monotonic(); attempts=0;policy_status='NOT_CHECKED';policy_reason=None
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
            # Optional one-time owner-held exact reviewed policy, never
            # download credentials or create new permission during offline run.
            registered=None;admitted=();policy_status='NO_LOCAL_GRANT'
            policy_dir=state/'rights';policy=policy_dir/rights.REGISTRY_NAME
            if policy.exists() or policy.is_symlink():
                try:
                    backup.private(policy_dir)
                    local_policy=backup.source(policy)
                    old.require(0<local_policy.stat().st_size<=1024*1024,'LOCAL_POLICY_SIZE')
                    raw=local_policy.read_bytes()
                    class LocalPolicy:
                        def names(self,name):return [name] if name==rights.REGISTRY_NAME else []
                        def get(self,name):
                            if name!=rights.REGISTRY_NAME:raise ValueError('LOCAL_POLICY_SCOPE')
                            return raw
                    registered=rights.private_registration(LocalPolicy(),datetime.now(timezone.utc))
                    # Legacy verifier returns only the market/summary pins;
                    # read quota pin from the same still-immutable marker.
                    old.require(ps.digest(ps.source(marker))==pin,'ORIGINAL_SNAPSHOT_CHANGED')
                    qp=source/'personal-quota.sqlite';qpin=json.loads(marker.read_bytes())['hashes'][qp.name]
                    shutil.copyfile(ps.source(s/qp.name),qp);qp.chmod(0o600)
                    ps.verify_immutable_backup(qp,qpin);old.require(backup.integrity(qp),'SQLITE_INTEGRITY_FAILED')
                    hashes[qp.name]=qpin
                    with closing(sqlite3.connect(dst.as_uri()+'?mode=ro',uri=True)) as db,closing(sqlite3.connect(qp.as_uri()+'?mode=ro',uri=True)) as q:
                        admitted=tuple(rights.admitted_assets(db,q,registered))+tuple(crypto.admitted_assets(db,registered,datetime.now(timezone.utc)))
                    policy_status='VALID_LOCAL_GRANT'
                except (ValueError,TypeError,KeyError,OSError,sqlite3.Error) as exc:
                    policy_reason=str(exc) if isinstance(exc,ValueError) and re.fullmatch('[A-Z0-9_]+',str(exc)) else type(exc).__name__
                    registered=None;admitted=();policy_status='INVALID_OR_EXPIRED_LOCAL_GRANT'
            scan_assets=tuple(ALLOWED)+admitted
            from src.research_simplified.hybrid_private_broker_context import load as broker_load,FILENAME as BROKER_FILENAME
            broker_clock=datetime.now(timezone.utc);bc=('OWNER_BROKER_CONTEXT_MISSING',{})
            if (policy_dir/BROKER_FILENAME).exists() or (policy_dir/BROKER_FILENAME).is_symlink():
                try:
                    backup.private(policy_dir)
                    bc=broker_load(policy_dir,now=broker_clock)
                except (ValueError,OSError):bc=('OWNER_BROKER_CONTEXT_INVALID',{})
            with patch.object(socket.socket,'connect',denied),patch.object(socket.socket,'connect_ex',denied),patch.object(socket,'create_connection',denied),patch.object(socket,'getaddrinfo',denied):
                formal_dir=state/'formal-v2';formal_options={}
                if formal_dir.exists() or formal_dir.is_symlink():
                    formal_options['formal_v2_directory']=formal_dir
                    # A reference report may use an independently hash-
                    # verified disposable daily-state copy, never mutate
                    # the valid original Mac backup or cloud daily DB.
                    try:
                        old.require(ps.digest(ps.source(marker))==pin,'ORIGINAL_SNAPSHOT_CHANGED')
                        sp=source/'daily-runs.sqlite';spin=json.loads(marker.read_bytes())['hashes'][sp.name]
                        shutil.copyfile(ps.source(s/sp.name),sp);sp.chmod(0o600)
                        ps.verify_immutable_backup(sp,spin);old.require(backup.integrity(sp),'FORMAL_STATE_COPY_INVALID')
                        hashes[sp.name]=spin;formal_options['formal_state_db']=sp
                    except (ValueError,TypeError,KeyError,OSError,sqlite3.Error):pass
                r=core.run(source,scan_assets,runroot/'report',backup_reference_day=a.day,**({'registered_expansion':registered} if admitted else {}),**({'broker_context':bc,'analysis_at':broker_clock} if bc[0]!='OWNER_BROKER_CONTEXT_MISSING' else {}),**formal_options)
            ps.verify_immutable_backup(dst,hashes[old.DB])
        old.require(attempts==0,'NETWORK_ACCESS_ATTEMPTED')
        old.require(r['status']=='PRIVATE_PERSONAL_REPORT_WRITTEN' and r['M5']=='LOCKED' and r['publication']=='BLOCKED_PRIVATE_ONLY','CORE_RUN_NOT_READY')
        old.require(ps.digest(ps.source(marker))==pin and all(ps.digest(ps.source(s/k))==v for k,v in hashes.items()),'ORIGINAL_SNAPSHOT_CHANGED')
        result={'status':'MAC_OFFLINE_BACKUP_REPORT_READY','source_mode':'BACKUP_FALLBACK_NOT_LIVE','snapshot_marker_day':a.day,'snapshot_report_day':prev.get('day'),'source_status':prev['status'],'actual_scopes':len(r['scopes']),'required_scopes':2*len(scan_assets),'errors_count':len(r['errors']),'coverage_status':'PARTIAL' if r['errors'] or len(r['scopes'])!=2*len(scan_assets) else ('BASE_12_SCOPES_COMPLETE' if not admitted else 'LOCALLY_AUTHORIZED_SCOPES_COMPLETE'),'expansion':policy_status,'expansion_reason':policy_reason,'expansion_assets_admitted':list(admitted),'expansion_assets_not_run':sorted(set(EXPANSION)-set(admitted)),'actual_latest_market_verified':False,'broker_context':bc[0],'formal_net_RR':r['formal_net_RR'],'private_report_file_count':r['private_report_file_count'],'source_snapshot_unchanged':True,'market_API_calls':0,'Drive_calls':0,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','private_report_path':str(runroot/'report'/'paired-report.zh.html'),'execution_seconds':time.monotonic()-started}
        # Report only already recomputed status and counts, never candidate
        # prices or unrelated private evidence in the terminal receipt.
        boards=r.get('formal_gap_summary',{}).get('A_B_board_status',{})
        fs=r.get('formal_gap_summary',{}).get('formal_source_current_freshness',{})
        result['independent_formal_source_freshness']={k:fs.get(k) for k in
            ('status','requested_asset_count','verified_latest_asset_count','actual_latest_market_verified')}
        result['formal_A_board_status']={k:{'status':v.get('A_formal',{}).get('status'),
            'displayed_assets':v.get('A_formal',{}).get('displayed_assets')}for k,v in boards.items()if k in ('global','etf')}
        # The operator can open the compact local reference directly rather
        # than loading the whole logical HTML. It cannot be published as a
        # current cloud report; verify its original sidecar bytes and marker.
        from src.research_simplified.hybrid_private_daily_view import BACKUP_MARK,SUFFIX,MAX_BYTES
        view=r.get('daily_view')or{}
        result['compact_reference_status']='MAC_LOCAL_COMPACT_REFERENCE_UNAVAILABLE'
        if view.get('status')=='PRIVATE_VIEW_PREPARED':
            try:
                f=runroot/('report'+SUFFIX);raw=backup.source(f).read_bytes()
                if (f.name==view.get('file') and 0<len(raw)<=MAX_BYTES and len(raw)==view.get('bytes')
                        and backup.sha(raw)==view.get('sha256') and raw.decode('utf-8').splitlines()[0]==BACKUP_MARK+' '+a.day):
                    result['compact_reference_status']='MAC_LOCAL_COMPACT_REFERENCE_READY'
                    result['private_compact_reference_path']=str(f)
            except (ValueError,OSError,AttributeError,KeyError,IndexError,TypeError):pass
        backup.write(runroot/'offline-receipt.json',backup.canonical(result));print(json.dumps(result,sort_keys=True));return 0
    except Exception as e:
        reason=str(e) if isinstance(e,ValueError) and re.fullmatch('[A-Z0-9_]+',str(e)) else type(e).__name__
        print(json.dumps({'status':'MAC_OFFLINE_BACKUP_REPORT_BLOCKED','reason':reason,'expansion':policy_status,'expansion_reason':policy_reason,'network_attempts':attempts,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','execution_seconds':time.monotonic()-started}));return 3
if __name__=='__main__':raise SystemExit(main())
