"""Exact PA path clock transport from existing independently admitted sources.

No new signer, quotes or tariffs. Replays the same complete quote archive and
typed cost source used by automatic_strategy, and refuses later substitute
quotes even when their price or spread is preferable. Legacy adapter input
without these archives remains unproved for strict actual path RR.
"""
from dataclasses import replace
from hashlib import sha256
import json
from math import isclose
from src.production.decisions.score import cost_basis_payload,obstacle_archive_sha256,selected_geometry_sha256,score_input_sha256


def _sha(obj):
    return sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False,default=str).encode()).hexdigest()


def prepare(frame,asset,ctx,historical,signal_idx,cutoff,quote_archive,timed_cost,*,synthetic,explicit):
    """Validate source once per candidate; returned in-memory binder is not a signer."""
    from .automatic_strategy import (_quote_prefix,_cost,_bar_known_at,_utc,_pa_live_quote_suffix,
                                     QuoteArchiveInput,TimedCostInput)
    from .pa_adapter import pa_reference_in_execution_bucket
    if not isinstance(quote_archive,QuoteArchiveInput) or not isinstance(timed_cost,TimedCostInput):
        raise ValueError('PA_TYPED_EXECUTION_ARCHIVES_MISSING')
    if not synthetic and not explicit:
        raise ValueError('PA_ACTUAL_TWO_CLOCKS_REQUIRED')
    q=_quote_prefix(quote_archive,asset,ctx.timeframe,cutoff,synthetic)
    if (ctx.cost_basis!=timed_cost.basis or ctx.cost_source!=timed_cost.basis.source
        or ctx.quote.source!=quote_archive.source or _utc(ctx.quote.observed_at)!=q.index[-1]
        or (ctx.quote.buy,ctx.quote.sell)!=(float(q.ask.iloc[-1]),float(q.bid.iloc[-1]))):
        raise ValueError('PA_SOURCE_CONTEXT_QUOTE_OR_COST_MISMATCH')
    if any(not isclose(float(v)/ctx.tick,round(float(v)/ctx.tick),rel_tol=0.,abs_tol=1e-7)
           for row in q[['bid','ask']].itertuples(index=False,name=None)for v in row):
        raise ValueError('PA_QUOTE_OFF_VERIFIED_TICK_GRID')
    signal_known=_bar_known_at(frame,signal_idx,explicit_clock=explicit,
        decision_clock=historical.signal_clock if explicit else None)
    if _utc(quote_archive.complete_from)>signal_known:
        raise ValueError('PA_FIRST_QUOTE_SCOPE_INCOMPLETE')
    known_zone=_utc(historical.prior_clock.decision_at)if explicit else _utc(historical.prior_as_of)
    if not known_zone<=signal_known<q.index[-1]:
        raise ValueError('PA_SIGNAL_QUOTE_CLOCK_ORDER_UNPROVED')
    # Replay the suffix from the exact independently admitted source before
    # evaluating the PA kernel. An omitted or self-rehashed caller tape
    # cannot erase a real first target/protection observation in this archive.
    canonical_tape=_pa_live_quote_suffix(q,quote_archive,signal_known,_utc(frame.index[-1]),cutoff)
    full_tape=_pa_live_quote_suffix(q,quote_archive,signal_known,signal_known,cutoff)
    if full_tape is None:raise ValueError('PA_TYPED_FULL_QUOTE_HISTORY_MISSING')
    ctx=replace(ctx,live_quote_path=canonical_tape,typed_full_quote_path=full_tape)
    live_path_sha=canonical_tape.evidence_sha256 if canonical_tape is not None else None
    full_path_sha=full_tape.evidence_sha256
    source_digest=_sha([(str(t),float(r.bid),float(r.ask))for t,r in q.iterrows()])
    cost_digest=_sha(cost_basis_payload(timed_cost.basis))
    source_ref=_sha(quote_archive.source_reference)if quote_archive.source_reference else None
    cost_ref=_sha(timed_cost.source_reference)if timed_cost.source_reference else None

    def bind(path,direction,plan):
        ref=ctx.path_references.get(path.path_id)
        if (ref is None or ref.verified is not True or ref.first_available is not True
            or ref.source!=quote_archive.source):
            raise ValueError('PA_FIRST_PATH_QUOTE_UNPROVED')
        side='ask'if direction=='long'else'bid'
        after=q.loc[q.index>signal_known,side]
        if path.entry_type in ('breakout','limit'):
            if path.intended_entry is None:raise ValueError('PA_PATH_BOUNDARY_MISSING')
            after=after[after>=path.intended_entry]if (direction=='long')==(path.entry_type=='breakout')else after[after<=path.intended_entry]
        elif path.entry_type!='next_quote':
            raise ValueError('PA_PATH_ENTRY_TYPE_UNPROVED')
        if after.empty:raise ValueError('PA_FIRST_PATH_QUOTE_UNOBSERVED')
        at=after.index[0];price=float(after.iloc[0])
        if (at!=_utc(ref.observed_at) or price!=ref.price or
            not pa_reference_in_execution_bucket(frame,at)):
            raise ValueError('PA_FIRST_PATH_QUOTE_OR_SESSION_MISMATCH')
        win,loss=_cost(timed_cost,quote_archive,q,at,cutoff,asset['instrument_id'],direction,synthetic)
        if (win,loss)!=(ctx.cost_win,ctx.cost_loss):
            raise ValueError('PA_TYPED_COST_TOTAL_MISMATCH')
        if path.entry_reference is None or path.entry_reference!=price:
            raise ValueError('PA_REPLAY_ENTRY_REFERENCE_UNBOUND')
        history=plan.get('adapter_source_binding',{}).get('typed_full_quote_history_receipt')
        if history!={'status':'TYPED_FULL_QUOTE_HISTORY_VERIFIED_NO_BOUNDARY','evidence_sha256':full_path_sha,'actual_order_fill':None}:
            raise ValueError('PA_TYPED_FULL_QUOTE_HISTORY_UNPROVED')
        binding=plan.get('execution_binding')
        if (not isinstance(binding,dict) or binding.get('first_reference')!=price
            or binding.get('current_quote')!=float(q[side].iloc[-1]) or binding.get('cost_basis')!=cost_basis_payload(timed_cost.basis)):
            raise ValueError('PA_EXECUTION_OPERANDS_UNBOUND')
        # Independently reselect the nearest causal obstacle using the same
        # frozen origin/ATR/complete archive that generated this path.
        from src.production.pa import _target,TRUE
        geometry=binding.get('first_obstacle')
        if not isinstance(geometry,dict) or historical.zone is None:
            raise ValueError('PA_TYPED_FIRST_OBSTACLE_UNPROVED')
        origin=float(frame.iloc[signal_idx].close) if path.path_id=='E1' else path.intended_entry
        selected,status=_target(historical.obstacles,direction,origin,geometry['atr20_before_signal'],
                                frame.index[signal_idx],historical.zone.zone_id,complete=historical.obstacle_set_verified)
        if (status!=TRUE or selected is None or geometry['search_origin']!=origin
            or geometry['obstacle_id']!=selected.obstacle_id or geometry['lower']!=selected.lower
            or geometry['upper']!=selected.upper or geometry['role']!=selected.kind
            or geometry['stars']!=selected.stars or geometry['created_at']!=selected.created_at
            or geometry['confirmed_at']!=selected.confirmed_at
            or geometry['kind']!=('horizontal'if selected.evidence_type=='support_resistance' else selected.evidence_type)
            or binding['target']!=path.target or binding['stop']!=path.stop or binding['entry']!=path.effective_current_price
            or not isclose(path.target,selected.lower-geometry['target_buffer'] if direction=='long' else selected.upper+geometry['target_buffer'],rel_tol=1e-12,abs_tol=1e-12)):
            raise ValueError('PA_TYPED_FIRST_OBSTACLE_SELECTION_MISMATCH')
        selection={'obstacle_universe_sha256':obstacle_archive_sha256(historical.obstacles),
                   'selected_geometry_sha256':selected_geometry_sha256(binding)}
        times={'zone_known_at':known_zone,'obstacle_known_at':signal_known,
               'reference_at':at,'current_at':q.index[-1],'quote_verified_at':_utc(quote_archive.verified_at),
               'cost_verified_at':_utc(timed_cost.verified_at),'cost_effective_at':_utc(timed_cost.effective_from),
               'cost_valid_through':_utc(timed_cost.valid_through),'decision_at':_utc(cutoff)}
        receipt={'schema':'GDT_PA_TYPED_EXECUTION_CLOCK_V6','lane':'SYNTHETIC_ONLY'if synthetic else'ACTUAL_SOURCE_ADAPTER_ONLY',
                 'instrument_id':asset['instrument_id'],'snapshot_id':plan['snapshot_id'],'event_id':plan['event_id'],
                 'path_id':path.path_id,'direction':direction,'quote_side':side,
                 'quote_prefix_sha256':source_digest,'quote_source_reference_sha256':source_ref,
                 'typed_cost_sha256':cost_digest,'cost_source_reference_sha256':cost_ref,
                 'score_inputs_sha256':score_input_sha256(path.score_receipt),
                 'live_quote_path_sha256':live_path_sha,'typed_full_quote_path_sha256':full_path_sha,
                 'clock_times':{k:v.isoformat() for k,v in times.items()},
                 'actual_clock_verified':not synthetic and explicit,
                 'M5':'LOCKED','actual_fill':None,'formal_trade_eligible':None,'rr_high_reviewed':ctx.rr_gt8_reviewed,**selection}
        receipt['receipt_sha256']=_sha(receipt)
        return times,receipt
    return ctx,bind


def verify_plan_clock(plan, *, synthetic, actual_known_at):
    """Recheck the adapter-emitted path clock at the formal decision boundary.

    The receipt is not a source signer. Verify exact transport and causal/cost
    consistency so deleting, substituting or resealing only downstream clock
    metadata cannot leave the arithmetic gate qualified.
    """
    from datetime import datetime, timezone
    import re
    source=plan.get('adapter_source_binding')
    receipt=plan.get('pa_execution_clock_evidence')
    if not isinstance(source,dict):
        return False,'PA_TYPED_CLOCK_SOURCE_BINDING_MISSING'
    clock_sha=source.get('pa_execution_clock_sha256')
    if receipt is None and clock_sha is None:
        # Legacy engineering synthetic fixtures may have no typed archive.
        # Actual PA formal decisions always require the explicit path clock.
        return (True,'LEGACY_SYNTHETIC_CLOCK_NOT_CLAIMED') if synthetic else (False,'PA_TYPED_CLOCK_REQUIRED_ACTUAL')
    def proof(x):return type(x)is str and re.fullmatch('[0-9a-f]{64}',x) is not None
    def stamp(x):
        t=datetime.fromisoformat(str(x).replace('Z','+00:00'))
        if t.tzinfo is None:raise ValueError('naive')
        return t.astimezone(timezone.utc)
    try:
        if (type(receipt)is not dict or set(receipt)!={
                'schema','lane','instrument_id','snapshot_id','event_id','path_id','direction','quote_side',
                'quote_prefix_sha256','quote_source_reference_sha256','typed_cost_sha256','cost_source_reference_sha256','live_quote_path_sha256',
                'typed_full_quote_path_sha256','clock_times','actual_clock_verified','M5','actual_fill','formal_trade_eligible','receipt_sha256',
                'obstacle_universe_sha256','selected_geometry_sha256','rr_high_reviewed','score_inputs_sha256'}
                or receipt['schema']!='GDT_PA_TYPED_EXECUTION_CLOCK_V6'
                or receipt['lane']!=('SYNTHETIC_ONLY'if synthetic else'ACTUAL_SOURCE_ADAPTER_ONLY')
                or receipt['actual_clock_verified']is not (not synthetic)
                or receipt['M5']!='LOCKED' or receipt['actual_fill']is not None or receipt['formal_trade_eligible']is not None
                or not proof(clock_sha) or receipt['receipt_sha256']!=clock_sha
                or _sha({k:v for k,v in receipt.items() if k!='receipt_sha256'})!=clock_sha):
            return False,'PA_TYPED_CLOCK_RECEIPT_BINDING_MISMATCH'
        if (any(receipt[k]!=plan.get(k) for k in ('instrument_id','snapshot_id','event_id','path_id','direction'))
                or receipt['quote_side']!=('ask' if plan.get('direction')=='long' else'bid')
                or plan.get('direction') not in ('long','short')):
            return False,'PA_TYPED_CLOCK_SCOPE_MISMATCH'
        score_pin=receipt['score_inputs_sha256']
        if (score_pin is not None and not proof(score_pin)
                or score_pin is None and plan.get('score_verified') is True
                or 'score_inputs_sha256' not in source or score_pin!=source['score_inputs_sha256']
                or score_pin!=score_input_sha256(plan.get('score_receipt'))):
            return False,'PA_TYPED_SCORE_INPUT_SOURCE_BINDING_MISMATCH'
        if not proof(receipt['quote_prefix_sha256']) or not proof(receipt['typed_cost_sha256']):
            return False,'PA_TYPED_CLOCK_QUOTE_OR_COST_PIN_MISSING'
        for name in ('quote_source_reference_sha256','cost_source_reference_sha256'):
            if not proof(receipt[name]) and not (synthetic and receipt[name] is None):
                return False,'PA_TYPED_CLOCK_SOURCE_REFERENCE_MISSING'
        # The quote-source suffix was used by the kernel itself; the
        # downstream path's no-boundary receipt must point to that exact tape.
        tape_sha=receipt['live_quote_path_sha256']
        transport=source.get('live_quote_path_receipt')
        if tape_sha is None:
            if transport is not None:return False,'PA_TYPED_LIVE_QUOTE_SUFFIX_BINDING_MISMATCH'
        elif (not proof(tape_sha) or not isinstance(transport,dict)
              or transport.get('status')!='VERIFIED_NO_BOUNDARY'
              or transport.get('evidence_sha256')!=tape_sha or transport.get('actual_order_fill') is not None):
            return False,'PA_TYPED_LIVE_QUOTE_SUFFIX_BINDING_MISMATCH'
        history=source.get('typed_full_quote_history_receipt')
        if (not proof(receipt['typed_full_quote_path_sha256']) or
            history!={'status':'TYPED_FULL_QUOTE_HISTORY_VERIFIED_NO_BOUNDARY',
                      'evidence_sha256':receipt['typed_full_quote_path_sha256'],'actual_order_fill':None}):
            return False,'PA_TYPED_FULL_QUOTE_HISTORY_BINDING_MISMATCH'
        binding=plan.get('execution_binding')
        if (not isinstance(binding,dict) or binding.get('source')!=source
                or binding.get('cost_basis') is None or _sha(binding['cost_basis'])!=receipt['typed_cost_sha256']):
            return False,'PA_TYPED_CLOCK_COST_OR_EXECUTION_BINDING_MISMATCH'
        if (any(not proof(receipt[k]) or source.get(k)!=receipt[k] for k in ('obstacle_universe_sha256','selected_geometry_sha256'))
                or selected_geometry_sha256(binding)!=receipt['selected_geometry_sha256']):
            return False,'PA_TYPED_FIRST_OBSTACLE_SELECTION_BINDING_MISMATCH'
        if (receipt['rr_high_reviewed'] is not plan.get('rr_high_reviewed')
                or source.get('rr_high_reviewed') is not receipt['rr_high_reviewed']
                or receipt['rr_high_reviewed'] is not None and type(receipt['rr_high_reviewed']) is not bool):
            return False,'PA_HIGH_RR_REVIEW_BINDING_MISMATCH'
        times=receipt['clock_times']
        keys={'zone_known_at','obstacle_known_at','reference_at','current_at','quote_verified_at',
              'cost_verified_at','cost_effective_at','cost_valid_through','decision_at'}
        if type(times)is not dict or set(times)!=keys:return False,'PA_TYPED_CLOCK_TIMES_MISSING'
        t={k:stamp(v) for k,v in times.items()}
        if not (t['zone_known_at']<=t['obstacle_known_at']<t['reference_at']<=t['current_at']<=t['quote_verified_at']==t['decision_at']
            and t['cost_effective_at']<=t['reference_at']<=t['current_at']<=t['cost_valid_through']
            and t['cost_verified_at']<=t['decision_at'] and t['decision_at']==stamp(plan['analysis_cutoff'])):
            return False,'PA_TYPED_CLOCK_APPLICABILITY_MISMATCH'
        if not synthetic:
            if (actual_known_at is None or stamp(actual_known_at)!=max(t[k] for k in
                    ('zone_known_at','obstacle_known_at','quote_verified_at','cost_verified_at'))
                    or t['decision_at']>datetime.now(timezone.utc)):
                return False,'PA_TYPED_CLOCK_ACTUAL_KNOWN_AT_MISMATCH'
        elif actual_known_at is not None:
            return False,'PA_TYPED_CLOCK_SYNTHETIC_ACTUAL_FORBIDDEN'
        return True,'PA_TYPED_CLOCK_EXACT_TRANSPORT_VERIFIED'
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return False,'PA_TYPED_CLOCK_RECEIPT_INVALID'
