"""Optional checkpointable strict regression *component* coverage.

Resumable after a managed computer reset via independently saved plan and
exact successful shard log+receipt. Not a replacement for a one-interpreter
full strict run: cross-shard interpreter state/resource interactions are not
tested by separate processes. No network, market data, or automatic export.
"""
from __future__ import annotations
from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path
import argparse,importlib.metadata,json,math,os,re,subprocess,sys,time,unittest

ROOT=Path(__file__).resolve().parents[1]
DEPENDENCIES=("pandas","numpy","scipy","PyYAML","python-dateutil","pytz","tzdata")

def digest(b):return sha256(b).hexdigest()
def stable(obj):return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
def stamp():return datetime.now(timezone.utc).isoformat()
def whole_git_identity(root):
    def git(*args):return subprocess.check_output(["git","-C",str(root),*args])
    head=git("rev-parse","HEAD").decode().strip()
    if git("status","--porcelain","--untracked-files=all"):raise ValueError("SOURCE_WORKTREE_DIRTY_OR_UNTRACKED")
    return {"head":head,"tree":git("rev-parse","HEAD^{tree}").decode().strip(),
            "lock_sha256":digest((root/"requirements.lock").read_bytes()),
            "python":sys.version,"dependencies":{d:importlib.metadata.version(d) for d in DEPENDENCIES}}

def flatten(s):
    if isinstance(s,unittest.TestSuite):
        for item in s:yield from flatten(item)
    else:yield s.id()

def inventory(root):
    # Discover using the same default loader and test root as strict audit.
    test_root=root/"tests";old=Path.cwd()
    try:
        os.chdir(root)
        suite=unittest.TestLoader().discover("tests",pattern="test*.py")
        ids=list(flatten(suite))
    finally:os.chdir(old)
    if not ids or len(set(ids))!=len(ids) or any(x.startswith("unittest.loader.") for x in ids):
        raise ValueError("DISCOVERY_FAILED_OR_DUPLICATE")
    modules={}
    for name in ids:
        m=name.split(".",1)[0]
        if not re.fullmatch(r"test[0-9A-Za-z_]*",m) or not (test_root/(m+".py")).is_file():
            raise ValueError("UNSUPPORTED_DISCOVERED_TEST_ID:"+name)
        modules.setdefault(m,[]).append(name)
    return ids,modules

def plan(root=ROOT,modules_per_shard=8):
    if type(modules_per_shard) is not int or not 1<=modules_per_shard<=30:raise ValueError("BAD_SHARD_SIZE")
    source=whole_git_identity(root)
    ids,modules=inventory(root); names=list(modules); shards=[]
    if whole_git_identity(root)!=source:raise ValueError("SOURCE_CHANGED_DURING_DISCOVERY")
    for i in range(0,len(names),modules_per_shard):
        ns=names[i:i+modules_per_shard]; subset=[x for n in ns for x in modules[n]]
        shards.append({"shard_id":len(shards),"modules":ns,"test_ids":subset,"expected_count":len(subset)})
    out={"status":"PLANNED_SHARDED_COMPONENT_COVERAGE_ONLY","source":source,
         "test_count":len(ids),"inventory_sha256":digest(stable(ids)),"shards":shards,"module_count":len(names),
         "modules_per_shard":modules_per_shard,"monolithic_full_equivalence":False,"formal_product_acceptance":False}
    return {**out,"plan_sha256":digest(stable(out))}

def read_plan(p,root):
    doc=json.loads(p.read_bytes())
    current=plan(root,doc.get("modules_per_shard"))
    if current!=doc:raise ValueError("STALE_OR_ALTERED_PLAN_OR_SOURCE")
    return doc

def strict_summary(log):
    # The exact strict auditor emits these once at terminal completion.
    text=log.decode("utf-8",errors="strict")
    def exact(s):
        v=re.findall(r"^"+re.escape(s)+r"=(\d+)$",text,flags=re.M)
        if len(v)!=1:raise ValueError("MISSING_OR_DUPLICATE_AUDIT_FIELD:"+s)
        return int(v[0])
    counts=re.findall(r"^Ran (\d+) tests? in [0-9.]+s$",text,flags=re.M)
    if len(counts)!=1 or len(re.findall(r"^OK$",text,flags=re.M))!=1 or len(re.findall(r"^UNITTEST_SUCCESS=True$",text,flags=re.M))!=1:
        raise ValueError("NO_UNAMBIGUOUS_TERMINAL_SUCCESS")
    if re.search(r"^UNCLOSED_SQLITE_ALLOCATION:|^UNRAISABLE:",text,flags=re.M):raise ValueError("LEAK_OR_UNRAISABLE")
    opened=exact("SQLITE_CONNECTIONS_OPENED");closed=exact("SQLITE_CONNECTIONS_EXPLICITLY_CLOSED");leaks=exact("SQLITE_CONNECTIONS_NOT_EXPLICITLY_CLOSED");unraisable=exact("UNRAISABLE_EXCEPTIONS")
    if opened!=closed or leaks or unraisable:raise ValueError("RESOURCE_AUDIT_FAILED")
    # Map unittest verbose id lines, not merely terminal count. Diagnostic
    # stdout sometimes appears after '...'; method/class identity still exact.
    test_ids=[]
    for m in re.finditer(r"^(test[0-9A-Za-z_]+) \(([0-9A-Za-z_.]+)\.\1\) \.\.\.",text,flags=re.M):
        test_ids.append(m.group(2)+"."+m.group(1))
    if len(test_ids)!=int(counts[0]) or len(set(test_ids))!=len(test_ids):raise ValueError("INCOMPLETE_OR_DUPLICATE_TEST_ID_LOG")
    return {"tests":int(counts[0]),"test_ids":test_ids,"sqlite_opened":opened,"sqlite_closed":closed,"unclosed":leaks,"unraisable":unraisable}

def write_new(p,b):
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"wb") as f:f.write(b)

def run_shard(directory,doc,shard,root=ROOT):
    directory=Path(directory);i=shard["shard_id"];logp=directory/f"shard-{i:03d}.txt";receiptp=directory/f"shard-{i:03d}.json"
    if logp.exists() or receiptp.exists():raise ValueError("REFUSE_OVERWRITE_OR_DUPLICATE_SHARD")
    if whole_git_identity(root)!=doc["source"]:raise ValueError("SOURCE_CHANGED")
    a=stamp();clock=time.monotonic()
    cmd=[sys.executable,"-W","error::ResourceWarning","-m","scripts.audit_sqlite_resources"]
    for m in shard["modules"]:cmd.extend(["--module",m])
    fd=os.open(logp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"wb") as f:proc=subprocess.run(cmd,cwd=root,stdout=f,stderr=subprocess.STDOUT)
    b=stamp();elapsed=time.monotonic()-clock
    if proc.returncode:raise ValueError(f"SHARD_FAILED_EXIT_{proc.returncode}; log retained")
    audit=strict_summary(logp.read_bytes())
    if audit["test_ids"]!=shard["test_ids"]:raise ValueError("EXACT_EXPECTED_TEST_SCOPE_MISMATCH")
    receipt={"status":"SHARD_COMPONENT_STRICT_PASS","plan_sha256":doc["plan_sha256"],"source":doc["source"],"shard_id":i,
             "started_at":a,"finished_at":b,"seconds":elapsed,"exit":proc.returncode,"audit":audit,"log_sha256":digest(logp.read_bytes())}
    receipt["receipt_sha256"]=digest(stable(receipt));write_new(receiptp,stable(receipt)+b"\n");return receipt

def verify_checkpoint(directory,doc):
    directory=Path(directory);checks=[];alltests=[]
    for s in doc["shards"]:
        i=s["shard_id"];rp=directory/f"shard-{i:03d}.json";lp=directory/f"shard-{i:03d}.txt"
        if not rp.is_file() or not lp.is_file():
            checks.append({"shard_id":i,"status":"MISSING_OR_INTERRUPTED"});continue
        try:
            r=json.loads(rp.read_bytes());proof=r.pop("receipt_sha256")
            assert proof==digest(stable(r)) and r["plan_sha256"]==doc["plan_sha256"] and r["source"]==doc["source"] and r["shard_id"]==i and r["exit"]==0 and r["status"]=="SHARD_COMPONENT_STRICT_PASS"
            assert r["log_sha256"]==digest(lp.read_bytes())
            audit=strict_summary(lp.read_bytes());assert audit==r["audit"] and audit["test_ids"]==s["test_ids"]
            alltests.extend(audit["test_ids"]);checks.append({"shard_id":i,"status":"PASS","tests":audit["tests"],"sqlite_opened":audit["sqlite_opened"],"sqlite_closed":audit["sqlite_closed"]})
        except (KeyError,ValueError,TypeError,AssertionError,UnicodeError):checks.append({"shard_id":i,"status":"INVALID"})
    complete=len(alltests)==doc["test_count"] and len(set(alltests))==len(alltests) and all(x["status"]=="PASS" for x in checks)
    return {"status":"ALL_SHARDED_COMPONENTS_PASS_NOT_MONOLITHIC" if complete else "INCOMPLETE_SHARDED_COMPONENT_COVERAGE",
            "plan_sha256":doc["plan_sha256"],"source":doc["source"],"expected_tests":doc["test_count"],"verified_tests":len(alltests),
            "shards":checks,"monolithic_full_equivalence":False,"formal_product_acceptance":False}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("action",choices=("plan","run","verify"));p.add_argument("directory",type=Path);p.add_argument("--size",type=int,default=8);p.add_argument("--shard",type=int);a=p.parse_args()
    d=a.directory.resolve()
    if d==ROOT or ROOT in d.parents:raise ValueError("PRIVATE_OR_TEMP_EVIDENCE_DIRECTORY_OUTSIDE_REPO_REQUIRED")
    if a.action=="plan":
        d.mkdir(mode=0o700,parents=True,exist_ok=True);x=plan(ROOT,a.size);write_new(d/"plan.json",stable(x)+b"\n");print(json.dumps({k:v for k,v in x.items() if k!="shards"},indent=2))
    else:
        x=read_plan(d/"plan.json",ROOT)
        if a.action=="run":
            if a.shard is None or not 0<=a.shard<len(x["shards"]):raise ValueError("SHARD_ID_REQUIRED")
            print(json.dumps(run_shard(d,x,x["shards"][a.shard]),indent=2))
        else:print(json.dumps(verify_checkpoint(d,x),indent=2))
if __name__=="__main__":main()
