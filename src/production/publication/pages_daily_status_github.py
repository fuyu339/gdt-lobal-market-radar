"""Read-only public workflow metadata -> bounded status-only Pages artifact.

This is not a market report. No job logs, report artifacts, private Drive or provider requests.
"""
from datetime import datetime,timedelta,timezone
from pathlib import Path
import argparse,json,subprocess
from zoneinfo import ZoneInfo
from .pages_daily_status_candidate import build,verify

REPO="fuyu339/gdt-lobal-market-radar"
WORKFLOW=".github/workflows/gdt-personal-daily.yml"
SCAN="Run private daily scan and backup"
ADELAIDE=ZoneInfo("Australia/Adelaide")

def api(route,params=()):
    # Only callers below construct fixed GitHub metadata routes and numeric run IDs.
    cmd=["gh","api","--method","GET",route]
    for k,v in params:cmd+=["-f",f"{k}={v}"]
    return json.loads(subprocess.check_output(cmd,timeout=30))

def run_day(run):
    x=datetime.fromisoformat(run["run_started_at"].replace("Z","+00:00"))
    if x.tzinfo is None:raise ValueError("TIME_ZONE_REQUIRED")
    return x.astimezone(ADELAIDE).date()

def verified_natural(run):
    return (type(run.get("id")) is int and run["id"]>0
        and run.get("repository",{}).get("full_name")==REPO
        and run.get("head_repository",{}).get("full_name")==REPO
        and run.get("path")==WORKFLOW and run.get("head_branch")=="main"
        and run.get("event")=="schedule" and run.get("run_attempt")==1
        and run.get("status")=="completed" and run.get("conclusion") in {"success","failure","cancelled","timed_out"})

def scan_status(run,jobs):
    if type(jobs) is not dict or jobs.get("total_count")!=len(jobs.get("jobs",[])):raise ValueError("INCOMPLETE_JOB_LIST")
    matches=[j for j in jobs["jobs"] if j.get("name")=="private" and j.get("run_id")==run["id"] and j.get("head_sha")==run.get("head_sha") and j.get("run_attempt")==1]
    if len(matches)!=1:return None
    steps=[s for s in matches[0].get("steps",[]) if s.get("name")==SCAN]
    if len(steps)!=1:return None
    step=steps[0]
    if step.get("status")!="completed":return None
    if step.get("conclusion")=="success" and matches[0].get("conclusion")=="success" and run["conclusion"]=="success":
        return "WORKFLOW_SUCCESS"
    if step.get("conclusion") in {"failure","cancelled","timed_out"}:return "WORKFLOW_FAILED"
    return None  # skipped seasonal schedule, incomplete evidence, or unrelated outcome.

def select(today,runs,get_jobs,parent_id,parent_sha):
    if type(runs) is not dict or runs.get("total_count")!=len(runs.get("workflow_runs",[])) or runs["total_count"]>100:
        raise ValueError("INCOMPLETE_RUN_LIST")
    eligible=[r for r in runs["workflow_runs"] if verified_natural(r) and today-timedelta(days=11)<=run_day(r)<=today]
    records={};parent=False
    for r in sorted(eligible,key=lambda r:r["run_started_at"]):
        status=scan_status(r,get_jobs(r["id"]))
        if status is None:continue
        day=run_day(r)
        records[day]=status
        if r["id"]==parent_id and r.get("head_sha")==parent_sha and day==today:parent=True
    if not parent:raise ValueError("PARENT_NOT_ACTUAL_DAILY_SCAN")
    return records

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--parent-id",type=int,required=True)
    p.add_argument("--parent-sha",required=True)
    a=p.parse_args()
    if len(a.parent_sha)!=40 or any(c not in "0123456789abcdef" for c in a.parent_sha):raise ValueError("SHA")
    now=datetime.now(timezone.utc)
    today=now.astimezone(ADELAIDE).date()
    earliest=(now-timedelta(days=13)).date().isoformat()
    runs=api(f"repos/{REPO}/actions/workflows/gdt-personal-daily.yml/runs",(("per_page","100"),("branch","main"),("event","schedule"),("created",">="+earliest)))
    records=select(today,runs,lambda runid:api(f"repos/{REPO}/actions/runs/{runid}/jobs",(("per_page","100"),)),a.parent_id,a.parent_sha)
    total=build(a.output,today,records)
    verify(a.output,today,records)
    print(json.dumps({"status":"STATUS_ONLY_ARTIFACT_VERIFIED","bytes":total}))
if __name__=="__main__":main()
