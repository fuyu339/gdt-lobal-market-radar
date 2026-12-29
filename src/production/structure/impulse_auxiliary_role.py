"""User-approved §13.2 auxiliary impulse direction, research ONLY.

A local independently recomputed role witness is not a formal role, validity,
star, parent, barrier, score, ranking or actual publication authorization.
"""
from pathlib import Path
from hashlib import sha256
from .reviewer import stamp,digest
from .impulse_position_evidence import audit_impulse_position_evidence,position_receipt_hash_bound

DEFINITION_VERSION="V1.2-SECTION-13.2-IMPULSE-AUXILIARY-ROLE-FROZEN-20261224.1"
DEFINITION_SHA256="7b3398ad4f027a4d35eb94b178a6cbf29be9366eda5f319d5104e4114b541468"
DEFINITION=Path(__file__).resolve().parents[3]/"docs/research-v1.2/section-13-2-impulse-auxiliary-role-frozen-2026-12-24.json"
ROLE_STATUS="CONDITIONAL_RESEARCH_AUXILIARY_ROLE_ONLY"

def _pair(position,side,decision):
    """Use the exact current independent ledger order, not a chosen best pair."""
    ledger=tuple(position["current_reaction_ledger"])
    observations=tuple(position["immutable_reaction_observations"])
    event_ids=tuple(position["current_reaction_event_ids"])
    if (position["current_independent_test_observation_count"]!=len(ledger)
        or event_ids!=tuple(x["same_source_event_id"] for x in ledger)
        or len(set(event_ids))!=len(ledger)
        or any(b["anchor_index"]-a["anchor_index"]<5 for a,b in zip(ledger,ledger[1:]))):
        raise ValueError("CURRENT_LEDGER_IDENTITY_OR_SPACING")
    found=[]
    for x in ledger:
        # Independent position already checks same source event identity and
        # current pivot membership, reaction threshold/confirmation, and excludes
        # completion-candle anchors. Check every ledger entry again for transport.
        matches=[r for r in observations if r["same_source_event_id"]==x["same_source_event_id"]
                 and r["anchor_index"]==x["anchor_index"] and r["observed_side"]==side]
        if len(matches)!=1:raise ValueError("CURRENT_OBSERVATION_NOT_EXACT")
        obs=matches[0]
        if (type(obs["anchor_index"]) is not int or obs["anchor_index"]<=position["completion_index"]
            or stamp(obs["anchor_candle_start"])<stamp(position["completion_research_known_at"])
            or stamp(obs["research_known_at"])>decision
            or stamp(obs["available_market_at"])>stamp(obs["research_known_at"])
            or obs["reaction_atr_at_own_availability"]<.5
            or obs["actual_registry_known_at"] is not None):
            raise ValueError("CURRENT_OBSERVATION_CAUSALITY")
        found.append(obs)
    return tuple(found[:2])

def _usable(position):
    # A proof of one observation does not cure conflicts/unknown identities
    # in selected source/nested grid. No automatic role conversion/invalidity.
    counts=position.get("observation_counts",{})
    return (position["status"] in ("POST_COMPLETION_POSITION_EVIDENCE_ONLY","NO_PROVED_POST_COMPLETION_REACTION")
            and position_receipt_hash_bound(position)
            and position.get("finest_calendar_membership_exact") is True
            and not any(counts.get(k,0) for k in ("reaction_identity_unknown","current_reaction_identity_unknown")))

def audit_impulse_auxiliary_role(frame,finest,raw,*,expected_bar_ends,market_as_of,decision_at,
                                  instrument_id,source_id,lane,position_receipt=None,expected_finest_bar_ends=None):
    out={"definition_version":DEFINITION_VERSION,"definition_sha256":DEFINITION_SHA256,
        "lane":lane,"instrument_id":instrument_id,"source_id":source_id,
        "raw_zone_id":getattr(raw,"zone_id",None),"status":"UNKNOWN","reason":None,
        "research_auxiliary_direction":None,"research_auxiliary_role_known_at":None,
        "role_early_prefix_verified":False,"role_earlier_position_proof_sha256":None,
        "role_earliest_pair_knowledge_at":None,"position_proof_sha256":None,
        "completion_index":None,"completion_research_known_at":None,
        "current_reaction_event_ids":(),"current_reaction_ledger":(),"current_pair_observations":(),
        "current_role":"UNKNOWN","current_validity":"UNKNOWN","stars":None,
        "formal_influence_directions":("support","resistance"),"formal_role_eligible":False,
        "formal_eligible":False,"actual_role_known_at":None,"formal_role_conversion_verified":False,
        "fusion_verified":False,"parent_verified":False,"Attention":None,
        "formal_rank_eligible":False,"actual_source_authority_verified":False}
    def finish(status,reason):
        out.update(status=status,reason=reason)
        return {**out,"proof_sha256":digest(out)}
    try:
        if sha256(DEFINITION.read_bytes()).hexdigest()!=DEFINITION_SHA256:
            return finish("UNKNOWN","FROZEN_AUXILIARY_ROLE_DEFINITION_HASH_MISMATCH")
        cut,decision=stamp(market_as_of),stamp(decision_at)
        expected=tuple(stamp(v) for v in expected_bar_ends)
        finer=tuple(stamp(v) for v in expected_finest_bar_ends) if expected_finest_bar_ends is not None else None
        out.update(market_as_of=cut.isoformat(),decision_at=decision.isoformat(),timeframe=raw.timeframe)
        if lane not in ("SYNTHETIC_ONLY","AUTHORIZED_DEVELOPMENT_RECONSTRUCTION"):
            return finish("UNKNOWN","RESEARCH_AUXILIARY_LANE_ONLY")
        if decision<cut or any(cut<t<=decision for t in expected):
            return finish("UNKNOWN","EXPECTED_CLOSED_BAR_NOT_EVALUATED_AT_DECISION")
        def position(at,deadline):
            return audit_impulse_position_evidence(frame,finest,raw,expected_bar_ends=expected,
                market_as_of=at,decision_at=deadline,instrument_id=instrument_id,
                source_id=source_id,lane=lane,expected_finest_bar_ends=finer)
        pos=position(cut,decision)
        out["position_proof_sha256"]=pos.get("proof_sha256")
        if position_receipt is not None and position_receipt!=pos:
            return finish("UNKNOWN","SUPPLIED_POSITION_RECOMPUTATION_MISMATCH")
        if not _usable(pos):
            return finish("UNKNOWN","INDEPENDENT_POSITION_OR_SOURCE_CONFLICT")
        out.update(completion_index=pos["completion_index"],
            completion_research_known_at=pos["completion_research_known_at"],
            source_prefix_sha256=pos["source_prefix_sha256"],finest_prefix_sha256=pos["finest_prefix_sha256"],
            frozen_geometry=pos["frozen_geometry"],
            current_reaction_event_ids=pos["current_reaction_event_ids"],
            current_reaction_ledger=pos["current_reaction_ledger"],
            adverse_boundary_times=pos["observed_adverse_strict_close_times"])
        # Keep all observed adverse closes (including completion). Equality is
        # not adverse: producer tests exact canonical <L or >U only.
        if pos["observed_adverse_strict_close_times"]:
            return finish("UNKNOWN","ADVERSE_STRICT_CLOSE_ROLE_UNKNOWN_NO_CONVERSION")
        pair=_pair(pos,raw.kind,decision)
        out["current_pair_observations"]=pair
        if len(pair)<2:
            return finish("UNKNOWN","FEWER_THAN_TWO_CURRENT_INDEPENDENT_POSITION_TESTS")
        candidate_known=max(stamp(p["research_known_at"]) for p in pair)
        out["role_earliest_pair_knowledge_at"]=candidate_known.isoformat()
        # Prove the same first two current tests actually existed, in order,
        # on the selected earlier eligible schedule prefix. A stale/later
        # reaction ledger cannot be backdated. If an earlier exact pair is
        # unprovable, role is first witnessed by THIS review (not earlier).
        earlier_cut=max(t for t in expected if t<=min(candidate_known,cut))
        earlier=position(earlier_cut,candidate_known)
        earlier_pair=()
        if _usable(earlier) and not earlier["observed_adverse_strict_close_times"]:
            earlier_pair=_pair(earlier,raw.kind,candidate_known)
        exact=(len(earlier_pair)==2 and earlier_pair==pair)
        out.update(role_early_prefix_verified=exact,role_earlier_position_proof_sha256=earlier.get("proof_sha256"),
            research_auxiliary_role_known_at=(candidate_known if exact else decision).isoformat(),
            research_auxiliary_direction=raw.kind)
        return finish(ROLE_STATUS,"CURRENT_EXACT_TWO_TEST_ROLE_RESEARCH_ONLY" if exact else
                      "CURRENT_EXACT_TWO_TEST_ROLE_RESEARCH_ONLY_NO_EARLIER_PROOF")
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,OSError) as exc:
        return finish("UNKNOWN","INVALID_AUXILIARY_ROLE_EVIDENCE:"+str(exc))

def auxiliary_role_receipt_hash_bound(receipt):
    """Integrity only; caller must independently recompute exact current role."""
    try:
        return (receipt["definition_sha256"]==DEFINITION_SHA256 and
            receipt["proof_sha256"]==digest({k:v for k,v in receipt.items() if k!="proof_sha256"}) and
            receipt["current_role"]==receipt["current_validity"]=="UNKNOWN" and
            receipt["formal_influence_directions"]==("support","resistance") and
            receipt["formal_role_eligible"] is receipt["formal_eligible"] is receipt["formal_rank_eligible"] is False and
            receipt["stars"] is receipt["actual_role_known_at"] is receipt["Attention"] is None)
    except (ValueError,TypeError,KeyError):return False
