"""Private candidate evidence, no inferred price or public export."""
from copy import deepcopy


def build(*,score,strategy,physical_id,structure_id,origin_period,market_label,
          captured_at,synthetic,phase,original_role,current_role,
          a_nominal=None,b_nominal=None,c_nominal=None,d_nominal=None,
          pattern=None,current_close=None,layout_bounds=None,structure_edge=None,
          model_protection=None,formation_clock_basis='NOMINAL_OBSERVATION_ONLY',position_type='horizontal',conditional_reference=None,stage_score_evidence=None):
    # The explicit current reference adapter returns only conditional geometry.
    # Unknown/invalid protection must not become an actual stop or an RR.
    if conditional_reference is not None:
        if (conditional_reference.get('scope')!='PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY'
            or conditional_reference.get('score_authority') is not False
            or any(conditional_reference.get(k) is not None for k in ('actual_entry','actual_stop','target','reference_RR','formal_RR','formal_eligible'))):
            raise ValueError('CURRENT_REFERENCE_DETAIL_SCOPE')
        if conditional_reference.get('nominal_protection_valid') is True:
            model_protection=conditional_reference['conditional_model_protection']
    if stage_score_evidence is not None and (stage_score_evidence.get('schema')!='GDT_STAGE_SCORE_FACTS_V1' or stage_score_evidence.get('candidate_id')!=score['candidate_id']):
        raise ValueError('STAGE_SCORE_DETAIL_BINDING')
    threshold=60 if strategy in ('G5','G6') else 70
    # Frozen arithmetic unchanged. Overlay existing confirmed/early display
    # threshold only; no rank, target, quote or execution qualification.
    return {'schema':'GDT_PRIVATE_CANDIDATE_EVIDENCE_V1',
            'lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT',
            'publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED',
            'candidate_id':score['candidate_id'],'snapshot_id':score['snapshot_id'],
            'physical_id':physical_id,'structure_id':structure_id,
            'instrument_id':score['instrument_id'],'symbol':score['symbol'],'pool':score['pool'],
            'strategy':strategy,'direction':score['direction'],'execution_period':score['timeframe'],
            'origin_period':origin_period,'position_type':position_type,'phase':phase,'pattern':pattern,
            'original_role':original_role,'current_role_verified':current_role,
            'formation_clock_basis':formation_clock_basis,'A_nominal_observation':a_nominal,
            'B_nominal_observation':b_nominal,'C_nominal_observation':c_nominal,'D_nominal_observation':d_nominal,
            'current_market_label':market_label,'actual_capture_at':None if synthetic else captured_at,
            'historical_actual_known_at':None,'actual_age':None,
            'reference_current_close':current_close,'layout_geometry_bounds':layout_bounds,
            'protective_structure_edge':structure_edge,'conditional_model_protection':model_protection,'conditional_reference':deepcopy(conditional_reference),
            'actual_entry':None,'actual_stop':None,'target':None,'reference_RR':score['reference_RR'],
            'price_basis':'SYNTHETIC_GEOMETRY_ONLY' if synthetic else 'COMPOSITE_MID_CONDITIONAL_GEOMETRY_NOT_EXECUTION',
            'score_lower':score['score_lower'],'score_upper':score['score_upper'],
            'components':deepcopy(score['components']),'stage_score_evidence':deepcopy(stage_score_evidence),'blocked_reasons':list(score['blocked_reasons']),
            'risk':list(score['risk']),'display_threshold':threshold,
            'display_eligible':not score['blocked_reasons'] and score['score_lower']>=threshold,
            'formal_trade_eligible':None,'actual_order':False}
