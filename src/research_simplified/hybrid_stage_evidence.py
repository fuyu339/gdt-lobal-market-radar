"""Source-side evidence for opt-in phase scoring; no weights or legacy score use."""
from math import isfinite
from .hybrid_math import _T_quality_scalars,digest,_stamp

def _fact(state,basis,value=None):
    q={'state':state,'basis':basis}
    if state=='MEASURED':q['value']=value
    return q

def _truth(v,basis):
    return _fact('TRUE'if v is True else 'FALSE'if v is False else 'UNKNOWN',basis)

def _unknown(basis):return _fact('UNKNOWN',basis)

def _ratio(v,basis):
    if type(v)not in(int,float)or not isfinite(v)or not 0<=v<=1:return _unknown(basis)
    return _fact('MEASURED',basis,float(v))

def prior_reaction_claims(evidence,identity,local_evidence):
    """Use only independent same-role reactions already available BEFORE latest
    observation; the current approach candle cannot award historical reaction."""
    if evidence is None or (local_evidence or {}).get('attention_same_event')is not True:return None
    matches=evidence.valid.get(identity,[])
    if len(matches)!=1:return None
    _,z,a=matches[0];led=a.retained_ledger;role=identity[3];n=len(evidence.frame)
    if not(a.state=='MATCH'and a.expected_status=='VALID'and a.expected_role==role and a.original_kind==z.kind==role
           and led and len({x[0]for x in led})==len(led)==z.test_count
           and all(x[4]=='CONFIRMED'and x[2]is not None and 0<=x[0]<=x[2]<n for x in led)):return None
    # Exact original anchors and initial role-confirmation proof are already
    # scored. Only a distinct post-origin reaction, fully observed before the
    # current approach, can contribute incremental reaction quality.
    try:
        anchors=tuple(int(evidence.frame.index.get_loc(t))for t in z.anchor_dates)
        path=a.event_path
        if len(anchors)!=2 or len(set(anchors))!=2 or len(path)!=1 or path[0][0]!='ORIGIN_CONFIRMED' or path[0][2]!=role:return None
        if set(anchors)-{x[0]for x in led}:return None
        origin=path[0][1]
        if any(x[2]>origin for x in led if x[0]in anchors):return None
        prior=[x for x in led if x[0]not in anchors and x[0]>origin and len(x)>=6 and x[2]<n-1 and x[5]<n-1]
    except (ValueError,KeyError,TypeError,AttributeError,IndexError):return None
    if not prior:return None
    def exact(x):return [_stamp(evidence.frame.index[x[k]])for k in (0,1,2,5)]+[float(x[3]),x[4]]
    return {'original':[exact(x)for x in led if x[0]in anchors],'extra':[exact(x)for x in prior],
            'quality':_T_quality_scalars(len(prior),max(x[3]for x in prior),n-1-max(x[0]for x in prior),('horizontal',))['reaction']/100}

def prior_reaction_quality(evidence,identity,local_evidence):
    claim=prior_reaction_claims(evidence,identity,local_evidence)
    return None if claim is None else claim['quality']

def build(*,candidate_id,strategy,row,position_original_role,proximity=None,local_evidence=None,
          conditional_reference=None,replay_state=None,phase=None,projection_verified=False,current_close=None,historical_reaction_quality=None):
    """Called only from the candidate producer with independent raw atoms.

    A geometry/role fact is not trade qualification; original A remains distinct
    from present post-break role. No legacy score totals or component inputs.
    """
    if strategy not in ('PA','G1','G2','G3','G4','G5','G6') or row['candidate_id']!=candidate_id:
        raise ValueError('STAGE_EVIDENCE_ID')
    f={'position_geometry':_truth(row.get('local_geometry'),'INDEPENDENT_RAW_GEOMETRY_A'),
       'position_independent_anchor':_truth(row.get('independent_anchor'),'INDEPENDENT_ORIGINAL_ANCHOR_A'),
       'position_original_role':_truth(position_original_role,'ORIGINAL_ROLE_AT_A_NOT_POST_BREAK_ROLE'),
       'background_context':_unknown('ADDITIONAL_SAME_EVENT_HIGHER_CONTEXT_UNPROVED'),
       'attention_incremental':_unknown('NO_DISTINCT_ATTENTION_ATOM_TRANSPORT_OLD_COMPOSITE_NOT_REUSED'),
       'layout_geometry':_unknown('DISTINCT_LAYOUT_GEOMETRY_NOT_PROVED_BY_POSITION_ALONE'),
       'protection_valid':_unknown('FROZEN_GEOMETRIC_PROTECTION_UNPROVED'),
       'target_rr_quality':_unknown('FULL_FIRST_OBSTACLE_AND_COST_UNPROVED'),
       'freshness':_unknown('ACTUAL_KNOWLEDGE_AGE_UNPROVED_NOMINAL_NOT_SUBSTITUTED')}
    if strategy=='PA':
        f['pa_standard_shape']=_truth(True,'INDEPENDENT_COMPLETE_STANDARD_PA_PATTERN_B')
        checks=row['quality_checks'];ks=[checks.get('K1'),checks.get('K3')]
        lo=sum(x is True for x in ks)/2;hi=(sum(x is True for x in ks)+sum(x is None for x in ks))/2
        f['pa_shape_quality']=_fact('MEASURED','INDEPENDENT_K1_K3_SHAPE_CHECKS_ONLY',lo if lo==hi else [lo,hi])
        f['pa_position_behavior']=_truth(checks.get('K2'),'INDEPENDENT_K2_ZONE_RESPONSE_NOT_SHAPE')
        if conditional_reference is not None and conditional_reference.get('scope')=='PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY' and conditional_reference.get('score_authority')is False:
            f['protection_valid']=_truth(conditional_reference.get('nominal_protection_valid'),'FROZEN_PA_SIGNAL_EXTREME_AND_ZONE_BUFFER_CONDITIONAL_TICK')
    elif strategy in ('G1','G2'):
        pr=proximity or {}
        f['g12_approach']=_truth(pr.get('approach'),'EXISTING_CURRENT_APPROACH_OR_GATE_NO_FUTURE_REVERSAL')
        # Current close distance, not maximum favorable wick or future candle.
        values=[1-float(pr[k])/scale for k,scale in (('distance_pct',5),('distance_atr',3)) if type(pr.get(k))in(int,float)and isfinite(pr[k])and pr[k]>=0]
        f['g12_proximity_quality']=_ratio(1. if pr.get('current_bar_touches') is True else max(0.,min(1.,max(values)))if values else None,'CLOSE_DISTANCE_RELATIVE_TO_EXISTING_OR_PROXIMITY_GATE')
        f['g12_historical_reaction_quality']=_ratio(historical_reaction_quality,'INDEPENDENT_EXTRA_POST_ORIGIN_SAME_ROLE_REACTION_FULLY_OBSERVED_BEFORE_CURRENT_APPROACH')
    else:
        state=replay_state or {};stage=phase or {}
        b=state.get('breakout_idx');c=state.get('first_idx')
        f['breakout_valid']=_truth(type(b)is int and b>=0 if state else None,'EXACT_ORIGINAL_BREAKOUT_B_REPLAY_PARITY')
        f['breakout_quality']=_unknown('DISTINCT_BREAKOUT_BODY_OR_STRENGTH_NOT_RETAINED_THRESHOLD_NOT_DUPLICATED')
        if strategy in ('G3','G4'):
            f['c_first_independent_retest']=_truth(True if type(b)is int and type(c)is int and b<c and stage.get('confirm')is True else None,'EXACT_FIRST_STANDARD_RETEST_C_NO_SECOND_RETEST_REQUIRED')
        else:
            # Future C explicitly remains future; geometry is independently
            # projected only for a source-proved dynamic A path, not both
            # the original position geometry and a second score for it.
            f['future_layout_geometry']=_truth(True if projection_verified is True else None,'INDEPENDENT_CURRENT_DYNAMIC_PROJECTION_NOT_FUTURE_TOUCH')
            f['future_layout_accessibility']=_unknown('CURRENT_REFERENCE_ACCESSIBILITY_UNPROVED_NO_FUTURE_TOUCH')
            f['target_valid']=_unknown('FULL_FIRST_OBSTACLE_UNPROVED')
        stop=state.get('stop');d=row.get('direction')
        if type(stop)in(int,float) and type(current_close)in(int,float) and isfinite(stop)and isfinite(current_close) and state.get('status')in('ACTIVE','OBSERVE'):
            f['protection_valid']=_truth(0<stop<current_close if d=='long'else stop>current_close>0 if d=='short'else None,'FROZEN_BREAKOUT_BUFFER_MODEL_PROTECTION_UNTOUCHED_CONDITIONAL_ONLY')
    return {'schema':'GDT_STAGE_SCORE_FACTS_V1','candidate_id':candidate_id,'facts':f}

def attach_ownership(detail,*,source,frame_sha,zone_key,anchors,origin_role_material,
                     frame,signal_indices=(),phase_material=None,proximity=None,
                     reaction_claims=None,projection_material=None):
    """Source producer only: material commitments are private, not a signer.
    Never derive independence from a fact name or candidate ID. Resource
    subjects bind underlying exact source structure or observed bar clocks.
    """
    evidence=detail.get('stage_score_evidence')
    if not evidence or evidence['candidate_id']!=detail['candidate_id']:return
    facts=evidence['facts'];period=detail['origin_period'];scope=[detail['instrument_id'],source,period]
    structure=scope+[zone_key];anchor_labels=list(anchors)
    if not anchor_labels or len(set(anchor_labels))!=len(anchor_labels):return
    def atom(kind,subject,material):
        sm={'source':scope,'identity':subject};om={'source_frame_sha256':frame_sha,'evidence':material}
        return {'kind':kind,'subject':digest(sm),'observation':digest(om),'subject_material':sm,'observation_material':om}
    atoms={}
    def put(name,kind,subject,proof):
        q=facts.get(name)
        if q and q['state'] in ('TRUE','MEASURED') and proof is not None:
            atoms.setdefault(name,[]).append(atom(kind,subject,proof))
    put('position_geometry','POSITION_RAW_GEOMETRY',structure,{'exact_origin_geometry':zone_key})
    put('position_independent_anchor','POSITION_ANCHOR_SET',structure,{'anchor_labels':anchor_labels})
    put('position_original_role','POSITION_ORIGINAL_ROLE',structure,origin_role_material)
    # Period metadata independently derives from the same verified source
    # origin, not from its direction or reaction magnitude.
    atoms['position_timeframe_quality']=[atom('POSITION_ORIGIN_TIMEFRAME',structure,{'origin_period':period,'source_period_identity':scope})]
    if reaction_claims is not None:
        for label,kind,name in [('original','ORIGINAL_ROLE_REACTION','position_original_role'),('extra','EXTRA_INDEPENDENT_REACTION','g12_historical_reaction_quality')]:
            for x in reaction_claims[label]:
                put(name,kind,scope+[x[0]],{'reaction_clock_and_magnitude':x})
    def bars(indices):
        return [[_stamp(frame.index[i]),*[float(frame.iloc[i][k]).hex()for k in ('open','high','low','close')]]for i in indices]
    indices=tuple(signal_indices);clocks=[_stamp(frame.index[i])for i in indices]
    event_subject=scope+[clocks,detail['direction']]
    pattern=detail.get('pattern');strategy=detail['strategy']
    if strategy=='PA' and indices:
        signal=bars(indices);meta=phase_material or {};checks=meta.get('checks',{});start=indices[0];last=indices[-1]
        put('pa_standard_shape','PA_STANDARD_PATTERN',event_subject,{'bars':signal,'standard_pattern':pattern})
        from src.production.pa import _combined,_pattern_metrics
        sig=_combined(frame,start,last);F,*_=_pattern_metrics(sig)
        if type(checks.get('K1'))is bool and meta.get('atr_prior') is not None and start>=20:
            med=float((frame.iloc[start-20:start].high-frame.iloc[start-20:start].low).median())
            put('pa_shape_quality','PA_K1_SHAPE',event_subject,{'pattern_extent':float(F),'prior_ATR':meta['atr_prior'],'prior20_median_range':med,'result':checks['K1']})
        if type(checks.get('K3'))is bool and start>=1:
            put('pa_shape_quality','PA_K3_SHAPE',event_subject,{'left_bar':bars([start-1]),'pattern_open':float(sig['open']),'pattern_close':float(sig['close']),'pattern_extent':float(F),'result':checks['K3']})
        put('pa_position_behavior','PA_K2_ZONE_RESPONSE',event_subject+[zone_key],{'bars':signal,'projected_zone_bounds':meta.get('projected_bounds'),'prior_ATR':meta.get('atr_prior'),'zone_response':checks.get('K2')})
        put('protection_valid','CONDITIONAL_PA_PROTECTION',event_subject+[zone_key],detail.get('conditional_reference'))
    elif strategy in ('G1','G2') and indices and proximity:
        event_subject+= [zone_key]
        put('g12_approach','G12_APPROACH_GATE',event_subject,{'current_bar':bars(indices),'approach_gate':{k:proximity.get(k)for k in ('approach','adverse_close','current_bar_touches','percent_pass','atr_pass')}})
        put('g12_proximity_quality','G12_CLOSE_DISTANCE',event_subject,{'distance_pct':proximity.get('distance_pct'),'distance_atr':proximity.get('distance_atr'),'bar_touches':proximity.get('current_bar_touches')})
    elif strategy in ('G3','G4','G5','G6') and indices and phase_material:
        b=indices[0];bs=scope+[_stamp(frame.index[b]),zone_key,detail['direction']]
        put('breakout_valid','G_BREAKOUT_B',bs,{'breakout_bar':bars([b]),'replayed_breakout_idx':phase_material['breakout_idx'],'breakout_boundary':phase_material.get('breakout_bounds'),'prior_ATR':phase_material.get('breakout_atr'),'original_buffer':phase_material.get('breakout_buffer')})
        if len(indices)==2:
            c=indices[1];cs=scope+[_stamp(frame.index[c]),zone_key,detail['direction']]
            put('c_first_independent_retest','G_FIRST_RETEST_C',cs,{'first_retest_bar':bars([c]),'replayed_first_idx':phase_material['first_idx'],'breakout_clock':_stamp(frame.index[b])})
        put('future_layout_geometry','CURRENT_PROJECTED_LAYOUT',structure+[_stamp(frame.index[-1])],projection_material)
        put('protection_valid','CONDITIONAL_G_BREAKOUT_PROTECTION',bs,{'frozen_model_stop':phase_material.get('stop'),'post_breakout_status':phase_material.get('status'),'evaluation_clock':_stamp(frame.index[-1]),'current_close':float(frame.close.iloc[-1])})
    payload={'schema':'GDT_STAGE_PROOF_OWNERSHIP_V1','candidate_id':detail['candidate_id'],'snapshot_id':detail['snapshot_id'],'atoms':atoms}
    detail['stage_proof_ownership']={**payload,'ownership_sha256':digest(payload)}
