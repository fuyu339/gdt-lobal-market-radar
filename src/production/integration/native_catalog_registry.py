"""Actual-clock continuity transport between individually reviewed catalog roots.

The existing formal-reviewed-prefix registry scope includes the market cutoff.
Its numeric version IDs cannot establish an episode's first recognition across
cutoffs. Record the same authenticated *exact* singleton-cluster geometry in a
stable execution/rules scope, at actual capture time, with the original
snapshot and prefix commitment. This records candidates, not formal approval.
It cannot backdate historic possession or cure a missing observation.

Every consuming read independently resolves the original actual-clock catalog
and the native candidate registry. No injected "verified" flags/hashes are
accepted as a replacement for either. Do not export this private registry.
"""
from __future__ import annotations
from dataclasses import asdict
from typing import Mapping
from collections import Counter
import sqlite3,json,math
import pandas as pd
from src.production.structure import record_cluster_versions
from src.production.structure.registry import (
    ZoneRegistry, candidate_prefix_commitment, _independent_tests, _stamp,
)
from .historical_inventory import (
    authenticate_cutoff_catalog, authenticate_historical_catalogs,
    _check_str, _digest, _iso, _utc, _data_errors, _calendar_error,
)

SCHEMA = "NATIVE_AUTHENTICATED_CATALOG_CONTINUITY_V1"


def native_catalog_scope(instrument_id, timeframe, rules_hash):
    if not _check_str(instrument_id) or timeframe not in {"D1", "H4"} or not _check_str(rules_hash):
        raise ValueError("NATIVE_REGISTRY_SCOPE_INVALID")
    # Snapshot identity changes across actual observations. The referenced
    # original snapshot and data digests are separately committed per batch.
    # Different instruments, execution periods or rules cannot share history.
    return "native-reviewed-catalog:" + _digest([instrument_id,timeframe,rules_hash])


def _blocked(reason, **kwargs):
    return {"status":"BLOCKED","native_observation_verified":False,
            "formal_eligible":False,"native_formal_lifecycle":"NOT_RUN","reason":reason,**kwargs}


def _original_binding(auth, catalog, snapshot):
    return {"schema":SCHEMA,"instrument_id":catalog.instrument_id,"timeframe":catalog.timeframe,
            "rules_hash":catalog.rules_hash,"market_as_of":_iso(catalog.as_of),
            "catalog_sha256":auth["catalog_sha256"],"snapshot_id":catalog.snapshot_id,
            "snapshot_proof_id":auth["snapshot_proof_id"],
            "original_registry_batch_id":auth["registry_batch_id"],
            "original_registry_scope":json.loads(snapshot.proof_manifest)["registry_scope"],
            "original_registry_known_at":auth["registry_known_at"],
            "snapshot_decision_at":auth["snapshot_decision_at"]}


def _cluster_material(snapshot, known):
    # Existing narrow FormalSnapshot signer proves these are exact singleton
    # clusters. Never generalize to unreviewed merges or substitute a current
    # candidate universe.
    groups=tuple((z,) for z in snapshot.zones)
    clustered={"status":"CANDIDATE_GEOMETRY_ONLY","clusters":groups,"rejected":()}
    candidates=record_cluster_versions(clustered,known)
    mapping={v.constituent_ids[0]:v.zone_id for v in candidates.values()}
    if len(mapping)!=len(groups) or set(mapping)!={z.zone_id for z in snapshot.zones}:
        raise ValueError("NATIVE_REGISTRY_CLUSTER_ID_COLLISION")
    links={mapping[z.zone_id]:mapping[z.parent_zone_id] for z in snapshot.zones if z.parent_zone_id}
    return clustered, candidates, mapping, links


def _tick_component(frames,catalog,asset):
    """A captured approved-prefix tick input, not an execution/quote proof.

    Legacy historical_prefix_digests do not cover tick_size. Commit it
    explicitly at the actual native observation boundary, not later as a
    caller-supplied parameter. No variable-tick history is silently collapsed
    to the current tick or used for a formal fill.
    """
    if (asset.get("special_data") or {}).get("tick_size_verified") is not True:
        return {"status":"APPROVED_TICK_METADATA_UNVERIFIED"}
    if (asset.get("data_checks") or {}).get("special_fields") is not True:
        return {"status":"APPROVED_TICK_METADATA_UNVERIFIED"}
    f=frames[catalog.timeframe].loc[frames[catalog.timeframe].index<=_utc(catalog.as_of)]
    if "tick_size" not in f or f.empty:
        return {"status":"APPROVED_PREFIX_TICK_FIELD_MISSING"}
    try:
        values=[float(x) for x in f.tick_size]
        if any(isinstance(x,bool) for x in f.tick_size) or not all(math.isfinite(x) and x>0 for x in values):
            raise ValueError("invalid tick")
        if len(set(values))!=1:return {"status":"VARIABLE_TICK_PREFIX_NOT_SUPPORTED"}
        source=(asset.get("periods") or {}).get(catalog.timeframe,{}).get("source_id")
        if not _check_str(source) or not f.source_id.eq(source).all():
            return {"status":"APPROVED_PREFIX_TICK_SOURCE_MISMATCH"}
        return {"status":"EXPLICIT_APPROVED_PREFIX_TICK_CAPTURED","tick_size":values[0],
                "source_id":source,"scope_count":len(values),
                "tick_series_sha256":_digest([[_iso(t),v.hex()] for t,v in zip(f.index,values)]),
                "actual_execution_tick_quote_review":"NOT_RUN"}
    except (ValueError,TypeError,OverflowError):
        return {"status":"APPROVED_PREFIX_TICK_VALUE_INVALID"}


def _commitment(frames, catalog, snapshot, known, auth, asset):
    commitment=candidate_prefix_commitment(frames,catalog.as_of,known,catalog.timeframe,
                                           snapshot_id=catalog.snapshot_id)
    commitment["authenticated_native_catalog"]=_original_binding(auth,catalog,snapshot)
    commitment["technical_tick_component"]=_tick_component(frames,catalog,asset)
    return commitment


def _verify_native_batch(batch, *, registry, scope, frames, catalog, snapshot, auth, deadline, asset):
    """Recompute registry material/commitment against this original snapshot.
    
    Candidate registry contents are integrity checked by as_of/get_version.
    The semantic catalog comparison additionally rejects a self-rehashed batch
    referring to another original reviewed snapshot or parent.
    """
    if not isinstance(batch,dict):
        return _blocked("NATIVE_REGISTRY_OBSERVATION_NOT_KNOWN_BY_DEADLINE")
    known=_utc(batch.get("known_at")); bound=_utc(deadline); original=_utc(auth["registry_known_at"])
    if None in (known,bound,original) or not original<=known<=bound:
        return _blocked("NATIVE_REGISTRY_OBSERVATION_CLOCK_INVALID")
    expected=_commitment(frames,catalog,snapshot,known,auth,asset)
    if batch.get("prefix_commitment")!=expected:
        return _blocked("NATIVE_REGISTRY_EXACT_CATALOG_OR_PREFIX_MISMATCH")
    _, candidates, mapping, links=_cluster_material(snapshot,known)
    rows={z["zone_id"]:z for z in batch["zones"]}
    if len(rows)!=len(batch["zones"]) or set(rows)!=set(candidates):
        return _blocked("NATIVE_REGISTRY_EXACT_MEMBERSHIP_MISMATCH")
    by_struct={z.zone_id:z for z in snapshot.zones}
    for structural_id,native_id in mapping.items():
        z=by_struct[structural_id];c=candidates[native_id];r=rows[native_id]
        p=links.get(native_id)
        tests=_independent_tests((z,),_stamp(known))
        if (r.get("timeframe")!=c.timeframe or r.get("kind")!=c.kind
                or r.get("zone_lower")!=c.zone_lower or r.get("zone_upper")!=c.zone_upper
                or r.get("constituent_ids")!=list(c.constituent_ids)
                or r.get("evidence_ids")!=list(c.evidence_ids)
                or r.get("method_candidates")!=list(c.method_candidates)
                or r.get("independent_tests")!=tests
                or r.get("independent_test_lower_bound")!=len(tests)
                or r.get("parent_zone_id")!=p
                or r.get("parent_zone_version")!=(rows[p]["zone_version"] if p else None)
                or registry.get_version(scope,native_id,r["zone_version"],known)!=r):
            return _blocked("NATIVE_REGISTRY_EXACT_ZONE_VERSION_OR_PARENT_MISMATCH")
    versions={}
    for item in catalog.zones:
        zid=item.zone.zone_id; p=mapping[item.parent.zone_id];r=rows[mapping[zid]]
        # Source zone version + exact full candidate/parent material are
        # separately committed. Native registry increments are NOT assumed to
        # modify original strategy event identity or to reset a failed touch.
        versions[zid]={"native_zone_id":r["zone_id"],"native_zone_version":r["zone_version"],
                       "native_first_known_at":r["first_known_at"],"native_version_known_at":r["version_known_at"],
                       "native_parent_id":p,"native_parent_version":rows[p]["zone_version"],
                       "source_zone_version":item.zone.zone_version,
                       "source_version_material_sha256":_digest({"zone":asdict(item.zone),
                            "parent":asdict(item.parent),"linked_parent_id":item.linked_parent_id,
                            "link_verified":item.link_verified}),
                       "source_zone_freeze_proof_id":item.freeze_proof_id}
    result={"status":"NATIVE_CATALOG_CANDIDATE_OBSERVATION_VERIFIED","native_observation_verified":True,
            "formal_eligible":False,"native_formal_lifecycle":"NOT_RUN","stable_scope":scope,
            "original_binding":expected["authenticated_native_catalog"],"native_batch_id":batch["batch_id"],
            "native_recorded_at":_iso(known),"market_as_of":_iso(catalog.as_of),
            "prefix_commitment_sha256":_digest(expected),"eligible_candidate_versions":versions,
            "technical_tick_component":expected["technical_tick_component"],
            "registry_zone_count":len(rows)}
    return {**result,"native_observation_sha256":_digest(result)}


def read_native_catalog_observation(registry, catalog, clock, frames, asset, *,
                                    snapshot_id, timeframe, market_as_of, latest_decision_at,rules_hash):
    """Resolve only the native observation actually persisted by the deadline.

    Returns BLOCKED after late recovery, chronological omission or any original
    proof mismatch, even if today's geometry could be recomputed.
    """
    try:
        if not isinstance(registry,ZoneRegistry):return _blocked("NATIVE_REGISTRY_REQUIRED")
        auth=authenticate_cutoff_catalog(catalog,clock,frames,asset,snapshot_id=snapshot_id,
            timeframe=timeframe,market_as_of=market_as_of,latest_decision_at=latest_decision_at,rules_hash=rules_hash)
        if auth.get("catalog_binding_verified") is not True:
            return _blocked("ORIGINAL_CATALOG_AUTHENTICATION_FAILED",original_reason=auth.get("reason"))
        scope=native_catalog_scope(asset.get("instrument_id"),timeframe,rules_hash)
        batch=registry.as_of(scope,latest_decision_at)
        return _verify_native_batch(batch,registry=registry,scope=scope,frames=frames,catalog=catalog,
                                    snapshot=clock.snapshot,auth=auth,deadline=latest_decision_at,asset=asset)
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,sqlite3.Error) as e:
        return _blocked("NATIVE_REGISTRY_READ_CONTRACT_INVALID:"+type(e).__name__)


def capture_current_native_catalog(registry,catalog,clock,frames,asset,*,snapshot_id,timeframe,rules_hash):
    """Append one actually authenticated observation at *current* clock only.

    No caller-supplied known_at is supported. A backdated market root can be
    observed at the actual present time, but can never become historical
    possession proof. Repeated identical capture is idempotent; a conflicting
    or older market root is not a new episode or a revision to earlier state.
    """
    try:
        if not isinstance(registry,ZoneRegistry):return _blocked("NATIVE_REGISTRY_REQUIRED")
        now=pd.Timestamp.now(tz="UTC")
        market=_utc(catalog.as_of)
        auth=authenticate_cutoff_catalog(catalog,clock,frames,asset,snapshot_id=snapshot_id,
            timeframe=timeframe,market_as_of=market,latest_decision_at=now,rules_hash=rules_hash)
        if auth.get("catalog_binding_verified") is not True:
            return _blocked("ORIGINAL_CATALOG_AUTHENTICATION_FAILED",original_reason=auth.get("reason"))
        scope=native_catalog_scope(asset.get("instrument_id"),timeframe,rules_hash)
        previous=registry.as_of(scope,now)
        if previous:
            old=previous.get("prefix_commitment") or {};old_binding=old.get("authenticated_native_catalog") or {}
            old_market=_utc(old_binding.get("market_as_of"))
            if old_market is None or old_binding.get("schema")!=SCHEMA:
                return _blocked("EXISTING_NATIVE_SCOPE_UNVERIFIED")
            if old_market>market:return _blocked("NATIVE_MARKET_ROOT_REGRESSION")
            if old_market==market:
                if old_binding!=_original_binding(auth,catalog,clock.snapshot):
                    return _blocked("NATIVE_MARKET_ROOT_CONFLICT_NO_REWRITE")
                result=_verify_native_batch(previous,registry=registry,scope=scope,frames=frames,catalog=catalog,
                              snapshot=clock.snapshot,auth=auth,deadline=now,asset=asset)
                return {**result,"idempotent_existing_observation":True}
        # Actual append timestamp sampled after independent authentication,
        # never before the source catalog was checked.
        known=pd.Timestamp.now(tz="UTC")
        clustered,_,_,links=_cluster_material(clock.snapshot,known)
        batch=registry.append_native_catalog(scope,clustered,parent_links=links,
                       commitment_builder=lambda actual_known:_commitment(frames,catalog,clock.snapshot,actual_known,auth,asset))
        result=_verify_native_batch(batch,registry=registry,scope=scope,frames=frames,catalog=catalog,
                           snapshot=clock.snapshot,auth=auth,deadline=pd.Timestamp.now(tz="UTC"),asset=asset)
        return {**result,"idempotent_existing_observation":False}
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,sqlite3.Error) as e:
        return _blocked("NATIVE_REGISTRY_CAPTURE_CONTRACT_INVALID:"+type(e).__name__)


def authenticate_native_historical_catalogs(registry,frames,asset,*,snapshot_id,cutoff,rules_hash,
                                            catalogs,catalog_clocks):
    """All 32 independent actual-clock roots, no late native registration.

    A partial result is informative but cannot support native replay. No
    original runtime or lifecycle acceptance flag is set here.
    """
    native_clocks=catalog_clocks if isinstance(catalog_clocks,Mapping) else {}
    auth=authenticate_historical_catalogs(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,
                         rules_hash=rules_hash,catalogs=catalogs,catalog_clocks=native_clocks)
    return _read_native_map_from_fresh_original_auth(registry,frames,asset,cutoff,rules_hash,catalogs,native_clocks,auth)


def _read_native_map_from_fresh_original_auth(registry,frames,asset,cutoff,rules_hash,catalogs,native_clocks,auth):
    # Internal only, used immediately after own original-auth execution.
    # Do not expose a public entry accepting a purported authenticated map.
    result={"status":"BLOCKED","native_catalog_map_verified":False,"formal_eligible":False,
            "native_formal_lifecycle":"NOT_RUN","required_catalog_count":0,"verified_native_count":0,
            "observations":[],"reasons":[]}
    result["required_catalog_count"]=auth.get("required_catalog_count",0)
    result["original_catalog_authentication"]=auth
    c=_utc(cutoff); now=pd.Timestamp.now(tz="UTC")
    bindings={(b["scope"]["timeframe"],b["scope"]["market_as_of"]):b for b in auth.get("bindings",[])}
    readiness=[]
    for root in auth.get("root_readiness",[]):
        tf=root["timeframe"];market=root["market_as_of"];deadline=root["consuming_deadline"]
        k=tf,market; binding=bindings.get(k); obs=None
        row={**root,"native_by_deadline_verified":False,"native_reason":None,
             "currently_authenticated_original_only":False,"currently_verified_late_native":False}
        if binding is not None:
            try:
                if not isinstance(registry,ZoneRegistry):obs=_blocked("NATIVE_REGISTRY_REQUIRED")
                else:
                    scope=native_catalog_scope(asset.get("instrument_id"),tf,rules_hash)
                    # As in the original gate, select the actual known-time
                    # batch by the original historical consuming deadline.
                    obs=_verify_native_batch(registry.as_of(scope,deadline),registry=registry,scope=scope,
                        frames=frames,catalog=catalogs[k],snapshot=native_clocks[k].snapshot,
                        auth=binding,deadline=deadline,asset=asset)
            except (ValueError,TypeError,KeyError,IndexError,AttributeError,sqlite3.Error) as exc:
                obs=_blocked("NATIVE_REGISTRY_READ_CONTRACT_INVALID:"+type(exc).__name__)
            if obs.get("native_observation_verified") is True:
                result["observations"].append(obs)
                row.update(native_by_deadline_verified=True,native_recorded_at=obs["native_recorded_at"],
                           native_observation_sha256=obs["native_observation_sha256"],
                           readiness_state="VERIFIED_BY_ORIGINAL_DEADLINE")
            else:
                row["native_reason"]=obs["reason"]
                result["reasons"].append(tf+"@"+market+":"+obs["reason"])
        # Late proof is useful for planning future captures, never a replacement
        # for a missing historical observation. Only independently re-authenticate
        # an extant catalog whose supplied actual clock is after the old deadline.
        current=binding
        try:
            old_deadline=_utc(deadline)
            if (current is None and k in catalogs and k in native_clocks and old_deadline is not None and
                _utc(getattr(native_clocks[k],"decision_at",None)) is not None and
                old_deadline<_utc(native_clocks[k].decision_at)<=now):
                newer=authenticate_cutoff_catalog(catalogs[k],native_clocks[k],frames,asset,
                    snapshot_id=auth["scope"]["snapshot_id"],timeframe=tf,market_as_of=market,
                    latest_decision_at=now,rules_hash=rules_hash)
                if newer.get("catalog_binding_verified") is True:
                    current=newer
                    row.update(currently_authenticated_original_only=True,
                        current_original_registry_known_at=newer["registry_known_at"],
                        current_original_consumption_at=newer["catalog_consumption_decision_at"])
            if current is not None and not row["native_by_deadline_verified"] and isinstance(registry,ZoneRegistry):
                scope=native_catalog_scope(asset.get("instrument_id"),tf,rules_hash)
                candidate=registry.native_catalog_batch_for_market_root(scope,market,now)
                if candidate is not None:
                    later=_verify_native_batch(candidate,registry=registry,scope=scope,frames=frames,
                        catalog=catalogs[k],snapshot=native_clocks[k].snapshot,auth=current,deadline=now,asset=asset)
                    if later.get("native_observation_verified") is True:
                        row.update(current_native_recorded_at=later["native_recorded_at"],
                            currently_verified_late_native=_utc(later["native_recorded_at"])>old_deadline)
        except (ValueError,TypeError,KeyError,IndexError,AttributeError,sqlite3.Error) as exc:
            row["late_probe_reason"]="CURRENT_ROOT_DIAGNOSTIC_READ_BLOCKED:"+type(exc).__name__
        if not row["native_by_deadline_verified"]:
            if row["currently_authenticated_original_only"]:
                row["readiness_state"]="ORIGINAL_CATALOG_AUTHENTICATED_CURRENTLY_NOT_BY_DEADLINE"
            elif row["currently_verified_late_native"]:
                row["readiness_state"]="NATIVE_OBSERVATION_VERIFIED_CURRENTLY_NOT_BY_DEADLINE"
            elif binding is not None:row["readiness_state"]="ORIGINAL_VERIFIED_NATIVE_UNRESOLVED"
            elif not root["catalog_present"] or not root["clock_present"]:row["readiness_state"]="ORIGINAL_CATALOG_OR_CLOCK_MISSING"
            else:row["readiness_state"]="ORIGINAL_CATALOG_AUTHENTICATION_UNRESOLVED"
        readiness.append(row)
    # Legacy/malformed internal envelopes cannot silently establish coverage.
    if len(readiness)!=result["required_catalog_count"]:
        result["reasons"].append("NATIVE_ROOT_READINESS_EXACT_SCOPE_MISSING")
    result["verified_native_count"]=len(result["observations"])
    if auth.get("catalog_map_verified") is not True:
        result["reasons"].append("ORIGINAL_HISTORICAL_CATALOG_MAP_UNVERIFIED")
    if c is None or not result["required_catalog_count"] or result["verified_native_count"]!=result["required_catalog_count"]:
        result["reasons"].append("NATIVE_EXACT_REQUIRED_OBSERVATION_SCOPE_UNVERIFIED")
    if not result["reasons"]:
        result["status"]="NATIVE_ACTUAL_OBSERVATION_MAP_VERIFIED"
        result["native_catalog_map_verified"]=True
    result["native_observations_sha256"]=_digest(result["observations"])
    result["root_readiness"]=readiness
    result["root_readiness_sha256"]=_digest(readiness)
    result["root_readiness_counts"]=dict(Counter(row["readiness_state"] for row in readiness))
    result["root_timing_budget_counts"]={"zero":sum(row["time_budget_seconds"]==0 for row in readiness),
        "positive":sum(row["time_budget_seconds"]>0 for row in readiness),
        "next_start_zero":sum(row["deadline_kind"]=="NEXT_BAR_START" and row["time_budget_seconds"]==0 for row in readiness),
        "next_start_positive":sum(row["deadline_kind"]=="NEXT_BAR_START" and row["time_budget_seconds"]>0 for row in readiness)}
    return result


def capture_latest_native_catalogs(registry,frames,asset,*,snapshot_id,review_as_of,rules_hash,
                                  calendars,catalogs,catalog_clocks):
    """Forward-capture exactly the latest supplied reviewed root per period.

    Explicit mutation seam for an owner-private runner; never called by the
    read-only report. Preflight all roots, including the exact existing data
    and calendar boundary, before any append. Each actual append is atomic,
    but multi-period capture is not all-or-nothing: report partial failure.
    Caller cannot submit a historical list or a nominated registry clock.
    A review cutoff is a source/calendar bound, not an append clock.
    """
    out={"status":"BLOCKED","lane":"ACTUAL_CURRENT_NATIVE_CAPTURE_ONLY","formal_eligible":False,
         "native_formal_lifecycle":"NOT_RUN","captured_observations":[],"reasons":[]}
    try:
        now=pd.Timestamp.now(tz="UTC"); review=_utc(review_as_of)
        if (not isinstance(registry,ZoneRegistry) or review is None or review>now or
                not _check_str(rules_hash) or not all(isinstance(x,Mapping) for x in (calendars,catalogs,catalog_clocks))):
            return {**out,"reasons":["LATEST_NATIVE_CAPTURE_SCOPE_INVALID"]}
        errors=_data_errors(frames,asset,snapshot_id,review)
        if errors:return {**out,"reasons":errors}
        required={}
        for tf in sorted(set(asset["required_execution"])):
            f=frames[tf]; e=_calendar_error(calendars.get(tf),tf,review,asset,f)
            if e:errors.append(tf+":"+e)
            required[(tf,_iso(f.index[-1]))]=tf
        if set(catalogs)!=set(required) or set(catalog_clocks)!=set(required):
            errors.append("LATEST_NATIVE_CAPTURE_EXACT_ROOT_SCOPE_REQUIRED")
        if errors:return {**out,"reasons":errors}
        for k,tf in required.items():
            a=authenticate_cutoff_catalog(catalogs[k],catalog_clocks[k],frames,asset,snapshot_id=snapshot_id,
                timeframe=tf,market_as_of=k[1],latest_decision_at=review,rules_hash=rules_hash)
            if a.get("catalog_binding_verified") is not True:errors.append(tf+":"+a["reason"])
        if errors:return {**out,"reasons":errors}
        for k,tf in required.items():
            r=capture_current_native_catalog(registry,catalogs[k],catalog_clocks[k],frames,asset,
                snapshot_id=snapshot_id,timeframe=tf,rules_hash=rules_hash)
            if r.get("native_observation_verified") is True:
                # No geometry/price from this mutation seam.
                out["captured_observations"].append({"timeframe":tf,"market_as_of":r["market_as_of"],
                    "native_recorded_at":r["native_recorded_at"],"native_batch_id":r["native_batch_id"],
                    "native_observation_sha256":r["native_observation_sha256"],
                    "idempotent_existing_observation":r["idempotent_existing_observation"]})
            else:out["reasons"].append(tf+":"+r["reason"])
        out["required_period_count"]=len(required)
        out["captured_period_count"]=len(out["captured_observations"])
        out["review_as_of"]=_iso(review)
        out["status"]=("CURRENT_NATIVE_LATEST_ROOTS_RECORDED" if not out["reasons"] else
                       "PARTIAL_CURRENT_NATIVE_CAPTURE" if out["captured_observations"] else "BLOCKED")
        return out
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,sqlite3.Error) as exc:
        out["reasons"].append("LATEST_NATIVE_CAPTURE_CONTRACT_INVALID:"+type(exc).__name__)
        if out["captured_observations"]:out["status"]="PARTIAL_CURRENT_NATIVE_CAPTURE"
        return out
