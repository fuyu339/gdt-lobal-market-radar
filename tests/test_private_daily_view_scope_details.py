"""Focused synthetic fixture exercising private report coverage and source-bound selected fields."""
from datetime import datetime,timezone
from unittest import TestCase
from src.research_simplified.hybrid_private_daily_view import render,_observed_coverage
from src.research_simplified.hybrid_math import digest

class DailyViewScopeDetails(TestCase):
    def test_selected_candidate_exact_plan_and_score_basis_without_new_rank(self):
        from tests.test_hybrid_private_daily_view import PrivateDailyView
        d=PrivateDailyView().fixture()
        row=d['pair_rows'][0];detail=row['detail']
        p={'schema':'GDT_PRIVATE_CONDITIONAL_PLAN_V1','publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED',
            'candidate_id':'selected','snapshot_id':'snap','actual_order':False,'actual_entry':None,'actual_stop':None,
            'score_authority':False,'formal_trade_eligible':None,'observation_zone':[99,100],
            'trigger_condition':'EXACT_TRIGGER','invalidation_condition':'EXACT_INVALIDATION',
            'provisional_watch_boundary':96,'conditional_model_protection':None}
        p['plan_sha256']=digest(p);detail['conditional_plan']=p
        row['new']['components']={'position':{'lower':20,'weight':35}}
        detail['known_seven_path_reference']['plan_sha256']=p['plan_sha256']
        seven=detail['known_seven_path_reference'];seven['reference_sha256']=digest({k:x for k,x in seven.items()if k!='reference_sha256'})
        row.update(source='SYNTHETIC_SOURCE',actual_capture_at=None,last_market_label='SYNTHETIC_DATE')
        text=render(d,analysis_at=PrivateDailyView.now,report_receipt_sha256='a'*64,synthetic=True).decode()
        self.assertIn('EXACT_TRIGGER',text);self.assertIn('EXACT_INVALIDATION',text);self.assertIn('关键位置 20/35',text)
        self.assertIn('提前观察保护边界 96',text);self.assertIn('参考毛RR 2',text)
        self.assertIn('正式净RR UNKNOWN',text);self.assertIn('合成测试不计入任何真实OHLC资产覆盖',text)
        # An altered detail cannot be emitted as exact same-event plan.
        p['trigger_condition']='TAMPERED'
        text=render(d,analysis_at=PrivateDailyView.now,report_receipt_sha256='a'*64,synthetic=True).decode()
        self.assertNotIn('TAMPERED',text);self.assertNotIn('参考毛RR 2',text);self.assertIn('当前UNKNOWN',text)

    def test_scope_count_does_not_use_roster_placeholders_or_reference_only(self):
        # Pure shape/aggregation fixture with no external data and no
        # actual-market qualification. Count only observed OHLC metadata.
        row={'instrument_id':'G18','pool':'global','period':'D1','actual_capture_at':'FIXTURE',
             'source':'FIXTURE_SOURCE','source_frame_sha256':'a'*64}
        tbl={'coverage':[row,{**row,'period':'H4'},
                         {**row,'instrument_id':'G19','actual_capture_at':None},
                         {**row,'instrument_id':'G20','period':'W1'},
                         {**row,'instrument_id':'G21','source_frame_sha256':None}]}
        expected=_observed_coverage(tbl,False)
        self.assertEqual(expected[None],(1,69,1));self.assertEqual(expected['global'],(1,37,1))
        self.assertEqual(expected['etf'],(0,24,0));self.assertIsNone(_observed_coverage(tbl,True))

    def test_verified_early_reference_survives_missing_seven_path_receipt(self):
        from tests.test_hybrid_private_daily_view import PrivateDailyView
        d=PrivateDailyView().fixture();detail=d['pair_rows'][0]['detail'];detail.pop('known_seven_path_reference')
        plan=detail['conditional_plan']
        plan['early_reference_target_scenarios']=[{'path':'ZONE_LOWER','reference_entry':100,
            'provisional_reference_stop':97,'known_subset_buffered_target':106,'gross_reference_RR':2,
            'net_RR':None,'global_first_obstacle':None,'score_authority':False,
            'scope':'EARLY_G12_REFERENCE_ONLY_KNOWN_LOCAL_EDGE_NOT_EFFECTIVE_FIRST_OBSTACLE'}]
        plan['plan_sha256']=digest({k:x for k,x in plan.items()if k!='plan_sha256'})
        text=render(d,analysis_at=PrivateDailyView.now,report_receipt_sha256='a'*64,synthetic=True).decode()
        self.assertIn('提前局部情景',text);self.assertIn('参考毛RR 2',text);self.assertIn('正式净RR UNKNOWN',text)

    def test_existing_reference_cost_scenario_and_formal_missing_reasons_not_promoted(self):
        from tests.test_hybrid_private_daily_view import PrivateDailyView
        d=PrivateDailyView().fixture();detail=d['pair_rows'][0]['detail']
        d['formal_source_current_freshness']['per_asset']=[{'status':'CURRENT_REVIEW_MISSING','actual_latest_market_verified':False}]
        d['formal_A_board']['diagnostics']={'reason_counts':{'PRIOR_SEED_UNVERIFIED':1}}
        detail['owner_broker_context']={'status':'OWNER_BROKER_CONTEXT_SCENARIO_ONLY','score_authority':False,
            'actual_quote_verified':False,'actual_cost_verified':False,'formal_net_RR':None,'formal_trade_eligible':None,
            'owner_input_sha256':'a'*64,'scenario_paths':[{'path':'E1','conditional_net_RR_cost_scenario':1.7,
                'formal_net_RR':None,'formal_trade_eligible':None}]}
        raw=render(d,analysis_at=PrivateDailyView.now,report_receipt_sha256='b'*64,synthetic=True).decode()
        self.assertIn('参考净RR 1.7',raw);self.assertIn('正式净RR UNKNOWN',raw)
        self.assertIn('CURRENT_REVIEW_MISSING 1',raw);self.assertIn('PRIOR_SEED_UNVERIFIED 1',raw)
        self.assertIn('A榜保持UNKNOWN',raw)
        detail['owner_broker_context']['score_authority']=True
        raw=render(d,analysis_at=PrivateDailyView.now,report_receipt_sha256='b'*64,synthetic=True).decode()
        self.assertNotIn('参考净RR 1.7',raw)
