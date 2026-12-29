"""No downstream Boolean can establish a frozen high-RR review."""
from copy import deepcopy
from dataclasses import replace
import unittest
import pandas as pd
from tests.test_production_g import base
from tests.test_production_g_adapter import make
from tests.test_g_typed_archive_lifecycle_binding import typed
from src.production.integration.g_adapter import prefix_digest,run_g_adapter,decision_plan_from_g_event
from src.production.integration.formal_rr_join import classify_bound_plan,verify_join_for_plan
from src.production.costs import CostComponent


class HighRRReviewBinding(unittest.TestCase):
    def test_g3_real_engine_unreviewed_high_rr_cannot_be_resealed(self):
        req=make()
        rows=[[x*.01 for x in row] for row in base()]+[[1.0005,1.002,1.0002,1.0016],[1.0007,1.002,1.0001,1.0017]]
        b=pd.DataFrame(rows,columns=['open','high','low','close'],index=pd.date_range('2020-01-01',periods=len(rows),freq='4h',tz='UTC'))
        b['is_closed']=1;idx=b.index;cut=idx[-1]+pd.Timedelta(hours=2)
        f=replace(req.frame,bars=b,symbol='EUR/USD',timeframe='H4',approved_as_of=cut)
        z=replace(req.zone.zone,lower=1.,upper=1.001,role='resistance',period='H4')
        za=replace(req.zone,zone=z,timeframe='H4',as_of=idx[44],max_input_bar_end=idx[44],archived_at=idx[44],prefix_sha256=prefix_digest(b,44))
        o=replace(req.obstacles.obstacles[0],lower=1.06,upper=1.061)
        oa=replace(req.obstacles,obstacles=(o,),timeframe='H4',as_of=idx[45],max_input_bar_end=idx[45],prefix_sha256=prefix_digest(b,45))
        cb=req.quote.quote.cost_basis
        cb=replace(cb,observed_spread=.00002,components={**cb.components,'commission':CostComponent(.00012,.00012,'APPLICABLE','synthetic fixed tariff'),'slippage':CostComponent(.00008,.00008,'APPLICABLE','synthetic fixed execution')})
        qq=replace(req.quote.quote,reference_price=1.0018,current_price=1.0018,c_win=.0002,c_loss=.0002,cost_basis=cb,rr_gt8_reviewed=False)
        qa=replace(req.quote,quote=qq,timeframe='H4',reference_at=idx[-1]+pd.Timedelta(minutes=1),current_at=cut-pd.Timedelta(minutes=1),verified_at=cut,cost_verified_at=cut,cost_effective_at=idx[0],cost_valid_through=cut)
        req=replace(req,frame=f,zone=za,obstacles=oa,quote=qa,path='G3',tick_size=.00001,cutoff=cut)
        req,_=typed(req,[(1.00178,1.0018),(1.00178,1.0018)])
        out=run_g_adapter(req);self.assertEqual(out.status,'COMPLETE',out.reject_reasons)
        p=decision_plan_from_g_event(out.events['G3'],evidence=out.evidence)
        self.assertAlmostEqual(p['rr_net'],22.4)
        self.assertIs(p['rr_high_reviewed'],False)
        self.assertIsNone(verify_join_for_plan(p,allow_synthetic=True)['gate'])
        q=deepcopy(p);q['rr_high_reviewed']=True
        q['formal_path_rr_evidence']=classify_bound_plan(q,synthetic=True,obstacle_complete=True,
            protection_verified=True,entry_reference_verified=True,cost_review_status='SYNTHETIC_VERIFIED')
        v=verify_join_for_plan(q,allow_synthetic=True)
        self.assertIsNone(v['gate'])
        self.assertEqual(q['formal_path_rr_evidence']['reason'],'G_HIGH_RR_REVIEW_BINDING_MISMATCH')
        # Independent original fixture evidence (not a post-adapter Boolean):
        fresh=replace(req,quote=replace(req.quote,quote=replace(req.quote.quote,rr_gt8_reviewed=True)))
        approved=run_g_adapter(fresh)
        reviewed=decision_plan_from_g_event(approved.events['G3'],evidence=approved.evidence)
        self.assertIs(reviewed['rr_high_reviewed'],True)
        self.assertTrue(verify_join_for_plan(reviewed,allow_synthetic=True)['gate'])
        print('SYNTHETIC_G3_HIGH_RR',p['rr_net'],'UNCHANGED_SOURCE_REVIEW_FALSE','DOWNSTREAM_TRUE_REJECTED','ORIGINAL_SYNTHETIC_REVIEW_TRUE_ALLOWED')

    def test_pa_clock_binds_original_review_fact_even_for_existing_path(self):
        from tests.test_pa_typed_execution_clock import PATypedExecutionClock
        fixture=PATypedExecutionClock()
        out=fixture.run_typed(fixture.fixture(100.45))
        p=next(x for x in out['observed_plans'] if x['path_id']=='E1')
        old=p['rr_high_reviewed']
        self.assertIs(p['pa_execution_clock_evidence']['rr_high_reviewed'],old)
        q=deepcopy(p);q['rr_high_reviewed']=False if old is True else True
        q['formal_path_rr_evidence']=classify_bound_plan(q,synthetic=True,obstacle_complete=True,
            protection_verified=True,entry_reference_verified=True,cost_review_status='SYNTHETIC_VERIFIED')
        self.assertEqual(q['formal_path_rr_evidence']['reason'],'PA_HIGH_RR_REVIEW_BINDING_MISMATCH')
        self.assertIsNone(verify_join_for_plan(q,allow_synthetic=True)['gate'])
