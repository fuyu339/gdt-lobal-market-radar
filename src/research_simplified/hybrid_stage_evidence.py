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

def g12_proximity_ratio(pr):
    """Replay the existing close-distance/OR gate quality scale; no new weights."""
    values=[1-float(pr[k])/scale for k,scale in (('distance_pct',5),('distance_atr',3)) if type(pr.get(k))in(int,float)and isfinite(pr[k])and pr[k]>=0]
    return 1. if pr.get('current_bar_touches') is True else max(0.,min(1.,max(values)))if values else None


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
        f['g12_proximity_quality']=_ratio(g12_proximity_ratio(pr),'CLOSE_DISTANCE_RELATIVE_TO_EXISTING_OR_PROXIMITY_GATE')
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
                     reaction_claims=None,projection_material=None,proximity_atr=None):
    """Source producer only: material commitments are private, not a signer.
    Never derive independence from a fact name or candidate ID. Resource
    subjects bind underlying exact source structure or observed bar clocks.
    """
    # Bind the exact producer source before any plan or receipt is sealed.
    # The owner handoff later confirms this same source; if it was absent
    # here, private-lane token replay could reject the first plan but accept
    # a different plan after the handoff added source, breaking byte parity.
    if detail.get('lane')=='PRIVATE_CURRENT_PRODUCT':
        if not isinstance(source,str) or not source or ('source' in detail and detail['source']!=source):
            raise ValueError('OWNERSHIP_PRODUCER_SOURCE_MISMATCH')
        detail['source']=source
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
                put(name,kind,scope+[x[0]],{'reaction_clock_and_magnitude':x,'exact_origin_geometry':zone_key})
    def bars(indices):
        return [[_stamp(frame.index[i]),*[float(frame.iloc[i][k]).hex()for k in ('open','high','low','close')]]for i in indices]
    indices=tuple(signal_indices);clocks=[_stamp(frame.index[i])for i in indices]
    event_subject=scope+[clocks,detail['direction']]
    pattern=detail.get('pattern');strategy=detail['strategy']
    if strategy=='PA' and indices:
        signal=bars(indices);meta=phase_material or {};checks=meta.get('checks',{});start=indices[0];last=indices[-1]
        put('pa_standard_shape','PA_STANDARD_PATTERN',event_subject,{'bars':signal,'standard_pattern':pattern,'signal_atr_prior':meta.get('atr_prior'),'signal_projected_bounds':meta.get('projected_bounds'),'signal_closed':[bool(frame.iloc[j]['is_closed']) for j in indices]})
        from src.production.pa import _combined,_pattern_metrics
        sig=_combined(frame,start,last);F,*_=_pattern_metrics(sig)
        if type(checks.get('K1'))is bool and meta.get('atr_prior') is not None and start>=20:
            med=float((frame.iloc[start-20:start].high-frame.iloc[start-20:start].low).median())
            put('pa_shape_quality','PA_K1_SHAPE',event_subject,{'pattern_extent':float(F),'prior_ATR':meta['atr_prior'],'prior20_median_range':med,'prior20_bars':bars(range(start-20,start)),'prior20_closed':[bool(frame.iloc[j]['is_closed']) for j in range(start-20,start)],'result':checks['K1']})
        if type(checks.get('K3'))is bool and start>=1:
            put('pa_shape_quality','PA_K3_SHAPE',event_subject,{'left_bar':bars([start-1]),'left_closed':bool(frame.iloc[start-1]['is_closed']),'pattern_open':float(sig['open']),'pattern_close':float(sig['close']),'pattern_extent':float(F),'result':checks['K3']})
        put('pa_position_behavior','PA_K2_ZONE_RESPONSE',event_subject+[zone_key],{'bars':signal,'projected_zone_bounds':meta.get('projected_bounds'),'prior_ATR':meta.get('atr_prior'),'zone_response':checks.get('K2')})
        put('protection_valid','CONDITIONAL_PA_PROTECTION',event_subject+[zone_key],detail.get('conditional_reference'))
    elif strategy in ('G1','G2') and indices and proximity:
        event_subject+= [zone_key]
        approach={'current_bar':bars(indices),'proximity_ATR':proximity_atr,'current_bar_closed':[bool(frame.iloc[j]['is_closed']) for j in indices],'projected_bounds':detail.get('layout_geometry_bounds'),'approach_gate':{k:proximity.get(k)for k in ('approach','adverse_close','current_bar_touches','percent_pass','atr_pass')}}
        ref=detail.get('conditional_reference')
        if isinstance(ref,dict) and ref.get('scope')=='PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY':
            pl=ref.get('prospective_layout')
            if isinstance(pl,dict) and pl.get('reference_buffer_basis') is not None:
                approach['prospective_reference']=pl
                approach['known_local_obstacle']=ref.get('nearest_known_local_obstacle')
        put('g12_approach','G12_APPROACH_GATE',event_subject,approach)
        put('g12_proximity_quality','G12_CLOSE_DISTANCE',event_subject,{'distance_pct':proximity.get('distance_pct'),'distance_atr':proximity.get('distance_atr'),'bar_touches':proximity.get('current_bar_touches')})
    elif strategy in ('G3','G4','G5','G6') and indices and phase_material:
        b=indices[0];bs=scope+[_stamp(frame.index[b]),zone_key,detail['direction']]
        put('breakout_valid','G_BREAKOUT_B',bs,{'breakout_bar':bars([b]),'breakout_closed':bool(frame.iloc[b]['is_closed']),'replayed_breakout_idx':phase_material['breakout_idx'],'breakout_boundary':phase_material.get('breakout_bounds'),'prior_ATR':phase_material.get('breakout_atr'),'original_buffer':phase_material.get('breakout_buffer'),'tick_size':(phase_material.get('layout_basis')or {}).get('tick_size')})
        if len(indices)==2:
            c=indices[1];cs=scope+[_stamp(frame.index[c]),zone_key,detail['direction']]
            put('c_first_independent_retest','G_FIRST_RETEST_C',cs,{'first_retest_bar':bars([c]),'replayed_first_idx':phase_material['first_idx'],'breakout_clock':_stamp(frame.index[b]),
                'B_to_C_prefix':bars(range(b+1,c+1)),'prefix_bounds':phase_material.get('C_prefix_bounds'),
                'prefix_closed':[bool(frame.iloc[j]['is_closed']) for j in range(b+1,c+1)]})
        put('future_layout_geometry','CURRENT_PROJECTED_LAYOUT',structure+[_stamp(frame.index[-1])],projection_material)
        protection={'frozen_model_stop':phase_material.get('stop'),'post_breakout_status':phase_material.get('status'),'evaluation_clock':_stamp(frame.index[-1]),'current_close':float(frame.close.iloc[-1]),
                    'post_B_prefix':bars(range(b+1,len(frame))),'prefix_bounds':phase_material.get('protection_prefix_bounds'),
                    'prefix_closed':[bool(frame.iloc[j]['is_closed']) for j in range(b+1,len(frame))]}
        if phase_material.get('layout_basis')is not None:protection['layout_basis']=phase_material['layout_basis']
        if phase_material.get('nominal_lifecycle')is not None:protection['nominal_lifecycle']=phase_material['nominal_lifecycle']
        put('protection_valid','CONDITIONAL_G_BREAKOUT_PROTECTION',bs,protection)
    payload={'schema':'GDT_STAGE_PROOF_OWNERSHIP_V1','candidate_id':detail['candidate_id'],'snapshot_id':detail['snapshot_id'],'atoms':atoms}
    detail['stage_proof_ownership']={**payload,'ownership_sha256':digest(payload)}


def attach_synthetic_distinct_r_structure_diagnostic(detail,*,evidence,identity,source,frame_sha,signal_indices):
    """One frozen R_structure contribution, no C/T/slope/retracement reuse.

    Initial synthetic-only validation. Require exact original/current horizontal
    role, complete reaction windows, and six disjoint causal pivot windows.
    Do not count any current approach, PA shape, original anchor, extra
    historical reaction, or higher-period direction contribution.
    """
    if detail.get('lane')!='SYNTHETIC_ONLY' or source!='SYNTHETIC_FIXTURE':
        return False
    return _attach_distinct_r_structure(detail,evidence=evidence,identity=identity,source=source,
                                      frame_sha=frame_sha,signal_indices=signal_indices)


def _attach_distinct_r_structure(detail,*,evidence,identity,source,frame_sha,signal_indices):
    from .hybrid_current_kernel import _frame_digest
    from .hybrid_local_evidence import CurrentG12Evidence
    from src.production.structure import production_pivots
    if (detail.get('strategy') not in ('G1','G2') or type(evidence)is not CurrentG12Evidence
        or detail.get('origin_period')!='D1' or evidence.period!='D1'):
        return False
    f=evidence.frame;n=len(f);scope=[detail['instrument_id'],source,'D1']
    if (_frame_digest(f)[1]!=frame_sha or tuple(signal_indices)!=(n-1,)
        or detail.get('current_market_label')!=_stamp(f.index[-1])):return False
    matches=evidence.valid.get(identity,[])
    if len(matches)!=1:return False
    _,z,a=matches[0];led=a.retained_ledger
    if not (a.state=='MATCH' and a.expected_status=='VALID' and a.original_kind==a.expected_role==z.kind==identity[3]
        and led and len(led)==len({x[0]for x in led})==z.test_count
        and all(len(x)>=6 and x[4]=='CONFIRMED' and type(x[5])is int
                and 0<=x[0]<=x[2]<=x[5]<n-1 for x in led)):return False
    anchor_indices={int(f.index.get_loc(t)) for t in z.anchor_dates}
    if not anchor_indices or not anchor_indices<={x[0]for x in led}:return False
    # Exclude every original and extra reaction: include prior ATR20
    # dependency, left pivot confirmation and the final reaction bar.
    used={n-1}
    for x in led:used.update(range(max(0,x[0]-21),x[5]+1))
    pt=[p for role in ('support','resistance') for p in [q for q in evidence.points if q[1]==role][-3:]]
    if len(pt)!=6:return False
    prod=production_pivots(f,'D1')
    production={(p.anchor_idx,p.kind,float(p.price).hex(),p.confirmed_idx) for p in prod}
    windows=[];values={}
    for i,kind,v,end in pt:
        if (i,kind,float(v).hex(),end) not in production or end!=i+2 or end>=n-1:return False
        series=f.low if kind=='support' else f.high
        start=i
        while start>0 and float(series.iloc[start-1])==float(v):start-=1
        w=set(range(start-2,end+1))
        if min(w)<0 or w&used:return False
        windows.append([kind,_stamp(f.index[i]),_stamp(f.index[start-2]),_stamp(f.index[end]),float(v).hex()])
        values.setdefault(kind,[]).append(float(v))
    deltas=[b-a for vs in values.values() for a,b in zip(vs,vs[1:])]
    r=25*max(sum(v>0 for v in deltas),sum(v<0 for v in deltas))
    if r!=evidence.r_atom['R_structure']:return False
    o=detail.get('stage_proof_ownership');fact=detail.get('stage_score_evidence',{}).get('facts')
    if not isinstance(o,dict) or not isinstance(fact,dict) or fact.get('attention_incremental',{}).get('state')!='UNKNOWN':return False
    if (o.get('ownership_sha256')!=digest({k:v for k,v in o.items() if k!='ownership_sha256'})
        or o.get('candidate_id')!=detail['candidate_id'] or o.get('snapshot_id')!=detail['snapshot_id']):return False
    try:
        own=o['atoms']['position_geometry']
        if len(own)!=1:return False
        t=own[0]
        if (t['kind']!='POSITION_RAW_GEOMETRY' or digest(t['subject_material'])!=digest({'source':scope,'identity':scope+[identity]})
            or t['observation_material']['source_frame_sha256']!=frame_sha
            or digest(t['observation_material']['evidence']['exact_origin_geometry'])!=digest(identity)
            or t['subject']!=digest(t['subject_material']) or t['observation']!=digest(t['observation_material'])):return False
    except (KeyError,TypeError,ValueError):return False
    # This is the existing S arithmetic, not a mapping onto the new
    # five-point incremental Attention atom. The latter stays UNKNOWN:
    # no frozen explicit mapping between these two quantities.
    share=.30*.40*r
    proof={'source':scope,'frame_sha256':frame_sha,'pivot_windows':windows,
           'excluded_original_and_extra_reaction_windows':sorted(used),'candidate_id':detail['candidate_id'],
           'snapshot_id':detail['snapshot_id'],'R_structure':r}
    detail['conditional_distinct_r_structure']={'schema':'GDT_SYNTHETIC_DISTINCT_R_STRUCTURE_V1',
         'candidate_id':detail['candidate_id'],'snapshot_id':detail['snapshot_id'],'R_structure':r,
         'original_S_contribution':share,'pivot_count':6,'role_reactions_count':len(led),
         'proof_sha256':digest(proof),'score_authority':False,'incremental_mapping':'UNKNOWN_NO_FROZEN_MAPPING',
         'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
    return True

def attach_private_distinct_r_structure(detail,*,source_record,evidence):
    """Only an already source-validated private D1 scan/readback. No score authority."""
    from datetime import datetime,timedelta
    from .hybrid_current_kernel import _frame_digest
    from src.collectors.hybrid_twelve_current import PROVIDER
    try:
        if (detail.get('lane')!='PRIVATE_CURRENT_PRODUCT' or detail.get('M5')!='LOCKED'
            or detail.get('publication')!='BLOCKED_PRIVATE_ONLY' or detail.get('formal_trade_eligible') is not None
            or detail.get('actual_order') is not False or detail.get('execution_period')!='D1'
            or source_record['period']!='D1' or detail.get('roster_asset_id')!=source_record['asset']
            or detail.get('actual_capture_at')!=source_record['captured_at']):
            return False
        f=source_record['frame']
        if _frame_digest(f)[1]!=source_record['frame_sha256']:return False
        frame_sha=_frame_digest(f.iloc[-250:])[1]
        if (len(evidence.frame)!=250 or _frame_digest(evidence.frame)[1]!=frame_sha
            or datetime.fromisoformat(source_record['captured_at']) < datetime.fromisoformat(_stamp(evidence.frame.index[-1]))+timedelta(days=1)):
            return False
        pins=source_record['receipt_sha256s']
        if not pins or not all(isinstance(p,str) and len(p)==64 and all(c in '0123456789abcdef' for c in p) for p in pins):return False
        sid=digest([detail['instrument_id'],PROVIDER,'D1',source_record['captured_at'],frame_sha])
        if sid!=detail['snapshot_id']:return False
        geom=detail['stage_proof_ownership']['atoms']['position_geometry'][0]['observation_material']['evidence']['exact_origin_geometry']
        # JSON-restored tuple identity, including nested anchors.
        identity=tuple(tuple(v) if isinstance(v,list) else v for v in geom)
        if detail['candidate_id']!=digest([sid,detail['strategy'],identity,detail['direction']]):return False
        if not _attach_distinct_r_structure(detail,evidence=evidence,identity=identity,source=PROVIDER,
            frame_sha=frame_sha,signal_indices=(249,)):return False
        x=detail['conditional_distinct_r_structure']
        x.update(schema='GDT_PRIVATE_DISTINCT_R_STRUCTURE_V1',frame_sha256=frame_sha,
                 capture_at=source_record['captured_at'],source_receipt_set_sha256=digest(sorted(pins)),
                 full_attention='UNKNOWN',higher_period_independence='UNKNOWN')
        x['diagnostic_sha256']=digest(x)
        return True
    except (KeyError,TypeError,ValueError,AttributeError,IndexError):return False


def private_distinct_r_structure_display(detail):
    x=detail.get('conditional_distinct_r_structure')
    if not isinstance(x,dict):return None
    try:
        atom=detail['stage_proof_ownership']['atoms']['position_geometry'][0]
        if (x['schema']!='GDT_PRIVATE_DISTINCT_R_STRUCTURE_V1' or detail['lane']!='PRIVATE_CURRENT_PRODUCT'
            or x['diagnostic_sha256']!=digest({k:v for k,v in x.items() if k!='diagnostic_sha256'})
            or any(x[k]!=detail[k] for k in ('candidate_id','snapshot_id'))
            or x['capture_at']!=detail['actual_capture_at']
            or x['frame_sha256']!=atom['observation_material']['source_frame_sha256']
            or x['score_authority'] is not False or x['full_attention']!='UNKNOWN'
            or x['higher_period_independence']!='UNKNOWN' or x['incremental_mapping']!='UNKNOWN_NO_FROZEN_MAPPING'
            or x['pivot_count']!=6 or x['R_structure'] not in (0,25,50,75,100)
            or x['original_S_contribution']!=.30*.40*x['R_structure']):return None
        return {k:x[k] for k in ('R_structure','original_S_contribution','pivot_count','role_reactions_count','full_attention','higher_period_independence','incremental_mapping','score_authority')}
    except (KeyError,TypeError,ValueError,IndexError):return None
