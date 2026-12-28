"""Versioned candidate-only transport of complete independent reaction ledgers.

The original §12.8 five-evidence limit applies to most recent structural
bases, not display rows per base. A candidate's full ledger is kept separate
from ProductionZone.reactions (last five display rows). No formal role or
source authority follows from this transport.
"""
import math
from .reviewer import stamp
from .fusion_audit import _hash

VERSION="FULL_REACTION_LEDGER_V2"
def validate_member_full_ledger(frame,zone,ledger):
    ledger=tuple(ledger)
    if (len(ledger)!=zone.test_count or tuple(zone.reactions)!=ledger[-5:]
            or (max((r.reaction_atr for r in ledger),default=None)!=zone.reaction_atr)):
        raise ValueError("FULL_MEMBER_LEDGER_COUNT_MAGNITUDE_OR_DISPLAY_MISMATCH")
    for i,r in enumerate(ledger):
        if (r.state!="CONFIRMED" or r.available_idx is None or not 0<=r.anchor_idx<r.confirmed_idx<=r.available_idx<len(frame)
            or stamp(frame.index[r.anchor_idx])!=stamp(r.anchor_at)
            or stamp(frame.index[r.confirmed_idx])!=stamp(r.confirmed_at)
            or stamp(r.last_observed_at)>stamp(frame.index[-1])
            or not math.isfinite(r.reaction_atr) or r.reaction_atr<.5
            or i and r.anchor_idx-ledger[i-1].anchor_idx<5):
            raise ValueError("FULL_MEMBER_LEDGER_CAUSALITY_OR_SPACING")
    return ledger

def full_ledger_material(ledgers):
    """Stable immutable canonical payload; explicit version for new snapshot."""
    return {str(k):tuple((r.anchor_idx,r.confirmed_idx,r.available_idx,str(stamp(r.anchor_at)),
             str(stamp(r.confirmed_at)),str(stamp(r.last_observed_at)),float(r.reaction_atr),r.state)
             for r in seq) for k,seq in sorted(ledgers.items())}

def versioned_ledger_digest(ledgers):
    return _hash({"version":VERSION,"ledgers":full_ledger_material(ledgers)})

def verify_independent_member_ledgers(frame,finest,tf,members,raw_by_id,claimed):
    """Reconstruct raw member event geometry independently before V2 fusion.

    Use the established independent horizontal role ledger and auxiliary
    pivot/reaction producer. Current formal/source identity is separately
    assessed by the full member audit; geometric candidates with unresolved
    market event identity remain candidates only. Canonical detector
    magnitudes may be carried only after independent numerical agreement
    under the existing reaction-audit tolerance.
    """
    from . import Reaction
    from .role_audit import audit_horizontal_role
    from .reviewer import oracle,_tr_atr
    from .full_fusion_audit import _aux_ledger
    _,points=oracle(frame,tf,include_points=True);arrays=_tr_atr(frame)
    if set(claimed)!={z.zone_id for z in members}:raise ValueError("INDEPENDENT_FULL_MEMBER_SCOPE_MISMATCH")
    for member in members:
        raw=raw_by_id[member.zone_id];method=raw.evidence_types[0]
        own=validate_member_full_ledger(frame,member,claimed[member.zone_id])
        if method=="horizontal":
            role=audit_horizontal_role(frame,raw)
            if role.state!="MATCH" or role.expected_status!="VALID" or raw.kind!=member.kind or "role_conversion" in raw.evidence_types:
                raise ValueError("INDEPENDENT_FULL_HORIZONTAL_ROLE_LEDGER_UNVERIFIED")
            independent=tuple(Reaction(frame.index[i],frame.index[q],frame.index[end],i,q,j,v,state)
                               for i,q,j,v,state,end in role.retained_ledger)
        else:
            if method=="impulse_origin":raise ValueError("V2_FORMAL_IMPULSE_MEMBER_NOT_ADMITTED")
            independent,_=_aux_ledger(frame,finest,member,raw,points,arrays)
        if len(independent)!=len(own):raise ValueError("INDEPENDENT_FULL_MEMBER_LEDGER_COUNT_MISMATCH")
        for a,b in zip(independent,own):
            if ((a.anchor_idx,a.confirmed_idx,a.available_idx,stamp(a.anchor_at),stamp(a.confirmed_at),stamp(a.last_observed_at),a.state)!=
                (b.anchor_idx,b.confirmed_idx,b.available_idx,stamp(b.anchor_at),stamp(b.confirmed_at),stamp(b.last_observed_at),b.state)
                    or not math.isclose(a.reaction_atr,b.reaction_atr,rel_tol=1e-12,abs_tol=1e-12)):
                raise ValueError("INDEPENDENT_FULL_MEMBER_LEDGER_PAYLOAD_MISMATCH")
    return claimed
