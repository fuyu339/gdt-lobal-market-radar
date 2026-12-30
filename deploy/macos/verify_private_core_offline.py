"""One-time local read-only reproduction of an already verified production snapshot.

Run with the existing Mac Python 3.12.16. No collection, OAuth, publication,
restore to production, or service installation. The report stays on this Mac.
"""
import argparse
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import socket
import subprocess
import sys
import tempfile
import time
from zoneinfo import ZoneInfo

BASE = "ba0e325c1e260308800d056f834d08923908d656"
ASSETS = tuple(f"G{i}" for i in range(18, 30))
DB = "current-product.sqlite"
EXPECTED_DBS = {DB, "personal-quota.sqlite", "daily-runs.sqlite"}

def require(ok, error):
    if not ok:
        raise ValueError(error)

def scope_from_plist(path):
    with path.open("rb") as f:
        obj=plistlib.load(f)
    args=obj["ProgramArguments"]
    require(obj["Label"]=="com.gdt.private-daily-backup" and isinstance(args,list)
            and len(args)>=8 and all(type(x)is str for x in args),
            "EXISTING_BACKUP_AGENT_REQUIRED")
    normal=args[2:5]==["-m","src.research_simplified.hybrid_simple_backup","pull"]
    assist=args[2:5]==["-m","src.research_simplified.hybrid_simple_mac_recovery","assist"]
    require(normal or assist,"EXISTING_BACKUP_AGENT_REQUIRED")
    if assist:
        # The approved hourly assistant replaces the pull subcommand but
        # keeps the same private backup location. Accept only its exact
        # existing DB scope (never infer a state from unrelated services).
        extras=[args[i+1] for i,x in enumerate(args[:-1]) if x=="--extra-database"]
        require(len(extras)==2 and set(extras)==EXPECTED_DBS-{DB} and
                all(args.count(k)==1 for k in ("--expected-folder","--repo","--workflow","--gh")),
                "EXISTING_ASSIST_BACKUP_SCOPE_INVALID")
    require(args.count("--state")==1 and args.count("--database")==1 and args.index("--state")+1<len(args) and args.index("--database")+1<len(args) and args[args.index("--database")+1]==DB,
            "EXISTING_BACKUP_SCOPE_INVALID")
    return Path(obj["WorkingDirectory"]).resolve(),Path(args[args.index("--state")+1]).resolve()

def snapshot_from_marker(state,day,backup,private_state,*,allow_data_only=False):
    b=backup.private(state/"backups")
    marker=b/("day-"+day+"-"+DB+".json")
    private_state.source(marker)
    marker_pin=private_state.digest(marker)
    obj=json.loads(marker.read_bytes())
    require(re.fullmatch(r"snapshot-[0-9]{8}T[0-9]{12}Z",obj["directory"]) is not None,"SNAPSHOT_NAME")
    s=backup.private(b/obj["directory"])
    hashes=obj["hashes"]
    require(set(obj["databases"])==EXPECTED_DBS and EXPECTED_DBS<=set(hashes) and obj["sha256"]==hashes[DB],"SNAPSHOT_DATABASE_SCOPE")
    for k,pin in hashes.items():
        require(isinstance(k,str) and Path(k).name==k and k not in (".","..")
                and isinstance(pin,str) and re.fullmatch("[0-9a-f]{64}",pin),"SNAPSHOT_MEMBER_SCOPE")
        # The independent rescan only reads the market DB and previous summary.
        # Do not repeat the already completed archive/other DB restore tests.
        if k==DB:
            p=private_state.source(s/k)
            private_state.verify_immutable_backup(p,pin)
            require(backup.integrity(p),"SQLITE_INTEGRITY_FAILED")
    summaries=[k for k in hashes if k.endswith(".run-summary.json")]
    require(len(summaries)==1,"SNAPSHOT_REPORT_SUMMARY")
    key=summaries[0]
    sp=private_state.source(s/key)
    require(private_state.digest(sp)==hashes[key],"SNAPSHOT_SUMMARY_HASH_MISMATCH")
    prev=json.loads(sp.read_bytes())
    require(prev["status"] in (("PRIVATE_REPORT_READY","PRIVATE_DATA_ONLY") if allow_data_only else ("PRIVATE_REPORT_READY",)) and prev["M5"]=="LOCKED"
            and prev["publication"]=="BLOCKED_PRIVATE_ONLY","PREVIOUS_REPORT_NOT_READY")
    return s,marker,marker_pin,{k:hashes[k] for k in (DB,key)},prev

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--day",default=datetime.now(ZoneInfo("Australia/Adelaide")).date().isoformat())
    p.add_argument("--plist",type=Path,default=Path.home()/"Library/LaunchAgents/com.gdt.private-daily-backup.plist")
    a=p.parse_args(argv)
    started=datetime.now(timezone.utc); t=time.monotonic()
    try:
        require(date.fromisoformat(a.day).isoformat()==a.day,"DAY_FORMAT")
        require(sys.version_info[:3]==(3,12,16) and platform.system()=="Darwin" and platform.machine()=="arm64","MAC_PYTHON_31216_REQUIRED")
        repo,state=scope_from_plist(a.plist)
        sha=subprocess.check_output(["git","-C",str(repo),"rev-parse","HEAD"],text=True).strip()
        require(sha==BASE,"EXACT_PRODUCTION_CODE_REQUIRED")
        require(not subprocess.check_output(["git","-C",str(repo),"status","--porcelain","--untracked-files=no"],text=True).strip(),"TRACKED_CODE_CHANGED")
        sys.path.insert(0,str(repo))
        from src.research_simplified import hybrid_simple_backup as backup, hybrid_personal_core as core
        from deploy.macos import private_state
        s,marker,marker_pin,hashes,prev=snapshot_from_marker(state,a.day,backup,private_state)
        outroot=backup.private(state/"offline-core-verification")
        runroot=Path(tempfile.mkdtemp(prefix=a.day+"-",dir=outroot))
        network_attempts=0
        def no_network(*args,**kwargs):
            nonlocal network_attempts
            network_attempts+=1
            raise OSError("OFFLINE_VERIFICATION_NO_NETWORK")
        # The core is local-only; enforce that property for this one process.
        socket.socket.connect=no_network
        socket.socket.connect_ex=no_network
        socket.create_connection=no_network
        r=core.run(s,ASSETS,runroot/"report")
        require(network_attempts==0,"NETWORK_ACCESS_ATTEMPTED")
        require(r["status"]=="PRIVATE_PERSONAL_REPORT_WRITTEN" and r["M5"]=="LOCKED"
                and r["publication"]=="BLOCKED_PRIVATE_ONLY","CORE_RUN_NOT_READY")
        require(private_state.digest(marker)==marker_pin and all(private_state.digest(private_state.source(s/k))==v for k,v in hashes.items()),
                "ORIGINAL_SNAPSHOT_CHANGED")
        result={"status":"MAC_INDEPENDENT_CORE_COMPUTE_OK","production_sha":sha,
                "day":a.day,"actual_assets":len({x["asset"] for x in r["scopes"]}),
                "actual_scopes":len(r["scopes"]),"source_rows":sum(x["rows"] for x in r["scopes"]),
                "candidates":r["total_candidates"],"paired":r["total_paired"],"previous_candidates":prev["report"]["total_candidates"],
                "candidate_count_matches":r["total_candidates"]==prev["report"]["total_candidates"],
                "board_count_matches":r["displayed_assets_by_model"]==prev["report"]["displayed_assets_by_model"],
                "errors_count":len(r["errors"]),"source_snapshot_unchanged":True,
                "formal_net_RR":r["formal_net_RR"],"actual_latest_market_verified":r["actual_latest_market_verified"],
                "report_file_count":r["private_report_file_count"],"market_API_calls":0,"Drive_calls":0,
                "M5":"LOCKED","publication":"BLOCKED_PRIVATE_ONLY","execution_start_utc":started.isoformat(),
                "execution_end_utc":datetime.now(timezone.utc).isoformat(),"execution_seconds":time.monotonic()-t}
        match=result["candidate_count_matches"] and result["board_count_matches"] and not r["errors"] and len(r["scopes"])==24
        if not match: result["status"]="MAC_CORE_COMPUTED_COMPARISON_REVIEW_REQUIRED"
        backup.write(runroot/"safe-verification.json",backup.canonical(result))
        print(json.dumps(result,sort_keys=True))
        return 0 if match else 3
    except Exception as e:
        reason=str(e) if isinstance(e,ValueError) and re.fullmatch("[A-Z0-9_]+",str(e)) else type(e).__name__
        print(json.dumps({"status":"MAC_INDEPENDENT_CORE_BLOCKED","reason":reason,"M5":"LOCKED","publication":"BLOCKED_PRIVATE_ONLY",
                          "execution_seconds":time.monotonic()-t}))
        return 3

if __name__=="__main__":
    raise SystemExit(main())
