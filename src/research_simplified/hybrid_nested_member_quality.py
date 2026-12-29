"""D1 raw member T diagnostic from exact nested child reaction audit.

Original A quality is not a post-break new-role T, nor fused Attention.
This module never changes eligibility or scoring. Only the synthetic
nested context has independently validated daily/child clock parity.
"""
from math import isfinite
from .hybrid_math import _T_quality_scalars,_interval,digest,_stamp

def _atoms(reactions,method):
    scalar=_T_quality_scalars(len(reactions),max(v for _,v in reactions),0,(method,))
    return {k:scalar[k] if k in ('test_count','reaction','methods') else None
            for k in ('test_count','zone_age','reaction','freshness','methods')}

def make(proof,receipt,ledger):
    """Consume the already independently replayed events, not detector labels."""
    if (proof.method not in ('trendline','channel') or proof.role not in ('support','resistance')
        or proof.source_period!='D1' or len(ledger)!=len(proof.reaction_ids)
        or tuple(v[1]for v in ledger)!=proof.reaction_ids
        or len(set(proof.reaction_ids))!=len(proof.reaction_ids)
        or any(side not in ('support','resistance') or type(v)not in (int,float) or not isfinite(v) or v<0
               for side,_,v in ledger)):
        return None
    same=[[eid,float(v)]for side,eid,v in ledger if side==proof.role]
    if not same:return None
    atoms=_atoms(same,proof.method)
    q={'schema':'GDT_SYNTHETIC_D1_NESTED_RAW_MEMBER_T_V1','scope':'EXACT_NESTED_D1_RAW_MEMBER_ONLY',
       'role_proof_id':proof.proof_id,'role':proof.role,'method':proof.method,
       'source_frame_sha256':proof.source_frame_sha256,'captured_source_sha256':proof.captured_source_sha256,
       'source_label':proof.source_label,'completed_end':receipt['effective_end'],
       'nested_receipt_sha256':receipt['receipt_sha256'],
       'reaction_ledger':[[side,eid,float(v)]for side,eid,v in ledger],'same_role_reactions':same,
       'T_atoms':atoms,'T_interval':_interval(list(atoms.values()),[.2]*5),
       'fused_T':None,'Attention':None,'score_authority':False,'independent_incremental_atom_proved':False,
       'historical_actual_known_at':None,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
    q['quality_sha256']=digest(q);return q

def verify(q,receipt):
    """Recompute canonical arithmetic and verify exact nested-role receipt.

    This is a diagnostic consistency check, not external source authority.
    """
    try:
        if (q.get('schema')!='GDT_SYNTHETIC_D1_NESTED_RAW_MEMBER_T_V1'
            or q.get('scope')!='EXACT_NESTED_D1_RAW_MEMBER_ONLY'
            or q.get('quality_sha256')!=digest({k:v for k,v in q.items()if k!='quality_sha256'})
            or receipt.get('receipt_sha256')!=digest({k:v for k,v in receipt.items()if k!='receipt_sha256'})
            or receipt.get('schema')!='GDT_D1_H4_NESTED_DYNAMIC_ROLE_V1'
            or receipt.get('lane')!='SYNTHETIC_ONLY' or receipt.get('M5')!='LOCKED'
            or receipt.get('actual_provider_verified') is not False or receipt.get('score_authority') is not False
            or receipt.get('historical_actual_known_at') is not None or receipt.get('formal') is not None
            or q['nested_receipt_sha256']!=receipt['receipt_sha256']
            or q['role_proof_id']!=receipt['role_proof_id'] or q['source_frame_sha256']!=receipt['source_frame_sha256']
            or q['completed_end']!=receipt['effective_end'] or q['method'] not in ('trendline','channel')
            or q['role'] not in ('support','resistance') or q['M5']!='LOCKED'
            or q['publication']!='BLOCKED_PRIVATE_ONLY' or q['score_authority'] is not False
            or q['independent_incremental_atom_proved'] is not False or q['historical_actual_known_at'] is not None
            or q['fused_T'] is not None or q['Attention'] is not None):return None
        import pandas as pd
        if _stamp(pd.Timestamp(q['source_label'])+pd.Timedelta(days=1))!=q['completed_end']:return None
        led=q['reaction_ledger'];same=q['same_role_reactions']
        if (not isinstance(led,list) or not led or not isinstance(same,list) or not same
            or receipt.get('nested_reactions_sha256')!=digest(led) or receipt.get('raw_member_role')!=q['role']
            or receipt.get('raw_member_method')!=q['method']):return None
        if (any(side not in ('support','resistance') or not isinstance(eid,str) or not eid
                   or type(v)not in (int,float) or not isfinite(v) or v<0 for side,eid,v in led)
            or len({eid for _,eid,_ in led})!=len(led)
            or [[eid,v]for side,eid,v in led if side==q['role']]!=same):return None
        atoms=_atoms(same,q['method']);t=_interval(list(atoms.values()),[.2]*5)
        if atoms!=q['T_atoms'] or t!=q['T_interval']:return None
        return {'scope':q['scope'],'role':q['role'],'T_atoms':atoms,'T_interval':t,'fused_T':None,
                'Attention':None,'score_authority':False,'independent_reaction_count':len(same)}
    except (ValueError,KeyError,TypeError,ArithmeticError,AttributeError):return None

def verify_candidate(detail):
    """Distinguish current D1 PA/G12 role from the ORIGINAL A of G3456."""
    try:
        q=detail['nested_d1_raw_member_T'];r=detail['nested_d1_role_receipt'];g=detail['strategy']
        if (detail['lane']!='SYNTHETIC_ONLY' or detail['origin_period']!='D1'
            or detail['execution_period']!='D1' or detail['M5']!='LOCKED'
            or q['role']!=detail['original_role'] or q['method']!=detail['position_type']
            or g not in ('PA','G1','G2','G3','G4','G5','G6')):return None
        if g in ('G3','G4','G5','G6'):
            # A is original role and must be strictly before B. Never treat
            # the old resistance/reactions as evidence of new support, etc.
            if (detail['prior_role_proof_id']!=q['role_proof_id']
                or detail['current_role_proof_id'] is not None
                or detail['current_role_verified'] is not None
                or detail['A_nominal_observation']!=q['source_label']
                or not q['source_label']<detail['B_nominal_observation']):return None
            label='ORIGINAL_A_BEFORE_BREAK_NOT_NEW_ROLE'
        else:
            if (detail['current_role_verified'] is not True
                or detail['current_market_label']!=q['source_label']):return None
            if g=='PA' and detail['current_role_proof_id']!=q['role_proof_id']:return None
            label='CURRENT_SAME_ROLE_RAW_MEMBER'
        ownership=detail['stage_proof_ownership']
        if (ownership.get('ownership_sha256')!=digest({k:v for k,v in ownership.items()if k!='ownership_sha256'})
            or ownership.get('candidate_id')!=detail['candidate_id'] or ownership.get('snapshot_id')!=detail['snapshot_id']):return None
        roles=ownership['atoms']['position_original_role']
        if not any(a['observation_material']['source_frame_sha256']==q['captured_source_sha256']
                   and (a['observation_material']['evidence']==r
                        or a['observation_material']['evidence'].get('current_proof')==r
                        or (g in ('G3','G4','G5','G6') and
                            a['observation_material']['evidence'].get('proof_id')==q['role_proof_id'] and
                            a['observation_material']['evidence'].get('original_reaction_ids')==[eid for _,eid,_ in q['reaction_ledger']]))
                   for a in roles):return None
        out=verify(q,r)
        if out is None:return None
        return {**out,'role_stage':label}
    except (ValueError,KeyError,TypeError,ArithmeticError,AttributeError):return None
