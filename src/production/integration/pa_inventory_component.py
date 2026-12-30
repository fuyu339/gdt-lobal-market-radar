"""Narrow actual-only PA component consumer for the historical inventory.

Uses the same CandidateSlot, original verified catalogs/registry clocks and
approved frames as historical_inventory. Does not change that inventory's
hard completeness gate or assert current formal readiness. Explicit typed
per-path close inputs are observations, never an asserted historical result.
"""
from dataclasses import dataclass, field, replace
from typing import Mapping

import pandas as pd

from src.production.integration.historical_inventory import (
    CandidateSlot,VerifiedCutoffCatalog,authenticate_cutoff_catalog,_digest,_slot,
)
from src.production.integration.pa_adapter import (
    SnapshotClockEvidence,historical_prefix_digests,_utc,
)
from src.production.integration.pa_historical_lifecycle import (
    PAClosedStep,birth_pa_paths,replay_pa_closes,
)
from src.production.lifecycle import TERMINAL
from src.production.pa import PAContext

SCHEMA='GDT_PA_HISTORICAL_INVENTORY_COMPONENT_V1'


@dataclass(frozen=True)
class PAInventoryComponentInput:
    """Original verified PA context + typed chronological evidence per path.

    No archived evaluator boolean or event result is accepted. The original
    HistoricalPAEvidence is derived by the consumer from shared catalogs.
    """
    context: PAContext
    path_steps: Mapping[str, tuple[PAClosedStep,...]]=field(default_factory=dict)


def recompute_pa_inventory_component(frames,asset,slot,catalogs,catalog_clocks,component,*,cutoff,rules_hash):
    """Actual-only independently recomputed single PA slot and provable paths.

    Expected slot enumeration, native complete inventory, initial active set,
    alternative E paths and PA+ qualification still have their prior gates.
    Insufficient source/time evidence returns NOT_RUN; no synthetic fallback.
    """
    def out(reason,**extra):
        return {'schema':SCHEMA,'status':'NOT_RUN','reason':reason,'formal_eligible':None,
                'formal_net_RR':None,'formal_exhaustive':False,'live_inventory_ready':False,
                'formal_replay_verified':False,'M5':'LOCKED',**extra}
    try:
        from src.production.__main__ import rule_hash
        from .pa_inventory_v2_component import PAInventoryV2ComponentInput,recompute_pa_v2_inventory_component
        if isinstance(component,PAInventoryV2ComponentInput):
            # Native V2 has its own owner-pinned request/clock verifier.
            # Never coerce its seven-class snapshot to V1 horizontal catalog.
            return recompute_pa_v2_inventory_component(frames,asset,slot,component,cutoff=cutoff,rules_hash=rules_hash)
        c=_utc(cutoff)
        if asset.get('synthetic_contract_transport_only') is True or any(
            str(v.get('source_id','')).upper().startswith('SYNTHETIC') for v in asset.get('periods',{}).values()):
            return out('PA_COMPONENT_SYNTHETIC_SOURCE_FORBIDDEN')
        if (not isinstance(slot,CandidateSlot) or slot.method!='PA' or not isinstance(component,PAInventoryComponentInput)
            or not isinstance(component.context,PAContext) or not isinstance(component.path_steps,Mapping)
            or not isinstance(catalogs,Mapping) or not isinstance(catalog_clocks,Mapping)
            or c is None or c>pd.Timestamp.now(tz='UTC') or rules_hash!=rule_hash() or slot.rules_hash!=rules_hash
            or slot.instrument_id!=asset.get('instrument_id') or slot.timeframe not in asset.get('required_execution',())):
            return out('PA_COMPONENT_SCOPE_TYPE_OR_RULESET_UNVERIFIED')
        prior,signal=(_utc(slot.prior_as_of),_utc(slot.cutoff))
        f=frames[slot.timeframe];tf=slot.timeframe
        if None in (prior,signal) or not prior<signal<=c or signal not in f.index:
            return out('PA_COMPONENT_SIGNAL_SCOPE_MISMATCH')
        if (slot.rule not in {'PINBAR','ENGULFING'} or slot.signal_idx!=f.index.get_loc(signal)
            or slot.pattern_start_idx!=slot.signal_idx-(slot.rule=='ENGULFING') or slot.pattern_start_idx<1
            or prior!=_utc(f.index[slot.pattern_start_idx-1])):
            return out('PA_COMPONENT_PATTERN_CAUSAL_ROOT_MISMATCH')
        pk,sk=(tf,prior.isoformat()),(tf,signal.isoformat())
        pc,sc=catalogs.get(pk),catalogs.get(sk)
        pclock,sclock=catalog_clocks.get(pk),catalog_clocks.get(sk)
        if not all(isinstance(x,VerifiedCutoffCatalog) for x in (pc,sc)) or not all(isinstance(x,SnapshotClockEvidence) for x in (pclock,sclock)):
            return out('PA_COMPONENT_ORIGINAL_CATALOG_CLOCKS_MISSING')
        deadline=_utc(f.iloc[slot.pattern_start_idx]['bar_start'])
        signal_decision=_utc(sclock.decision_at)
        if deadline is None or signal_decision is None or not prior<=deadline<=signal<=signal_decision<=c:
            return out('PA_COMPONENT_ORIGINAL_CLOCK_ORDER_UNPROVED')
        # Independent original registry readback for both clocks. A catalog
        # that became known after the original pre-touch deadline cannot
        # create an alleged historical PA birth, even if now authenticated.
        checks=(
            authenticate_cutoff_catalog(pc,pclock,frames,asset,snapshot_id=slot.snapshot_id,
                timeframe=tf,market_as_of=prior,latest_decision_at=deadline,rules_hash=rules_hash),
            authenticate_cutoff_catalog(sc,sclock,frames,asset,snapshot_id=slot.snapshot_id,
                timeframe=tf,market_as_of=signal,latest_decision_at=signal_decision,rules_hash=rules_hash))
        if any(x.get('catalog_binding_verified') is not True for x in checks):
            return out('PA_COMPONENT_ORIGINAL_CATALOG_BY_DEADLINE_UNVERIFIED',
                       catalog_reasons=[x.get('reason') for x in checks])
        item=None
        if slot.zone_id is not None:
            items=[x for x in pc.zones if x.zone.zone_id==slot.zone_id and x.zone.zone_version==slot.zone_version]
            if len(items)!=1:return out('PA_COMPONENT_EXACT_ORIGINAL_ZONE_MISSING')
            item=items[0]
        expected=_slot('PA',asset,tf,slot.signal_idx,slot.pattern_start_idx,pc,sc,slot.rule,
                       slot.direction,item,slot.snapshot_id,rules_hash)
        if slot!=expected:return out('PA_COMPONENT_EXACT_SLOT_OR_CATALOG_PAYLOAD_MISMATCH')
        # Use the original structural adapter's own HistoricalPAEvidence
        # packer; the authenticated catalog item and exact slot were checked
        # above. Attach genuine clocks, not later fabricated cutoffs.
        from src.production.structure.formal_replay import build_historical_pa_evidence
        h=replace(build_historical_pa_evidence(pclock.snapshot,sclock.snapshot,slot.zone_id,slot.rule),
                  prior_clock=pclock,signal_clock=sclock)
        if h.evidence_reference!=_digest([pc.evidence_id,sc.evidence_id]):
            return out('PA_COMPONENT_ORIGINAL_EVIDENCE_BINDING_MISMATCH')
        b=birth_pa_paths(frames,asset,slot,component.context,h,known_at=signal_decision)
        if b.get('status')!='PARTIAL_TECHNICAL_PATH_BIRTHS':
            return out('PA_COMPONENT_TECHNICAL_BIRTH_NOT_PROVED',signal_state=b.get('signal_state'),
                       birth_reason=b.get('reason'))
        paths={e['frozen']['path_id']:e for e in b['births']}
        if set(component.path_steps)-set(paths):
            return out('PA_COMPONENT_UNMAPPED_PATH_INPUT_FORBIDDEN')
        results={}
        for path,e in paths.items():
            steps=component.path_steps.get(path,())
            if not isinstance(steps,tuple) or not all(isinstance(x,PAClosedStep) for x in steps):
                return out('PA_COMPONENT_TYPED_CLOSE_STEP_REQUIRED')
            # Each independently supplied prefix must equal the common
            # approved history through that step. No alternate candle or
            # later unapproved period data can certify a component.
            for x in steps:
                end=_utc(x.frames[tf].index[-1]);known=_utc(x.known_at)
                if (end is None or known is None or not signal<end<=known<=c or set(x.frames)!=set(frames)
                    or any(len(p)==0 or _utc(p.index[-1])>end for p in x.frames.values())
                    or historical_prefix_digests(x.frames,end)!=historical_prefix_digests(frames,end)):
                    return out('PA_COMPONENT_STEP_SOURCE_PREFIX_OR_CLOCK_MISMATCH')
            if not steps:
                results[path]={'status':'BIRTH_ONLY_TRANSITIONS_NOT_RUN','event_id':e['event_id']}
            else:
                replay=replay_pa_closes(frames,asset,slot,component.context,h,steps,path_id=path,known_at=signal_decision)
                state=(replay.get('event') or {}).get('status')
                last=_utc((replay.get('event') or {}).get('last_bar_time'))
                latest=_utc(f.index[f.index<=c][-1])
                results[path]={'status':replay.get('status'),'reason':replay.get('reason'),
                    'event_id':e['event_id'],'technical_state':state,'last_bar_time':None if last is None else last.isoformat(),
                    'terminal_or_latest_close_observed':state in TERMINAL or (state not in (None,'UNKNOWN','PATH_UNKNOWN') and last==latest),
                    'bridge_sha256':replay.get('bridge_sha256')}
        result=out('PA_COMPONENT_PARTIAL_NOT_FORMAL_INVENTORY',
            slot_id=slot.slot_id,canonical_pa_signal_event_id=b.get('canonical_pa_signal_event_id'),
            original_catalog_binding_sha256=[x['binding_sha256'] for x in checks],
            birth_bridge_sha256=b['bridge_sha256'],source_lane='ACTUAL_REVIEW_ONLY',
            technical_paths=results,unmapped_paths=b['unmapped_paths'],PA_plus=b['PA_plus'])
        result['status']='PARTIAL_PA_COMPONENT_RECOMPUTED'
        result['component_sha256']=_digest(result)
        return result
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError):
        return out('PA_COMPONENT_CONTRACT_REJECTED')
