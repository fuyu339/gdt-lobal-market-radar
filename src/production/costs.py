"""Chapter 29 cost provenance and RR math; no broker orders or inferred costs.

All component amounts use instrument price units per unit of position, not
account-currency cash or percentages. A quote-embedded spread has zero extra
deduction. Missing applicability/evidence remains UNKNOWN, not zero.
"""
from dataclasses import dataclass
from math import isfinite, isclose
from typing import Mapping

COST_NAMES = frozenset({"spread", "commission", "slippage", "financing", "overnight", "tax"})
DIRECTIONS = {"long":("ask","bid"), "short":("bid","ask")}
EVIDENCE_KINDS = {"ACTUAL", "SYNTHETIC", "RESEARCH_ESTIMATE"}

def _amount(v):
    return type(v) in (int,float) and isfinite(v) and v>=0

def _nonempty(value):
    return isinstance(value,str) and bool(value.strip())

@dataclass(frozen=True)
class CostComponent:
    win: float | None
    loss: float | None
    applicability: str   # APPLICABLE / NOT_APPLICABLE
    evidence: str         # quote record, tariff, model or reason why N/A

@dataclass(frozen=True)
class CostBasis:
    instrument_id: str
    direction: str
    source: str
    evidence_kind: str
    entry_side: str
    exit_side: str
    spread_embedded: bool | None
    observed_spread: float | None
    components: Mapping[str, CostComponent]
    unit: str = "PRICE_PER_UNIT"

@dataclass(frozen=True)
class CostReview:
    status: str
    win: float | None
    loss: float | None
    reasons: tuple[str,...]
    evidence_kind: str | None

def quote_cost_endpoint_verified(bid, ask, price, *, side, observed_spread):
    """Check the applicable two-sided executable quote; never infer a side."""
    if not all(_amount(v) for v in (bid,ask,price,observed_spread)):
        return False
    if not (0 < bid <= ask and price > 0 and side in ("bid","ask")):
        return False
    return (isclose(price,bid if side=="bid" else ask,rel_tol=1e-9,abs_tol=1e-10)
            and isclose(ask-bid,observed_spread,rel_tol=1e-9,abs_tol=1e-10))

def review_cost_basis(basis: CostBasis | None, *, expected_win=None, expected_loss=None,
                      expected_source=None, instrument_id=None, direction=None) -> CostReview:
    if not isinstance(basis, CostBasis):
        return CostReview("UNKNOWN",None,None,("COST_BREAKDOWN_MISSING",),None)
    unknown=[]; invalid=[]
    if not all(map(_nonempty,(basis.instrument_id,basis.source))):
        unknown.append("COST_SCOPE_OR_SOURCE_MISSING")
    if instrument_id is not None and basis.instrument_id!=instrument_id:
        invalid.append("COST_INSTRUMENT_MISMATCH")
    if direction is not None and basis.direction!=direction:
        invalid.append("COST_DIRECTION_MISMATCH")
    if expected_source is not None and basis.source!=expected_source:
        invalid.append("COST_SOURCE_MISMATCH")
    if basis.unit!="PRICE_PER_UNIT":
        invalid.append("COST_UNIT_MISMATCH")
    if basis.evidence_kind not in EVIDENCE_KINDS:
        unknown.append("COST_EVIDENCE_KIND_UNKNOWN")
    if DIRECTIONS.get(basis.direction)!=(basis.entry_side,basis.exit_side):
        invalid.append("QUOTE_SIDE_DIRECTION_MISMATCH")
    if type(basis.spread_embedded) is not bool:
        unknown.append("SPREAD_EMBEDDED_STATUS_UNKNOWN")
    if not _amount(basis.observed_spread):
        unknown.append("OBSERVED_SPREAD_MISSING")
    if not isinstance(basis.components, Mapping):
        return CostReview("UNKNOWN",None,None,("COST_COMPONENTS_MISSING",),basis.evidence_kind)
    if set(basis.components)-COST_NAMES:
        invalid.append("UNRECOGNIZED_COST_COMPONENT")
    if COST_NAMES-set(basis.components):
        unknown.append("APPLICABLE_COST_COMPONENTS_NOT_REVIEWED")
    win=loss=0.
    for name in sorted(COST_NAMES & set(basis.components)):
        c=basis.components[name]
        if not isinstance(c,CostComponent) or not _nonempty(c.evidence):
            unknown.append(name.upper()+"_EVIDENCE_MISSING"); continue
        if not _amount(c.win) or not _amount(c.loss):
            unknown.append(name.upper()+"_AMOUNT_UNKNOWN"); continue
        if c.applicability not in {"APPLICABLE","NOT_APPLICABLE"}:
            unknown.append(name.upper()+"_APPLICABILITY_UNKNOWN"); continue
        if c.applicability=="NOT_APPLICABLE" and (c.win!=0 or c.loss!=0):
            invalid.append(name.upper()+"_NONZERO_WHILE_NOT_APPLICABLE")
        if name=="spread":
            if c.applicability!="APPLICABLE":
                invalid.append("SPREAD_NOT_REVIEWED_AS_APPLICABLE")
            if basis.spread_embedded is True and (c.win!=0 or c.loss!=0):
                invalid.append("DOUBLE_COUNTED_EMBEDDED_SPREAD")
            if basis.spread_embedded is False and _amount(basis.observed_spread):
                # If the spread is not already represented in the executable
                # two-sided prices, each complete win/loss path must include
                # at least the independently observed spread. A token
                # positive charge is not evidence of full coverage.
                observed=basis.observed_spread
                if any(v<observed and not isclose(v,observed,rel_tol=1e-9,abs_tol=1e-12)
                       for v in (c.win,c.loss)):
                    invalid.append("UNACCOUNTED_NONEMBEDDED_SPREAD")
        win+=c.win; loss+=c.loss
    for label,expected,total in (("WIN",expected_win,win),("LOSS",expected_loss,loss)):
        if expected is not None:
            if not _amount(expected): invalid.append(label+"_TOTAL_INVALID")
            elif not isclose(total,expected,rel_tol=1e-9,abs_tol=1e-12):
                invalid.append(label+"_TOTAL_MISMATCH")
    if invalid:return CostReview("INVALID",None,None,tuple(invalid+unknown),basis.evidence_kind)
    if unknown:return CostReview("UNKNOWN",None,None,tuple(unknown),basis.evidence_kind)
    status={"ACTUAL":"VERIFIED","SYNTHETIC":"SYNTHETIC_VERIFIED","RESEARCH_ESTIMATE":"ESTIMATED"}[basis.evidence_kind]
    return CostReview(status,win,loss,(),basis.evidence_kind)

def validate_cost_basis(basis, *, expected_win, expected_loss, expected_source,
                        instrument_id=None, direction=None, allow_synthetic=False) -> bool | None:
    if any(v is None for v in (expected_win,expected_loss,expected_source)):
        return None
    review=review_cost_basis(basis,expected_win=expected_win,expected_loss=expected_loss,
                             expected_source=expected_source,instrument_id=instrument_id,direction=direction)
    if review.status=="VERIFIED":return True
    if review.status=="SYNTHETIC_VERIFIED":return True if allow_synthetic else False
    if review.status=="INVALID":return False
    return None

def gross_rr(entry,stop,target,direction):
    if direction not in DIRECTIONS or not all(_amount(v) and v>0 for v in (entry,stop,target)):
        return None
    s=1 if direction=="long" else -1
    r=s*(entry-stop); g=s*(target-entry)
    return g/r if min(g,r)>0 else None

def rr_metrics(*, direction, plan_entry, reference_price, current_price, stop, target,
               legal_plan_rrs=(), rr_standard=None, cost_basis=None):
    """Current entry uses the less-favourable reference/current execution side.
    RR_best is descriptive only: never includes invalid/untriggered current net RR.
    Caller must supply causally established legal plans and first obstacle.
    """
    plan=gross_rr(plan_entry,stop,target,direction)
    current_entry=None
    if direction in DIRECTIONS and all(_amount(x) and x>0 for x in (reference_price,current_price)):
        current_entry=(max if direction=="long" else min)(reference_price,current_price)
    current=gross_rr(current_entry,stop,target,direction)
    legal=[x for x in legal_plan_rrs if _amount(x)]
    review=review_cost_basis(cost_basis,direction=direction)
    net=None
    if current is not None and review.win is not None:
        net=(abs(target-current_entry)-review.win)/(abs(current_entry-stop)+review.loss)
    return {"RR_standard":rr_standard if _amount(rr_standard) else None,
            "RR_plan":plan,"RR_best":max(legal,default=None),"RR_current":current,
            "RR_net":net,"net_status":review.status,"effective_entry":current_entry,
            "cost_reasons":review.reasons}

def contains_synthetic_evidence(obj):
    """Reject an explicit synthetic provenance marker anywhere in a formal archive."""
    if isinstance(obj, Mapping):
        if (obj.get("synthetic_fixture") is True or obj.get("evidence_kind")=="SYNTHETIC"
                or obj.get("cost_evidence_kind")=="SYNTHETIC"
                or obj.get("lane") in ("SYNTHETIC_ONLY","SYNTHETIC_ONLY_NOT_PRODUCTION")):
            return True
        return any(contains_synthetic_evidence(value) for value in obj.values())
    if isinstance(obj,(tuple,list)):
        return any(contains_synthetic_evidence(value) for value in obj)
    return False
