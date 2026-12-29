"""First-run replay protocol: 30 calendar-verified, complete historical bars.

This is an evidence consumer, not a provider or strategy detector. It never
constructs a historical zone from the current chart. Upstream verification
must create an explicit immutable receipt at EACH historical as-of close,
using only that prefix, with original frozen zone/target/plan evidence.

A decisive data/analysis/transition gap stops the causal chain. Even later
valid-looking evidence cannot silently bridge an earlier missing bar or reset
an active event. No data = NOT_RUN, missing part after progress = PARTIAL.
"""
from __future__ import annotations
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
from math import isfinite
from pathlib import Path
import json
from . import ACTIVE,TERMINAL,advance_event,make_event,_dt

MIN_REPLAY_BARS=30
SCHEMA="v4.2-historical-replay-evidence-1"

def _canonical(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"),sort_keys=True,allow_nan=False)

def _hash(value):return sha256(_canonical(value).encode()).hexdigest()

def _at(value,expected):
    try:return _dt(value)==expected
    except (ValueError,TypeError):return False

def _nonempty(value):return isinstance(value,str) and bool(value.strip())

def _digest(value):return isinstance(value,str) and len(value)==64 and all(ch in "0123456789abcdef" for ch in value)

def _method(strategy):
    s=str(strategy).upper()
    if s.startswith("PA"):return "PA"
    if s.startswith("G"):return "G"
    return None

def _calendar(envelope,cutoff):
    calendar=envelope.get("calendar_evidence") or {}
    if calendar.get("verified") is not True or not _nonempty(calendar.get("calendar_id")):
        raise ValueError("CALENDAR_UNVERIFIED")
    if not _nonempty(calendar.get("source_id")) or not _at(calendar.get("as_of"),cutoff):
        raise ValueError("CALENDAR_CUTOFF_UNVERIFIED")
    values=calendar.get("expected_bar_ends")
    if not isinstance(values,list) or len(values)<MIN_REPLAY_BARS:
        raise ValueError("FEWER_THAN_30_EXPECTED_COMPLETE_BARS")
    ends=[_dt(t) for t in values]
    if ends!=sorted(set(ends)) or ends[-1]>cutoff:
        raise ValueError("CALENDAR_TIMESTAMPS_INVALID_OR_FUTURE")
    # The verifier explicitly records that the list contains the most recent
    # expected complete bar as-of cutoff, not a stale arbitrary 30-bar prefix.
    if calendar.get("latest_expected_complete_verified") is not True:
        raise ValueError("LATEST_EXPECTED_BAR_NOT_VERIFIED")
    return ends[-MIN_REPLAY_BARS:]

def _warmup(envelope,first):
    warmup=envelope.get("warmup_evidence") or {}
    if any(warmup.get(k) is not True for k in ("data_approved","sufficient_for_strategy","continuity_verified","prefix_only")):
        return False
    if (not _nonempty(warmup.get("snapshot_id")) or not _nonempty(warmup.get("evidence_id"))
            or not _digest(warmup.get("prefix_sha256")) or not _nonempty(warmup.get("source_signature"))):
        return False
    try:
        return _dt(warmup["first_bar_end"])<=_dt(warmup["last_bar_end"])==_dt(warmup["as_of"])<first
    except (KeyError,ValueError,TypeError):return False

def _step_error(step,expected,envelope):
    if not _at(step.get("as_of"),expected):return "HISTORICAL_ASOF_MISMATCH"
    if step.get("rules_hash")!=envelope["rules_hash"]:return "RULES_HASH_MISMATCH"
    if step.get("instrument_id")!=envelope["instrument_id"] or step.get("timeframe")!=envelope["timeframe"]:
        return "ASSET_OR_TIMEFRAME_MISMATCH"
    for name in ("data_approved","continuity_verified","prefix_only","latest_at_that_asof_verified"):
        if step.get(name) is not True:return name.upper()+"_MISSING_OR_FALSE"
    if not _nonempty(step.get("snapshot_id")) or not _nonempty(step.get("data_evidence_id")) or not _digest(step.get("prefix_sha256")):return "SOURCE_SNAPSHOT_PREFIX_OR_EVIDENCE_MISSING"
    if not _nonempty(step.get("source_signature")):return "SOURCE_SIGNATURE_UNKNOWN"
    bar=step.get("bar") or {}
    if not _at(bar.get("bar_end"),expected) or bar.get("is_closed") not in (1,True):return "BAR_NOT_COMPLETE_ASOF"
    try:
        o,h,l,c=[float(bar[k]) for k in ("open","high","low","close")]
        if not all(isfinite(k) for k in (o,h,l,c)) or l>min(o,c) or h<max(o,c):return "BAR_OHLC_INVALID"
    except (KeyError,ValueError,TypeError):return "BAR_FIELDS_MISSING"
    for method in ("PA","G"):
        record=(step.get("strategy_evaluations") or {}).get(method) or {}
        # An actual verified detector receipt may legitimately say no signal,
        # insufficient, or waiting. UNKNOWN and NOT_RUN aren't full replay.
        if record.get("status")!="COMPLETED":return method+"_STRATEGY_NOT_FULLY_EVALUATED"
        if record.get("outcome") not in {"NO_SIGNAL","INSUFFICIENT","SIGNAL","WAIT_CONFIRM","WAIT_RETEST","WAIT_ENTRY","ELIGIBLE","EVENTS_TRACKED"}:
            return method+"_OUTCOME_UNKNOWN"
        if not _at(record.get("as_of"),expected) or record.get("snapshot_id")!=step["snapshot_id"]:
            return method+"_EVIDENCE_ASOF_MISMATCH"
        if not _nonempty(record.get("evidence_id")) or record.get("all_events_enumerated") is not True:
            return method+"_EVENT_EVIDENCE_INCOMPLETE"
        expected_births=record.get("expected_birth_event_ids")
        if (not isinstance(expected_births,list) or any(not _nonempty(x) for x in expected_births)
                or len(set(expected_births))!=len(expected_births)):
            return method+"_EXPECTED_BIRTH_INVENTORY_MISSING_OR_INVALID"
    return None

def frozen_birth_binding(birth,step):
    """Hash the complete original birth and cutoff/source identity.

    This is an integrity commitment, not independent proof of the underlying
    structure or market data. The evidence producer must preserve the hash
    before replay; it must never be silently recomputed on load.
    """
    return _hash({"birth":{k:v for k,v in birth.items() if k!="frozen_birth_binding_sha256"},
                  "scope":{k:step.get(k) for k in ("instrument_id","timeframe","as_of","rules_hash",
                    "snapshot_id","source_signature","data_evidence_id","prefix_sha256")}})

def _birth_error(birth,step,envelope,expected,verified_prefixes):
    if not isinstance(birth,dict):return "BIRTH_RECORD_TYPE_INVALID"
    event=birth.get("event")
    if not isinstance(event,dict):return "EVENT_RECORD_TYPE_INVALID"
    if birth.get("frozen_evidence_verified") is not True:return "FROZEN_PLAN_UNVERIFIED"
    if not _nonempty(birth.get("frozen_snapshot_id")) or not _nonempty(birth.get("frozen_evidence_id")):
        return "HISTORICAL_FREEZE_RECEIPT_MISSING"
    if not _at(birth.get("event_snapshot_as_of"),expected) or not _at(event.get("signal_time"),expected):
        return "EVENT_BIRTH_NOT_AT_HISTORICAL_ASOF"
    if not _digest(birth.get("frozen_prefix_sha256")):
        return "HISTORICAL_FREEZE_PREFIX_MISSING"
    if event.get("instrument_id")!=envelope["instrument_id"] or event.get("timeframe")!=envelope["timeframe"]:
        return "EVENT_SCOPE_MISMATCH"
    if (not _nonempty(event.get("event_id")) or not isinstance(event.get("status"),str)
        or event.get("status") not in ACTIVE-{"UNKNOWN","PATH_UNKNOWN"} or type(event.get("version")) is not int or event["version"]!=1):
        return "EVENT_ID_STATE_OR_VERSION_INVALID"
    if (type(event.get("age")) is not int or event["age"]!=0 or not _at(event.get("last_bar_time"),expected)
        or event.get("actual_fill") is not None or event.get("actual_pnl") is not None
        or event.get("technical_only") is not True or event.get("history")!=[]
        or type(event.get("confirmed_age")) is not int or event["confirmed_age"]!=0):
        return "EVENT_NOT_FRESH_TECHNICAL_SCENARIO"
    if type(event.get("ttl")) is not int or event["ttl"]<=0 or str(event.get("direction")).upper() not in {"LONG","SHORT","UP","DOWN"}:
        return "EVENT_TTL_OR_DIRECTION_INVALID"
    try:
        confirmed=_dt(birth["zone_confirmed_at"]);frozen=_dt(birth["zone_frozen_at"])
        if confirmed>=expected or frozen>=expected or frozen<confirmed:return "ZONE_NOT_FROZEN_BEFORE_SIGNAL"
        if _dt(birth["frozen_snapshot_as_of"])>frozen:return "FROZEN_SNAPSHOT_AFTER_ZONE_FREEZE"
        if _dt(birth["target_evidence_as_of"])>expected:return "TARGET_USES_FUTURE_EVIDENCE"
    except (KeyError,ValueError,TypeError):return "ZONE_OR_TARGET_TIMESTAMP_MISSING"
    if not _nonempty(event.get("zone_id")) or not isinstance(event.get("frozen"),dict):return "PLAN_ZONE_MISSING"
    if not _nonempty(event.get("strategy")):return "EVENT_STRATEGY_UNKNOWN"
    method=_method(event.get("strategy"))
    if method is None:return "EVENT_STRATEGY_UNKNOWN"
    rec=step["strategy_evaluations"][method]
    if rec.get("outcome") in {"NO_SIGNAL","INSUFFICIENT"}:
        return "STRATEGY_EVENT_CONTRADICTS_OUTCOME"
    if birth.get("strategy_evidence_id")!=rec["evidence_id"]:
        return "EVENT_STRATEGY_EVIDENCE_MISMATCH"
    # Canonical identity must be derived from exact frozen event scope, not a
    # caller-supplied arbitrary token. A new geometry needs a new version.
    try:
        canonical=make_event(instrument=event["instrument_id"],timeframe=event["timeframe"],
            zone_id=event["zone_id"],strategy=event["strategy"],direction=event["direction"],
            signal_time=event["signal_time"],frozen=event["frozen"],ttl=event["ttl"],status=event["status"])
    except (ValueError,TypeError,KeyError,OverflowError):return "EVENT_CANONICAL_CONSTRUCTION_INVALID"
    if event["event_id"]!=canonical["event_id"]:return "EVENT_CANONICAL_ID_MISMATCH"
    if set(event)!=set(canonical):return "EVENT_UNEXPECTED_FIELDS"
    f=event["frozen"];prices={}
    for k in ("entry","stop","target"):
        v=f.get(k)
        if v is None:continue
        try:
            if isinstance(v,bool) or not isinstance(v,(int,float)) or not isfinite(v) or v<=0:return "FROZEN_PLAN_PRICE_INVALID"
        except (TypeError,ValueError,OverflowError):return "FROZEN_PLAN_PRICE_INVALID"
        prices[k]=v
    long=str(event["direction"]).upper() in {"LONG","UP"}
    if event["status"] in {"CONFIRMED","WAIT_ENTRY","ELIGIBLE"} and not {"stop","target"}<=set(prices):return "FROZEN_PLAN_BOUNDARIES_MISSING"
    if {"stop","target"}<=set(prices) and not (prices["stop"]<prices["target"] if long else prices["target"]<prices["stop"]):return "FROZEN_PLAN_PRICE_ORDER_INVALID"
    if len(prices)==3 and not (prices["stop"]<prices["entry"]<prices["target"] if long else prices["target"]<prices["entry"]<prices["stop"]):return "FROZEN_PLAN_PRICE_ORDER_INVALID"
    try:binding=frozen_birth_binding(birth,step)
    except (ValueError,TypeError):return "FROZEN_BIRTH_BINDING_INVALID"
    if birth.get("frozen_birth_binding_sha256")!=binding:return "FROZEN_BIRTH_BINDING_MISSING_OR_MISMATCH"
    # An integrity commitment supplied by the producer is not enough: resolve
    # exact frozen data prefix to a previously committed replay root or to the
    # explicit warmup end. Never accept a syntactically valid invented hash.
    if not _at(birth.get("frozen_snapshot_as_of"),frozen):return "FROZEN_SNAPSHOT_NOT_EXACT_FREEZE_CUTOFF"
    prior=verified_prefixes.get(frozen)
    if prior is None:return "FROZEN_DATA_PREFIX_NOT_PREVIOUSLY_VERIFIED"
    if (birth.get("frozen_prefix_sha256")!=prior["prefix_sha256"]
            or birth.get("frozen_data_snapshot_id")!=prior["snapshot_id"]
            or birth.get("frozen_data_evidence_id")!=prior["data_evidence_id"]
            or prior["source_signature"]!=step["source_signature"]):
        return "FROZEN_DATA_PREFIX_OR_SOURCE_BINDING_MISMATCH"
    return None

def _frozen_event_digest(event):
    return _hash({k:event.get(k) for k in ("event_id","version","instrument_id","timeframe","zone_id",
        "strategy","direction","signal_time","frozen","ttl","technical_only")})


def _frozen_event_error(event):
    if not isinstance(event,dict):return "EVENT_RECORD_TYPE_INVALID"
    if "historical_freeze" not in event:return None # legacy/manual event: separate caller verification
    freeze=event["historical_freeze"]
    if not isinstance(freeze,dict) or not freeze:return "FROZEN_EVENT_EVIDENCE_TYPE_INVALID"
    try:expected=_frozen_event_digest(event)
    except (ValueError,TypeError,OverflowError):return "FROZEN_EVENT_CONTENT_OR_VERSION_CHANGED"
    if not _digest(freeze.get("frozen_birth_binding_sha256")) or freeze.get("original_event_frozen_sha256")!=expected:
        return "FROZEN_EVENT_CONTENT_OR_VERSION_CHANGED"
    return None

def _transition_error(receipt,step,expected,event):
    error=_frozen_event_error(event)
    if error:return error
    if not isinstance(receipt,dict) or receipt.get("verified") is not True:return "TRANSITION_EVIDENCE_UNVERIFIED"
    if receipt.get("event_id")!=event["event_id"] or type(receipt.get("version")) is not int or receipt.get("version")!=event["version"]:
        return "TRANSITION_EVENT_VERSION_MISMATCH"
    if not _at(receipt.get("as_of"),expected) or receipt.get("snapshot_id")!=step["snapshot_id"]:
        return "TRANSITION_ASOF_OR_SNAPSHOT_MISMATCH"
    if not _nonempty(receipt.get("evidence_id")):return "TRANSITION_EVIDENCE_ID_MISSING"
    binding=(event.get("historical_freeze") or {}).get("frozen_birth_binding_sha256")
    if binding and receipt.get("frozen_birth_binding_sha256")!=binding:return "TRANSITION_FROZEN_BIRTH_BINDING_MISMATCH"
    flags=receipt.get("verified_flags")
    if not isinstance(flags,dict):return "TRANSITION_FLAGS_MISSING"
    allowed={"verified_sequence","resolve_previous_path","invalidated","entry_touch","verified_entry_path","quote_verified","strategy_confirmation_verified"}
    if set(flags)-allowed:return "TRANSITION_FLAG_OVERRIDE_FORBIDDEN"
    if "verified_sequence" in flags and flags["verified_sequence"] not in (None,"TARGET_FIRST","STOP_FIRST","ENTRY_FIRST"):
        return "TRANSITION_SEQUENCE_INVALID"
    if any(v not in (True,False,None) for k,v in flags.items() if k!="verified_sequence"):
        return "TRANSITION_FLAGS_NOT_EXPLICIT"
    return None

def replay_initial_30(envelope):
    """Consume a full 30-bar historical verified evidence envelope.

    Returns an immutable-ready receipt. Per-step verification is transactional:
    no changes to earlier frozen events if the current step is incomplete.
    No provider data or closed trade/return is generated.
    """
    payload_hash=_hash(envelope)
    output={"schema_version":SCHEMA,"evidence_sha256":payload_hash,"technical_only":True,
            "instrument_id":envelope.get("instrument_id"),"timeframe":envelope.get("timeframe"),
            "cutoff":envelope.get("cutoff"),"rules_hash":envelope.get("rules_hash"),
            "status":"NOT_RUN","attempted_evidence_count":len(envelope.get("steps") or []),
            "required_bars":MIN_REPLAY_BARS,"verified_replayed_bars":0,"events":[],"step_receipts":[],
            "gap":None,"reason":None}
    try:
        if envelope.get("schema_version")!=SCHEMA or not _nonempty(envelope.get("instrument_id")) or envelope.get("timeframe") not in {"D1","H4"} or not _nonempty(envelope.get("rules_hash")):
            raise ValueError("EVIDENCE_SCHEMA_OR_SCOPE_INVALID")
        cutoff=_dt(envelope["cutoff"])
        expected=_calendar(envelope,cutoff)
        if not _warmup(envelope,expected[0]):raise ValueError("WARMUP_NOT_VERIFIED_BEFORE_FIRST_BAR")
        by_end={}
        for step in envelope.get("steps") or []:
            end=_dt(step["as_of"])
            if end in by_end:raise ValueError("DUPLICATE_HISTORICAL_ASOF_RECEIPT")
            if end>cutoff:raise ValueError("FUTURE_EVIDENCE_NOT_ALLOWED")
            by_end[end]=step
    except (ValueError,TypeError,KeyError) as exc:
        output["reason"]=str(exc);return output
    active={};all_events={};verified_prefixes={}
    warmup=envelope.get("warmup_evidence") or {}
    # The exact warmup-end prefix can anchor a first-root birth only when its
    # actual source, evidence and snapshot binding is available.
    if (_at(warmup.get("as_of"),_dt(warmup["last_bar_end"]))
            and _digest(warmup.get("prefix_sha256")) and _nonempty(warmup.get("source_signature"))):
        verified_prefixes[_dt(warmup["as_of"])]=dict(prefix_sha256=warmup["prefix_sha256"],snapshot_id=warmup["snapshot_id"],
            data_evidence_id=warmup["evidence_id"],source_signature=warmup["source_signature"])
    prev_signature=warmup["source_signature"]
    for ts in expected:
        step=by_end.get(ts)
        error="MISSING_EXPECTED_BAR_RECEIPT" if step is None else _step_error(step,ts,envelope)
        if error is None and prev_signature is not None and step["source_signature"]!=prev_signature:
            error="SOURCE_SIGNATURE_CHANGED_REVERIFY_PRIOR_HISTORY"
        births=[];next_active=deepcopy(active);next_all=deepcopy(all_events)
        if error is None:
            receipts=step.get("active_event_transitions")
            if not isinstance(receipts,list):error="ACTIVE_TRANSITION_RECEIPTS_MISSING"
            elif any(not isinstance(r,dict) or not _nonempty(r.get("event_id")) for r in receipts):error="ACTIVE_TRANSITION_RECORD_TYPE_INVALID"
            elif len({r.get("event_id") for r in receipts})!=len(receipts):error="DUPLICATE_TRANSITION_RECEIPTS"
            else:
                transition_map={r.get("event_id"):r for r in receipts}
                if set(transition_map)!=set(active):error="ACTIVE_EVENT_RECEIPTS_INCOMPLETE_OR_EXTRA"
                for eid,event in active.items():
                    if error:break
                    err=_transition_error(transition_map[eid],step,ts,event)
                    if err:error=err;break
                    bar={**step["bar"],**transition_map[eid]["verified_flags"]}
                    advanced=advance_event(event,[bar])
                    if advanced.get("status") in {"UNKNOWN","PATH_UNKNOWN"}:
                        error="EVENT_PATH_OR_STATUS_UNRESOLVED";break
                    next_all[eid]=advanced
                    if advanced["status"] in TERMINAL:next_active.pop(eid,None)
                    else:next_active[eid]=advanced
        if error is None:
            if not isinstance(step.get("births"),list):error="BIRTH_ENUMERATION_MISSING"
            else:
                for birth in step["births"]:
                    err=_birth_error(birth,step,envelope,ts,verified_prefixes)
                    if err:error=err;break
                    event=birth["event"];eid=event["event_id"]
                    if eid in next_all:error="DUPLICATE_EVENT_ID";break
                    fresh=deepcopy(event);fresh["historical_freeze"]={k:birth.get(k) for k in
                        ("zone_confirmed_at","zone_frozen_at","target_evidence_as_of","frozen_snapshot_id","frozen_evidence_id","frozen_snapshot_as_of","frozen_prefix_sha256","frozen_data_snapshot_id","frozen_data_evidence_id","event_snapshot_as_of","strategy_evidence_id","frozen_birth_binding_sha256")}
                    fresh["historical_freeze"]["original_event_frozen_sha256"]=_frozen_event_digest(fresh)
                    births.append(eid);next_active[eid]=fresh;next_all[eid]=fresh
        if error is None:
            # Compare explicit producer inventory with actual accepted births.
            # The separate raw-slot binder must prove that the expected set
            # was independently enumerated; this consumer cannot infer it.
            for method in ("PA","G"):
                record=step["strategy_evaluations"][method]
                observed={eid for eid in births if _method(next_all[eid]["strategy"])==method}
                expected_ids=set(record["expected_birth_event_ids"])
                if observed!=expected_ids:
                    error=method+"_BIRTH_INVENTORY_MISMATCH";break
                if record["outcome"]=="SIGNAL" and not observed:
                    error=method+"_SIGNAL_WITHOUT_EVENT_BIRTH";break
                if record["outcome"] in {"NO_SIGNAL","INSUFFICIENT"} and observed:
                    error=method+"_NO_SIGNAL_CONTRADICTS_EVENT_BIRTH";break
                if record["outcome"] in {"WAIT_CONFIRM","WAIT_RETEST","WAIT_ENTRY","ELIGIBLE","EVENTS_TRACKED"} and not observed and not any(_method(v["strategy"])==method for v in active.values()):
                    error=method+"_ACTIVE_OUTCOME_WITHOUT_EVENT";break
        if error is not None:
            output["status"]="PARTIAL" if output["verified_replayed_bars"] else "NOT_RUN"
            output["reason"]="CAUSAL_CHAIN_INTERRUPTED"
            output["gap"]={"bar_end":ts.isoformat(),"reason":error,"downstream_status":"NOT_RUN",
                           "active_events_frozen":list(active)}
            output["step_receipts"].append({"as_of":ts.isoformat(),"status":"UNKNOWN","reason":error})
            break
        active=next_active;all_events=next_all;prev_signature=step["source_signature"]
        verified_prefixes[ts]={k:step[k] for k in ("prefix_sha256","snapshot_id","data_evidence_id","source_signature")}
        output["verified_replayed_bars"]+=1
        output["step_receipts"].append({"as_of":ts.isoformat(),"status":"COMPLETED","snapshot_id":step["snapshot_id"],
              "evidence_id":step["data_evidence_id"],"prefix_sha256":step["prefix_sha256"],"strategy_evidence_ids":{m:r["evidence_id"] for m,r in step["strategy_evaluations"].items()},
              "births":births,"active_event_count":len(active),"terminal_event_count":len(all_events)-len(active)})
    if output["verified_replayed_bars"]==MIN_REPLAY_BARS:
        output["status"]="COMPLETED";output["reason"]="30_VERIFIED_CAUSAL_COMPLETE_BARS"
    output["events"]=list(all_events.values())
    return output

def load_replay_evidence(path,expected_sha256):
    """Read only a named, explicitly hash-bound evidence file. Reject edited
    or substituted historical records. In no case read a current-zone file.
    """
    path=Path(path)
    record=json.loads(path.read_text(encoding="utf-8"))
    if _hash(record)!=expected_sha256:raise ValueError("REPLAY_EVIDENCE_HASH_MISMATCH")
    if record.get("schema_version")!=SCHEMA:raise ValueError("REPLAY_EVIDENCE_SCHEMA_MISMATCH")
    return record

def persist_replay_receipt(directory,envelope):
    """Append immutable evidence and result files bound by canonical SHA256.
    The envelope must already be authorized for local archival; it may contain
    only approved historical OHLC and derived evidence, never restricted data.
    No archive of unknown licensing or credentials is accepted.
    """
    if envelope.get("archival_allowed") is not True:raise ValueError("LOCAL_REPLAY_ARCHIVE_NOT_AUTHORIZED")
    result=replay_initial_30(envelope)
    target=Path(directory)/result["evidence_sha256"]
    target.mkdir(parents=True,exist_ok=False)
    for name,data in (("evidence.json",envelope),("replay_receipt.json",result)):
        with (target/name).open("x",encoding="utf-8") as f:f.write(_canonical(data)+"\n")
    return {"status":result["status"],"evidence_sha256":result["evidence_sha256"],"archive":str(target),"receipt":result}


def recover_existing_event(event, calendar_evidence=None, step_receipts=(), *, rules_hash):
    """Resume one existing frozen event only over new verified expected bars.

    A verified holiday/no-new-bar is not an unknown market gap. It preserves
    event age/status/history exactly and emits explicit NO_NEW_COMPLETE_BAR;
    absent calendar evidence is UNKNOWN, never assumed a holiday.
    """
    original=deepcopy(event)
    result={"status":"UNKNOWN","reason":None,"event":original,"processed_new_bars":0,
            "existing_event_id":original.get("event_id") if isinstance(original,dict) else None}
    frozen_error=_frozen_event_error(original)
    if frozen_error:
        result["reason"]=frozen_error;return result
    if not isinstance(original.get("status"),str) or original["status"] not in ACTIVE|TERMINAL:
        result["reason"]="EVENT_STATE_INVALID";return result
    if original.get("status") in TERMINAL:
        result.update(status="UNCHANGED",reason="TERMINAL_EVENT_NOT_REOPENED");return result
    cal=calendar_evidence or {}
    try:
        last=_dt(original["last_bar_time"]);cutoff=_dt(cal["as_of"])
        if cutoff<last or cal.get("verified") is not True or cal.get("latest_expected_complete_verified") is not True or not _nonempty(cal.get("calendar_id")) or not _nonempty(cal.get("source_id")):
            raise ValueError("CALENDAR_EVIDENCE_UNVERIFIED")
        if cal.get("instrument_id")!=original.get("instrument_id") or cal.get("timeframe")!=original.get("timeframe"):
            raise ValueError("CALENDAR_SCOPE_MISMATCH")
        if not _at(cal.get("from_exclusive"),last):
            raise ValueError("CALENDAR_MUST_START_FROM_LAST_VERIFIED_BAR")
        ends=[_dt(x) for x in cal["expected_bar_ends"]]
        if ends!=sorted(set(ends)) or any(not(last<x<=cutoff) for x in ends):
            raise ValueError("CALENDAR_NEW_BAR_TIMES_INVALID")
    except (ValueError,KeyError,TypeError) as exc:
        result["reason"]=str(exc);return result
    if not ends:
        result.update(status="UNCHANGED",reason="NO_NEW_COMPLETE_BAR_VERIFIED")
        return result
    by_end={}
    for s in step_receipts:
        try:end=_dt(s["as_of"])
        except (ValueError,KeyError,TypeError):
            result["reason"]="INVALID_TRANSITION_RECEIPT_TIME";return result
        if end in by_end:
            result["reason"]="DUPLICATE_TRANSITION_RECEIPT";return result
        if end>cutoff:
            result["reason"]="FUTURE_TRANSITION_RECEIPT";return result
        by_end[end]=s
    current=original;prior_signature=cal.get("prior_source_signature")
    for ts in ends:
        step=by_end.get(ts)
        error=None
        if not step:error="MISSING_EXPECTED_NEW_BAR_RECEIPT"
        elif step.get("rules_hash")!=rules_hash or step.get("instrument_id")!=original.get("instrument_id") or step.get("timeframe")!=original.get("timeframe"):
            error="NEW_BAR_RULE_OR_SCOPE_MISMATCH"
        elif any(step.get(k) is not True for k in ("data_approved","continuity_verified","prefix_only","latest_at_that_asof_verified")) or not _digest(step.get("prefix_sha256")):
            error="NEW_BAR_UNVERIFIED"
        elif not _nonempty(step.get("snapshot_id")) or not _nonempty(step.get("source_signature")) or not _nonempty(step.get("data_evidence_id")):
            error="NEW_BAR_PROVENANCE_MISSING"
        elif prior_signature is not None and step.get("source_signature")!=prior_signature:
            error="SOURCE_REVISED_OR_SWITCHED_REPLAY_REQUIRED"
        elif not _at((step.get("bar") or {}).get("bar_end"),ts) or (step.get("bar") or {}).get("is_closed") not in (1,True):
            error="NEW_BAR_NOT_COMPLETE"
        else:
            receipts=step.get("active_event_transitions",[])
            matching=[x for x in receipts if isinstance(x,dict) and x.get("event_id")==current.get("event_id")] if isinstance(receipts,list) else []
            error="MISSING_OR_DUPLICATE_EVENT_TRANSITION" if len(matching)!=1 else _transition_error(matching[0],step,ts,current)
            if error is None:
                next_event=advance_event(current,[{**step["bar"],**matching[0]["verified_flags"]}])
                if next_event.get("status") in {"UNKNOWN","PATH_UNKNOWN"}:error="EVENT_PATH_OR_STATUS_UNRESOLVED"
                else:current=next_event
        if error:
            result.update(status="PARTIAL" if result["processed_new_bars"] else "UNKNOWN",
                          reason=error,event=current,first_missing_bar=ts.isoformat())
            return result
        prior_signature=step["source_signature"];result["processed_new_bars"]+=1
        if current["status"] in TERMINAL:break
    result.update(status="COMPLETED",reason="VERIFIED_NEW_COMPLETE_BAR_REPLAY",event=current)
    return result
