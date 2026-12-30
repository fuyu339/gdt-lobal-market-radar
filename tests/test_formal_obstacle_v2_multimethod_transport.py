from copy import deepcopy
from dataclasses import replace,asdict
from unittest import TestCase
import pandas as pd
from tests.test_production_g_adapter import make
from tests.test_production_pa_adapter import setup,run
from tests.test_g_verified_live_quote_path_1415 import case
from tests.test_g_typed_archive_lifecycle_binding import typed
import tests.test_pa_typed_execution_clock as pa_typed_fixture
from src.production.integration.g_adapter import run_g_adapter,decision_plan_from_g_event
from src.production.structure.formal_obstacle_v2 import (Root,Member,Fusion,DynamicProjection,RoleConversionEvidence,Universe,Path,PERIODS,digest,join_bound_synthetic_plan,verify)
from tests.test_formal_obstacle_v2 import rows,H

def make_nonhorizontal(k):
    req=make();x=req.obstacles.obstacles[0]
    if k in ('trendline','channel'):x=replace(x,upper=x.lower)
    out=run_g_adapter(replace(req,obstacles=replace(req.obstacles,obstacles=(replace(x,kind=k),))))
    g=decision_plan_from_g_event(out.events['G1'],evidence=out.evidence)
    f,a,h,c,i,t=setup();x=h.obstacles[0]
    if k in ('trendline','channel'):x=replace(x,upper=x.lower)
    q=run((f,a,replace(h,obstacles=(replace(x,evidence_type=k),)),c,i,t))
    return [g,next(x for x in q['plans']if x['path_id']=='E1')]

def v2(plan,with_adjunct=False):
    b=plan['execution_binding']['first_obstacle'];signal=str(plan['signal_time']);d=plan['direction'];k=b['kind']
    root=Root(plan['snapshot_id'],plan['instrument_id'],plan['timeframe'],signal,signal,signal,signal,'registry',H,tuple((t,H)for t in PERIODS),tuple((t,H)for t in PERIODS),H)
    known=str(b.get('confirmed_at',signal));created=str(b.get('created_at',known))
    origin=Member(plan['zone_id'],plan['zone_version'],'horizontal',plan['timeframe'],'support'if d=='long'else'resistance',True,signal,signal,signal,(plan['zone_lower'],plan['zone_upper']),H,('origin',),plan['zone_stars'])
    geometry=(b['lower'],b['upper']);dynamic=None;conversion=None
    if k in ('trendline','channel'):
        n=3 if k=='trendline'else 5;idx=n+1;slope=1.;shift=0. if k=='trendline'else 5.
        base=geometry[0]-idx-shift
        times=[str(pd.Timestamp(signal)-pd.Timedelta(days=n+1-j))for j in range(1,n+1)]
        anchors=tuple((j,t,base+slope*j+(shift if j>3 else 0))for j,t in enumerate(times,1))
        rec={'method':k,'slope_per_period':slope,'parallel_offset':shift,'anchor_time_price_confirmations':tuple(('support'if j<=3 else'resistance',j,t,v,t)for j,t,v in anchors),'actual_publication_verified':False,'formal_role_or_version_verified':False}
        rec['recognition_sha256']=digest(rec);intercept=base+shift
        dynamic=DynamicProjection(anchors,slope,intercept,intercept,idx,signal,geometry,digest([anchors,slope,intercept,intercept,1,rec['recognition_sha256']]),1,signal,rec)
    if k=='role_conversion':
        assert pd.Timestamp(known)==pd.Timestamp(created)
        conversion=RoleConversionEvidence('support'if b['role']=='resistance'else'resistance','independent-retest',known,H)
    target=Member(b['obstacle_id'],1,'horizontal'if k=='role_conversion'else k,plan['timeframe'],b['role'],True,created,known,known,geometry,H,('target',),b['stars'],dynamic=dynamic,conversion=conversion)
    members=(origin,target);fusions=()
    if with_adjunct:
        raw=replace(target,stable_id='raw-target')
        adj=tuple(Member('adj-'+j,1,j,target.period,target.role,True,created,known,known,geometry,H,('adj-'+j,),None)for j in('impulse_origin','fibonacci'))
        members=(origin,raw,*adj);mm=sorted(members[1:],key=lambda x:x.stable_id)
        fusions=(Fusion(target.stable_id,tuple(x.stable_id for x in mm),geometry,target.role,digest([asdict(x)for x in mm]),H,tuple(x.reaction_ids[0]for x in mm),target.stars),)
    u=rows(Universe(root,(),members,(),fusions))
    p=Path(plan['path_id'],u.proof_digest,'PA'if plan['method']=='PA'else plan['path_id'],d,plan['zone_id'],signal,b.get('signal_idx',0),plan['entry'],plan['stop'],b['atr20_before_signal'],b['target_buffer'],digest([plan['event_id'],plan['path_id'],plan['zone_id'],d,plan['stop']]),b['search_origin'],b['search_origin_kind'],plan['event_id'])
    return u,p

class TestV2MultiMethodTransport(TestCase):
    def test_frozen_pa_g_actual_synthetic_kernel_nonhorizontal(self):
        for k in ('density','trendline','channel','gap','role_conversion'):
            for plan in make_nonhorizontal(k):
                with self.subTest(method=plan['method'],kind=k):
                    u,p=v2(plan,with_adjunct=k=='density')
                    r=join_bound_synthetic_plan(u,p,plan)
                    self.assertEqual(r['synthetic_classification'],'QUALIFIED',r['reason'])
                    self.assertIsNone(r['formal_net_RR'])
                    if k=='role_conversion':
                        old=rows(replace(u,members=(u.members[0],replace(u.members[1],conversion=None))))
                        self.assertEqual(join_bound_synthetic_plan(old,replace(p,universe_digest=old.proof_digest),plan)['synthetic_classification'],'UNKNOWN')
                        bad=rows(replace(u,members=(u.members[0],replace(u.members[1],conversion=replace(u.members[1].conversion,retest_event_id='target')))))
                        self.assertFalse(verify(bad)[0])
    def test_v6_quote_cost_clock_and_history_bound(self):
        for method in ('G','PA'):
            if method=='G':
                req,_=case('G1');rt=req.quote.quote.reference_price
                req,_=typed(req,[(rt-.02,rt),(rt-.02,rt)])
                x=req.obstacles.obstacles[0];req=replace(req,obstacles=replace(req.obstacles,obstacles=(replace(x,kind='density'),)))
                out=run_g_adapter(req);plan=decision_plan_from_g_event(out.events['G1'],evidence=out.evidence);clock='g_execution_clock_evidence'
            else:
                test=pa_typed_fixture.PATypedExecutionClock();f,a,h,c,i,cut,arc,cost=test.fixture(100.45)
                x=h.obstacles[0];h=replace(h,obstacles=(replace(x,evidence_type='density'),))
                out=test.run_typed((f,a,h,c,i,cut,arc,cost));plan=next(x for x in out['observed_plans']if x['path_id']=='E1');clock='pa_execution_clock_evidence'
            u,p=v2(plan);r=join_bound_synthetic_plan(u,p,plan)
            self.assertTrue(plan[clock]['schema'].endswith('_V6'));self.assertEqual(r['synthetic_classification'],'QUALIFIED',r['reason']);self.assertIsNone(r['formal_net_RR'])
            for mode in ('clock','cost','history'):
                bad=deepcopy(plan)
                if mode=='clock':bad[clock]['clock_times']['reference_at']=bad[clock]['clock_times']['decision_at']
                elif mode=='cost':bad['execution_binding']['cost_basis']['components']['slippage']['loss']+=.01
                else:bad['adapter_source_binding']['typed_full_quote_history_receipt']['evidence_sha256']='a'*64
                self.assertEqual(join_bound_synthetic_plan(u,p,bad)['synthetic_classification'],'UNKNOWN')
