"""Reader negative controls; in-memory synthetic payload, no network."""
import json,sqlite3,unittest
from datetime import datetime,timezone,timedelta
from src.collectors import hybrid_twelve_current as i,hybrid_twelve_owner as o
from src.research_simplified.hybrid_personal_core import load_source
class PersonalCoreReader(unittest.TestCase):
    def setUp(self):
        self.c=sqlite3.connect(':memory:');self.addCleanup(self.c.close)
        self.c.executescript("""CREATE TABLE attempts(scope_id,asset,period,lower_label,upper_label,plan_sha,status);
        CREATE TABLE captures(scope_id,receipt_json,original_response);
        CREATE TABLE rows(scope_id,source_label,o,h,l,c);
        CREATE TABLE invalid_labels(scope_id,source_label);""")
        cap=datetime(2026,12,26,12,tzinfo=timezone.utc);end=cap.date()-timedelta(days=1);start=end-timedelta(days=249)
        p=i.plan('G18','D1',start.isoformat(),end.isoformat(),now=cap)
        values=[dict(datetime=(start+timedelta(days=n)).isoformat(),open='2.1',high='3',low='1',close='2')for n in range(250)]
        raw=json.dumps({'status':'ok','meta':{'symbol':i.ASSETS['G18'],'interval':'1day'},'values':values}).encode()
        self.r,rows,bad=i.validate_response(raw,p,cap)
        self.r.update(scope_id='fixture',request_plan=p,accepted_rows_sha256=o._digest(rows),invalid_labels_sha256=o._digest(bad),actual_network_verified=True,personal_scope='GDT_USER_20261230_PRIVATE_PERSONAL')
        self.c.execute('INSERT INTO attempts VALUES(?,?,?,?,?,?,?)',('fixture','G18','D1',p['request']['start_date'],p['request']['end_date'],p['plan_sha256'],'CAPTURED'))
        self.c.execute('INSERT INTO captures VALUES(?,?,?)',('fixture',json.dumps(self.r),raw))
        self.c.executemany('INSERT INTO rows VALUES(?,?,?,?,?,?)',[('fixture',*x)for x in rows])
    def test_exact_raw_and_marker(self):
        result=load_source(self.c,'G18','D1',analysis_at=datetime(2026,12,26,12,tzinfo=timezone.utc))
        self.assertEqual(len(result['frame']),250)
        self.assertEqual(result['cutoff_diagnostic']['nominal_status'],'NOMINAL_LABEL_CAPTURE_BOUND')
        self.assertTrue(result['cutoff_diagnostic']['source_nominal_latest_verified'])
        self.assertFalse(result['cutoff_diagnostic']['latest_market_verified'])
        self.c.execute("UPDATE rows SET c='2.2' WHERE source_label=(SELECT min(source_label) FROM rows)")
        with self.assertRaisesRegex(ValueError,'RAW_NORMALIZED_PARITY'):load_source(self.c,'G18','D1')
    def test_unapproved_marker_rejected(self):
        self.r.pop('personal_scope');self.c.execute('UPDATE captures SET receipt_json=?',(json.dumps(self.r),))
        with self.assertRaisesRegex(ValueError,'PERSONAL_CAPTURE_MARKER'):load_source(self.c,'G18','D1')

class FormalGapDisclosures(unittest.TestCase):
    def test_conditional_gross_does_not_confer_formal_qualification(self):
        from src.research_simplified.hybrid_personal_core import formal_gap_summary
        x={'detail':{'formal_trade_eligible':None,'actual_entry':None,
                     'seven_obstacle_diagnostic':{'cost_status':'UNKNOWN','reason':'KNOWN_RAW_GEOMETRY'},
                     'higher_obstacle_diagnostic':{'global_first_obstacle':None},
                     'known_seven_path_reference':{'paths':[{'gross_scenario_RR':2.0,'status':'CONDITIONAL'},{'gross_scenario_RR':None,'status':'NO_PATH'}]}}}
        y=formal_gap_summary([x])
        self.assertEqual(y['formal_qualification_unknown_count'],1)
        self.assertEqual(y['conditional_gross_reference_ge_1_5_count'],1)
        self.assertEqual(y['global_first_obstacle_unknown'],1)
        self.assertEqual(y['cost_unknown'],1)
        x['detail']['entry_local_corridors']=[{'status':'LOCAL_UNKNOWN','local_conditional_gross_RR_floor':0.0},
                                             {'status':'INCOMPLETE','local_conditional_gross_RR_floor':None}]
        z=formal_gap_summary([x]);self.assertEqual(z['local_corridor_path_count'],2)
        self.assertEqual(z['local_corridor_gross_floor_count'],1);self.assertEqual(z['local_corridor_singleton_count'],0)
        self.assertEqual(z['formal_qualification_unknown_count'],1)

class DailyH4Entry(unittest.TestCase):
    def test_scan_scope_tags_unavailable_h4_before_private_report_handoff(self):
        from unittest.mock import patch
        from src.research_simplified import hybrid_personal_core as m
        from tests.test_hybrid_g12_entry_priority import G12EntryPriority
        import pandas as pd
        from contextlib import ExitStack
        from pathlib import Path
        f=pd.DataFrame([(100.,101.,99.,100.,True)]*250,
                       index=pd.date_range('2026-01-01',periods=250,tz='UTC'),
                       columns=['open','high','low','close','is_closed'])
        source={'asset':'G18','period':'D1','frame':f,'price_texts':['100'],
                'captured_at':'2026-12-30T00:00:00+00:00','receipt_sha256s':['a'*64],
                'cutoff_diagnostic':{'nominal_status':'CAPTURE_REQUEST_CUTOFF_BEHIND','latest_market_verified':False}}
        d=G12EntryPriority().example('G1')
        d.update(formal_trade_eligible=None,actual_order=False,target=None,reference_RR=None)
        ref=d['known_seven_path_reference']
        # All expensive strategy calculations and the owner schema validator
        # are isolated; the genuine scan_scope handoff and H4 gate are exercised.
        with ExitStack() as st:
            for name, rv in (('_calculate_bound',({},[d])),('_compute',({},[])),
                             ('inventory_handoff',({},[])),('compile_inventory',[]),
                             ('diagnose',{}),('seven_paths',ref),('entry_corridors',[]),
                             ('compact_reference_inventory',{})):
                st.enter_context(patch.object(m,name,return_value=rv))
            report=st.enter_context(patch.object(m.report,'_scope_from_owner',side_effect=lambda result,**kw: {'strategy_status':{},'private_result':result}))
            from tempfile import TemporaryDirectory
            with TemporaryDirectory() as private_root:
                ret,summary=m.scan_scope(source,None,h4=None,private_root=Path(private_root))
        self.assertEqual(report.call_count,1)
        x=ret['private_result']['candidate_details']['candidates'][0]
        self.assertEqual(x['h4_aux_obstacle_status'],'H4_SOURCE_NOT_ADMITTED')
        self.assertEqual(summary['h4_aux_obstacle_counts']['status'],'H4_SOURCE_NOT_ADMITTED')
        self.assertEqual(summary['cutoff_diagnostic']['nominal_status'],'CAPTURE_REQUEST_CUTOFF_BEHIND')
        self.assertFalse(summary['cutoff_diagnostic']['latest_market_verified'])
        self.assertIn('CAPTURE_REQUEST_CUTOFF_BEHIND',ret['scope_reason'])
        self.assertEqual(x['known_seven_path_reference'],ref)
        from src.research_simplified.hybrid_conditional_cost_capacity import evaluate
        rows=evaluate(x)
        self.assertEqual(len(rows),2)
        self.assertTrue(all(p['weighted_cost_capacity_price_per_unit'] is None for p in rows))
        self.assertIsNone(x['formal_trade_eligible'])
        self.assertIsNone(x['owner_broker_context']['formal_net_RR'])
        self.assertEqual(x['owner_broker_context']['status'],'OWNER_BROKER_CONTEXT_MISSING')
        self.assertEqual(summary['owner_broker_context_statuses'],{'OWNER_BROKER_CONTEXT_MISSING':1})
        self.assertEqual(m.formal_gap_summary([{'detail':x}])['H4_aux_candidate_status_counts'],{'H4_SOURCE_NOT_ADMITTED':1})
