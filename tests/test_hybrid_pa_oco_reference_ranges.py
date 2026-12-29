"""Synthetic arithmetic and source binding controls; not market evidence."""
from unittest import TestCase
from copy import deepcopy
from src.production.costs import gross_rr
from src.research_simplified.hybrid_known_seven_path_reference import exclusive_pa_ranges

class ExclusiveRanges(TestCase):
    def setup_pair(self,direction,status):
        sign=1 if direction=='long'else -1
        stop=100-2*sign;entries=[100+sign,100-sign]
        plan={'conditional_pa_oco_observations':[{
            'path':'E8_E5','constituent_paths':['E2','E5'],
            'conditional_entry_references':entries,'conditional_model_protection':stop,
            'exclusive_reference_risk_range':sorted(abs(e-stop)for e in entries)}]}
        rows=[]
        for name,e in zip(('E2','E5'),entries):
            target=100+4*sign
            rows.append({'path':name,'reference_entry':e,'reference_stop':stop,
                'risk_distance':abs(e-stop),'status':status,'known_subset_buffered_target':target,
                'gross_scenario_RR':gross_rr(e,stop,target,direction)})
        return plan,rows
    def test_mirror_local_and_combined(self):
        for status in ('CONDITIONAL_KNOWN_ROLE_SUBSET_IF_RETAINED','CONDITIONAL_COMBINED_KNOWN_SUBSET_IF_RETAINED'):
            for direction in ('long','short'):
                plan,rows=self.setup_pair(direction,status)
                x=exclusive_pa_ranges(plan,rows,direction,verified_status=status)
                self.assertEqual(x[0]['known_subset_gross_RR_range'],[1.,5.])
                self.assertEqual(x[0]['known_subset_branch_count'],2)
                self.assertFalse(x[0]['actual_order']);self.assertIsNone(x[0]['net_RR'])
                self.assertIsNone(x[0]['global_first_obstacle']);self.assertIsNone(x[0]['first_trigger'])
                self.assertFalse(x[0]['score_authority'])
                rows[1].update(status='KNOWN_COMBINED_OVERLAP_OR_TIE_NO_SCENARIO',
                    known_subset_buffered_target=None,gross_scenario_RR=None)
                x=exclusive_pa_ranges(plan,rows,direction,verified_status=status)
                self.assertIsNone(x[0]['known_subset_gross_RR_range'])
                self.assertEqual(x[0]['known_subset_branch_count'],1)
    def test_binding_tamper(self):
        status='CONDITIONAL_KNOWN_ROLE_SUBSET_IF_RETAINED'
        p,rs=self.setup_pair('long',status)
        for field,bad in [('reference_entry',12),('reference_stop',12),('risk_distance',12),('gross_scenario_RR',9)]:
            t=deepcopy(rs);t[1][field]=bad
            with self.assertRaises(ValueError):exclusive_pa_ranges(p,t,'long',verified_status=status)
        for t in (rs[:1],rs+[rs[0]]):
            with self.assertRaises(ValueError):exclusive_pa_ranges(p,t,'long',verified_status=status)
        self.assertEqual(exclusive_pa_ranges({},rs,'long',verified_status=status),[])
