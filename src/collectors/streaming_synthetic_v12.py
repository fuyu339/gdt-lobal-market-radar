"""Offline, provider-agnostic streaming *synthetic-only* ingestion proof.

No acquisition or production data interface. Real provider/partition grants,
calendar, split, source and download recovery are NOT implemented here. Never
route actual archived prices through this proof. Records are sorted UTC paired
quotes encoded as synthetic CSV in a ZIP; raw quote OHLC is separate by side.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime,timezone,timedelta,date,time
from decimal import Decimal,InvalidOperation
from zoneinfo import ZoneInfo
from pathlib import Path
import csv,hashlib,io,zipfile,tempfile,os,stat

UTC=timezone.utc;NY=ZoneInfo("America/New_York")
MEMBER="SYNTHETIC_ONLY.csv"
HEADER=("timestamp_utc","bid","ask")
MAX_COMPRESSED=8*1024*1024;MAX_UNCOMPRESSED=64*1024*1024
TIMEFRAMES=("MN","W1","D1","H4")

@dataclass(frozen=True)
class SyntheticGrant:
    source_id:str
    archive_sha256:str
    partition:str
    start:datetime
    end:datetime
    marker:str="SYNTHETIC_ONLY"

def _utc(value):
    if not isinstance(value,datetime):value=datetime.fromisoformat(value.replace("Z","+00:00"))
    if value.tzinfo is None or value.utcoffset()!=timedelta(0):raise ValueError("CANONICAL_UTC_QUOTE_REQUIRED")
    return value.astimezone(UTC)

def _ny_at(day,hour):return datetime.combine(day,time(hour),NY)

def _window(t,tf):
    local=t.astimezone(NY);day=local.date()+timedelta(days=int(local.hour>=17))
    if tf=="D1":start=_ny_at(day-timedelta(days=1),17);end=_ny_at(day,17)
    elif tf=="H4":
        naive=local.replace(tzinfo=None);start=(naive.replace(minute=0,second=0,microsecond=0)-timedelta(hours=(naive.hour-1)%4)).replace(tzinfo=NY,fold=local.fold)
        end=(start.replace(tzinfo=None)+timedelta(hours=4)).replace(tzinfo=NY)
    elif tf=="W1":
        monday=day-timedelta(days=day.weekday());start=_ny_at(monday-timedelta(days=1),17);end=_ny_at(monday+timedelta(days=4),17)
    elif tf=="MN":
        first=day.replace(day=1);following=(first.replace(day=28)+timedelta(days=4)).replace(day=1);start=_ny_at(first-timedelta(days=1),17);end=_ny_at(following-timedelta(days=1),17)
    else:raise ValueError("UNKNOWN_TIMEFRAME")
    a,b=start.astimezone(UTC),end.astimezone(UTC)
    if not a<=t<b:raise ValueError("UNVERIFIED_SESSION_OR_DST_BOUNDARY")
    return a,b

def _flush(active,output,limit):
    if len(output)>=limit:raise ValueError("SYNTHETIC_OUTPUT_LIMIT")
    output.append(active)

def _run_synthetic_file(stream,grant:SyntheticGrant,*,batch_size=1024,max_rows=1_000_000,max_bars=10_000):
    """Bounded row-wise parse of a seekable synthetic stream; no path access.
    Explicit synthetic grant only. Every quote must lie in the authorized toy
    partition; no post-window price is parsed. No output returned on error.
    """
    if (type(grant) is not SyntheticGrant or grant.marker!="SYNTHETIC_ONLY" or not grant.source_id.startswith("SYNTHETIC_")
         or grant.partition not in ("TRAIN","VALIDATION")):raise PermissionError("BLOCKED_ACTUAL_OR_HOLDOUT_INPUT")
    a,b=_utc(grant.start),_utc(grant.end)
    if not a<b:raise ValueError("BAD_SYNTHETIC_PARTITION")
    if not (1<=batch_size<=8192 and 1<=max_rows<=2_000_000 and 1<=max_bars<=20_000):raise ValueError("INVALID_RESOURCE_LIMIT")
    stream.seek(0); hash_state=hashlib.sha256(); compressed=0
    while (chunk:=stream.read(64*1024)):
        compressed+=len(chunk)
        if compressed>MAX_COMPRESSED:raise ValueError("COMPRESSED_LIMIT")
        hash_state.update(chunk)
    h=hash_state.hexdigest();stream.seek(0)
    if h!=grant.archive_sha256:raise ValueError("ARCHIVE_HASH_MISMATCH")
    output=[];active={};previous=None;previous_fields=None;seen=0;duplicates=0;accepted=0;peak_batch=0
    def consume(batch):
        nonlocal previous,previous_fields,accepted,duplicates
        for timestamp,fields in batch:
            if previous is not None and timestamp<previous:raise ValueError("OUT_OF_ORDER")
            if timestamp==previous:
                if fields==previous_fields:duplicates+=1;continue
                raise ValueError("CONFLICTING_SAME_TIMESTAMP")
            try:bid,ask=map(Decimal,fields)
            except InvalidOperation:raise ValueError("MALFORMED_QUOTE") from None
            if not bid.is_finite() or not ask.is_finite() or not (0<bid<=ask):raise ValueError("INVALID_CROSSED_QUOTE")
            previous,previous_fields=timestamp,fields;accepted+=1
            for tf in TIMEFRAMES:
                low,high=_window(timestamp,tf)
                if tf in active and active[tf]["start"]!=low:
                    _flush(active.pop(tf),output,max_bars)
                if tf not in active:
                    active[tf]={"timeframe":tf,"start":low,"end":high,"count":0,"bid":[bid,bid,bid,bid],"ask":[ask,ask,ask,ask],"source_id":grant.source_id,"archive_sha256":h,"partition":grant.partition,"synthetic_only":True,"formal_eligible":False,"calendar_complete":"UNVERIFIED","first_observed":timestamp,"last_observed":timestamp}
                bar=active[tf];bar["count"]+=1;bar["last_observed"]=timestamp
                for key,v in (("bid",bid),("ask",ask)):
                    o,hi,lo,_=bar[key];bar[key]=[o,max(hi,v),min(lo,v),v]
    with zipfile.ZipFile(stream) as z:
        if z.namelist()!=[MEMBER]:raise ValueError("SYNTHETIC_ONLY_ARCHIVE_SCHEMA")
        info=z.getinfo(MEMBER)
        if info.file_size>MAX_UNCOMPRESSED:raise ValueError("INFLATED_LIMIT")
        with z.open(info) as raw,io.TextIOWrapper(raw,encoding="ascii",newline="") as text:
            # bounded lines prevent a malicious CSV cell from causing unbounded
            # memory use. Row parser accepts simple strict synthetic CSV only.
            header=text.readline(1025)
            if len(header)>1024 or tuple(next(csv.reader([header])))!=HEADER:raise ValueError("SYNTHETIC_HEADER")
            batch=[]
            while (line:=text.readline(1025)):
                if len(line)>1024:raise ValueError("ROW_SIZE_LIMIT")
                seen+=1
                if seen>max_rows:raise ValueError("ROW_COUNT_LIMIT")
                fields=next(csv.reader([line]))
                if len(fields)!=3:raise ValueError("ROW_SCHEMA")
                timestamp=_utc(fields[0])
                if not a<=timestamp<b:raise PermissionError("SYNTHETIC_PARTITION_BOUNDARY")
                batch.append((timestamp,tuple(fields[1:])))
                peak_batch=max(peak_batch,len(batch))
                if len(batch)==batch_size:consume(batch);batch=[]
            consume(batch)
    for bar in active.values():_flush(bar,output,max_bars)
    # No whole-window bar certification; a period touching or crossing a
    # partition boundary can remain as diagnostic observed partial geometry.
    for bar in output:bar["partition_complete_boundary"]=a<=bar["start"] and bar["end"]<=b
    return {"status":"SYNTHETIC_ONLY","formal_eligible":False,"source_id":grant.source_id,"archive_sha256":h,"partition":grant.partition,"raw_rows":seen,"valid_distinct_quotes":accepted,"exact_duplicate_rows":duplicates,"peak_batch_rows":peak_batch,"bars":output}

def run_synthetic_zip(blob:bytes,grant:SyntheticGrant,**limits):
    """Memory-fixture convenience wrapper; not an acquisition API."""
    if type(blob) is not bytes:raise TypeError("SYNTHETIC_BYTES_REQUIRED")
    return _run_synthetic_file(io.BytesIO(blob),grant,**limits)

def run_synthetic_disk_fixture(path,grant:SyntheticGrant,*,fixture_root,**limits):
    """Proof of disk-backed streaming. Exact generated temp fixture path only.
    The grant and fixture filename are engineering controls, not a production
    rights authorization or an adversarial sandbox. No raw provider path accepted.
    """
    if type(grant) is not SyntheticGrant or grant.marker!="SYNTHETIC_ONLY" or not grant.source_id.startswith("SYNTHETIC_") or grant.partition not in ("TRAIN","VALIDATION"):
        raise PermissionError("BLOCKED_ACTUAL_OR_HOLDOUT_INPUT")
    root=Path(fixture_root);p=Path(path)
    tmp=Path(tempfile.gettempdir()).resolve()
    if root.is_symlink() or root.resolve().parent!=tmp or not root.name.startswith("gdt-synthetic-v12-") or p!=root/"SYNTHETIC_ONLY.zip" or p.is_symlink():
        raise PermissionError("SYNTHETIC_TEMP_FIXTURE_ONLY")
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,"rb") as stream:
        st=os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_nlink!=1:raise PermissionError("SYNTHETIC_TEMP_FIXTURE_ONLY")
        return _run_synthetic_file(stream,grant,**limits)
