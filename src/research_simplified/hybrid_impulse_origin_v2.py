"""Strict §13.2 independently produced A-only receipt; never Ch29 target."""
from dataclasses import asdict
from .hybrid_math import _stamp,digest
from .hybrid_conditional_plan import _owned,_one
from src.production.structure.formal_obstacle_v2 import ImpulseOriginEvidence
from src.production.structure.impulse_auxiliary_role import ROLE_STATUS,DEFINITION_SHA256,auxiliary_role_receipt_hash_bound
from src.production.structure.section_12_4_completion import audit_section_12_4_completion,completion_receipt_hash_bound

def make_receipt(derived,z,role,proof,expected,market):
    """Called in accepted independent impulse_current branch only.
    Completion receipt rechecked for the accepted A, no strategy/full scan.
    """
    try:
        if (role['status']!=ROLE_STATUS or not auxiliary_role_receipt_hash_bound(role) or proof.method!='impulse_origin' or proof.role!=role['research_auxiliary_direction'] or proof.anchor_label_clock!='DERIVED_NOMINAL_END' or proof.historical_actual_known_at is not None or proof.formal is not None):return None
        q=audit_section_12_4_completion(derived,z,expected_bar_ends=expected,market_as_of=market,decision_at=market,instrument_id=proof.instrument_id,source_id=proof.source_identity,lane='AUTHORIZED_DEVELOPMENT_RECONSTRUCTION')
        if not completion_receipt_hash_bound(q) or q['completion_admits_independent_position_audit']is not True or q['completion_index']!=role['completion_index'] or q['completion_research_known_at']!=role['completion_research_known_at']:return None
        pair=role['current_pair_observations'];ids=tuple(t['same_source_event_id']for t in pair)
        if (len(pair)!=2 or len(set(ids))!=2 or ids!=proof.reaction_ids or pair[1]['anchor_index']-pair[0]['anchor_index']<5 or any(t['observed_side']!=proof.role or t['reaction_atr_at_own_availability']<.5 or t['actual_registry_known_at'] is not None or _stamp(t['anchor_candle_start'])<_stamp(q['completion_research_known_at']) or _stamp(t['research_known_at'])>_stamp(proof.modeled_at)for t in pair) or _stamp(proof.modeled_at)!=_stamp(role['research_auxiliary_role_known_at'])):return None
        typed=ImpulseOriginEvidence(DEFINITION_SHA256,q['proof_sha256'],role['position_proof_sha256'],ids)
        result={'schema':'GDT_PRIVATE_V2_IMPULSE_ORIGIN_A_ONLY_V1','role':proof.role,'zone_id':proof.zone_id,'zone_version':proof.zone_version,'anchor_labels':proof.anchor_labels,'bounds':list(proof.bounds),'role_proof_id':proof.proof_id,
                'instrument_id':proof.instrument_id,'source_identity':proof.source_identity,'source_period':'H4','source_frame_sha256':proof.source_frame_sha256,'source_label':proof.source_label,'captured_at':proof.captured_at,'nominal_role_known_at':proof.modeled_at,
                'completion_nominal_known_at':q['completion_research_known_at'],'earlier_prefix_proved':role['role_early_prefix_verified'],'independent_role_review_sha256':role['proof_sha256'],'typed_impulse_origin':asdict(typed),'test_observations':tuple({k:x[k]for k in ('same_source_event_id','anchor_index','anchor_at','anchor_candle_start','research_known_at','reaction_atr_at_own_availability')}for x in pair),
                'target_obstacle_eligible':False,'formal_trade_eligible':None,'formal_net_RR':None,'historical_actual_known_at':None,'score_authority':False,'M5':'LOCKED'}
        return {**result,'receipt_sha256':digest(result)}
    except (ValueError,TypeError,AttributeError,KeyError,IndexError):return None

def attach_origin_A(detail,sink):
    """Only receipts produced in this candidate computation; exact original A."""
    if detail.get('position_type')!='impulse_origin':return None
    base={'schema':'GDT_PRIVATE_V2_IMPULSE_CANDIDATE_A_V1','candidate_id':detail['candidate_id'],'snapshot_id':detail['snapshot_id'],'status':'UNKNOWN','target_obstacle_eligible':False,'formal_trade_eligible':None,'formal_net_RR':None,'score_authority':False,'M5':'LOCKED'}
    def finish(reason,**kw):
        v={**base,'reason':reason,**kw};detail['v2_impulse_origin_A']=dict(v,receipt_sha256=digest(v));return detail['v2_impulse_origin_A']
    try:
        if detail.get('execution_period')!='H4':return finish('IMPULSE_FINER_SOURCE_UNPROVED')
        role=_one(_owned(detail),'position_original_role','POSITION_ORIGINAL_ROLE')
        if not role:return finish('IMPULSE_A_ROLE_OWNERSHIP_MISSING')
        pa=detail['strategy']=='PA';pin=role.get('prior_proof')if pa else role.get('proof_id');curpin=role.get('current_proof')if pa else None
        a=sink.get(pin);cur=sink.get(curpin)if pa else None
        def valid(x,p,label):
            return (isinstance(x,dict)and x.get('receipt_sha256')==digest({k:v for k,v in x.items()if k!='receipt_sha256'}) and x.get('schema')=='GDT_PRIVATE_V2_IMPULSE_ORIGIN_A_ONLY_V1' and x.get('role_proof_id')==p and x.get('source_label')==_stamp(label) and x.get('instrument_id')==detail['instrument_id'] and x.get('source_period')==detail['origin_period']=='H4' and x.get('role')==role['role']==detail['original_role'] and (detail['actual_capture_at']is None or _stamp(x['captured_at'])==_stamp(detail['actual_capture_at'])) and x.get('target_obstacle_eligible')is False and x.get('formal_trade_eligible')is None and x.get('historical_actual_known_at')is None and x.get('score_authority')is False and x.get('typed_impulse_origin',{}).get('definition_sha256')==DEFINITION_SHA256)
        if not valid(a,pin,detail['A_nominal_observation']) or tuple(a['typed_impulse_origin']['two_test_ids'])!=tuple(role.get('original_reaction_ids',())):return finish('IMPULSE_ORIGINAL_A_TWO_TEST_RECEIPT_UNPROVED')
        if pa and (not valid(cur,curpin,detail['current_market_label']) or any(a[k]!=cur[k]for k in ('zone_id','zone_version','bounds','anchor_labels','role','source_identity'))):return finish('IMPULSE_PA_CURRENT_ROLE_IDENTITY_UNPROVED')
        if a['bounds']!=detail.get('layout_geometry_bounds'):return finish('IMPULSE_A_STATIC_BOUNDARY_MISMATCH')
        return finish('ACTUAL_FORMAL_ROLE_AND_TARGET_AUTHORITY_NOT_ESTABLISHED',status='STRICT_PRIVATE_NOMINAL_A_RECEIPT_BOUND',original_A=a,current_PA_role=cur)
    except (TypeError,ValueError,AttributeError,KeyError,IndexError):return finish('IMPULSE_A_RECEIPT_BINDING_UNPROVED')

def describe_origin_A(detail):
    """Replay an explicitly attached A receipt before any new report statement."""
    if detail.get('position_type')!='impulse_origin' or 'v2_impulse_origin_A' not in detail:return None
    q=detail.get('v2_impulse_origin_A')
    unknown={'A角色证据':'UNKNOWN（未证）','目标/正式资格':'不得作为独立障碍或正式资格；不增加评分'}
    if not isinstance(q,dict) or q.get('status')!='STRICT_PRIVATE_NOMINAL_A_RECEIPT_BOUND':return unknown
    try:
        if q.get('receipt_sha256')!=digest({k:v for k,v in q.items()if k!='receipt_sha256'}):return unknown
        a=q['original_A'];cur=q['current_PA_role'];sink={a['role_proof_id']:a}
        if cur is not None:sink[cur['role_proof_id']]=cur
        rebuilt=attach_origin_A(dict(detail),sink)
        # JSON transport converts tuples to lists; canonical digest checks
        # preserve equivalent receipt semantics across report reload.
        if digest(rebuilt)!=digest(q) or q['target_obstacle_eligible']is not False or q['formal_trade_eligible']is not None or q['score_authority']is not False:return unknown
        return {'A角色证据':'当前名义源严格两次独立测试已绑定（起涨跌区域A；非历史实际可知）','测试引用数':2,'独立§12.4完成/§13.2角色凭证':'已绑定','目标/正式资格':'不得作为独立障碍或正式资格；不增加评分'}
    except (TypeError,ValueError,KeyError,AttributeError):return unknown
