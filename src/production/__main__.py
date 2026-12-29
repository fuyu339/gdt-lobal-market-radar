"""Run the formal v4.2 production core report. Never execute a trade.

python -m src.production --manifest data/manifests/production_scan.json --db data/production_market.sqlite --output data/private_reports/production
"""
from __future__ import annotations
import argparse,hashlib,json,math
from datetime import datetime,timezone
from pathlib import Path
import sqlite3
from contextlib import closing
from zoneinfo import ZoneInfo
from dataclasses import asdict,is_dataclass
import pandas as pd
from src.production.decisions import combine_asset, rank_boards,QUALITY
from src.production.lifecycle import compare_reports
from src.production.lifecycle.recovery import recover_existing_event
from src.production.integration.runner import revision_audit,orchestrate_verified_asset
from src.production.reporting import archive_report,status_statistics
from src.production.macro import historical_change,currency_strength,yield_curve_spread

ROOT=Path(__file__).resolve().parents[2]

def clean(value):
    if is_dataclass(value):return clean(asdict(value))
    if isinstance(value,dict):return {str(k):clean(v) for k,v in value.items()}
    if isinstance(value,(list,tuple,set)):return [clean(v) for v in value]
    if isinstance(value,float) and not math.isfinite(value):return None
    if hasattr(value,"isoformat"):return value.isoformat()
    if hasattr(value,"item"):
        try:return clean(value.item())
        except Exception:return None
    return value

def rule_hash():
    h=hashlib.sha256()
    for p in sorted([*ROOT.joinpath("config").glob("production*.json"),*ROOT.joinpath("src/production").rglob("*.py")]):
        h.update(str(p.relative_to(ROOT)).encode());h.update(p.read_bytes())
    original=ROOT/"docs/specifications/v4.2-production-original.txt"
    h.update(original.read_bytes())
    return h.hexdigest()

def _previous(output,explicit):
    path=Path(explicit) if explicit else None
    if path is None:
        pointer=Path(output)/"latest.json"
        if pointer.exists():
            path=Path(json.loads(pointer.read_text(encoding="utf-8"))["report_json"])
    if path and path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return None

def _frame(rows):
    if not rows:return None
    f=pd.DataFrame(rows)
    if not {"bar_end","open","high","low","close","is_closed"}.issubset(f.columns):raise ValueError("approved source missing explicit OHLC/time/closed")
    f.index=pd.to_datetime(f.bar_end,utc=True,errors="raise")
    if not f.index.is_monotonic_increasing or not f.index.is_unique or not f.is_closed.isin([1,True]).all():
        raise ValueError("approved source timestamp or completed bars invalid")
    return f

def current_structural_receipt_ok(formal_structure,frames,asset,snapshot_id,decision_cutoff):
    """Validate the *current* real structural receipt on its actual clock.

    Prefix end is the market clock, not the report decision. A historical
    replay produced later is never evidence already available at an earlier
    real report. Rehash availability and current prefix to reject stale or
    substituted receipts, even when OHLC values happen to match.
    """
    from src.production.structure.formal_replay import FormalSnapshot,_approved_prefix,_availability_digests
    from src.production.integration.pa_adapter import historical_prefix_digests
    try:
        if not (isinstance(formal_structure,FormalSnapshot)
                and formal_structure.status=="VERIFIED_HORIZONTAL_CASE"
                and formal_structure.structure_verified is True
                and formal_structure.proof_bound() and formal_structure.registry_batch_id
                and formal_structure.instrument_id==asset.get("instrument_id")
                and formal_structure.snapshot_id==snapshot_id
                and formal_structure.execution_timeframe in asset.get("required_execution",[])):return False
        market=pd.Timestamp(formal_structure.as_of).tz_convert("UTC")
        deadline=pd.Timestamp(formal_structure.decision_at).tz_convert("UTC")
        known=pd.Timestamp(formal_structure.registry_known_at).tz_convert("UTC")
        cutoff=pd.Timestamp(decision_cutoff).tz_convert("UTC")
        if not market<=deadline<=known<=cutoff<=pd.Timestamp.now(tz="UTC"):return False
        allowed,errors=_approved_prefix(frames,asset,market,formal_structure.execution_timeframe,
            decision_at=deadline if formal_structure.clock_scope=="EXPLICIT_DECISION_DEADLINE" else None)
        if errors or dict(formal_structure.prefix_digests)!=historical_prefix_digests(allowed,market):return False
        if dict(formal_structure.availability_digests)!=_availability_digests(allowed,market,deadline):return False
        # No newer completed bar has appeared in any required period when
        # current evidence is consumed.
        return dict(formal_structure.prefix_digests)==historical_prefix_digests(
            {tf:frames[tf] for tf in allowed},cutoff)
    except (ValueError,KeyError,TypeError,AttributeError):
        return False

def recovery_summary(rows,period_events,*,previous_present):
    """Report separate actual per-asset coverage and verified prior-event outcomes.
    A technical replay receipt alone does not establish full formal event inventory.
    This is a reporting calculation, never an authorization gate.
    """
    if previous_present:
        outcomes={}
        for e in period_events:
            state=e.get("recovery_status","UNKNOWN")
            state=state if state in {"COMPLETED","UNCHANGED","PARTIAL"} else "UNKNOWN"
            outcomes[state]=outcomes.get(state,0)+1
        confirmed=outcomes.get("COMPLETED",0)+outcomes.get("UNCHANGED",0)
        return {"status":"NO_PRIOR_EVENTS" if not period_events else "COMPLETED" if confirmed==len(period_events) else "PARTIAL" if confirmed or outcomes.get("PARTIAL") else "UNKNOWN",
                "prior_events_observed":len(period_events),"prior_events_recovered":confirmed,
                "prior_event_outcomes":outcomes}
    required=[r for r in rows if r.get("required_execution")]
    observed=0;technical=0;formal=0;partial=0
    for r in required:
        receipt=r.get("causal_replay_receipt")
        if not isinstance(receipt,dict):continue
        observed+=1
        if receipt.get("status")=="COMPLETED":
            technical+=1
            if r.get("formal_replay_verified") is True:formal+=1
        elif receipt.get("status")=="PARTIAL":partial+=1
    done=bool(required) and formal==len(required)
    return {"status":"COMPLETED" if done else "PARTIAL" if technical or partial else "NOT_RUN",
            "reason":"FIRST_RUN_FORMAL_EVENT_INVENTORY_VERIFIED" if done else "FIRST_RUN_30_BAR_STRATEGY_REPLAY_NOT_FULLY_VERIFIED",
            "required_execution_assets":len(required),"replay_receipts_observed":observed,
            "technical_replay_assets_completed":technical,"technical_replay_assets_partial":partial,
            "formal_replay_assets_verified":formal,"prior_events_recovered":0}

def create_report(manifest,db_path,previous=None,as_of=None,*,instrument_config=None,evidence_contexts=None,event_recovery=None,formal_structures=None):
    """Formal report data boundary: only approved current snapshot rows, never
    parsed-probe or candidate tables. If auxiliary structure not verified the
    PA/G stage stays NOT_RUN, separately UNKNOWN at formal qualification.
    """
    manifest=manifest or {}
    instruments=(instrument_config or json.loads((ROOT/"config/production_instruments.json").read_text(encoding="utf-8")))["instruments"]
    ids=[r["instrument_id"] for r in instruments]
    if ids!=[*(f"G{i:02d}" for i in range(1,38)),*(f"A{i:02d}" for i in range(1,25)),*(f"R{i:02d}" for i in range(1,9))]:
        raise ValueError("fixed asset universe mismatch")
    cutoff=pd.Timestamp(as_of or manifest.get("as_of") or datetime.now(timezone.utc))
    if cutoff.tz is None:raise ValueError("report as_of must carry timezone")
    report_date=cutoff.tz_convert("Australia/Adelaide").date().isoformat()
    generated=datetime.now(timezone.utc).isoformat()
    snapshot_id=manifest.get("snapshot_id")
    rules=rule_hash()
    revision_receipt=revision_audit(db_path,snapshot_id)
    repaired_ids={x.get('instrument_id') for x in revision_receipt.get('repairs',[])}
    run_id=hashlib.sha256(json.dumps([rules,snapshot_id,cutoff.isoformat(),generated],ensure_ascii=False).encode()).hexdigest()[:24]
    observed={}
    for source in manifest.get("assets",[]):
        iid=source.get("instrument_id")
        if iid in observed:raise ValueError("duplicate instrument rows in data manifest")
        observed[iid]=source
    source_log=[];rows=[];frames_cache={};daily_by_symbol={};limitations=[];period_events=[]
    for base in instruments:
        iid=base["instrument_id"]
        source=observed.get(iid)
        match=source is not None and source.get("symbol")==base["symbol"] and source.get("pool")==base["pool"]
        if not match:
            source={"quality_grade":None,"status":"NOT_RUN" if iid not in observed else "UNKNOWN",
                    "data_checks":{k:None for k in ("identity","freshness","periods","continuity","special_fields")},
                    "checks_passed":None,"periods":{},"probe_log":[]}
        period_meta={t:{k:v for k,v in (source.get("periods",{}).get(t) or {}).items() if k not in {"bars","data","rows"}} for t in ("MN","W1","D1","H4")}
        row={**base,"snapshot_id":snapshot_id,"quality_grade":source.get("quality_grade"),"data_status":source.get("status"),
             "data_checks":source.get("data_checks"),"checks_passed":source.get("checks_passed"),
             "source_signature":{t:period_meta[t].get("source_id") for t in period_meta},
             "periods":period_meta,"source_revision":True if iid in repaired_ids else source.get("source_revision"),
             "probe_log":source.get("probe_log",[]),"structure_status":"UNKNOWN","structure_qualified":False,
             "structure_watch_ready":False,"strategy_evaluation_completed":False,"strategy_execution_ready":False,
             "zone_valid":False,"zone":None,"zone_stars":None,"attention":None,"structure_state":"UNKNOWN",
             "close":None,"close_time":None,"support":None,"resistance":None,
             **{p+"_structure":"UNKNOWN" for p in ("MN","W1","D1","H4")},
             "pa_status":"NOT_RUN","g_status":"NOT_RUN","pa_analysis_completed":False,"g_analysis_completed":False,
             "avg_turnover_20_cny":None,"premium_pct":None,
             "reject_reasons":["DATA_MANIFEST_MISSING_OR_IDENTITY_MISMATCH"] if not match else ["DATA_NOT_APPROVED_OR_INCOMPLETE"],
             "historical_changes":historical_change(None),
             "reference_data":source.get("special_data"),"scan_attempted":source.get("scan_attempted")}
        row["reject_reasons"].extend(str(x) for x in (source.get("blockers") or []))
        for field in ("avg_turnover_20_cny","premium_pct","comparable_valuation_verified",
                      "historical_rules_verified","tradable_scale_verified","availability_verified",
                      "cross_border_checks_passed","avg_turnover_20_usd"):
            if field in source:row[field]=source[field]
        for probe in row["probe_log"]:
            source_log.append({"instrument_id":iid,**(probe if isinstance(probe,dict) else {"record":probe})})
        frames={}
        if match and snapshot_id:
            for t in period_meta:
                if period_meta[t].get("approved") is not True:continue
                try:
                    from src.production.data.storage import load_bars
                    actual=load_bars(db_path,snapshot_id,iid,t)
                    frame=_frame(actual)
                    if frame is not None:
                        frame=frame.loc[frame.index<=cutoff.tz_convert("UTC")]
                        if len(frame):
                            frames[t]=frame
                except Exception as ex:
                    row["reject_reasons"].append(t+"_APPROVED_LOAD_FAILED:"+type(ex).__name__+":"+str(ex)[:160])
        frames_cache[iid]=frames
        if "D1" in frames:
            d1=frames["D1"]
            daily_by_symbol[base["symbol"]]=d1
            row["close"]=float(d1.close.iloc[-1]);row["close_time"]=str(d1.index[-1])
            row["historical_changes"]=historical_change(d1,yield_percent=base.get("asset_class")=="YIELD")
        plans=[]
        if frames:
            try:
                from src.production.structure import build_market_snapshot
                structure=build_market_snapshot(frames,as_of=cutoff,asset_class=base["asset_class"],
                    data_qualified=row["quality_grade"] in QUALITY and row["checks_passed"]==5)
                row["structure_status"]=structure["status"]
                # Candidate-only seven-method pass on complete required approved
                # periods. This does not manufacture independent review or
                # change formal screen eligibility; the runtime proof remains required.
                needed=set(base.get("required_structure",()))|set(base.get("required_execution",()))
                if needed and needed.issubset(frames) and row["quality_grade"] in QUALITY and row["checks_passed"]==5:
                    from src.production.structure.automatic import calculate_automatic_structure
                    automatic=calculate_automatic_structure(frames,cutoff,
                        execution_tf="D1" if "D1" in frames else next(iter(sorted(needed))))
                    row["automatic_structure_audit"]={
                        "status":automatic["status"],"formal_eligible":False,
                        "method_reviews":clean(automatic["method_reviews"]),
                        "method_review_digest":automatic["method_review_digest"],
                        "calculation_complete":automatic["calculation_complete"],
                        "candidate_zone_counts":{tf:len(zs) for tf,zs in automatic["zones"].items()},
                        "reasons":list(automatic["reasons"])}
                for p,ps in structure["periods"].items():
                    row[p+"_structure"]=ps.get("direction") or "UNKNOWN"
                zones=[z for p,zs in structure["zones"].items() if p in {"MN","W1"} for z in zs if z.active and z.role_status=="VALID"]
                if zones and row["close"] is not None:
                    nearest=min(zones,key=lambda z:(max(0,z.zone_lower-row["close"],row["close"]-z.zone_upper),-z.zone_stars,z.zone_id))
                    row["zone"]=clean(nearest);row["zone_lower"]=nearest.zone_lower;row["zone_upper"]=nearest.zone_upper;row["zone_stars"]=nearest.zone_stars
                    row["attention"]=structure["attention"]["score"]
                    # Separate structurally computed values (PARTIAL) from facts
                    # sufficient for official watch board. Auxiliary verification
                    # not completed => do not promote to a formal watch.
                    row["zone_valid"]=bool(structure.get("screen_eligible"))
                    row["structure_qualified"]=bool(structure.get("screen_eligible"))
                    row["structure_state"]="WATCH" if row["zone_valid"] else "UNKNOWN"
                # Audit-bound formal structure may replace a PARTIAL private
                # computation only if built from identical approved source
                # prefixes, matching snapshot, current cutoff, and actual
                # independently reviewed registry evidence. Never from JSON
                # loaded from an untrusted report or private diagnostic zone.
                formal_structure=(formal_structures or {}).get(iid)
                formal_proof_ok=False
                if formal_structure is not None:
                    watch_proof_ok=(current_structural_receipt_ok(formal_structure,frames,{**base,**source},snapshot_id,cutoff)
                                    and formal_structure.screen_eligible is True)
                    if watch_proof_ok:
                        row["structure_status"]=formal_structure.status
                        row["formal_structure_evidence_reference"]=formal_structure.evidence_reference
                        row["formal_structure_registry_batch"]=formal_structure.registry_batch_id
                        reviewed_parents=[z for z in formal_structure.zones if z.timeframe in {"MN","W1"} and z.active and z.role_status=="VALID"]
                        if reviewed_parents and row["close"] is not None:
                            reviewed_near=min(reviewed_parents,key=lambda z:(max(0,z.zone_lower-row["close"],row["close"]-z.zone_upper),-z.zone_stars,z.zone_id))
                            # C/T/R/Attention must use the exact reviewed universe,
                            # not a score left over from a different detector zone.
                            from src.production.structure import attention_score
                            reviewed_by_tf={tf:tuple(z for z in formal_structure.zones if z.timeframe==tf)
                                            for tf in ("MN","W1","D1","H4")}
                            # The direction and R are recomputed from the same
                            # approved closed price prefix; neither quotes nor
                            # execution-target RR is required for a watch score.
                            att=attention_score(structure["periods"],reviewed_by_tf,frames,
                                is_yield=base["asset_class"].upper() in {"YIELD","TREASURY_YIELD"})
                            row["attention"]=att["score"]
                            row["verified_watch_components"]=clean(att)
                            row["zone"]=clean(reviewed_near);row["zone_lower"]=reviewed_near.zone_lower;row["zone_upper"]=reviewed_near.zone_upper;row["zone_stars"]=reviewed_near.zone_stars
                            row["structure_qualified"]=True;row["zone_valid"]=True
                            row["structure_watch_ready"]=att["score"] is not None
                            row["structure_state"]="WATCH"
                        else:
                            row["structure_qualified"]=False;row["zone_valid"]=False;row["attention"]=None
                            row["structure_state"]="UNKNOWN";watch_proof_ok=False
                        for tf,direction in formal_structure.direction_by_tf.items():row[tf+"_structure"]=direction
                        # Runtime strategy admission is a separate evidence
                        # boundary; never convert watch readiness into a quote,
                        # target or historical event proof.
                        formal_proof_ok=watch_proof_ok and formal_structure.obstacle_set_verified is True
                    else:row["reject_reasons"].append("FORMAL_STRUCTURE_PROOF_UNVERIFIED_OR_PREFIX_MISMATCH")
                if not formal_proof_ok: row["reject_reasons"].append(structure.get("screen_reason") or "STRUCTURE_SCREEN_UNVERIFIED")
                # PA/G adapter requires legally approved bars plus fully verified
                # frozen parent and nearest obstacle, quote/cost and tool fields.
                # Current structure emits PARTIAL/BLOCKED. Do not call research
                # PA0/GR0/GB0 as substitutes. Record unexecuted independent paths.
                verified_context=(evidence_contexts or {}).get(iid)
                if formal_proof_ok and verified_context is not None:
                    evaluation=orchestrate_verified_asset({**base,**source},frames,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules,contexts=verified_context)
                    for method in ("pa","g"):
                        row[method+"_status"]=evaluation[method+"_status"]
                        row[method+"_analysis_completed"]=evaluation[method+"_analysis_completed"]
                    row["verified_integration_stages"]=evaluation["stages"]
                    row["formal_rr_evidence_summary"]=evaluation.get("formal_rr_evidence_summary")
                    row["strategy_evaluation_completed"]=any(row.get(m+"_analysis_completed") is True for m in ("pa","g"))
                    row["causal_replay_receipt"]=evaluation["causal_replay"]
                    row["formal_replay_verified"]=evaluation.get("formal_replay_verified") is True
                    plans=evaluation["formal_plans"]
                    if evaluation["status"]!="COMPLETED":row["reject_reasons"].append("PRODUCTION_VERIFIED_CONTEXT_INCOMPLETE")
                else:
                    row["reject_reasons"].append("PRODUCTION_PA_G_VERIFIED_CONTEXT_ADAPTER_NOT_RUN")
            except Exception as ex:
                row["reject_reasons"].append("STRUCTURE_STAGE_ERROR:"+type(ex).__name__+":"+str(ex)[:160])
        decision_row=combine_asset(row,plans)
        decision_row["strategy_execution_ready"]=decision_row.get("eligible") is True
        rows.append(decision_row)
    core=[r for r in rows if r["pool"] in {"global","etf"}];reserve=[r for r in rows if r["pool"]=="reserve"]
    rank=rank_boards(rows)
    for row in rows:
        row["rankings"]={key:next((i+1 for i,a in enumerate(entries) if a["instrument_id"]==row["instrument_id"]),None) for key,entries in rank["boards"].items()}
        if row.get("eligible") is True and not any(row["rankings"].get(k) for k in ("global_opportunities","etf_opportunities")):
            excluded=[e for e in rank["excluded"] if e["instrument_id"]==row["instrument_id"]]
            row["primary_reason"]=excluded[0]["reason"] if excluded else "RANK_LIMIT"
    waiting=[{"instrument_id":r["instrument_id"],"zone_type":"数据/策略待核" if r["formal_status"] in {"UNKNOWN","NOT_RUN"} else r["formal_status"],
              "reason":"；".join(r.get("reject_reasons",[]))} for r in core if r.get("formal_status")!="ELIGIBLE"]
    waiting.extend({"instrument_id":r["instrument_id"],"zone_type":"合格但未入榜","reason":r["reason"]} for r in rank["excluded"])
    for old in (previous or {}).get("events",[]):
        event=old.copy()
        try:
            # Do not age an old event over raw bars without explicit calendar
            # and each as-of transition receipt. Verified holiday leaves original unchanged.
            evidence=(event_recovery or {}).get(event.get("event_id"),{})
            receipt=recover_existing_event(event,evidence.get("calendar"),evidence.get("step_receipts",()),rules_hash=rules)
            event=receipt["event"]
            event["recovery_status"]=receipt["status"]
            event["recovery_reason"]=receipt["reason"]
        except Exception as ex:
            event["recovery_status"]="UNKNOWN_REPLAY_FAILED:"+type(ex).__name__
        period_events.append(event)
    recovery=recovery_summary(rows,period_events,previous_present=bool(previous))
    limitations=["未完成正式生产 PA/G 上下文适配及首期30根逐根状态验证；不开启任何历史研究基线作为正式资格。",
                 "合格行情仅可来自审批后的生产快照；候选探测、受限制行情和决定性资料缺失不等于无信号。",
                 "缺少可验证实际报价、成本、完整关键位置依据等时暂停正式排名，不构成收益或交易建议。",
                 "未自动发送，未发布市场日报任务，未执行真实交易。"]
    if not manifest:limitations.append("生产行情采集清单不存在；输入 NOT_RUN 与正式资格 UNKNOWN。")
    if not daily_by_symbol:limitations.append("当前没有可用于合规生产分析的D1完整行情；无法计算市场方向和货币强弱。")
    reference_frames={}
    if snapshot_id and Path(db_path).is_file():
        try:
            with closing(sqlite3.connect("file:"+str(Path(db_path).resolve())+"?mode=ro",uri=True)) as con, con:
                for iid in ("G02","G03"):
                    data=con.execute("select trade_date,observed_value,source_id from macro_reference where snapshot_id=? and instrument_id=? order by trade_date",(snapshot_id,iid)).fetchall()
                    if data and len({r[2] for r in data})==1 and len({r[0] for r in data})==len(data):
                        f=pd.DataFrame(data,columns=["trade_date","close","source_id"])
                        f.index=pd.to_datetime(f.trade_date,utc=True)
                        f["is_closed"]=1
                        reference_frames[iid]=f
        except sqlite3.Error:
            limitations.append("收益率旁证数据库读入失败；无法核算同日利差。")
    reference_spread=yield_curve_spread(reference_frames.get("G02"),reference_frames.get("G03"))
    reference_spread["note"]="US Treasury daily par yield observations only; not OHLC or tradable tool."
    macro={"currency_strength":currency_strength({k:v for k,v in daily_by_symbol.items() if "/" in k}),
           "yield_spread":reference_spread,
           "indicators":{r["symbol"]:{"MN":r["MN_structure"],"W1":r["W1_structure"],"D1":r["D1_structure"],"history":r["historical_changes"],"reference_only":r.get("reference_data")}
                         for r in core if r["instrument_id"] in {"G01","G02","G03","G11","G12","G13","G14","G15","G16"}},
           "risk_appetite":{"status":"UNKNOWN","reason":"交叉市场证据尚未完成核验"},
           "dollar_yield_alignment":{"status":"UNKNOWN","reason":"无完整可比较证据"}}
    report={"schema_version":"v4.2-production-1","run_id":run_id,"as_of":cutoff.isoformat(),
            "generated_at":generated,"report_date":report_date,"status":"BLOCKED" if not any(frames_cache.values()) else "PARTIAL",
            "rules_hash":rules,"source_snapshot_id":snapshot_id,"core_rows":core,"reserve_rows":reserve,
            "boards":rank["boards"],"board_counts":rank["counts"],"ranking_excluded":rank["excluded"],
            "metrics":status_statistics(core,manifest.get("metrics")),"market_summary":macro,
            "waiting_risk_conflict":waiting,"source_log":manifest.get("source_log",source_log),"limitations":limitations,
            "repairs":revision_receipt.get("repairs",[]),"repair_audit":revision_receipt,
            "events":period_events,"recovery":recovery,"archive_path":None,"sent":False}
    for p in ("global","etf","core"):
        report["metrics"][p]["formal_listed_count"]=(rank["counts"]["global_opportunities"] if p=="global" else rank["counts"]["etf_opportunities"] if p=="etf" else rank["counts"]["global_opportunities"]+rank["counts"]["etf_opportunities"])
    report["metrics"]["collector_core_metrics"]={k:v for k,v in (manifest.get("metrics") or {}).items() if k not in ("global","etf","core")}
    report["changes"]=compare_reports(previous,report)
    return clean(report)

def cli(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest",default="data/manifests/production_scan.json")
    p.add_argument("--db",default="data/production_market.sqlite")
    p.add_argument("--output",default="data/private_reports/production")
    p.add_argument("--as-of")
    p.add_argument("--previous")
    args=p.parse_args(argv)
    file=Path(args.manifest)
    manifest=json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    report=create_report(manifest,args.db,_previous(args.output,args.previous),args.as_of)
    pointer=archive_report(report,args.output)
    print(json.dumps({**pointer,"core_count":len(report["core_rows"]),"reserve_count":len(report["reserve_rows"]),
                      "board_counts":report["board_counts"]},ensure_ascii=False))
    return 0

if __name__=="__main__":raise SystemExit(cli())
