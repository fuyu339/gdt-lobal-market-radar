"""Raw-derived synthetic candidate slot inventory, explicitly not formal proof.

Every candidate zone comes from automatic structure of an actual raw prefix.
PA uses the pre-pattern snapshot; G freezes each previous-close candidate.
Each slot invokes the technical engine with unknown independent/formal gates.
No manually supplied zone, event, quote or pass is used.
"""
from dataclasses import asdict
from hashlib import sha256
import json,time
import pandas as pd
from src.patterns import pinbar,engulfing
from src.production.structure.automatic import calculate_automatic_structure
from src.production.pa import PAContext,ZoneEvidence,evaluate_pa
from src.production.g import FrozenZone,replay_g
from src.production.integration.synthetic_scenarios import scenario_raw,_frames_from_raw,ID,TICK


def _digest(value):return sha256(json.dumps(value,sort_keys=True,default=str,separators=(',',':')).encode()).hexdigest()


def _role_zones(result):
    # Exact scope is all active reaction-proven local candidates associated
    # with a same-direction M/W candidate, not the formal verified universe.
    view=result['strategy_candidate_view'];grouped=view.get('reaction_proven_zones') or {}
    zones=[z for zs in grouped.values() for z in zs if z.active and z.associated_mn_w1]
    if len({z.zone_id for z in zones})!=len(zones):raise ValueError('candidate identity collision')
    return sorted(zones,key=lambda z:z.zone_id)


def run_raw_slot_inventory(*,decisions=3):
    if type(decisions) is not int or not 1<=decisions<=3:raise ValueError('bounded synthetic raw sample 1..3')
    started=time.perf_counter();raw,frames,freeze,prior,z,signal,confirm=scenario_raw(.6,gapless_approach=True)
    if z is None:return {'status':'NOT_RUN','reason':'RAW_SCENARIO_PRE_EVENT_CANDIDATE_MISSING','formal_eligible':False}
    d=frames['D1'];indices=range(len(d)-decisions,len(d));context_indices=range(indices.start-2,indices.stop)
    views={};proofs={}
    for i in context_indices:
        t=d.index[i];cut_raw=raw.loc[:t];prefix_frames=_frames_from_raw(cut_raw)
        # Independent raw aggregation must match each exact clipped frame.
        if any(not prefix_frames[tf].equals(f.loc[:t]) for tf,f in frames.items()):raise AssertionError('raw aggregation prefix mismatch')
        r=calculate_automatic_structure(prefix_frames,t,execution_tf='D1',event_frame=cut_raw)
        v=r['strategy_candidate_view'];zs=_role_zones(r)
        if r['formal_eligible'] is not False or v['formal_eligible'] is not False:raise AssertionError('synthetic promotion')
        views[i]=r;proofs[i]={'index':i,'as_of':str(t),'prefix_digest':v['prefix_digest'],'snapshot_digest':v['snapshot_digest'],
            'candidate_universe_sha256':_digest([asdict(q) for q in zs]),'candidate_count':len(zs)}
    slots=[];cutoffs=[]
    def add(method,rule,direction,i,start,prior_i,zone,technical):
        fr=proofs[prior_i];sig=proofs[i]
        payload={'method':method,'rule':rule,'direction':direction,'signal_index':i,'pattern_start_index':start,
            'freeze_index':prior_i,'freeze_snapshot_sha256':fr['snapshot_digest'],'freeze_prefix_sha256':fr['prefix_digest'],
            'signal_snapshot_sha256':sig['snapshot_digest'],'zone_id':zone.zone_id if zone else None,
            'frozen_zone_sha256':_digest(asdict(zone)) if zone else None,'candidate_universe_sha256':fr['candidate_universe_sha256']}
        slots.append({**payload,'slot_id':_digest(payload),'technical':technical,'formal_event_eligibility':'UNKNOWN','formal_slot_complete':False})
    for i in indices:
        current=d.iloc[:i+1];n0=len(slots);t=d.index[i]
        for direction,role in [('long','support'),('short','resistance')]:
            patterns=[]
            if pinbar(d.iloc[i],direction):patterns.append(('PINBAR',i))
            if engulfing(d.iloc[i-1],d.iloc[i],direction):patterns.append(('ENGULFING',i-1))
            for rule,start in patterns:
                prior_i=start-1; pool=[q for q in _role_zones(views[prior_i]) if q.kind==role]
                for q in pool or [None]:
                    result=evaluate_pa(current,direction,i,None if q is None else ZoneEvidence.from_structure(q,source_verified=None),(),PAContext(ID,'D1',analysis_cutoff=t),pattern_name=rule)
                    if result.eligible=='TRUE':raise AssertionError('PA unreviewed promotion')
                    add('PA',rule,direction,i,start,prior_i,q,{'state':result.status,'local_signal':result.PA_Signal,'eligible':result.eligible})
        prior_i=i-1
        for q in _role_zones(views[prior_i]):
            rules=(('G1','long'),('G4','short')) if q.kind=='support' else (('G2','short'),('G3','long'))
            events=replay_g(current,FrozenZone.from_structure(q,current,frozen_idx=prior_i,valid=None),(),instrument=ID,timeframe='D1',tick_size=TICK,obstacles_complete=False,history_complete=False)
            for rule,direction in rules:
                event=events[rule]
                if event.eligible is True or event.status=='ELIGIBLE':raise AssertionError('G unreviewed promotion')
                add('G',rule,direction,i,i,prior_i,q,{'state':event.status,'trigger':event.gates.get('trigger'),'confirmation':event.gates.get('confirm'),
                    'signal_index':event.signal_idx,'confirmation_index':event.confirmation_idx,'eligible':event.eligible})
        cutoffs.append({'index':i,'slots':len(slots)-n0,'all_enumerated_candidate_slots_evaluated':True})
    if len({s['slot_id'] for s in slots})!=len(slots):raise AssertionError('duplicate slot')
    # Recompute the last raw-derived freeze from full future-bearing source;
    # exact digest equivalence confirms the explicit cutoff path.
    j=indices.stop-2;ind=calculate_automatic_structure(frames,d.index[j],execution_tf='D1',event_frame=raw)
    equal=ind['strategy_candidate_view']['snapshot_digest']==proofs[j]['snapshot_digest'] and _digest([asdict(q) for q in _role_zones(ind)])==proofs[j]['candidate_universe_sha256']
    return {'status':'SYNTHETIC_RAW_CANDIDATE_INVENTORY_COMPLETE' if equal else 'CAUSAL_MISMATCH','lane':'SYNTHETIC_ONLY','formal_eligible':False,
        'formal_inventory_complete':False,'formal_replay_status':'NOT_RUN','candidate_scope':'all active reaction-proven M/W-linked automatic candidates; no independent formal obstacle proof',
        'cutoffs':cutoffs,'proofs':list(proofs.values()),'slots':slots,'candidate_slots_evaluated':len(slots),'independent_prefix_equal':equal,
        'elapsed_seconds':time.perf_counter()-started,'blockers':['FORMAL_INDEPENDENT_FULL_STRUCTURE_REVIEW','EXECUTABLE_QUOTE_COST','FORMAL_BIRTH_TRANSITION_MAPPING']}


def audit_raw_slot_bindings(report):
    """Check stored synthetic receipt integrity without claiming source truth.

    A correct hash cannot prove independent formal structure or event birth.
    This verifies only exact recorded slot-to-freeze linkage and completeness
    relative to the recorded raw-derived candidate requirements.
    """
    problems=[]
    if (not isinstance(report,dict) or report.get('lane')!='SYNTHETIC_ONLY'
            or report.get('status')!='SYNTHETIC_RAW_CANDIDATE_INVENTORY_COMPLETE'
            or report.get('formal_eligible') is not False or report.get('independent_prefix_equal') is not True):
        return {'synthetic_binding_integrity_pass':False,'formal_inventory_complete':False,'reasons':['RAW_SYNTHETIC_EVIDENCE_SCOPE_MISSING']}
    proofs=report.get('proofs');slots=report.get('slots');cutoffs=report.get('cutoffs')
    if (not all(isinstance(x,list) for x in (proofs,slots,cutoffs)) or not 1<=len(cutoffs)<=3
            or not all(isinstance(x,dict) for rows in (proofs,slots,cutoffs) for x in rows)
            or any(type(x.get('index')) is not int for x in proofs+cutoffs)):
        return {'synthetic_binding_integrity_pass':False,'formal_inventory_complete':False,'reasons':['RAW_SYNTHETIC_RECEIPT_STRUCTURE_INVALID']}
    first=cutoffs[0]['index'];last=cutoffs[-1]['index']
    if ([x['index'] for x in cutoffs]!=list(range(first,last+1)) or [x['index'] for x in proofs]!=list(range(first-2,last+1))
            or any(x.get('all_enumerated_candidate_slots_evaluated') is not True for x in cutoffs)
            or any(type(x.get('candidate_count')) is not int or x['candidate_count']<0 for x in proofs)):
        return {'synthetic_binding_integrity_pass':False,'formal_inventory_complete':False,'reasons':['RAW_SYNTHETIC_CUTOFF_OR_FREEZE_COVERAGE_MISMATCH']}
    p={x['index']:x for x in proofs};ids=set();counts={x['index']:0 for x in cutoffs};g_counts={k:0 for k in counts}
    if len(p)!=len(proofs):problems.append('DUPLICATE_FREEZE_INDEX')
    for s in slots:
        i=s.get('signal_index');j=s.get('pattern_start_index');k=s.get('freeze_index')
        if not all(type(x) is int for x in (i,j,k)) or not k<j<=i or k!=j-1 or i not in counts or k not in p or i not in p:
            problems.append('SLOT_CAUSAL_SCOPE_MISMATCH');continue
        fr,si=p[k],p[i]
        if (s.get('freeze_snapshot_sha256')!=fr['snapshot_digest'] or s.get('freeze_prefix_sha256')!=fr['prefix_digest']
            or s.get('candidate_universe_sha256')!=fr['candidate_universe_sha256'] or s.get('signal_snapshot_sha256')!=si['snapshot_digest']):
            problems.append('SLOT_FREEZE_RECEIPT_MISMATCH')
        fields={a:b for a,b in s.items() if a not in {'slot_id','technical','formal_event_eligibility','formal_slot_complete'}}
        if s.get('slot_id')!=_digest(fields) or s.get('slot_id') in ids:problems.append('SLOT_ID_DIGEST_OR_DUPLICATE')
        ids.add(s.get('slot_id'));counts[i]+=1
        if s.get('method')=='G':g_counts[i]+=1
        if s.get('formal_event_eligibility')!='UNKNOWN' or s.get('formal_slot_complete') is not False:problems.append('UNVERIFIED_FORMAL_PROMOTION')
    if any(counts[x['index']]!=x['slots'] for x in cutoffs) or len(slots)!=report.get('candidate_slots_evaluated'):problems.append('SLOT_RECEIPT_COVERAGE_MISMATCH')
    # Each previously observed role candidate requires two G slots; dropping
    # a pair and rehashing declared totals must not pass even this limited QA.
    if any(g_counts[i]!=2*p[i-1]['candidate_count'] for i in counts):problems.append('G_ROLE_REQUIREMENT_COUNT_MISMATCH')
    return {'synthetic_binding_integrity_pass':not problems,'formal_inventory_complete':False,'reasons':problems}


def continue_raw_g_births(report):
    """Carry actual triggered synthetic slots through later closes, no re-freeze.

    Reconstruct the raw scenario and verify the exact frozen snapshot and zone
    evidence before replaying the same G path on each later prefix. No formal
    quote/obstacle/cost or independent lifecycle evidence is synthesized.
    """
    audit=audit_raw_slot_bindings(report)
    if not audit['synthetic_binding_integrity_pass']:return {'status':'NOT_RUN','reasons':audit['reasons'],'formal_eligible':False}
    raw,frames,freeze,prior,z,signal,confirm=scenario_raw(.6,gapless_approach=True);d=frames['D1'];proofs={x['index']:x for x in report['proofs']};results=[]
    for s in report['slots']:
        if s['method']!='G' or s['technical'].get('signal_index') is None:continue
        j=s['freeze_index'];t=d.index[j]
        view=prior if t==freeze else calculate_automatic_structure(_frames_from_raw(raw.loc[:t]),t,execution_tf='D1',event_frame=raw.loc[:t])
        v=view['strategy_candidate_view'];pool=_role_zones(view)
        if v['snapshot_digest']!=s['freeze_snapshot_sha256'] or _digest([asdict(q) for q in pool])!=s['candidate_universe_sha256']:raise AssertionError('original frozen candidate set mismatch')
        q=next(x for x in pool if x.zone_id==s['zone_id'])
        if _digest(asdict(q))!=s['frozen_zone_sha256']:raise AssertionError('original frozen zone changed')
        trail=[];eid=None
        for i in range(s['signal_index'],report['cutoffs'][-1]['index']+1):
            b=d.iloc[:i+1];events=replay_g(b,FrozenZone.from_structure(q,b,frozen_idx=j,valid=None),(),instrument=ID,timeframe='D1',tick_size=TICK,obstacles_complete=False,history_complete=False)
            ev=events[s['rule']]
            if ev.signal_idx!=s['technical']['signal_index'] or ev.eligible is True or ev.status=='ELIGIBLE':raise AssertionError('event birth scope changed or promoted')
            if ev.event_id is not None and eid is not None and eid!=ev.event_id:raise AssertionError('event identity drift')
            if ev.event_id is not None:eid=ev.event_id
            trail.append({'decision_index':i,'state':ev.status,'signal_idx':ev.signal_idx,'confirmation_idx':ev.confirmation_idx,'event_id':ev.event_id,'formal_eligible':False})
        results.append({'slot_id':s['slot_id'],'freeze_snapshot_sha256':s['freeze_snapshot_sha256'],'frozen_zone_sha256':s['frozen_zone_sha256'],'engine_event_id':eid,'technical_trail':trail,'formal_lifecycle':'NOT_RUN'})
    return {'status':'SYNTHETIC_TRIGGERED_SLOTS_CONTINUED','formal_eligible':False,'formal_lifecycle':'NOT_RUN','technical_birth_count':len(results),'births':results}
