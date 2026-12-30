"""Private path cost envelope controls, no network or broker estimates."""
from fractions import Fraction
import unittest
from copy import deepcopy
from src.research_simplified.hybrid_conditional_cost_capacity import limit,evaluate,summarize,normalized_display
from tests import test_hybrid_g12_entry_priority as fixture_module
from src.research_simplified.hybrid_higher_obstacles import _path_references
from src.research_simplified.hybrid_math import digest

class ConditionalCostCapacity(unittest.TestCase):
    def test_exact_mirrored_price_units_and_boundary(self):
        for side,stop,positive,zero,negative in [('long',98,104,103,102),('short',102,96,97,98)]:
            for target,n,state in [(positive,1,'POSITIVE_CONDITIONAL_COST_CAPACITY'),(zero,0,'ZERO_COST_ONLY_AT_THRESHOLD'),(negative,-1,'REFERENCE_ZERO_COST_BELOW_1_5')]:
                q=limit(100,stop,target,side);self.assertEqual(q['weighted_cost_capacity_price_per_unit'],n)
                self.assertEqual(q['weighted_cost_capacity_over_reference_risk'],n/2);self.assertEqual(q['status'],state)
        q=limit(1.03,0.991,1.14,'long');exact=Fraction(1.14)-Fraction(1.03)-Fraction(3,2)*(Fraction(1.03)-Fraction(0.991))
        self.assertLessEqual(Fraction(q['weighted_cost_capacity_price_per_unit']),exact)
        with self.assertRaisesRegex(ValueError,'GEOMETRY'):limit(100,102,104,'long')
        with self.assertRaisesRegex(ValueError,'PRICE'):limit(100,98,float('nan'),'long')
    def test_same_owner_path_and_nearer_combined_precedence(self):
        for strategy in ('G1','G2'):
            d=fixture_module.G12EntryPriority().example(strategy);local=evaluate(d);self.assertEqual(len(local),2)
            self.assertTrue(all(p['scope']=='LOCAL_KNOWN_SUBSET' and p['cost_win'] is None and p['formal_net_RR'] is None for p in local))
            sign=1 if strategy=='G1'else -1;edge=100.+1.25*sign
            h=dict(candidate_id=d['candidate_id'],snapshot_id=d['snapshot_id'],source_daily_frame_sha256='a'*64,source_receipts_sha256='b'*64,evaluation_last_daily='2024-01-02')
            h['known_combined_layout_paths']=_path_references(d,[dict(role='resistance'if sign==1 else'support',period='W1',method='horizontal',bounds=[edge,edge])],h,'fixed');d['higher_obstacle_diagnostic']=h
            combined=evaluate(d);self.assertEqual(len(combined),2)
            self.assertTrue(all(p['scope']=='COMBINED_KNOWN_SUBSET' and p['weighted_cost_capacity_price_per_unit']<q['weighted_cost_capacity_price_per_unit'] for p,q in zip(combined,local)))
            self.assertTrue(all('weighted_cost_capacity_price_per_unit'not in x for x in normalized_display(d)))
            bad=deepcopy(d);r=bad['higher_obstacle_diagnostic']['known_combined_layout_paths'];r['paths'][0]['gross_scenario_RR']+=1;r['reference_sha256']=digest({k:v for k,v in r.items()if k!='reference_sha256'})
            self.assertEqual(evaluate(bad),[]);self.assertEqual(summarize([bad])['unbound_reference_paths'],2)
    def test_unproved_target_no_budget_and_no_formal_rejection(self):
        d=fixture_module.G12EntryPriority().example('G1',True);rows=evaluate(d);self.assertEqual(len(rows),2)
        self.assertTrue(any(p['status']=='UNKNOWN_CONDITIONAL_TARGET' and p['weighted_cost_capacity_price_per_unit'] is None for p in rows))
        self.assertTrue(all(p['formal_trade_eligible']is None and p['global_first_obstacle']is None for p in rows))
        q=summarize([d]);self.assertEqual(q['reference_paths'],2);self.assertFalse(q['price_values_exported'])

class H4CostConsistency(unittest.TestCase):
    def setup_path(self):
        d=fixture_module.G12EntryPriority().example('G1')
        h=dict(candidate_id=d['candidate_id'],snapshot_id=d['snapshot_id'],source_daily_frame_sha256='a'*64,source_receipts_sha256='b'*64,evaluation_last_daily='2024-01-02')
        h['known_combined_layout_paths']=_path_references(d,[dict(role='resistance',period='W1',method='horizontal',bounds=[101.25,101.25])],h,'fixed');d['higher_obstacle_diagnostic']=h
        old=h['known_combined_layout_paths']
        q={'schema':'GDT_PRIVATE_H4_AUX_OBSTACLE_ADVISORY_V2','prior_reference_sha256':old['reference_sha256'],'candidate_id':d['candidate_id'],'snapshot_id':d['snapshot_id'],
           'paths':[], 'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','score_authority':False,'formal':None,'global_first_obstacle':None,'historical_actual_known_at':None}
        for p in old['paths']:
            e=p['reference_entry'];s=p['reference_stop'];target=(e+p['known_subset_buffered_target'])/2
            q['paths'].append(dict(path=p['path'],status='H4_NEARER_CONDITIONAL_REFERENCE',reference_entry=e,reference_stop=s,previous_conditional_gross_RR=p['gross_scenario_RR'],lower_conditional_gross_RR=abs(target-e)/abs(e-s),lower_conditional_buffered_target=target))
        return d,q
    def attach(self,d,q):
        q['advisory_sha256']=digest({k:v for k,v in q.items() if k!='advisory_sha256'});d['h4_aux_obstacle_advisory']=q
    def test_h4_nearer_bound_target_reduces_capacity(self):
        d,q=self.setup_path();before=evaluate(d);self.attach(d,q);after=evaluate(d)
        self.assertEqual(len(after),2)
        for a,b in zip(after,before):
            self.assertLess(a['weighted_cost_capacity_price_per_unit'],b['weighted_cost_capacity_price_per_unit'])
            self.assertIsNone(a['formal_net_RR'])
    def test_h4_withheld_no_positive_and_unknown_do_not_fallback(self):
        for state in ('H4_OVERLAP_OR_TIE_WITHHOLDS_REFERENCE','H4_EDGE_NO_POSITIVE_BUFFERED_SPACE','UNCHANGED_OR_UNPROVED'):
            d,q=self.setup_path()
            for p in q['paths']:p.update(status=state,lower_conditional_gross_RR=None,lower_conditional_buffered_target=None)
            self.attach(d,q);self.assertTrue(all(x['weighted_cost_capacity_price_per_unit'] is None for x in evaluate(d)))
    def test_wrong_path_and_hash_do_not_fallback(self):
        d,q=self.setup_path();q['paths'][0]['path']='WRONG';self.attach(d,q);self.assertIsNone(evaluate(d)[0]['weighted_cost_capacity_price_per_unit'])
        q['prior_reference_sha256']='bad';self.attach(d,q);self.assertTrue(all(x['weighted_cost_capacity_price_per_unit'] is None for x in evaluate(d)))

    def test_h4_dynamic_boundary_requires_future_recheck(self):
        d,q=self.setup_path()
        for row in q['paths']:row['conditional_dynamic_recheck_required']=True
        self.attach(d,q)
        self.assertTrue(all(v['dynamic_recheck_required'] is True for v in evaluate(d)))

    def test_daily_h4_scope_failure_withholds_prior_capacity(self):
        from unittest.mock import patch
        from src.research_simplified.hybrid_personal_core import attach_h4_auxiliary
        for case,expected in (
            ('missing','H4_SOURCE_NOT_ADMITTED'),
            ('failed','H4_AUDIT_FAILED'),
            ('unbound','H4_CANDIDATE_UNBOUND'),
            ('bound','H4_ADVISORY_BOUND'),
        ):
            with self.subTest(case=case):
                d,q=self.setup_path()
                before=evaluate(d)
                self.assertTrue(all(x['weighted_cost_capacity_price_per_unit'] is not None for x in before))
                self.attach(d,q) # stale advisory cannot survive a fresh attempt
                advice={d['candidate_id']:q} if case=='bound' else {}
                with patch('src.research_simplified.hybrid_h4_aux_obstacles.compare',
                           return_value=({},advice),side_effect=ValueError('H4_TEST') if case=='failed' else None) as compare:
                    attach_h4_auxiliary({},None if case=='missing' else {},[d],analysis_at='2026-12-30T04:00:00Z')
                    self.assertEqual(compare.call_count,0 if case=='missing' else 1)
                self.assertEqual(d['h4_aux_obstacle_status'],expected)
                after=evaluate(d);self.assertEqual(len(before),len(after))
                if case=='bound':
                    self.assertTrue(all(a['weighted_cost_capacity_price_per_unit']<b['weighted_cost_capacity_price_per_unit'] for a,b in zip(after,before)))
                else:
                    self.assertNotIn('h4_aux_obstacle_advisory',d)
                    self.assertTrue(all(x['weighted_cost_capacity_price_per_unit'] is None and x['H4_aux_status']==expected for x in after))
                self.assertTrue(all(x['formal_net_RR'] is None and x['score_authority'] is False for x in after))
