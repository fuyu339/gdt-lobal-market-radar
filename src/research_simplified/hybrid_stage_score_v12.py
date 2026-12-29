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
from math import isfinite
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


def _g12_geometry_candidate_replay(detail,geom):
    """A registered G12 geometry must reproduce its candidate identities."""
    go=geom['observation_material']
    if detail['strategy'] not in ('G1','G2') or ('source_frame_sha256' not in go and detail['lane']!='PRIVATE_CURRENT_PRODUCT'):
        return
    gm=geom['subject_material'];scope=gm['source'];key=go['evidence']['exact_origin_geometry']
    sid=detail['snapshot_id']
    if detail['lane']=='PRIVATE_CURRENT_PRODUCT' and sid!=digest([scope[0],scope[1],detail['execution_period'],detail['actual_capture_at'],go.get('source_frame_sha256')]):
        raise ValueError('OWNERSHIP_G12_GEOMETRY_SNAPSHOT_UNPROVED')
    struct=digest(scope+[key]);strategy=detail['strategy'];side=detail['direction']
    if (scope!=[detail['instrument_id'],scope[1],detail['origin_period']]
        or gm['identity']!=scope+[key] or sid!=detail['snapshot_id']
        or struct!=detail['structure_id']
        or digest([sid,strategy,key,side])!=detail['candidate_id']
        or digest([struct,strategy,side])!=detail['physical_id']):
        raise ValueError('OWNERSHIP_G12_GEOMETRY_CANDIDATE_BINDING_UNPROVED')


def _phase_geometry_candidate_replay(detail,geom):
    """Rebuild G3/G4/G5/G6 identities from the exact A lineage and B/C clocks."""
    go=geom['observation_material'];strategy=detail['strategy']
    if strategy not in ('G3','G4','G5','G6') or ('source_frame_sha256' not in go and detail['lane']!='PRIVATE_CURRENT_PRODUCT'):
        return
    try:
        gm=geom['subject_material'];scope=gm['source'];key=go['evidence']['exact_origin_geometry']
        b=detail['B_nominal_observation'];c=detail['C_nominal_observation']
        side=detail['direction'];early=strategy in ('G5','G6')
        if (not isinstance(key,(list,tuple)) or len(key) not in (3,4)
            or not isinstance(key[0],str) or not HEX.fullmatch(key[0])
            or scope!=[detail['instrument_id'],scope[1],detail['origin_period']]
            or gm['identity']!=scope+[key]
            or side!=('long' if strategy in ('G3','G5') else 'short')
            or not isinstance(b,str) or not b
            or (c is not None if early else not isinstance(c,str) or not c)
            or detail['phase']!=('EARLY_AB' if early else 'CONFIRMED_ABC')):
            raise ValueError
        struct=digest(scope+[key[0],key])
        physical=digest(scope+[key[0],key,b,'CURRENT_NOMINAL_A_B'])
        if (detail['structure_id']!=struct or detail['physical_id']!=physical
            or detail['candidate_id']!=digest([physical,strategy,detail['phase'],b if early else c])):
            raise ValueError
    except (ValueError,KeyError,TypeError,IndexError,AttributeError):
        raise ValueError('OWNERSHIP_G_PHASE_GEOMETRY_CANDIDATE_BINDING_UNPROVED')


def _original_role_geometry_replay(detail,role):
    """Original A role is evidence for the exact candidate geometry."""
    ro=role['observation_material']
    if 'source_frame_sha256' not in ro and detail['lane']!='PRIVATE_CURRENT_PRODUCT':
        return
    ownership,_=_ownership(detail)
    geom,=[_validate_token(t,('POSITION_RAW_GEOMETRY',),detail)
            for t in ownership['position_geometry']]
    _g12_geometry_candidate_replay(detail,geom)
    _phase_geometry_candidate_replay(detail,geom)
    rm=role['subject_material'];gm=geom['subject_material']
    go=geom['observation_material'];scope=gm['source']
    key=go['evidence']['exact_origin_geometry']
    if (rm!=gm or gm['identity']!=scope+[key]
        or scope!=[detail['instrument_id'],scope[1],detail['origin_period']]
        or go['source_frame_sha256']!=ro['source_frame_sha256']
        or ro['evidence']['role']!=detail['original_role']):
        raise ValueError('OWNERSHIP_ORIGINAL_ROLE_GEOMETRY_BINDING_UNPROVED')


def _breakout_replay(detail,toks):
    """Recheck retained B against the unchanged Chapter 28 buffer.
    This is a consistency gate, not a substitute for source authentication
    or a new breakout-strength scoring formula.
    """
    from src.production.g import buffers
    if len(toks)!=1:raise ValueError('OWNERSHIP_G_BREAKOUT_TOKEN_COUNT')
    t=toks[0]
    try:
        e=t['observation_material']['evidence'];subject=t['subject_material']
        # Frozen G breakout is a completed-bar event. A plausible close
        # and positive buffer cannot validate an unclosed B, even when
        # the producer's token and ownership receipt are resealed.
        if ('source_frame_sha256' in t['observation_material'] or
            detail.get('lane')=='PRIVATE_CURRENT_PRODUCT' or 'breakout_closed' in e):
            if e.get('breakout_closed') is not True:raise ValueError
        bar,=e['breakout_bar']
        label,o,h,l,c=bar
        o,h,l,c=map(float.fromhex,(o,h,l,c))
        low,high=e['breakout_boundary'];atr=e['prior_ATR'];tick=e['tick_size'];buf=e['original_buffer']
        if not all(type(v)in(int,float) and isfinite(v) and v>0 for v in (low,high,atr,tick,buf,o,h,l,c)):
            raise ValueError
        if not (l<=min(o,c)<=max(o,c)<=h and low<=high):raise ValueError
        side=detail['direction'];method=detail['strategy']
        if side!=('long'if method in ('G3','G5')else'short') or label!=detail['B_nominal_observation']:raise ValueError
        if type(e['replayed_breakout_idx'])is not int or e['replayed_breakout_idx']<0:raise ValueError
        scope=[detail['instrument_id'],subject['source'][1],detail['origin_period']]
        if subject['source']!=scope or subject['identity'][:3]!=scope or subject['identity'][3]!=label or subject['identity'][-1]!=side:raise ValueError
        # Source-produced B must claim the exact original A structure,
        # not merely a plausible buffered close with a self-consistent
        # replacement event. C and protection call this same replay.
        om=t['observation_material']
        if 'source_frame_sha256' in om or detail['lane']=='PRIVATE_CURRENT_PRODUCT':
            ownership,_=_ownership(detail)
            role,=[_validate_token(a,('POSITION_ORIGINAL_ROLE',),detail)
                   for a in ownership['position_original_role'] if a['kind']=='POSITION_ORIGINAL_ROLE']
            _original_role_geometry_replay(detail,role)
            rm=role['subject_material'];ro=role['observation_material']
            if (rm['source']!=scope or len(rm['identity'])!=4 or rm['identity'][:3]!=scope
                or subject['identity']!=scope+[label,rm['identity'][-1],side]
                or om['source_frame_sha256']!=ro['source_frame_sha256']):raise ValueError
        frozen= buffers(detail['instrument_id'],detail['origin_period'],tick,atr)
        clear=c-high if side=='long'else low-c
        if frozen is None or frozen[0]!=buf or clear<buf:raise ValueError
    except (TypeError,ValueError,KeyError,IndexError,AttributeError,ArithmeticError):
        raise ValueError('OWNERSHIP_G_BREAKOUT_REPLAY_MISMATCH')



def _first_retest_replay(detail,toks,b_tokens):
    """Replay the retained bounded B→C prefix, not an external source attestation."""
    from datetime import datetime
    import pandas as pd
    from src.production.g import standard_retest_components
    try:
        if len(toks)!=1 or len(b_tokens)!=1:raise ValueError
        b=_validate_token(b_tokens[0],('G_BREAKOUT_B',),detail)
        _breakout_replay(detail,[b])
        t=toks[0];e=t['observation_material']['evidence'];be=b['observation_material']['evidence']
        subject=t['subject_material'];bs=b['subject_material']
        if detail['strategy'] not in ('G3','G4') or subject['source']!=bs['source']:raise ValueError
        if t['observation_material']['source_frame_sha256']!=b['observation_material']['source_frame_sha256']:raise ValueError
        c_clock=detail['C_nominal_observation'];b_clock=detail['B_nominal_observation']
        if subject['identity']!=bs['identity'][:3]+[c_clock]+bs['identity'][4:] or e['breakout_clock']!=b_clock:raise ValueError
        c=e['replayed_first_idx'];bi=be['replayed_breakout_idx']
        if type(c)is not int or not 1<=c-bi<=6:raise ValueError
        rows=e['B_to_C_prefix'];bounds=e['prefix_bounds'];flags=e['prefix_closed']
        if not len(rows)==len(bounds)==len(flags)==c-bi or e['first_retest_bar']!=[rows[-1]] or rows[-1][0]!=c_clock:raise ValueError
        prev=datetime.fromisoformat(b_clock);side=detail['direction'];d=1 if side=='long'else -1
        blo,bhi=be['breakout_boundary'];stop=(blo if d==1 else bhi)-d*be['original_buffer']
        for j,(bar,zone,closed) in enumerate(zip(rows,bounds,flags)):
            label,*vals=bar;now=datetime.fromisoformat(label)
            if not prev<now or closed is not True:raise ValueError
            prev=now;lo,hi=zone
            if not all(type(v)in(int,float)and isfinite(v)and v>0 for v in (lo,hi))or lo>hi:raise ValueError
            row=pd.Series(dict(zip(('open','high','low','close'),map(float.fromhex,vals)))|{'is_closed':True})
            ret=standard_retest_components(row,direction=side,lower=lo,upper=hi)
            if ret['standard'] is None or (row.low<=stop if d==1 else row.high>=stop) or d*(row.close-(lo if d==1 else hi))<0:raise ValueError
            if ret['standard'] is not (j==len(rows)-1):raise ValueError
    except (TypeError,ValueError,KeyError,IndexError,AttributeError,ArithmeticError):
        raise ValueError('OWNERSHIP_G_FIRST_RETEST_REPLAY_MISMATCH')


def _g_protection_replay(detail,toks,b_tokens,c_tokens):
    """Positive protection needs the exact frozen B stop and surviving prefix."""
    from datetime import datetime
    import pandas as pd
    from src.production.g import standard_retest_components
    try:
        if len(toks)!=1 or len(b_tokens)!=1:raise ValueError
        b=_validate_token(b_tokens[0],('G_BREAKOUT_B',),detail)
        _breakout_replay(detail,[b])
        t=toks[0];e=t['observation_material']['evidence'];be=b['observation_material']['evidence']
        if t['subject_material']!=b['subject_material'] or t['observation_material']['source_frame_sha256']!=b['observation_material']['source_frame_sha256']:raise ValueError
        side=detail['direction'];sign=1 if side=='long' else -1
        early=detail['strategy'] in ('G5','G6')
        blo,bhi=be['breakout_boundary'];stop=(blo if sign==1 else bhi)-sign*be['original_buffer']
        if not isfinite(stop) or stop<=0 or e['frozen_model_stop']!=stop or detail['conditional_model_protection']!=stop:raise ValueError
        if e['post_breakout_status']!=('OBSERVE' if early else 'ACTIVE'):raise ValueError
        rows=e['post_B_prefix'];bounds=e['prefix_bounds'];closed=e['prefix_closed']
        if not len(rows)==len(bounds)==len(closed) or len(rows)>11:raise ValueError
        age=len(rows)
        if not early:
            c=_validate_token(c_tokens[0],('G_FIRST_RETEST_C',),detail)
            _first_retest_replay(detail,[c],[b])
            ce=c['observation_material']['evidence'];n=len(ce['B_to_C_prefix'])
            if rows[:n]!=ce['B_to_C_prefix'] or bounds[:n]!=ce['prefix_bounds'] or closed[:n]!=ce['prefix_closed']:raise ValueError
            age-=n
        if not 0<=age<6 or e['nominal_lifecycle']['phase_age']!=age:raise ValueError
        label,*vals=be['breakout_bar'][0];prev=datetime.fromisoformat(label);now=prev;close=float.fromhex(vals[-1])
        current_bounds=[blo,bhi]
        for bar,zone,flag in zip(rows,bounds,closed):
            label,*vals=bar;now=datetime.fromisoformat(label);o,h,l,close=map(float.fromhex,vals)
            lo,hi=zone
            if not prev<now or flag is not True or not all(type(v) in (int,float) and isfinite(v) and v>0 for v in (o,h,l,close,lo,hi)):raise ValueError
            if not l<=min(o,close)<=max(o,close)<=h or lo>hi:raise ValueError
            if (l<=stop if sign==1 else h>=stop) or sign*(close-(lo if sign==1 else hi))<0:raise ValueError
            ret=standard_retest_components(pd.Series(dict(open=o,high=h,low=l,close=close,is_closed=True)),direction=side,lower=lo,upper=hi)
            if ret['standard'] is None or early and ret['standard'] is True:raise ValueError
            prev=now;current_bounds=[lo,hi]
        if label!=e['evaluation_clock'] or label!=detail['current_market_label'] or close!=e['current_close'] or close!=detail['reference_current_close']:raise ValueError
        if current_bounds!=list(detail['layout_geometry_bounds']) or sign*(close-stop)<=0:raise ValueError
    except (TypeError,ValueError,KeyError,IndexError,AttributeError,ArithmeticError):
        raise ValueError('OWNERSHIP_G_PROTECTION_REPLAY_MISMATCH')


def _current_layout_projection_replay(detail,toks,role_tokens,b_tokens,protection_tokens):
    """Current dynamic layout must replay the same immutable A model.

    No positive geometry from a self-sealed projected endpoint alone.
    The retained B/current prefix establishes the projection index, not
    a future reaction, trade trigger or second role confirmation.
    """
    from .hybrid_nonhorizontal_roles import _project_index
    try:
        role,=[t for t in role_tokens if t['kind']=='POSITION_ORIGINAL_ROLE']
        t,=toks;b,=b_tokens;pr,=protection_tokens
        rs=role['subject_material'];subject=t['subject_material']
        ro=role['observation_material'];o=t['observation_material'];e=o['evidence']
        be=b['observation_material']['evidence'];pe=pr['observation_material']['evidence']
        if detail['strategy'] not in ('G5','G6') or detail['position_type'] not in ('trendline','channel'):raise ValueError
        if (subject['source']!=rs['source'] or subject['identity']!=rs['identity']+[detail['current_market_label']]
            or len({x['observation_material']['source_frame_sha256']for x in (t,role,b,pr)})!=1
            or e['exact_role_proof']!=ro['evidence']['proof_id'] or e['exact_role_proof']!=detail['prior_role_proof_id']
            or not e['exact_role_proof']):raise ValueError
        key=rs['identity'][3][2];model=e['original_model']
        if (key[0]!=detail['position_type'] or dict(key[-1])!=model or model!=detail['projection_model']
            or model['source_timeframe']!=detail['origin_period']
            or key[1]!=detail['original_role']):raise ValueError
        bi=be['replayed_breakout_idx'];prefix=pe['post_B_prefix'];zones=pe['prefix_bounds']
        if pe['evaluation_clock']!=detail['current_market_label'] or len(prefix)!=len(zones):raise ValueError
        def bounds(j):return [_project_index(model,j)]*2
        if be['breakout_boundary']!=bounds(bi) or any(z!=bounds(bi+i)for i,z in enumerate(zones,1)):raise ValueError
        current=bounds(bi+len(prefix))
        if e['current_bounds']!=current or detail['layout_geometry_bounds']!=current:raise ValueError
    except (TypeError,ValueError,KeyError,IndexError,AttributeError,ArithmeticError):
        raise ValueError('OWNERSHIP_CURRENT_DYNAMIC_PROJECTION_UNPROVED')


def _pa_standard_replay(detail,toks):
    """Verify the claimed core PA pattern with the frozen §11 detector."""
    from datetime import datetime
    from src.patterns import pinbar,engulfing,valid_bar
    try:
        if len(toks)!=1 or detail['strategy']!='PA':raise ValueError
        token=_validate_token(toks[0],('PA_STANDARD_PATTERN',),detail)
        e=token['observation_material']['evidence'];pattern=detail['pattern'];side=detail['direction']
        rows=e['bars'];flags=e['signal_closed']
        if pattern not in ('PINBAR','ENGULFING') or side not in ('long','short') or e['standard_pattern']!=pattern:raise ValueError
        if len(rows)!=(1 if pattern=='PINBAR' else 2) or len(flags)!=len(rows):raise ValueError
        bars=[];prev=None
        for row,flag in zip(rows,flags):
            label,*values=row;stamp=datetime.fromisoformat(label)
            if stamp.tzinfo is None or flag is not True or prev is not None and stamp<=prev or len(values)!=4:raise ValueError
            bar=dict(zip(('open','high','low','close'),map(float.fromhex,values)))
            bar['is_closed']=True
            if not valid_bar(bar):raise ValueError
            bars.append(bar);prev=stamp
        if label!=detail['B_nominal_observation'] or label!=detail['current_market_label'] or bars[-1]['close']!=detail['reference_current_close']:raise ValueError
        if not (pinbar(bars[0],side) if pattern=='PINBAR' else engulfing(*bars,side)):raise ValueError
        # A correct pattern formula does not identify the event. Source-
        # generated receipts must bind the same observed clocks, direction
        # and captured frame as their registered primary geometry.
        om=token['observation_material']
        if 'source_frame_sha256' in om or detail['lane']=='PRIVATE_CURRENT_PRODUCT':
            own,_=_ownership(detail)
            g,=own['position_geometry'];g=_validate_token(g,('POSITION_RAW_GEOMETRY',),detail)
            gm=g['subject_material'];go=g['observation_material'];scope=gm['source']
            key=go['evidence']['exact_origin_geometry']
            if (scope[0]!=detail['instrument_id'] or scope[2]!=detail['origin_period']
                or gm['identity']!=scope+[key]
                or token['subject_material']!={'source':scope,'identity':scope+[[row[0] for row in rows],side]}
                or om['source_frame_sha256']!=go['source_frame_sha256']):raise ValueError

    except (TypeError,ValueError,KeyError,IndexError,AttributeError,ArithmeticError):
        raise ValueError('OWNERSHIP_PA_STANDARD_PATTERN_REPLAY_MISMATCH')


def _pa_zone_subject_matches(detail,t,pattern):
    """Zone-dependent PA proofs must identify the exact candidate A."""
    ownership,_=_ownership(detail)
    geom,=[_validate_token(g,('POSITION_RAW_GEOMETRY',),detail)
           for g in ownership['position_geometry']]
    scope=geom['subject_material']['source']
    key=geom['observation_material']['evidence']['exact_origin_geometry']
    return (geom['subject_material']['identity']==scope+[key]
            and t['subject_material']=={'source':scope,'identity':pattern['subject_material']['identity']+[key]}
            and t['observation_material']['source_frame_sha256']==geom['observation_material']['source_frame_sha256'])


def _pa_protection_replay(detail,toks,shape_tokens):
    """Recompute the conditional stop from the retained PA signal and final
    projected zone; a hashed positive reference alone is not arithmetic proof.
    This does not establish source rights, target, cost or execution authority.
    """
    from datetime import datetime
    from .hybrid_current_reference import pa_protection
    try:
        if len(toks)!=1 or len(shape_tokens)!=1:raise ValueError
        _pa_standard_replay(detail,shape_tokens)
        t=toks[0];pattern=_validate_token(shape_tokens[0],('PA_STANDARD_PATTERN',),detail)
        e=t['observation_material']['evidence'];sig=pattern['observation_material']['evidence']
        if detail['strategy']!='PA' or e!=detail['conditional_reference']:raise ValueError
        if not _pa_zone_subject_matches(detail,t,pattern):raise ValueError
        if t['observation_material']['source_frame_sha256']!=pattern['observation_material']['source_frame_sha256']:raise ValueError
        if detail['origin_period']!=detail['execution_period']:raise ValueError
        shape=detail['pattern'];rows=sig['bars'];flags=sig['signal_closed'];proj=sig['signal_projected_bounds']
        if shape not in ('PINBAR','ENGULFING') or sig['standard_pattern']!=shape or len(rows)!=(1 if shape=='PINBAR'else 2):raise ValueError
        if len(flags)!=len(rows) or len(proj)!=len(rows) or not all(v is True for v in flags):raise ValueError
        if rows[-1][0]!=detail['B_nominal_observation'] or rows[-1][0]!=detail['current_market_label']:raise ValueError
        prev=None;low=[];high=[];distances=[]
        direction=detail['direction'];atr=sig['signal_atr_prior']
        if type(atr) not in (int,float) or not isfinite(atr) or atr<=0:raise ValueError
        for bar,bounds in zip(rows,proj):
            label,*vals=bar;now=datetime.fromisoformat(label);o,h,l,c=map(float.fromhex,vals)
            zone=bounds['bounds'] if isinstance(bounds,dict) else bounds
            lo,hi=zone
            if prev is not None and not prev<now:raise ValueError
            if not all(type(v)in(int,float) and isfinite(v) and v>0 for v in (o,h,l,c,lo,hi)) or not l<=min(o,c)<=max(o,c)<=h or lo>hi:raise ValueError
            # Original PA A+B kernel requires near shape range, bounded
            # close distance and no adverse constituent close. A valid stop
            # formula cannot substitute an invalid A+B location.
            if (c<lo if direction=='long' else c>hi):raise ValueError
            distances.append(max(0.,lo-h,l-hi))
            prev=now;low.append(l);high.append(h)
        if min(distances)>.25*atr or max(0.,lo-c,c-hi)>5*atr:raise ValueError
        if list(zone)!=list(detail['layout_geometry_bounds']) or list(zone)!=e['layout_bounds']:raise ValueError
        direction=detail['direction'];edge=min(lo,min(low))if direction=='long'else max(hi,max(high))
        if c!=e['reference_current_close'] or c!=detail['reference_current_close'] or edge!=e['protective_structure_edge'] or edge!=detail['protective_structure_edge']:raise ValueError
        basis=e['conditional_target_buffer_basis']
        if basis['atr_prior']!=sig['signal_atr_prior']:raise ValueError
        replay=pa_protection(instrument=detail['instrument_id'],period=detail['execution_period'],direction=direction,
                             structure_edge=edge,current_close=c,atr_prior=basis['atr_prior'],tick_size=basis['tick_size'],tick_basis=e['tick_basis'])
        if replay['nominal_protection_valid'] is not True or e['nominal_protection_valid'] is not True:raise ValueError
        for k in ('conditional_model_protection','nominal_risk_distance','conditional_target_buffer_basis'):
            if replay[k]!=e[k]:raise ValueError
        if replay['conditional_model_protection']!=detail['conditional_model_protection']:raise ValueError
    except (TypeError,ValueError,KeyError,IndexError,AttributeError,ArithmeticError):
        raise ValueError('OWNERSHIP_PA_PROTECTION_REPLAY_MISMATCH')



def _pa_zone_response_replay(detail,toks,shape_tokens):
    """K2 uses the bar-specific projection, not the final projected zone
    retroactively. Replay only the retained evidence; no source attestation."""
    from datetime import datetime
    try:
        if len(toks)!=1 or len(shape_tokens)!=1:raise ValueError
        t=toks[0];shape=_validate_token(shape_tokens[0],('PA_STANDARD_PATTERN',),detail)
        e=t['observation_material']['evidence'];sig=shape['observation_material']['evidence']
        a=t['subject_material'];b=shape['subject_material']
        if detail['strategy']!='PA' or not _pa_zone_subject_matches(detail,t,shape):raise ValueError
        if t['observation_material']['source_frame_sha256']!=shape['observation_material']['source_frame_sha256']:raise ValueError
        rows=e['bars'];bounds=e['projected_zone_bounds'];atr=e['prior_ATR'];flags=sig['signal_closed']
        if rows!=sig['bars'] or bounds!=sig['signal_projected_bounds'] or atr!=sig['signal_atr_prior']:raise ValueError
        if type(atr)not in (int,float) or not isfinite(atr) or atr<=0 or e['zone_response'] is not True:raise ValueError
        pat=detail['pattern'];side=detail['direction']
        if pat not in ('PINBAR','ENGULFING') or sig['standard_pattern']!=pat or side not in ('long','short'):raise ValueError
        if len(rows)!=(1 if pat=='PINBAR' else 2) or len(rows)!=len(bounds) or len(rows)!=len(flags):raise ValueError
        prev=None;penetrated=False
        for bar,zone,closed in zip(rows,bounds,flags):
            label,*vals=bar;now=datetime.fromisoformat(label);o,h,l,c=map(float.fromhex,vals)
            lo,hi=zone['bounds'] if isinstance(zone,dict) else zone
            if closed is not True or prev is not None and not prev<now:raise ValueError
            if not all(type(v)in(int,float) and isfinite(v) and v>0 for v in (o,h,l,c,lo,hi)) or not l<=min(o,c)<=max(o,c)<=h or lo>hi:raise ValueError
            penetrated |= (l<=lo-.3*atr if side=='long' else h>=hi+.3*atr)
            prev=now
        if label!=detail['B_nominal_observation'] or label!=detail['current_market_label'] or c!=detail['reference_current_close'] or [lo,hi]!=list(detail['layout_geometry_bounds']):raise ValueError
        if not penetrated or not (c>hi if side=='long' else c<lo):raise ValueError
    except (TypeError,ValueError,KeyError,IndexError,AttributeError,ArithmeticError):
        raise ValueError('OWNERSHIP_PA_K2_ZONE_RESPONSE_REPLAY_MISMATCH')


def _pa_shape_replay(detail,toks,shape_tokens):
    """Replay K1/K3 with same-source signal and closed causal prior bars.

    A resealed boolean or a median scalar is not evidence of shape quality.
    This checks retained arithmetic; it does not attest provider history.
    """
    from datetime import datetime
    from statistics import median
    try:
        if len(shape_tokens)!=1:raise ValueError
        shape=_validate_token(shape_tokens[0],('PA_STANDARD_PATTERN',),detail)
        signal=shape['observation_material']['evidence']
        def parse(rows,flags):
            if not rows or len(rows)!=len(flags):raise ValueError
            out=[]
            for row,flag in zip(rows,flags):
                label,*vals=row;stamp=datetime.fromisoformat(label)
                o,h,l,c=map(float.fromhex,vals)
                if (stamp.tzinfo is None or flag is not True or out and stamp<=out[-1][0]
                    or not all(isfinite(v) and v>0 for v in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h):raise ValueError
                out.append((stamp,o,h,l,c))
            return out
        rows=parse(signal['bars'],signal['signal_closed'])
        pattern=detail['pattern'];side=detail['direction']
        if pattern not in ('PINBAR','ENGULFING') or signal['standard_pattern']!=pattern or side not in ('long','short') or len(rows)!=(1 if pattern=='PINBAR' else 2):raise ValueError
        if signal['bars'][-1][0]!=detail['B_nominal_observation'] or signal['bars'][-1][0]!=detail['current_market_label']:raise ValueError
        start=rows[0][0];o=rows[0][1];c=rows[-1][4];F=max(r[2] for r in rows)-min(r[3] for r in rows)
        if not F>0 or c!=detail['reference_current_close']:raise ValueError
        prior_last=left=None
        for t in toks:
            if t['subject_material']!=shape['subject_material'] or t['observation_material']['source_frame_sha256']!=shape['observation_material']['source_frame_sha256']:raise ValueError
            e=t['observation_material']['evidence']
            if e['pattern_extent']!=F:raise ValueError
            if t['kind']=='PA_K1_SHAPE':
                atr=e['prior_ATR'];prior=parse(e['prior20_bars'],e['prior20_closed'])
                if (len(prior)!=20 or prior[-1][0]>=start or atr!=signal['signal_atr_prior']
                    or type(atr) not in (int,float) or not isfinite(atr) or atr<=0):raise ValueError
                m=median(r[2]-r[3] for r in prior);prior_last=prior[-1]
                if e['prior20_median_range']!=m or e['result'] is not bool(F>=atr and F>=1.5*m):raise ValueError
            elif t['kind']=='PA_K3_SHAPE':
                lefts=parse(e['left_bar'],[e['left_closed']])
                if len(lefts)!=1 or lefts[0][0]>=start or e['pattern_open']!=o or e['pattern_close']!=c:raise ValueError
                left=lefts[0];h,l=left[2:4]
                if e['result'] is not bool(l<=min(o,c) and max(o,c)<=h and F>h-l):raise ValueError
            else:raise ValueError
        if prior_last is not None and left is not None and prior_last!=left:raise ValueError
    except (TypeError,ValueError,KeyError,IndexError,AttributeError,ArithmeticError):
        raise ValueError('OWNERSHIP_PA_K13_SHAPE_REPLAY_MISMATCH')


def _g12_approach_replay(detail, approach_tokens, distance_tokens=None):
    """Replay candidate-side approach arithmetic from the retained raw bar.
    Source producers retain current ATR explicitly; legacy source records
    without it remain unproved. This is not independent raw source custody.
    """
    from .hybrid_math import proximity,_stamp
    try:
        if len(approach_tokens)!=1:raise ValueError
        t=_validate_token(approach_tokens[0],('G12_APPROACH_GATE',),detail)
        material=t['observation_material'];a=material['evidence']
        if (detail['strategy'],detail['direction']) not in (('G1','long'),('G2','short')):raise ValueError
        role='support' if detail['direction']=='long' else 'resistance'
        if detail['original_role']!=role:raise ValueError
        row,=a['current_bar'];label,*values=row;o,h,l,c=map(float.fromhex,values)
        lo,hi=detail['layout_geometry_bounds'];atr=a['proximity_ATR']
        if (_stamp(label)!=_stamp(detail['current_market_label']) or c!=detail['reference_current_close']
            or a['current_bar_closed']!=[True] or type(a['current_bar_closed'][0]) is not bool
            or a['projected_bounds']!=[lo,hi]
            or not all(type(v) in (int,float) and isfinite(v) and v>0 for v in (o,h,l,c,lo,hi,atr))
            or l>min(o,c) or h<max(o,c)):raise ValueError
        pr=proximity(lower=lo,upper=hi,role=role,price=c,low=l,high=h,atr=atr)
        if not pr['approach'] or pr['adverse_close'] or any(a['approach_gate'].get(k) is not pr[k] for k in ('approach','adverse_close','current_bar_touches','percent_pass','atr_pass')):raise ValueError
        if distance_tokens is not None:
            if len(distance_tokens)!=1:raise ValueError
            dt=distance_tokens[0];dm=dt['observation_material'];v=dm['evidence']
            if (dt['subject']!=t['subject'] or dm.get('source_frame_sha256')!=material.get('source_frame_sha256')
                or v['bar_touches'] is not pr['current_bar_touches']
                or any(v[k]!=pr[k] for k in ('distance_pct','distance_atr'))):raise ValueError
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,ArithmeticError):
        raise ValueError('OWNERSHIP_G12_CURRENT_APPROACH_REPLAY_MISMATCH')


def _g12_reaction_replay(detail, atom, extra, original):
    """Recompute historical reaction bucket from retained same-source clocks.

    This verifies arithmetic and causal separation only. The source-side
    historical ledger remains responsible for geometry and raw price proof.
    """
    from datetime import datetime
    from .hybrid_math import _T_quality_scalars
    try:
        def stamp(x):
            t=datetime.fromisoformat(x)
            if t.tzinfo is None:raise ValueError
            return t
        role,=[t for t in original if t['kind']=='POSITION_ORIGINAL_ROLE']
        _original_role_geometry_replay(detail,role)
        role_sm=role['subject_material'];role_om=role['observation_material']
        scope=role_sm['source'];geometry=role_sm['identity'][-1]
        if role_sm['identity']!=scope+[geometry]:raise ValueError
        def parse(t):
            sm=t['subject_material'];om=t['observation_material']
            if (sm['source']!=scope or om['source_frame_sha256']!=role_om['source_frame_sha256']
                or om['evidence']['exact_origin_geometry']!=geometry):raise ValueError
            v=om['evidence']['reaction_clock_and_magnitude']
            if len(v)!=6 or v[5]!='CONFIRMED':raise ValueError
            a,q,c,end=map(stamp,v[:4]);m=v[4]
            if not(a<q<=c<=end and type(m) in (int,float) and isfinite(m) and m>=.5):raise ValueError
            if not isinstance(sm['source'],list) or len(sm['source'])!=3 or sm['identity']!=sm['source']+[v[0]]:raise ValueError
            return (a,c,end,m,sm['source'],om['source_frame_sha256'])
        orig=[parse(t) for t in original if t['kind']=='ORIGINAL_ROLE_REACTION']
        rows=[parse(t) for t in extra]
        if len(orig)!=2 or not rows:raise ValueError
        current=stamp(detail['current_market_label']);origin=max(r[1] for r in orig)
        if len({r[0] for r in orig+rows})!=len(orig+rows):raise ValueError
        if len({(tuple(r[4]),r[5]) for r in orig+rows})!=1:raise ValueError
        if any(not origin<r[0] or not r[2]<current for r in rows):raise ValueError
        ratio=_T_quality_scalars(len(rows),max(r[3] for r in rows),0,('horizontal',))['reaction']/100
        if atom['state']!='MEASURED' or atom['lower']!=atom['upper'] or atom['lower']!=round(atom['weight']*ratio,10):raise ValueError
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,ArithmeticError):
        raise ValueError('OWNERSHIP_G12_REACTION_CAUSAL_REPLAY_MISMATCH')


def assess_detail(detail):
    p=verify_definition();prior=v11.assess_detail(detail);result=deepcopy(prior)
    supplied,ownership_status=_ownership(detail);supplied.update(_background_tokens(detail,result))
    allowed=p['allowed_kinds_by_fact'];families=p['collision_families']
    flat={name:(group,atom) for _,group in result['components'].items() for name,atom in group['atoms'].items()}
    # Actual D1 trend/channel A requires verified native D1/H4 nesting.
    # The only admitted nested producer is synthetic; internally resealed
    # ownership tokens cannot establish a provider session or exact parity.
    # Preserve independent native geometry and unchanged paired baselines.
    native_nested_unproved=(detail.get('lane')=='PRIVATE_CURRENT_PRODUCT'
        and detail.get('origin_period')=='D1'
        and detail.get('position_type') in ('trendline','channel'))
    nested_reason='ACTUAL_NATIVE_D1_H4_ROLE_NESTING_UNPROVED'
    valid={};why={};used_resources=defaultdict(set);used_observations=defaultdict(set)
    # Negative/NA/FUTURE/UNKNOWN unchanged; no positive lower from
    # an unbound source. all positive atoms processed independently.
    for name,(group,atom) in flat.items():
        if atom['lower']<=0:continue
        try:
            if native_nested_unproved and name in ('position_original_role','position_timeframe_quality','g12_historical_reaction_quality'):
                raise ValueError(nested_reason)
            raw=supplied.get(name)
            if not isinstance(raw,(list,tuple)) or not raw:raise ValueError('OWNERSHIP_MISSING_POSITIVE_PROOF')
            toks=[_validate_token(t,allowed.get(name,()),detail) for t in raw]
            if len({(t['kind'],t['subject'],t['observation']) for t in toks})!=len(toks):raise ValueError('OWNERSHIP_DUPLICATE_ATOM_TOKEN')
            kinds={t['kind'] for t in toks}
            if name=='position_geometry':
                geom,=toks
                _g12_geometry_candidate_replay(detail,geom)
                _phase_geometry_candidate_replay(detail,geom)
            if name=='position_original_role' and 'POSITION_ORIGINAL_ROLE' not in kinds:raise ValueError('OWNERSHIP_ORIGINAL_ROLE_PROOF_MISSING')
            if name=='position_original_role':
                role,=[t for t in toks if t['kind']=='POSITION_ORIGINAL_ROLE']
                _original_role_geometry_replay(detail,role)
            if detail['strategy']=='PA' and name in ('pa_standard_shape','pa_shape_quality','pa_position_behavior','protection_valid'):
                _pa_standard_replay(detail,supplied.get('pa_standard_shape',[]))
            if name=='pa_shape_quality':
                _pa_shape_replay(detail,toks,supplied.get('pa_standard_shape',[]))
                checks={}
                for t in toks:
                    material=t['observation_material'];proof=material.get('evidence') if isinstance(material,dict) else None
                    v=proof.get('result') if isinstance(proof,dict) else None
                    if type(v)is not bool or t['kind'] in checks:raise ValueError('OWNERSHIP_PA_ATOM_RESULT_UNBOUND')
                    checks[t['kind']]=v
                proven_lower=5*sum(v is True for v in checks.values())
                possible_upper=10-5*sum(v is False for v in checks.values())
                if atom['lower']!=proven_lower:raise ValueError('OWNERSHIP_PA_ATOMS_INCOMPLETE')
                # Ownership may only constrain, never widen an already
                # known negative fact from the frozen stage score. A
                # separately retained FALSE subcheck also narrows the
                # upper bound without discarding the independent TRUE.
                atom['upper']=min(atom['upper'],possible_upper)
            if name=='pa_position_behavior':_pa_zone_response_replay(detail,toks,supplied.get('pa_standard_shape',[]))
            if name=='breakout_valid':_breakout_replay(detail,toks)
            if name=='protection_valid' and 'CONDITIONAL_PA_PROTECTION' in kinds:_pa_protection_replay(detail,toks,supplied.get('pa_standard_shape',[]))
            if name=='protection_valid' and 'CONDITIONAL_G_BREAKOUT_PROTECTION' in kinds:_g_protection_replay(detail,toks,supplied.get('breakout_valid',[]),supplied.get('c_first_independent_retest',[]))
            if name=='c_first_independent_retest':_first_retest_replay(detail,toks,supplied.get('breakout_valid',[]))
            if name=='g12_approach' and ('source_frame_sha256' in toks[0]['observation_material'] or detail['lane']=='PRIVATE_CURRENT_PRODUCT'):
                _g12_approach_replay(detail,toks)
            if name=='g12_proximity_quality':
                from .hybrid_stage_evidence import g12_proximity_ratio
                if len(toks)!=1:raise ValueError('OWNERSHIP_G12_PROXIMITY_TOKEN_COUNT')
                material=toks[0]['observation_material']
                evidence=material.get('evidence') if isinstance(material,dict) else None
                if not isinstance(evidence,dict) or set(evidence)!={'distance_pct','distance_atr','bar_touches'}:
                    raise ValueError('OWNERSHIP_G12_PROXIMITY_MATERIAL')
                ratio=g12_proximity_ratio({'distance_pct':evidence['distance_pct'],'distance_atr':evidence['distance_atr'],
                                           'current_bar_touches':evidence['bar_touches']})
                if ratio is None or atom['state']!='MEASURED' or atom['lower']!=atom['upper'] or atom['lower']!=round(ratio*atom['weight'],10):
                    raise ValueError('OWNERSHIP_G12_PROXIMITY_MEASUREMENT_MISMATCH')
                if 'source_frame_sha256' in material or detail['lane']=='PRIVATE_CURRENT_PRODUCT':
                    _g12_approach_replay(detail,supplied.get('g12_approach',[]),toks)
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
    # A source-generated anchor set rates the same exact geometry, not
    # an arbitrary re-sealed list. Source keys retain anchor labels in
    # horizontal/static and dynamic model identities; phase horizontal
    # lineage hashes do not expose the labels, so require distinct clocks
    # and exact geometry ownership without inventing an inverse hash.
    if 'position_independent_anchor' in valid:
        try:
            anchors=valid['position_independent_anchor']
            if len(anchors)!=1:raise ValueError
            anchor=anchors[0];obs=anchor['observation_material']
            if 'source_frame_sha256' in obs or detail['lane']=='PRIVATE_CURRENT_PRODUCT':
                geom=valid.get('position_geometry',[])
                if 'position_geometry' in why or len(geom)!=1:raise ValueError
                g=geom[0];go=g['observation_material'];owner=anchor['subject_material']
                labels=obs['evidence']['anchor_labels'];key=go['evidence']['exact_origin_geometry']
                if (owner!=g['subject_material'] or obs['source_frame_sha256']!=go['source_frame_sha256']
                    or digest(owner['identity'][-1])!=digest(key)
                    or not isinstance(labels,(list,tuple)) or not labels or len(set(labels))!=len(labels)
                    or not all(isinstance(x,str) and x for x in labels)):
                    raise ValueError
                # Phase dynamic keys wrap the original role key. All
                # unwrapped explicit key shapes retain anchors at index 4.
                explicit=key[2] if isinstance(key,(list,tuple)) and len(key)==3 else key
                if isinstance(explicit,(list,tuple)) and len(explicit)>4:
                    if list(explicit[4])!=list(labels):raise ValueError
        except (TypeError,ValueError,KeyError,IndexError,AttributeError):
            why['position_independent_anchor']='OWNERSHIP_ANCHOR_GEOMETRY_BINDING_UNPROVED'
    # Period identity describes the quality of a proved original role.
    # Keep the independent metadata atom, but do not award it for an
    # unbound role, unrelated structure or different execution frame.
    if 'position_timeframe_quality' in valid:
        try:
            period_tokens=valid['position_timeframe_quality']
            roles=[t for t in valid.get('position_original_role',[]) if t['kind']=='POSITION_ORIGINAL_ROLE']
            if 'position_original_role' in why or len(roles)!=1 or len(period_tokens)!=1:raise ValueError
            role,period=roles[0],period_tokens[0]
            owner=period['subject_material'];obs=period['observation_material'];ev=obs['evidence']
            if (owner!=role['subject_material']
                or obs['source_frame_sha256']!=role['observation_material']['source_frame_sha256']
                or ev['origin_period']!=detail['origin_period']
                or ev['source_period_identity']!=owner['source']
                or owner['source']!=[detail['instrument_id'],owner['source'][1],detail['origin_period']]):
                raise ValueError
        except (TypeError,ValueError,KeyError,IndexError,AttributeError):
            why['position_timeframe_quality']='OWNERSHIP_ORIGINAL_ROLE_PERIOD_BINDING_UNPROVED'
    # Arithmetic alone does not identify the approach event. Both lower
    # atoms must refer to the actual observation clock, direction and same
    # exact origin geometry/source frame, not a borrowed or re-sealed event.
    for name in ('g12_approach','g12_proximity_quality'):
        if name not in valid:continue
        try:
            ts=valid[name]
            if len(ts)!=1:raise ValueError
            t=ts[0];om=t['observation_material']
            if 'source_frame_sha256' not in om and detail['lane']!='PRIVATE_CURRENT_PRODUCT':continue
            if 'position_geometry' in why:raise ValueError
            g,=valid['position_geometry'];gm=g['subject_material'];go=g['observation_material']
            scope=gm['source'];key=go['evidence']['exact_origin_geometry']
            if (gm['identity']!=scope+[key]
                or t['subject_material']!={'source':scope,'identity':scope+[[detail['current_market_label']],detail['direction'],key]}
                or om['source_frame_sha256']!=go['source_frame_sha256']):
                raise ValueError
        except (ValueError,KeyError,TypeError,IndexError,AttributeError):
            why[name]='OWNERSHIP_G12_APPROACH_EVENT_GEOMETRY_UNPROVED'
    if 'future_layout_geometry' in valid:
        try:
            dependencies=('position_original_role','breakout_valid','protection_valid')
            if any(name not in valid or name in why for name in dependencies):raise ValueError
            _current_layout_projection_replay(detail,valid['future_layout_geometry'],
                *(valid[name] for name in dependencies))
        except ValueError:
            why['future_layout_geometry']='OWNERSHIP_CURRENT_DYNAMIC_PROJECTION_UNPROVED'
    if 'g12_historical_reaction_quality' in valid:
        role=valid.get('position_original_role',[])
        if 'position_original_role' in why or not any(t['kind']=='ORIGINAL_ROLE_REACTION' for t in role):
            why['g12_historical_reaction_quality']='OWNERSHIP_ORIGINAL_REACTION_SET_UNPROVED'
        else:
            try:_g12_reaction_replay(detail,flat['g12_historical_reaction_quality'][1],valid['g12_historical_reaction_quality'],role)
            except ValueError as exc:why['g12_historical_reaction_quality']=str(exc)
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
    if native_nested_unproved and nested_reason not in result['blocked_reasons']:
        result['blocked_reasons'].append(nested_reason)
    result.update(version=VERSION,definition_sha256=DEFINITION_SHA256,base_v1_1_definition_sha256=v11.DEFINITION_SHA256,
        v1_1_score_lower=prior['score_lower'],v1_1_score_upper=prior['score_upper'],v1_1_display_eligible=prior['display_eligible'],
        display_eligible=not result['blocked_reasons'] and result['score_lower']>=result['threshold'],
        ownership_status=ownership_status,positive_atom_proof_ledger=ledger,ownership_gate='DISTINCT_CANONICAL_SOURCE_RESOURCES_ONLY',
        old_score_preserved=True,raw_proof_material_returned=False)
    return result
