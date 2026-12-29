"""Source-bound metadata and clock diagnostics for approved Twelve OHLC windows.

No networking, credential logic, raw-price persistence or calendar assumption
as authority. Intended for in-memory use after provider rights and exact
bounded window checks. A missing official session witness remains UNKNOWN.
"""
from dataclasses import asdict
from datetime import date,datetime,timedelta,timezone
from hashlib import sha256
import json
from zoneinfo import ZoneInfo
from .twelve_data_bounded import Window,windows,qa_response,PERIOD,ROW_LIMIT,CUT
UTC=timezone.utc
FMT="%Y-%m-%d %H:%M:%S"

def _canon(x):return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
def _sha(x):return sha256(_canon(x)).hexdigest()

def _stamp(value,w):
    if w.interval=="1day":
        t=date.fromisoformat(value)
        if t.isoformat()!=value:raise ValueError("NATIVE_DATE_LABEL_INVALID")
        return t
    t=datetime.strptime(value,FMT).replace(tzinfo=UTC)
    if t.strftime(FMT)!=value or t+PERIOD[w.interval]>=CUT:raise ValueError("UTC_LABEL_OR_M5_BOUNDARY")
    return t

def audit_window_metadata(response,w,*,raw_body_sha256=None):
    """Use existing all-timestamps-first QA before computing non-price witness.

    `row_data_sha256` hashes the exact JSON values sorted by source timestamp.
    It is only an audit identifier; not permission to transfer source data,
    nor independent calendar/clock/price-side verification.
    """
    if type(w) is not Window or w not in windows(w.symbol,w.interval):raise ValueError("WINDOW_NOT_REGISTERED")
    safe=qa_response(response,w)
    vals=sorted(response["values"],key=lambda r:r["datetime"])
    stamps=[_stamp(r["datetime"],w) for r in vals]
    digest_rows=[tuple(r[k] for k in ("datetime","open","high","low","close")) for r in vals]
    m=response.get("meta",{})
    tz=m.get("timezone");ex=m.get("exchange_timezone")
    approved_tzs={"UTC","Etc/UTC","Australia/Sydney","America/New_York","Europe/London"}
    result={"status":"SOURCE_BOUNDED_METADATA_QA_ONLY","symbol":w.symbol,"interval":w.interval,
        "planned_window_sha256":_sha(asdict(w)),"accepted_rows":safe["row_count"],
        "first_label":safe["first"],"last_label":safe["last"],"row_data_sha256":_sha(digest_rows),
        "raw_body_sha256":raw_body_sha256 if isinstance(raw_body_sha256,str) and len(raw_body_sha256)==64
          and all(x in "0123456789abcdef" for x in raw_body_sha256) else None,
        "response_clock_label":tz if isinstance(tz,str) and tz in approved_tzs else None,"exchange_timezone_label":ex if isinstance(ex,str) and ex in approved_tzs else None,
        "source_output_clock_independently_verified":False,"source_historical_actual_known_at_verified":False,
        "calendar_coverage":None,"calendar_authority":"NOT_VERIFIED","source_quote":"PROVIDER_COMPOSITE_MID_DEFAULT_NOT_EXECUTABLE_SIDE",
        "formal_OHLC":False,"formal_research":False,"M5":"LOCKED"}
    if w.interval=="1day":
        lo=date.fromisoformat(w.start_date);hi=date.fromisoformat(w.end_date)
        # The dates are metadata witnesses only. Weekdays are not a trading
        # calendar, and the original expected horizon is not silently shortened.
        expected_assumption={lo+timedelta(days=i) for i in range((hi-lo).days+1) if (lo+timedelta(days=i)).weekday()<5}
        gaps=sorted(expected_assumption-set(stamps))
        result.update(weekday_assumption_count=len(expected_assumption),weekday_missing_labels_NOT_PROVED_CLOSED=[x.isoformat() for x in gaps],
            weekend_labels_NOT_PROVED_OPEN=[x.isoformat() for x in stamps if x.weekday()>=5])
    else:
        step=PERIOD[w.interval]
        gap=[];offences=[]
        zone=ZoneInfo("Australia/Sydney")
        for a,b in zip(stamps,stamps[1:]):
            seconds=int((b-a).total_seconds());grid=step.total_seconds()
            if seconds>grid:
                gap.append({"left_label_UTC":a.isoformat(),"right_label_UTC":b.isoformat(),
                    "elapsed_seconds":seconds,"grid_slots_floor":int(seconds//grid)-1,"disposition":"MISSING_OR_SESSION_GAP_UNKNOWN"})
            if seconds%grid:
                changed=a.astimezone(zone).utcoffset()!=b.astimezone(zone).utcoffset()
                offences.append({"left_label_UTC":a.isoformat(),"right_label_UTC":b.isoformat(),
                    "elapsed_seconds":seconds,"Sydney_offset_changed_between_labels":changed,
                    "disposition":"IRREGULAR_GRID_NOT_VERIFIED_AS_DST_OR_SESSION"})
        result.update(observed_gap_intervals=gap,irregular_grid_pairs=offences)
    result["metadata_sha256"]=_sha(result)
    return result

def strict_verified_slot_coverage(observed_stamps,expected_slots,*,authority_sha256=None):
    """Arithmetic only. Expected slots must be independently certified upstream.

    A matching digest of caller-supplied slots proves integrity, not authority.
    No auto-holiday exclusion, price filling, or quality-grade promotion.
    """
    o=tuple(observed_stamps);e=tuple(expected_slots)
    if any(type(x) is not str for x in (*o,*e)) or tuple(sorted(set(o)))!=o or tuple(sorted(set(e)))!=e or not e:
        raise ValueError("EXACT_SORTED_UNIQUE_SLOT_LABELS_REQUIRED")
    verified_digest=_sha(e)
    if authority_sha256!=verified_digest:
        return {"status":"EXPECTED_SLOT_DIGEST_MISSING_OR_MISMATCH","coverage":None,"formal_OHLC":False}
    missing=sorted(set(e)-set(o));unexpected=sorted(set(o)-set(e))
    # Arithmetic on an external expected slot set; still no formal gate grant.
    return {"status":"COVERAGE_ARITHMETIC_ON_EXTERNAL_CALENDAR_ONLY","expected":len(e),"observed":len(o),
        "matched":len(set(o)&set(e)),"coverage":len(set(o)&set(e))/len(e),"missing":missing,"unexpected":unexpected,
        "calendar_authority_independently_verified":False,"formal_OHLC":False,"formal_research":False}
