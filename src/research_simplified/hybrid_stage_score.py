"""Independent phase-specific candidate score, predeclared and paired.

Does not authenticate source rights; called only after verified owner scan.
Never changes original frozen score, formal qualification or underlying data.
"""
from hashlib import sha256
from pathlib import Path
from math import isfinite
import json

DEFINITION=Path(__file__).resolve().parents[2]/'docs/research-v1.2/stage-aware-candidate-score-v1.0-frozen.json'
DEFINITION_SHA256='9ed3158f3bd15a38269118a46bf4770964d272c437eacffe7c88f4b82e23dccd'
VERSION='STAGE-AWARE-CANDIDATE-1.0-20261226.1'
CLASSES={'PA':'PA','G1':'G12','G2':'G12','G3':'G34','G4':'G34','G5':'G56','G6':'G56'}
PHASES={'PA':'STANDARD_SHAPE_OBSERVED','G12':'APPROACH_OBSERVED','G34':'CONFIRMED_ABC','G56':'EARLY_AB'}
STATES=('TRUE','FALSE','UNKNOWN','MEASURED','NA','NOT_APPLICABLE','FUTURE')


def verify_definition():
    raw=DEFINITION.read_bytes()
    if sha256(raw).hexdigest()!=DEFINITION_SHA256:raise ValueError('STAGE_SCORE_FREEZE_SHA')
    p=json.loads(raw)
    if p['version']!=VERSION or p['M5']!='LOCKED' or set(p['groups'])!=set(PHASES):raise ValueError('STAGE_SCORE_FREEZE_SCOPE')
    for k,v in p['groups'].items():
        atoms=[(name,weight) for group in v['groups'].values() for name,weight in group.items()]
        if sum(w for n,w in atoms)!=100 or len(set(n for n,w in atoms))!=len(atoms) or v['threshold']!=(60 if k=='G56' else 70):
            raise ValueError('STAGE_SCORE_FREEZE_WEIGHTS')
    return p


def _fact(state,basis,value=None):
    r={'state':state,'basis':basis}
    if value is not None:r['value']=value
    return r


def _legacy(d,group):
    """Only exact individually retained evidence or proved native branch phase."""
    f={};pos=d.get('components',{}).get('position',{}).get('evidence')
    def binary(label):
        return {'KNOWN_TRUE':'TRUE','KNOWN_FALSE':'FALSE'}.get(label,'UNKNOWN')
    if isinstance(pos,list) and len(pos)==3:
        f.update(position_geometry=_fact(binary(pos[0]),'LEGACY_EXACT_POSITION_GEOMETRY_ATOM'),
                 position_independent_anchor=_fact(binary(pos[1]),'LEGACY_EXACT_POSITION_ANCHOR_ATOM'))
        if group in ('PA','G12'):
            f['position_original_role']=_fact(binary(pos[2]),'LEGACY_EXACT_CURRENT_ORIGINAL_ROLE_ATOM')
        elif pos[0]==pos[1]=='KNOWN_TRUE' and d.get('original_role') in ('support','resistance') and d.get('A_nominal_observation') and d.get('B_nominal_observation'):
            f['position_original_role']=_fact('TRUE','VERIFIED_CURRENT_REPLAY_ORIGINAL_A_NOT_NEW_ROLE')
    if group=='PA':
        if d.get('pattern') in ('PINBAR','ENGULFING') and d.get('B_nominal_observation'):
            f['pa_standard_shape']=_fact('TRUE','RETAINED_STANDARD_SHAPE_B')
        e=d.get('components',{}).get('signal',{}).get('evidence')
        # Original K1,K2,K3,K4,K5 individual evidence (not aggregate K13).
        if isinstance(e,list) and len(e)==6:
            vals=[binary(e[1]),binary(e[3])];low=vals.count('TRUE')/2;high=(vals.count('TRUE')+vals.count('UNKNOWN'))/2
            if high!=1 or low!=0:f['pa_shape_quality']=_fact('MEASURED','LEGACY_EXACT_K1_K3_WITHOUT_K2',[low,high])
            f['pa_position_behavior']=_fact(binary(e[2]),'LEGACY_EXACT_K2_POSITION_BEHAVIOR')
    elif group=='G12':
        if d.get('B_nominal_observation') and d.get('current_role_verified') is True:
            f['g12_approach']=_fact('TRUE','RETAINED_CURRENT_APPROACH_B')
    else:
        if d.get('A_nominal_observation') and d.get('B_nominal_observation'):
            f['breakout_valid']=_fact('TRUE','RETAINED_VERIFIED_CURRENT_BREAKOUT_PHASE')
        if group=='G34' and d.get('C_nominal_observation'):
            f['c_first_independent_retest']=_fact('TRUE','RETAINED_FIRST_CONFIRMED_C_NO_FORMAL_ROLE_TRANSPORT')
    ref=d.get('conditional_reference')
    if isinstance(ref,dict) and ref.get('scope')=='PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY' and ref.get('score_authority') is False:
        v=ref.get('nominal_protection_valid')
        if type(v)is bool:
            f['protection_valid']=_fact('TRUE' if v else 'FALSE','EXACT_CONDITIONAL_NOMINAL_PROTECTION_NOT_EXECUTION')
    # No old score aggregate scaling. Mixed old Attention, nominal age or
    # directional background from a different clock cannot be transported.
    return f


def _atom(f,weight):
    if not isinstance(f,dict) or not set(f)<= {'state','basis','value','evidence_id'} or not {'state','basis'}<=set(f):raise ValueError('STAGE_SCORE_FACT_SHAPE')
    state=f['state'];basis=f['basis']
    if state not in STATES or type(basis)is not str or not basis.strip() or len(basis)>240:raise ValueError('STAGE_SCORE_FACT_BASIS')
    if 'evidence_id' in f and (type(f['evidence_id'])is not str or not f['evidence_id'] or len(f['evidence_id'])>240):raise ValueError('STAGE_SCORE_EVIDENCE_ID')
    if state=='NOT_APPLICABLE':state='NA'
    if state=='MEASURED':
        val=f.get('value')
        if type(val) in (int,float):lo=hi=val
        elif isinstance(val,(list,tuple)) and len(val)==2:lo,hi=val
        else:raise ValueError('STAGE_SCORE_MEASURE')
        if not all(type(x)in(int,float) and isfinite(x) for x in (lo,hi)) or not 0<=lo<=hi<=1:
            raise ValueError('STAGE_SCORE_MEASURE_RANGE')
    else:
        if 'value' in f:raise ValueError('STAGE_SCORE_NONMEASURE_VALUE')
        lo=1 if state=='TRUE' else 0
        hi=1 if state in ('TRUE','UNKNOWN') else 0
    return {'state':state,'basis':basis,'weight':weight,'lower':round(lo*weight,10),'upper':round(hi*weight,10),
            **({'evidence_id':f['evidence_id']} if 'evidence_id' in f else {})}


def assess_detail(detail):
    p=verify_definition();d=detail
    if (not isinstance(d,dict) or d.get('schema')!='GDT_PRIVATE_CANDIDATE_EVIDENCE_V1'
        or d.get('lane') not in ('PRIVATE_CURRENT_PRODUCT','SYNTHETIC_ONLY') or d.get('publication')!='BLOCKED_PRIVATE_ONLY'
        or d.get('M5')!='LOCKED' or d.get('formal_trade_eligible') is not None or d.get('actual_order') is not False):
        raise ValueError('STAGE_SCORE_DETAIL_LANE')
    method=d.get('strategy');group=CLASSES.get(method)
    if group is None or d.get('phase')!=PHASES[group] or d.get('direction') not in ('long','short'):
        raise ValueError('STAGE_SCORE_PHASE')
    if d.get('display_threshold')!=p['groups'][group]['threshold'] or any(not isinstance(d.get(k),str) or not d[k] for k in ('candidate_id','snapshot_id','physical_id','structure_id')):
        raise ValueError('STAGE_SCORE_DETAIL_IDENTITY')
    # Pair exact baseline. No conversion, no rerun.
    oldlo=d.get('score_lower');oldhi=d.get('score_upper');blocked=d.get('blocked_reasons');oldelig=d.get('display_eligible')
    if not all(type(x)in(int,float) and isfinite(x) for x in (oldlo,oldhi)) or not 0<=oldlo<=oldhi<=100 or not isinstance(blocked,list) or any(type(x)is not str for x in blocked) or type(oldelig)is not bool:
        raise ValueError('STAGE_SCORE_OLD_PAIR')
    threshold=p['groups'][group]['threshold']
    if oldelig!=(not blocked and oldlo>=threshold):raise ValueError('STAGE_SCORE_OLD_THRESHOLD')
    facts=_legacy(d,group);explicit=d.get('stage_score_evidence')
    if explicit is not None:
        if not isinstance(explicit,dict) or set(explicit)!={'schema','candidate_id','facts'} or explicit['schema']!='GDT_STAGE_SCORE_FACTS_V1' or explicit['candidate_id']!=d['candidate_id'] or not isinstance(explicit['facts'],dict):
            raise ValueError('STAGE_SCORE_EXPLICIT_SCOPE')
        allnames={n for obj in p['groups'].values() for g in obj['groups'].values() for n in g}
        if not set(explicit['facts'])<=allnames:raise ValueError('STAGE_SCORE_UNKNOWN_FACT')
        for k,v in explicit['facts'].items():
            q=_atom(v,1);prior=facts.get(k)
            if prior and prior['state']!='UNKNOWN':
                old=_atom(prior,1)
                if q['state'] in ('UNKNOWN','FUTURE','NA'):
                    # Exact legacy evidence cannot be overwritten by missing
                    # details. Explicit future/not-applicable may only be
                    # supplied for facts not already observed.
                    if q['state']!='UNKNOWN':raise ValueError('STAGE_SCORE_INAPPLICABLE_OBSERVED_FACT')
                    continue
                if q['lower']<old['lower']-1e-9 or q['upper']>old['upper']+1e-9:
                    raise ValueError('STAGE_SCORE_EXPLICIT_CONTRADICTS_EXACT_LEGACY')
            facts[k]=v
    # Generic actual_age may refer to the old execution lifecycle, not this
    # phase. No scoring until a separately admitted, stage-specific proof exists.
    if facts.get('freshness',{}).get('state') not in (None,'UNKNOWN','NA','NOT_APPLICABLE','FUTURE'):
        raise ValueError('STAGE_SCORE_ACTUAL_PHASE_FRESHNESS_PROOF_NOT_IMPLEMENTED')
    # An original-period quality subscore is independent of role existence;
    # merely proving A cannot exhaust the position bucket.
    role=facts.get('position_original_role')
    period=d.get('origin_period')
    if role and role['state']=='TRUE' and period in ('MN','W1','D1','H4'):
        q=_fact('MEASURED','VERIFIED_ORIGINAL_ROLE_PERIOD_FIXED_QUALITY_SCALE',{'MN':1.,'W1':.85,'D1':.65,'H4':.4}[period])
        if 'position_timeframe_quality' in facts and facts['position_timeframe_quality']['state']!='UNKNOWN':
            if _atom(facts['position_timeframe_quality'],1)['lower']!=_atom(q,1)['lower'] or _atom(facts['position_timeframe_quality'],1)['upper']!=_atom(q,1)['upper']:
                raise ValueError('STAGE_SCORE_ORIGIN_PERIOD_QUALITY_CONFLICT')
        facts['position_timeframe_quality']=q
    components={};seen={};missing=[];na=[];future=[]
    for cat,weights in p['groups'][group]['groups'].items():
        atoms={}
        for k,w in weights.items():
            v=_atom(facts.get(k,_fact('UNKNOWN','NO_INDEPENDENT_RETAINED_EVIDENCE')),w)
            if v['state'] in ('TRUE','MEASURED') and v['lower']>0 and 'evidence_id' in v:
                eid=v['evidence_id']
                if eid in seen:raise ValueError('STAGE_SCORE_DUPLICATE_EVIDENCE_ID')
                seen[eid]=k
            if v['state']=='UNKNOWN' or v['state']=='MEASURED' and v['lower']!=v['upper']:missing.append(k)
            elif v['state']=='NA':na.append(k)
            elif v['state']=='FUTURE':future.append(k)
            atoms[k]=v
        components[cat]={'weight':sum(weights.values()),'lower':round(sum(v['lower'] for v in atoms.values()),10),
                         'upper':round(sum(v['upper'] for v in atoms.values()),10),'atoms':atoms}
    lo=round(sum(x['lower'] for x in components.values()),10);hi=round(sum(x['upper'] for x in components.values()),10)
    if not 0<=lo<=hi<=100:raise ValueError('STAGE_SCORE_RANGE')
    return {'schema':'GDT_STAGE_CANDIDATE_SCORE_V1','version':VERSION,'definition_sha256':DEFINITION_SHA256,
            'lane':d['lane'],'publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED','formal_trade_eligible':None,'actual_order':False,
            **{k:d[k] for k in ('candidate_id','snapshot_id','physical_id','structure_id','strategy','direction','phase')},
            'model_class':group,'score_lower':lo,'score_upper':hi,'components':components,'threshold':threshold,
            'display_eligible':not blocked and lo>=threshold,'blocked_reasons':list(blocked),'missing_facts':missing,
            'not_applicable_facts':na,'future_unobserved_facts':future,'rank_uses':'RELIABLE_LOWER_ONLY',
            'old_score_lower':oldlo,'old_score_upper':oldhi,'old_display_eligible':oldelig}
