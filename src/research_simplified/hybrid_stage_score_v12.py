"""Independent v1.2 score ownership gate. No new weights or market access.

Only new registered owner handoffs. v1.0/v1.1 are unchanged paired baselines.
Pure gate validates canonical in-process proof materials, not external rights.
Raw proof material remains private and is never copied into score summaries.
"""
from copy import deepcopy
from collections import defaultdict
from pathlib import Path
from hashlib import sha256
import json,re
from . import hybrid_stage_score_v11 as v11
from .hybrid_math import digest

DEFINITION=Path(__file__).resolve().parents[2]/'docs/research-v1.2/stage-aware-candidate-ownership-v1.2-frozen.json'
DEFINITION_SHA256='fb0d8e3910c2c6a6440dc80ec6c547e40c5ae62f533c9e357c03e895a0fa55ed'
VERSION='STAGE-AWARE-CANDIDATE-1.2-OWNERSHIP-20261227.1'
HEX=re.compile('[0-9a-f]{64}')


def verify_definition():
    raw=DEFINITION.read_bytes()
    if sha256(raw).hexdigest()!=DEFINITION_SHA256:raise ValueError('STAGE_V12_FREEZE_SHA')
    p=json.loads(raw);v11.verify_definition()
    if p['version']!=VERSION or p['M5']!='LOCKED' or p['base_v1_1_sha256']!=v11.DEFINITION_SHA256 or p['base_v1_0_sha256']!=v11.base.DEFINITION_SHA256:
        raise ValueError('STAGE_V12_FREEZE_SCOPE')
    return p


def _ownership(detail):
    o=detail.get('stage_proof_ownership')
    if o is None:return {},'OWNERSHIP_NOT_RETAINED'
    if (not isinstance(o,dict) or set(o)!={'schema','candidate_id','snapshot_id','atoms','ownership_sha256'}
        or o['schema']!='GDT_STAGE_PROOF_OWNERSHIP_V1' or o['candidate_id']!=detail['candidate_id'] or o['snapshot_id']!=detail['snapshot_id']
        or not isinstance(o['atoms'],dict) or digest({k:v for k,v in o.items() if k!='ownership_sha256'})!=o['ownership_sha256']):
        return {},'OWNERSHIP_RECEIPT_UNBOUND'
    return deepcopy(o['atoms']),'OWNERSHIP_RECEIPT_BOUND'


def _token(kind,subject,observation):
    return {'kind':kind,'subject':digest(subject),'observation':digest(observation),
            'subject_material':subject,'observation_material':observation}


def _background_tokens(detail,result):
    weights=v11.verify_definition()['background_weights'].get(detail.get('execution_period'))
    if weights is None:return {}
    ctx=v11._context(detail,weights)
    if not ctx:return {}
    if detail['lane']=='PRIVATE_CURRENT_PRODUCT' and digest([detail['instrument_id'],detail.get('source'),detail['execution_period'],
            detail['actual_capture_at'],ctx.get('execution_frame_sha256')])!=detail['snapshot_id']:
        return {}
    out={}
    for period in weights:
        e=ctx['evidence'][period]
        if ctx['alignments'][period]!='ALIGNED':continue
        # Immutable native source + complete group endpoint; candidate
        # event proves admissibility, but cannot create a second direction.
        subject={'instrument_id':detail['instrument_id'],'source':detail.get('source'),'period':period,
                 'group_end':e['latest_nominal_completed_group'],'source_receipts':ctx['owner_capture_receipts_sha256']}
        observation={'period':period,'direction':e['direction'],'trailing_start':e['trailing_start'],
                     'trailing_end':e['trailing_end'],'reason':e['reason'],'source_frame':ctx['daily_source_frame_sha256']}
        out['background_'+period]=[_token('PERIOD_DIRECTION',subject,observation)]
    return out


def _validate_token(t,allowed,detail):
    if not isinstance(t,dict) or set(t)!={'kind','subject','observation','subject_material','observation_material'} or t['kind'] not in allowed:
        raise ValueError('OWNERSHIP_KIND')
    for a in ('subject','observation'):
        material=t[a+'_material']
        # Require concrete structured owner material, not self-assigned
        # IDs alone; both digests independently recomputed. Actual producer
        # verifies underlying source structure/bar payload before handoff.
        if not isinstance(material,(dict,list,tuple)) or not material or not isinstance(t[a],str) or not HEX.fullmatch(t[a]) or digest(material)!=t[a]:
            raise ValueError('OWNERSHIP_CANONICAL_MATERIAL')
    if detail['lane']=='PRIVATE_CURRENT_PRODUCT' and t['kind']!='PERIOD_DIRECTION':
        subject=t['subject_material'];obs=t['observation_material']
        # Canonical registered producer source-scope and captured execution
        # frame bind to the actual snapshot ID, not arbitrary refreshed ID.
        if (not isinstance(subject,dict) or subject.get('source')!=[detail['instrument_id'],detail.get('source'),detail['origin_period']]
            or not isinstance(obs,dict) or not isinstance(obs.get('source_frame_sha256'),str)
            or not HEX.fullmatch(obs['source_frame_sha256'])
            or digest([detail['instrument_id'],detail.get('source'),detail['execution_period'],detail['actual_capture_at'],obs['source_frame_sha256']])!=detail['snapshot_id']):
            raise ValueError('OWNERSHIP_ACTUAL_FRAME_SCOPE')
    return t


def assess_detail(detail):
    p=verify_definition();prior=v11.assess_detail(detail);result=deepcopy(prior)
    supplied,ownership_status=_ownership(detail);supplied.update(_background_tokens(detail,result))
    allowed=p['allowed_kinds_by_fact'];families=p['collision_families']
    flat={name:(group,atom) for _,group in result['components'].items() for name,atom in group['atoms'].items()}
    valid={};why={};used_resources=defaultdict(set);used_observations=defaultdict(set)
    # Negative/NA/FUTURE/UNKNOWN unchanged; no positive lower from
    # an unbound source. all positive atoms processed independently.
    for name,(group,atom) in flat.items():
        if atom['lower']<=0:continue
        try:
            raw=supplied.get(name)
            if not isinstance(raw,(list,tuple)) or not raw:raise ValueError('OWNERSHIP_MISSING_POSITIVE_PROOF')
            toks=[_validate_token(t,allowed.get(name,()),detail) for t in raw]
            if len({(t['kind'],t['subject'],t['observation']) for t in toks})!=len(toks):raise ValueError('OWNERSHIP_DUPLICATE_ATOM_TOKEN')
            kinds={t['kind'] for t in toks}
            if name=='position_original_role' and 'POSITION_ORIGINAL_ROLE' not in kinds:raise ValueError('OWNERSHIP_ORIGINAL_ROLE_PROOF_MISSING')
            if name=='pa_shape_quality':
                checks={}
                for t in toks:
                    material=t['observation_material'];proof=material.get('evidence') if isinstance(material,dict) else None
                    v=proof.get('result') if isinstance(proof,dict) else None
                    if type(v)is not bool or t['kind'] in checks:raise ValueError('OWNERSHIP_PA_ATOM_RESULT_UNBOUND')
                    checks[t['kind']]=v
                proven_lower=5*sum(v is True for v in checks.values())
                possible_upper=10-5*sum(v is False for v in checks.values())
                if atom['lower']!=proven_lower or possible_upper<atom['upper']:raise ValueError('OWNERSHIP_PA_ATOMS_INCOMPLETE')
                atom['upper']=possible_upper
            if name=='g12_historical_reaction_quality' and not all(t['kind']=='EXTRA_INDEPENDENT_REACTION' for t in toks):raise ValueError('OWNERSHIP_EXTRA_REACTION_REQUIRED')
            valid[name]=toks
            for t in toks:
                family=families.get(t['kind'],t['kind'])
                used_resources[(family,t['subject'])].add(name)
                used_observations[t['observation']].add(name)
        except (TypeError,ValueError,KeyError) as exc:
            why[name]=str(exc)
    # All overlapping claimants become UNKNOWN; no arbitrary owner choice.
    for names in list(used_resources.values())+list(used_observations.values()):
        if len(names)>1:
            for name in names:why[name]='OWNERSHIP_RESOURCE_REUSED_ACROSS_SCORE_ATOMS'
    if 'g12_historical_reaction_quality' in valid:
        role=valid.get('position_original_role',[])
        if 'position_original_role' in why or not any(t['kind']=='ORIGINAL_ROLE_REACTION' for t in role):
            why['g12_historical_reaction_quality']='OWNERSHIP_ORIGINAL_REACTION_SET_UNPROVED'
    ledger={}
    for name,(group,atom) in flat.items():
        if atom['lower']<=0:continue
        if name in why or name not in valid:
            atom.update(state='UNKNOWN',lower=0,upper=atom['weight'],basis=why.get(name,'OWNERSHIP_UNPROVED'))
            ledger[name]={'status':'UNKNOWN','reason':atom['basis']}
        else:
            # Private source material is not exposed in output/rank.
            ledger[name]={'status':'PROVED_DISTINCT','resources':[{k:t[k] for k in ('kind','subject','observation')} for t in valid[name]]}
    for group in result['components'].values():
        group['lower']=round(sum(a['lower'] for a in group['atoms'].values()),10)
        group['upper']=round(sum(a['upper'] for a in group['atoms'].values()),10)
    for field in ('lower','upper'):
        result['score_'+field]=round(sum(g[field] for g in result['components'].values()),10)
    result['missing_facts']=sorted({n for n,(_,a) in flat.items() if a['state']=='UNKNOWN' or a['state']=='MEASURED' and a['lower']!=a['upper']})
    result.update(version=VERSION,definition_sha256=DEFINITION_SHA256,base_v1_1_definition_sha256=v11.DEFINITION_SHA256,
        v1_1_score_lower=prior['score_lower'],v1_1_score_upper=prior['score_upper'],v1_1_display_eligible=prior['display_eligible'],
        display_eligible=not result['blocked_reasons'] and result['score_lower']>=result['threshold'],
        ownership_status=ownership_status,positive_atom_proof_ledger=ledger,ownership_gate='DISTINCT_CANONICAL_SOURCE_RESOURCES_ONLY',
        old_score_preserved=True,raw_proof_material_returned=False)
    return result
