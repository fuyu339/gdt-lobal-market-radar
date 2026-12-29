import unittest
from tests import test_hybrid_pa_e4_entry_priority as early
from src.research_simplified.hybrid_higher_obstacles import _path_references
from src.research_simplified.hybrid_math import digest

class E1Combined(unittest.TestCase):
    def test_mirrored_closer_higher_at_signal_close_and_overlap(self):
        for direction in ('long','short'):
            d=early.PaE4EntryPriority().example(direction);sign=1 if direction=='long' else -1
            e=d['known_seven_path_reference']['e1_signal_close_reference']
            h=dict(source_daily_frame_sha256='a'*64,source_receipts_sha256='b'*64,evaluation_last_daily='2024-01-02')
            def ref(edge):
                return _path_references(d,[dict(role='resistance' if sign==1 else 'support',period='W1',method='horizontal',bounds=[edge,edge])],h,'fixed')['e1_signal_close_reference']
            self.assertEqual(e['known_subset_buffered_target'],100.+6*sign-sign*.1)
            x=ref(100.+5*sign)
            self.assertEqual(x['known_subset_buffered_target'],100.+5*sign-sign*.1)
            self.assertEqual(x['nearest_known_periods'],['W1'])
            self.assertIsNone(x['actual_first_quote']);self.assertIsNone(x['gross_scenario_RR'])
            self.assertIsNone(ref(d['reference_current_close'])['known_subset_buffered_target'])
            print('SYNTHETIC E1 LOCAL COMBINED',direction,e['known_subset_buffered_target'],x['known_subset_buffered_target'])
            e['signal_close_anchor']+=1
            r=d['known_seven_path_reference'];r['reference_sha256']=digest({k:v for k,v in r.items() if k!='reference_sha256'})
            with self.assertRaisesRegex(ValueError,'HIGHER_E1_CLOSE_BINDING'):ref(100.+5*sign)

    def test_dynamic_e1_receipt_and_resealed_local_arithmetic(self):
        for direction in ('long','short'):
            d=early.PaE4EntryPriority().example(direction);sign=1 if direction=='long'else -1
            h=dict(source_daily_frame_sha256='a'*64,source_receipts_sha256='b'*64,evaluation_last_daily='2024-01-02')
            edge=100.+5*sign
            receipt=dict(identity='dynamic',projected_at='2024-01-03T00:00:00Z',nested_proof_sha256='a'*64)
            known=[dict(role='resistance'if sign==1 else'support',period='W1',method='trendline',bounds=[edge,edge],**receipt)]
            out=_path_references(d,known,h,'fixed')
            e=out['e1_signal_close_reference']
            self.assertTrue(e['future_projection_must_be_rechecked'])
            self.assertEqual(e['nearest_projected_role_receipts'],[receipt])
            self.assertEqual(e['known_subset_buffered_target'],edge-sign*.1)
            self.assertIsNone(e['gross_scenario_RR']);self.assertIsNone(e['actual_first_quote'])
            ref=d['known_seven_path_reference']
            row=next(r for r in ref['paths']if r['gross_scenario_RR'] is not None)
            row['gross_scenario_RR']+=1
            ref['reference_sha256']=digest({k:v for k,v in ref.items() if k!='reference_sha256'})
            with self.assertRaisesRegex(ValueError,'HIGHER_PATH_LOCAL_RR_BINDING'):
                _path_references(d,known,h,'fixed')
            row['status']='NO_KNOWN_ROLE_EDGE_WITHIN_4ATR'
            ref['reference_sha256']=digest({k:v for k,v in ref.items() if k!='reference_sha256'})
            with self.assertRaisesRegex(ValueError,'HIGHER_PATH_LOCAL_STATUS_PAYLOAD'):
                _path_references(d,known,h,'fixed')
