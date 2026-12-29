"""Price-free explanation of retained same-event background points.

This is a renderer, never a scoring engine. It only explains the exact
already-computed score atoms from a sealed paired report, and the corresponding
independent completed-period evidence. No model or provider is called.
"""
from math import isfinite
from .hybrid_math import digest


def describe(detail, score, event):
    ctx=detail.get('candidate_higher_context')
    if not isinstance(ctx,dict) or not isinstance(score,dict):
        return {}
    try:
        expected={'D1':('W1','MN'),'H4':('D1','W1','MN')}[event['period']]
        anchor='C' if event['strategy'] in ('G3','G4') else 'B'
        if not (
            ctx.get('schema')=='GDT_PRIVATE_D1_CANDIDATE_HIGHER_CONTEXT_V1'
            and ctx.get('candidate_id')==detail.get('candidate_id')==event['candidate_id']==score.get('candidate_id')
            and ctx.get('snapshot_id')==detail.get('snapshot_id')==event['snapshot_id']==score.get('snapshot_id')
            and ctx.get('asset')==detail.get('roster_asset_id')
            and ctx.get('execution_period')==event['period']==detail.get('execution_period')
            and ctx.get('strategy')==event['strategy']==detail.get('strategy')==score.get('strategy')
            and event.get('phase')==detail.get('phase')==score.get('phase')
            and ctx.get('candidate_phase_anchor')==anchor
            and score.get('direction')==detail.get('direction')==event['direction']
            and ctx.get('lane')==detail.get('lane')
            and ctx.get('publication')=='BLOCKED_PRIVATE_ONLY' and ctx.get('M5')=='LOCKED'
            and ctx.get('score_transport_allowed') is False
            and ctx.get('historical_actual_known_at') is None
            and ctx.get('candidate_background_v1_1_scope')=='CURRENT_CONDITIONAL_ONLY'
            and ctx.get('raw_prices_returned') is False
            and digest({k:v for k,v in ctx.items()if k!='context_evidence_sha256'})==ctx.get('context_evidence_sha256')
            and set(ctx['evidence'])==set(expected)==set(ctx['alignments'])):
            return {}
        atoms=score['components']['background_attention']['atoms']
        out={}
        for p in expected:
            a=atoms['background_'+p]; e=ctx['evidence'][p]
            lo,hi,w=(a[k] for k in ('lower','upper','weight'))
            if not all(type(x) in (int,float) and isfinite(x) for x in (lo,hi,w)) or not 0<=lo<=hi<=w:
                return {}
            direction=e['direction']; alignment=ctx['alignments'][p]
            if direction is None:
                if alignment!='UNKNOWN' or lo!=0:return {}
            else:
                if (direction not in ('long','short') or alignment!=('ALIGNED' if direction==event['direction'] else 'OPPOSED')
                    or e.get('ATR20_prev_label_ready') is not True or e.get('reason')!='INDEPENDENT_BOTH_DIRECTIONS_AGREE_NOMINAL_ONLY'):
                    return {}
            if lo>0 and (alignment!='ALIGNED' or a['state']!='TRUE'):return {}
            if alignment=='OPPOSED' and hi!=0:return {}
            ledger=score.get('positive_atom_proof_ledger')
            if lo>0 and score.get('version')=='STAGE-AWARE-CANDIDATE-1.2-OWNERSHIP-20261227.1' and not (isinstance(ledger,dict) and ledger.get('background_'+p,{}).get('status')=='PROVED_DISTINCT'):return {}
            out[p]={'方向':{'long':'多','short':'空',None:'UNKNOWN'}[direction],
                    '关系':{'ALIGNED':'同向','OPPOSED':'反向','UNKNOWN':'UNKNOWN'}[alignment],
                    '已计可靠分':lo,'可能上界':hi,'权重':w,
                    '得分状态':{'TRUE':'已证','FALSE':'不满足','UNKNOWN':'UNKNOWN'}.get(a['state'],'UNKNOWN')}
        return out
    except (TypeError,KeyError,ValueError,ArithmeticError,AttributeError):
        return {}
