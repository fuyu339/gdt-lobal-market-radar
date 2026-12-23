"""Persistent private production dispatcher scaffold, never a public DB exporter.

Scheduling/activation, private storage, data permissions and public release
are separate gates. A blocked/dry-run attempt never promotes a public pointer.
The local run ledger is atomic and refuses overlapping runs.
"""
from __future__ import annotations
from datetime import datetime, timedelta, UTC, time, date
from zoneinfo import ZoneInfo
from pathlib import Path
import argparse, hashlib, json, os, stat, subprocess, sys, tempfile, uuid

ROOT=Path(__file__).resolve().parents[1]
ADELAIDE=ZoneInfo("Australia/Adelaide")
UTC_TRIGGERS={"0 22 * * *":22,"0 23 * * *":23}

def resolve_slot(schedule: str, now:datetime):
    """Determine nominal UTC scheduled instant, not late runner start.

    Two UTC crons cover Adelaide DST. A late event is not silently
    repurposed for tomorrow; allow two-hour grace for delayed Actions.
    """
    if now.tzinfo is None:raise ValueError("timezone required")
    if schedule not in UTC_TRIGGERS:raise ValueError("unknown schedule")
    n=now.astimezone(UTC);t=n.replace(hour=UTC_TRIGGERS[schedule],minute=0,second=0,microsecond=0)
    if t>n:t-=timedelta(days=1)
    loc=t.astimezone(ADELAIDE)
    if loc.hour!=8 or loc.minute!=30:return {"status":"SKIP_WRONG_DST_SLOT","nominal_utc":t.isoformat(),"local":loc.isoformat()}
    if n-t>timedelta(hours=2):return {"status":"SKIP_STALE","nominal_utc":t.isoformat(),"local":loc.isoformat()}
    return {"status":"DUE","nominal_utc":t.isoformat(),"local":loc.isoformat(),"local_date":loc.date().isoformat()}

def recovery_slot(schedule: str, now: datetime, local_date: str):
    """Explicit same-day late recovery only; never backdate a live snapshot."""
    if now.tzinfo is None:raise ValueError("timezone required")
    requested=date.fromisoformat(local_date)
    loc=now.astimezone(ADELAIDE)
    if requested!=loc.date():raise ValueError("recovery date must be current Adelaide date; historical as-of replay is separate")
    nominal=datetime.combine(requested,time(8,30),tzinfo=ADELAIDE).astimezone(UTC)
    if schedule not in UTC_TRIGGERS or nominal.hour!=UTC_TRIGGERS[schedule]:
        raise ValueError("recovery schedule does not match Adelaide DST slot")
    if now.astimezone(UTC)<nominal:raise ValueError("recovery is not allowed before the local 08:30 slot")
    return {"status":"DUE","nominal_utc":nominal.isoformat(),"local":nominal.astimezone(ADELAIDE).isoformat(),
            "local_date":requested.isoformat(),"recovery":True,"evaluated_at":now.astimezone(UTC).isoformat()}

def atomic_json(path:Path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=path.name+".",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(data,f,ensure_ascii=False,indent=2);f.write("\n");f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        # Persist the directory entry as well as file content on the Linux
        # private runner. A crash between finished and pointer commits is
        # recovered from the durable, validated finished receipt.
        fd_dir=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd_dir)
        finally:os.close(fd_dir)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

class RunLedger:
    """Private daily ledger with single owner and recoverable success markers.

    An orphan lock or unfinished attempt is never cleared or rerun merely
    because a subsequent task started. A durable completed receipt is the
    only source for repairing interrupted pointer commits, without executing
    another market collection. No data availability or rights are attested.
    """
    def __init__(self,root):
        given=Path(root)
        if given.is_symlink():raise ValueError("symlinked ledger root")
        self.root=given.resolve();self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.lock=self.root/"active.lock"
        self._held=False;self._attempt=None

    @staticmethod
    def _read_record(path):
        if path.is_symlink() or not path.is_file():raise ValueError("invalid receipt path")
        obj=json.loads(path.read_text())
        if not isinstance(obj,dict):raise ValueError("invalid receipt")
        return obj

    def _day_root(self,day):
        parent=self.root/"days";path=parent/day
        for part in (parent,path):
            if part.is_symlink() or (part.exists() and not part.is_dir()):raise ValueError("invalid day directory")
        return path

    def _read_attempt(self,attempt,day):
        if attempt.is_symlink() or not attempt.is_dir():raise ValueError("invalid attempt")
        if str(uuid.UUID(attempt.name))!=attempt.name:raise ValueError("invalid attempt key")
        start=self._read_record(attempt/"started.json")
        if (start.get("status")!="RUNNING" or start.get("day")!=day or
            start.get("attempt_id")!=attempt.name or not isinstance(start.get("nominal_utc"),str)
            or not isinstance(start.get("created_at"),str)):
            raise ValueError("invalid started receipt")
        finishpath=attempt/"finished.json"
        if not finishpath.exists():return start,None
        finish=self._read_record(finishpath)
        if (any(start.get(k)!=finish.get(k) for k in ("day","attempt_id","nominal_utc","created_at"))
            or finish.get("status") not in ("COMPLETED","FAILED","BLOCKED")
            or not isinstance(finish.get("finished_at"),str) or not isinstance(finish.get("evidence"),dict)):
            raise ValueError("finished receipt scope mismatch")
        return start,finish

    def _advance_success_pointer(self,result):
        latest=self.root/"latest-success.json"
        if latest.exists():
            old=self._read_record(latest)
            day=old.get("day");aid=old.get("attempt_id")
            if (not isinstance(day,str) or len(day)!=10 or datetime.fromisoformat(day).date().isoformat()!=day
                or not isinstance(aid,str) or str(uuid.UUID(aid))!=aid or old.get("status")!="COMPLETED"):
                raise ValueError("latest success pointer invalid")
            dayroot=self._day_root(day);attempts=dayroot/"attempts"
            if attempts.is_symlink():raise ValueError("invalid attempts directory")
            _,source=self._read_attempt(attempts/aid,day)
            if source!=old:raise ValueError("latest pointer not tied to finished receipt")
            mark=self._read_record(dayroot/"completed.json")
            if mark!=old:raise ValueError("latest pointer and completion marker disagree")
            if day>result["day"]:return  # never regress to an older day
            if day==result["day"] and old!=result:raise ValueError("multiple successful attempts for same day")
            if old==result:return
        atomic_json(latest,result)

    def _recover_day(self,day,nominal_utc):
        dayroot=self._day_root(day);marker=dayroot/"completed.json"
        attempts=dayroot/"attempts";success=[];unfinished=False
        if attempts.is_symlink():raise ValueError("invalid attempts directory")
        if attempts.exists():
            if not attempts.is_dir():raise ValueError("invalid attempts directory")
            for attempt in sorted(attempts.iterdir()):
                started,finish=self._read_attempt(attempt,day)
                if started["nominal_utc"]!=nominal_utc:raise ValueError("nominal slot changed for day")
                if finish is None:unfinished=True
                elif finish["status"]=="COMPLETED":success.append(finish)
        if len(success)>1:raise ValueError("multiple successful attempts")
        if marker.exists():
            recorded=self._read_record(marker)
            if len(success)!=1 or recorded!=success[0]:raise ValueError("completion marker without matching receipt")
        if unfinished:return "UNFINISHED_ATTEMPT_REQUIRES_REVIEW"
        if success:
            # A prior crash may have landed the durable finished receipt but
            # not its success pointers. Repair only from that exact receipt.
            if not marker.exists():atomic_json(marker,success[0])
            self._advance_success_pointer(success[0])
            return "ALREADY_COMPLETED"
        return None

    def begin(self,day,nominal_utc):
        if self._held:return None,"ACTIVE_OR_ORPHAN_LOCK"
        if not isinstance(day,str) or len(day)!=10 or datetime.fromisoformat(day).date().isoformat()!=day:
            raise ValueError("invalid day key")
        if not isinstance(nominal_utc,str) or not nominal_utc:raise ValueError("invalid nominal slot")
        try:self.lock.mkdir(mode=0o700)
        except FileExistsError:return None,"ACTIVE_OR_ORPHAN_LOCK"
        self._held=True
        try:
            try:recovered=self._recover_day(day,nominal_utc)
            except (ValueError,TypeError,KeyError,OSError):recovered="LEDGER_INTEGRITY_UNVERIFIED"
            if recovered:self.release();return None,recovered
            attempt_id=str(uuid.uuid4())
            attempt=self._day_root(day)/"attempts"/attempt_id
            attempt.mkdir(parents=True,mode=0o700)
            atomic_json(attempt/"started.json",{"status":"RUNNING","nominal_utc":nominal_utc,"day":day,"attempt_id":attempt_id,"created_at":datetime.now(UTC).isoformat()})
            self._attempt=attempt
            return attempt,"STARTED"
        except Exception:
            self.release();raise

    def finish(self,attempt,status,evidence):
        if not self._held or self._attempt is None or Path(attempt)!=self._attempt:
            raise RuntimeError("not owner of this attempt")
        if status not in ("COMPLETED","BLOCKED","FAILED") or not isinstance(evidence,dict):
            raise ValueError("unknown completion status or evidence")
        day=attempt.parent.parent.name
        started,previous=self._read_attempt(attempt,day)
        if previous is not None:raise RuntimeError("attempt already finalized")
        result={**started,"status":status,"finished_at":datetime.now(UTC).isoformat(),"evidence":evidence}
        # Durable terminal receipt comes first. A failure writing it leaves
        # an orphan/unfinished attempt requiring review, never a green run.
        atomic_json(attempt/"finished.json",result)
        try:
            if status=="COMPLETED":
                atomic_json(self._day_root(started["day"])/"completed.json",result)
                self._advance_success_pointer(result)
        finally:self.release()
        return result

    def release(self):
        if self._held:self.lock.rmdir();self._held=False;self._attempt=None

def verify_attempt_report(reportdir,manifest_path,slot,started_at,previous_run_id=None,*,now=None):
    """Bind a successful dispatcher outcome to this attempt's actual output.

    A stale latest pointer, wrong daily snapshot, foreign archive, future or
    pre-attempt generation, and synthetic evidence never count as a new
    formal run. It is an archive-consistency guard, not market acceptance.
    """
    from src.production.costs import contains_synthetic_evidence
    given=Path(reportdir)
    if given.is_symlink():raise ValueError("REPORT_ARCHIVE_PATH_MISMATCH")
    root=given.resolve()
    manifest=RunLedger._read_record(Path(manifest_path))
    latest=RunLedger._read_record(root/"latest.json")
    run=latest.get("run_id");day=slot.get("local_date");sid=manifest.get("snapshot_id")
    def hexid(v,n):return isinstance(v,str) and len(v)==n and all(c in "0123456789abcdef" for c in v)
    if not hexid(run,24) or run==previous_run_id or not hexid(sid,64):
        raise ValueError("STALE_OR_INVALID_REPORT_OR_SNAPSHOT_ID")
    if not isinstance(day,str) or datetime.fromisoformat(day).date().isoformat()!=day or latest.get("report_date")!=day:
        raise ValueError("REPORT_DAY_MISMATCH")
    archive=root/day/run
    expected=archive/f"Global_Radar_v4.2_{day}.json"
    if any(p.is_symlink() for p in (root/day,archive,expected)) or latest.get("report_json")!=str(expected):
        raise ValueError("REPORT_ARCHIVE_PATH_MISMATCH")
    report=RunLedger._read_record(expected)
    stored=RunLedger._read_record(archive/"manifest.json")
    fields=("schema_version","run_id","as_of","report_date","status","archive_path","rules_hash","source_snapshot_id","saved")
    if any(stored.get(k)!=report.get(k) for k in fields):
        raise ValueError("REPORT_ARCHIVE_MANIFEST_MISMATCH")
    if (report.get("schema_version")!="v4.2-production-1" or report.get("run_id")!=run
        or report.get("report_date")!=day or report.get("source_snapshot_id")!=sid
        or report.get("status")!=latest.get("status") or report.get("status") not in ("COMPLETED","PARTIAL","BLOCKED")
        or report.get("archive_path")!=str(archive) or report.get("saved") is not True
        or not hexid(report.get("rules_hash"),64) or contains_synthetic_evidence(report)):
        raise ValueError("REPORT_SCOPE_OR_STATUS_MISMATCH")
    def stamp(v):
        t=datetime.fromisoformat(v.replace("Z","+00:00"))
        if t.tzinfo is None:raise ValueError("REPORT_TIMEZONE_REQUIRED")
        return t.astimezone(UTC)
    start=stamp(started_at);generated=stamp(report["generated_at"]);asof=stamp(report["as_of"])
    end=now or datetime.now(UTC)
    if end.tzinfo is None:raise ValueError("REPORT_TIMEZONE_REQUIRED")
    # Collector as-of cannot predate the actual attempt, nor occur after
    # generation. An explicit late same-day recovery remains current only.
    if not (start<=asof<=generated<=end.astimezone(UTC)) or asof!=stamp(manifest["as_of"]) or asof.astimezone(ADELAIDE).date().isoformat()!=day:
        raise ValueError("REPORT_TIME_OR_MANIFEST_CUTOFF_MISMATCH")
    expected_run=hashlib.sha256(json.dumps([report["rules_hash"],sid,report["as_of"],report["generated_at"]],ensure_ascii=False).encode()).hexdigest()[:24]
    if run!=expected_run:raise ValueError("REPORT_RUN_ID_CONTENT_BINDING_MISMATCH")
    return {"report_run_id":run,"formal_status":report["status"],"source_snapshot_id":sid,
            "archive_sha256":hashlib.sha256(expected.read_bytes()).hexdigest(),
            "report_generated_at":report["generated_at"],"report_as_of":report["as_of"]}


def check_activation(state,storage_attested):
    p=state.get("production",{})
    reasons=[]
    if p.get("formal_acceptance") is not True:reasons.append("FORMAL_PRODUCTION_NOT_ACCEPTED")
    if p.get("private_automated_data_rights_verified") is not True:reasons.append("PRIVATE_AUTOMATED_DATA_PERMISSIONS_UNVERIFIED")
    if storage_attested is not True:reasons.append("PERSISTENT_PRIVATE_STORAGE_NOT_ATTESTED")
    return reasons

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--trigger-schedule",choices=tuple(UTC_TRIGGERS),required=True)
    p.add_argument("--now-utc");p.add_argument("--storage-root")
    p.add_argument("--execute",action="store_true")
    p.add_argument("--recover-local-date",help="Same Adelaide day only; manual late recovery, actual current snapshot, not historical replay")
    a=p.parse_args(argv)
    now=datetime.fromisoformat(a.now_utc.replace("Z","+00:00")) if a.now_utc else datetime.now(UTC)
    if a.execute and a.now_utc:
        p.error("--now-utc is a dry-run simulation only")
    try:
        slot=recovery_slot(a.trigger_schedule,now,a.recover_local_date) if a.recover_local_date else resolve_slot(a.trigger_schedule,now)
    except ValueError as ex:
        p.error(str(ex))
    state=json.loads((ROOT/"PROJECT_STATE.json").read_text())
    reasons=check_activation(state,os.environ.get("GDT_PRIVATE_STORAGE_ATTESTED")=="true" and bool(a.storage_root))
    if slot["status"]!="DUE" or reasons or not a.execute:
        execution="SKIPPED" if slot["status"]=="SKIP_WRONG_DST_SLOT" else "BLOCKED" if reasons else "DRY_RUN_OR_SKIP"
        print(json.dumps({**slot,"execution":execution,"blocking_reasons":reasons},ensure_ascii=False))
        if not a.execute or slot["status"]=="SKIP_WRONG_DST_SLOT":return 0
        return 3  # due but gated off, or missed grace period; never green success
    declared=Path(a.storage_root)
    if declared.is_symlink():raise SystemExit("BLOCKED: symlinked private storage")
    root=declared.resolve()
    # Do not create data inside publicly shareable repo or ephemeral /tmp.
    if not root.is_dir() or root==Path("/tmp") or Path("/tmp") in root.parents or root==ROOT or ROOT in root.parents:
        raise SystemExit("BLOCKED: require an existing authorized private persistent storage directory outside repository")
    st=root.stat()
    if st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)&0o077:
        raise SystemExit("BLOCKED: private storage must be owned by runner and inaccessible to group/other")
    led=RunLedger(root/"ledger");attempt,why=led.begin(slot["local_date"],slot["nominal_utc"])
    if not attempt:print(why);return 0 if why=="ALREADY_COMPLETED" else 4
    try:
        db=root/"production_market.sqlite"
        manifest=attempt/"production_scan.json"
        reportdir=root/"private_reports"
        if reportdir.is_symlink() or (reportdir.exists() and not reportdir.is_dir()):
            raise ValueError("unsafe private report directory")
        reportdir.mkdir(mode=0o700,exist_ok=True)
        st=reportdir.stat()
        if st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)&0o077:raise ValueError("private report directory permissions")
        started=RunLedger._read_record(attempt/"started.json")
        old_pointer=reportdir/"latest.json"
        prior=RunLedger._read_record(old_pointer).get("run_id") if old_pointer.exists() else None
        subprocess.run([sys.executable,"-m","src.production.data.pipeline","--live","--manifest",str(manifest),"--db",str(db)],cwd=ROOT,check=True,timeout=1800)
        subprocess.run([sys.executable,"-m","src.production","--manifest",str(manifest),"--db",str(db),"--output",str(reportdir)],cwd=ROOT,check=True,timeout=1800)
        evidence=verify_attempt_report(reportdir,manifest,slot,started["created_at"],prior)
        latest_status=evidence["formal_status"]
        # Actual formal result must be complete. Partial local report may be
        # inspected separately but does not advance successful daily ledger.
        outcome="COMPLETED" if latest_status=="COMPLETED" else "BLOCKED"
        led.finish(attempt,outcome,evidence)
        print(outcome);return 0 if outcome=="COMPLETED" else 3
    except Exception as ex:
        if led._held and led._attempt==attempt and not (attempt/"finished.json").exists():
            led.finish(attempt,"FAILED",{"type":type(ex).__name__})
        raise
if __name__=="__main__":raise SystemExit(main())
