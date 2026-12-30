"""Independently recompute narrow lifecycle components against exact slots.

This bridge is not an exhaustive/current inventory producer. Component proofs
remain separate from the original complete historical/live market gates.
"""
from dataclasses import asdict, dataclass
from typing import Mapping
from .historical_inventory import CandidateSlot, _digest


@dataclass(frozen=True)
class PAComponentBinding:
    slot_id: str
    component: object
    catalog_clocks: Mapping


@dataclass(frozen=True)
class GBComponentBinding:
    slot_id: str
    clocks: Mapping
    prepared_requests: tuple|None = None


@dataclass(frozen=True)
class GRConfirmedComponentBinding:
    slot_id: str
    prior_clock: object
    signal_clock: object
    confirmation_clocks: tuple
    prepared_requests: tuple


def audit_lifecycle_components(requirements, frames, asset, catalogs, components, *, cutoff, rules_hash):
    """Re-read trusted actual sources through their original typed entry points.

    The diagnostics are deliberately status-only. Technical proof cannot
    establish a current candidate, actual fill, complete method or A board.
    """
    def blocked(reason):
        return {'status':'NOT_RUN','reason':reason,'component_count':0,
                'recomputed_components':0,'components':[],
                'formal_exhaustive':False,'formal_replay_verified':False,'live_inventory_ready':False}
    try:
        if requirements.get('requirements_verified') is not True or type(components) is not tuple:
            return blocked('LIFECYCLE_EXACT_REQUIREMENTS_REQUIRED')
        slots=requirements['slots'];scope=requirements['scope']
        if (not all(type(s) is CandidateSlot for s in slots) or
            scope.get('instrument_id')!=asset.get('instrument_id') or scope.get('rules_hash')!=rules_hash or
            requirements.get('requirements_sha256')!=_digest({'scope':scope,'cutoffs':requirements['cutoffs'],'slots':[asdict(s) for s in slots]})):
            return blocked('LIFECYCLE_COMPONENT_REQUIREMENT_DIGEST_OR_SCOPE_MISMATCH')
        expected={s.slot_id:s for s in slots}
        if len(expected)!=len(slots):return blocked('LIFECYCLE_DUPLICATE_REQUIRED_SLOT')
        if not components:return blocked('LIFECYCLE_COMPONENTS_NOT_SUPPLIED')
        seen=set();rows=[]
        for c in components:
            if type(c) not in (PAComponentBinding, GBComponentBinding, GRConfirmedComponentBinding) or c.slot_id not in expected or c.slot_id in seen:
                return blocked('LIFECYCLE_COMPONENT_SLOT_OUTSIDE_OR_DUPLICATED')
            seen.add(c.slot_id);s=expected[c.slot_id]
            gb_observation=None;no_birth=False
            if type(c) is PAComponentBinding and s.method=='PA':
                from .pa_inventory_component import recompute_pa_inventory_component
                r=recompute_pa_inventory_component(frames,asset,s,catalogs,c.catalog_clocks,c.component,cutoff=cutoff,rules_hash=rules_hash)
                ok=r.get('status')=='PARTIAL_PA_COMPONENT_RECOMPUTED' and r.get('source_lane')=='ACTUAL_REVIEW_ONLY'
                from .pa_inventory_v2_component import PAInventoryV2ComponentInput
                if type(c.component) is PAInventoryV2ComponentInput:
                    bound=(r.get('slot_id')==s.slot_id and r.get('component_sha256')==_digest({k:v for k,v in r.items() if k!='component_sha256'}))
                    no_birth=(bound and r.get('status')=='V2_PA_TECHNICAL_NEGATIVE_SLOT_RECOMPUTED' and r.get('signal_state')=='FALSE'
                              and r.get('canonical_pa_signal_event_id') is None and r.get('technical_paths')=={})
                    resolved=(r.get('technical_slot_resolution') or {}).get('technical_slot_complete') is True
                    ok=no_birth or (bound and (r.get('status')=='PARTIAL_V2_PA_COMPONENT_RECOMPUTED' or
                                              (r.get('status')=='V2_PA_TECHNICAL_SLOT_ALL_EIGHT_RESOLVED' and resolved)))
                    kind='PA_V2'
                else:kind='PA'
            elif type(c) is GBComponentBinding and s.method=='G' and s.rule in ('G3','G4'):
                if c.prepared_requests is None:
                    from .gb_actual_phase_v2 import project_actual_gb
                    r=project_actual_gb(s,frames,c.clocks,latest_decision_at=cutoff)
                    no_birth=(r.get('status')=='NO_BIRTH_TECHNICALLY_VERIFIED' and r.get('actual_clock_binding_verified') is True and r.get('technical_no_birth') is True)
                    ok=no_birth or (r.get('status')=='ACTUAL_TECHNICAL_PHASE' and r.get('actual_clock_binding_verified') is True)
                    if ok and not no_birth:
                        # Same freshly verified projection, no second raw
                        # calculation, no extra G5/G6 formal candidate.
                        from .gb_observation_stage_v2 import _observe
                        stage=_observe(r['phase_projection'],True)
                        gb_observation=stage.get('status') if stage.get('actual_source_verified') is True else 'UNKNOWN'
                    kind='GB'
                else:
                    # The explicit quote window cannot fall back to an
                    # unfilled technical-only phase if its evidence is absent.
                    from .gb_confirmed_quote_v2 import verify_actual_gb_clean_confirmed_window
                    r=verify_actual_gb_clean_confirmed_window(s,frames,c.clocks,prepared_requests=c.prepared_requests,latest_decision_at=cutoff)
                    ok=r.get('status')=='ACTUAL_CLEAN_GB_WINDOW_COMPONENT' and r.get('actual_source_verified') is True
                    kind='GB_CONFIRMED'
            elif type(c) is GRConfirmedComponentBinding and s.method=='G' and s.rule in ('G1','G2'):
                from .historical_lifecycle_v2 import verify_actual_gr_clean_confirmed_window
                r=verify_actual_gr_clean_confirmed_window(s,frames,c.prior_clock,c.signal_clock,
                    confirmation_clocks=c.confirmation_clocks,prepared_requests=c.prepared_requests)
                ok=r.get('status')=='CONFIRMED_CLEAN_WINDOW_COMPONENT_VERIFIED' and r.get('actual_source_verified') is True
                kind='GR_CONFIRMED'
            else:return blocked('LIFECYCLE_COMPONENT_METHOD_SLOT_MISMATCH')
            reason=r.get('reason')
            state=r.get('status')
            def safe(v):return v if isinstance(v,str) and v.isascii() and v.replace('_','').isalnum() else 'UNVERIFIED'
            rows.append({'slot_id':s.slot_id,'kind':kind,'technical_component_recomputed':bool(ok),
                         'status':safe(state),'reason':safe(reason),'technical_no_birth':bool(no_birth),
                         'observation_status':safe(gb_observation) if gb_observation is not None else None})
        n=sum(x['technical_component_recomputed'] for x in rows)
        return {'status':'COMPONENTS_RECOMPUTED_ONLY' if n==len(rows) else 'PARTIAL_OR_UNKNOWN',
                'reason':'COMPLETE_CURRENT_INVENTORY_REMAINS_SEPARATE','component_count':len(rows),
                'recomputed_components':n,'components':rows,'formal_exhaustive':False,
                'formal_replay_verified':False,'live_inventory_ready':False}
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,ArithmeticError):
        return blocked('LIFECYCLE_COMPONENT_INPUT_INVALID')
