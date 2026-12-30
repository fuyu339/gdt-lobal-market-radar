"""New common production entry tests; no real source or authority generated."""
from dataclasses import asdict,replace
from hashlib import sha256
import json
import unittest
from src.production.integration.formal_v2_kernels import run_pa_v2,run_g_v2
from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence,_parse_review
from src.production.structure.formal_obstacle_v2 import digest,Member,PERIODS
from src.production.integration.pa_adapter import historical_prefix_digests
from tests.test_formal_v2_reverse_kernels import universe,H,add_meta,pa_fixture,case,typed

def payload(u,source):
    r=u.root
    m=lambda values,key:[{'id':key(v),'sha256':digest(asdict(v)),'actual_review_reference':'independent-review-contract-example'} for v in values]
    return {'schema':'GDT_V2_INDEPENDENT_FORMAL_REVIEW_V1','universe_digest':u.proof_digest,'registry_scope':'review-test',
      'source_snapshot_id':source,'registry_member_binding_sha256':H,'reviewed_at':r.actual_verified_at,
      'actual_clock_reference':'review-contract-example','chronology':{p:{'prefix_sha256':dict(r.prefix_digests)[p],
        'availability_sha256':dict(r.availability_digests)[p],'actual_publication_revision_reference':'review-contract-example'} for p in PERIODS},
      'methods':m(u.methods,lambda v:v.period+'/'+v.method),'members':m(u.members,lambda v:v.stable_id),
      'exclusions':m(u.exclusions,lambda v:v.raw_id),'fusions':m(u.fusions,lambda v:v.fused_id),
      'higher_retracement':None,'higher_structure_verified':None,'higher_context_reference':None}

def pa(buy):
    f,a,h,c,i,cut,arc,cost=pa_fixture.PATypedExecutionClock().fixture(buy)
    t=h.signal_as_of
    f['H4']=add_meta([(101.,101.2,100.8,101.)]*300,t,'H4')
    a={**a,'periods':{**a['periods'],'H4':{'approved':True,'source_id':'synthetic_source'}}}
    h=replace(h,prior_prefix_digests=historical_prefix_digests(f,h.prior_as_of),signal_prefix_digests=historical_prefix_digests(f,t))
    z=h.zone;o=h.obstacles[0]
    origin=Member(z.zone_id,z.zone_version,'horizontal',z.timeframe,z.kind,True,str(z.created_at),str(z.confirmed_at),str(z.confirmed_at),(z.zone_lower,z.zone_upper),H,('origin',),z.zone_stars)
    target=Member(o.obstacle_id,1,'density',h.execution_timeframe,o.kind,True,str(o.created_at),str(o.confirmed_at),str(o.confirmed_at),(o.lower,o.upper),H,('target',),o.stars)
    u=universe(f,t,a['instrument_id'],h.snapshot_id,h.execution_timeframe,origin,target)
    return u,f,a,i,c,replace(h,obstacles=()),cut,arc,cost

class TestFormalV2ProductionEntry(unittest.TestCase):
    def test_actual_entry_pa_positive_negative_synthetic_only(self):
        for buy,wanted,rr in ((100.45,'QUALIFIED',2.280254777070064),(103.45,'PROVED_NEGATIVE',.12691466083150868)):
            u,f,a,i,c,h,cut,arc,cost=pa(buy)
            x=run_pa_v2(u,f,a,i,'long',c,h,as_of=cut,quote_archive=arc,timed_cost=cost,synthetic=True)
            self.assertEqual(x['status'],'SYNTHETIC_KERNEL_RUN',x['reason'])
            p=x['formal_paths']['E1']
            self.assertEqual(p['synthetic_classification'],wanted)
            self.assertAlmostEqual(p['synthetic_net_RR'],rr)
            self.assertIsNone(p['formal_net_RR']);self.assertIsNone(p['formal_rr_pass'])
            self.assertFalse(x['source_authority_verified'])
            self.assertEqual(p['classification'],'UNKNOWN')
        print('V2_PRODUCTION_PA_SHARED_ENTRY_SYNTHETIC_POSITIVE_NEGATIVE')

    def test_actual_entry_g_same_kernel(self):
        req,_=case('G1');r=req.quote.quote.reference_price;req,_=typed(req,[(r-.02,r),(r-.02,r)])
        b=req.frame.bars;t=req.obstacles.as_of;z=req.zone.zone;o=req.obstacles.obstacles[0]
        f={p:add_meta([(101.,101.2,100.8,101.)]*5,t,p)for p in PERIODS if p!=req.frame.timeframe};f[req.frame.timeframe]=b
        zclock=str(b.index[z.frozen_idx]);oclock=str(b.index[o.available_idx])
        origin=Member(z.zone_id,z.version,'horizontal',z.period,z.role,True,zclock,zclock,zclock,(z.lower,z.upper),H,('origin',),z.stars)
        target=Member(o.obstacle_id,1,'density',req.frame.timeframe,o.role,True,oclock,oclock,oclock,(o.lower,o.upper),H,('target',),o.stars)
        u=universe(f,t,req.frame.instrument_id,req.frame.snapshot_id,req.frame.timeframe,origin,target)
        x=run_g_v2(u,f,replace(req,obstacles=replace(req.obstacles,obstacles=())),synthetic=True)
        self.assertEqual(x['formal_paths']['G1']['synthetic_classification'],'QUALIFIED')
        self.assertIsNone(x['formal_paths']['G1']['formal_net_RR'])
        self.assertGreaterEqual(x['formal_paths']['G1']['synthetic_net_RR'],1.5)
        self.assertFalse(x['source_authority_verified'])
        print('V2_PRODUCTION_G_SHARED_ENTRY_SYNTHETIC_POSITIVE')

    def test_actual_without_approved_clock_and_lane_reject(self):
        u,f,a,i,c,h,cut,arc,cost=pa(100.45)
        x=run_pa_v2(u,f,a,i,'long',c,h,as_of=cut,quote_archive=arc,timed_cost=cost)
        self.assertEqual(x['reason'],'V2_ACTUAL_REGISTRY_AUTHORITY_NOT_ESTABLISHED')
        actual=replace(u,root=replace(u.root,lane='ACTUAL_REVIEW_ONLY'))
        x=run_pa_v2(actual,f,a,i,'long',c,h,as_of=cut,quote_archive=arc,timed_cost=cost)
        self.assertEqual(x['reason'],'V2_TYPED_QUOTE_COST_LANE_REQUIRED')
        x=run_pa_v2(actual,f,a,i,'long',c,h,as_of=cut,quote_archive=replace(arc,evidence_kind='ACTUAL'),
                       timed_cost=replace(cost,basis=replace(cost.basis,evidence_kind='ACTUAL')))
        self.assertEqual(x['reason'],'V2_ACTUAL_TYPED_SOURCE_REGISTRY_CLOCK_REQUIRED')
        self.assertFalse(x['formal_paths']);self.assertIsNone(x['formal_net_RR'])
        print('V2_ACTUAL_ENTRY_MISSING_TYPED_CLOCK_REJECT')

    def test_actual_current_source_sqlite_failure_retains_unknown(self):
        import sqlite3
        from unittest.mock import patch
        from src.production.integration.formal_v2_kernels import _actual_current_source
        u,f,a,i,c,h,cut,arc,cost=pa(100.45)
        with patch('src.production.structure.formal_obstacle_v2_source._approved_current_source',
                   side_effect=sqlite3.OperationalError('fixture source schema unavailable')) as read:
            with self.assertRaisesRegex(ValueError,'V2_ACTUAL_CURRENT_SOURCE_READBACK_UNVERIFIED'):
                _actual_current_source(u.root,f,None,'fixture',u.root.market_as_of,cut)
            read.assert_called_once()
        print('V2_CURRENT_SOURCE_SQLITE_ERROR_FAIL_CLOSED')
    def test_review_exact_rows_and_separate_source_pin(self):
        u,*_=pa(100.45)
        actual=replace(u,root=replace(u.root,lane='ACTUAL_REVIEW_ONLY'))
        packet=payload(actual,'separate-source-prefix')
        def clock(doc,pin=None,source='separate-source-prefix'):
            raw=json.dumps(doc).encode()
            return V2SnapshotClockEvidence(actual,None,None,'review-test',actual.root.registry_known_at,raw,pin or sha256(raw).hexdigest(),source)
        # Review fixture is syntactically valid; parsing grants no actual
        # authority, and no DB or external review is supplied in this test.
        self.assertEqual(_parse_review(clock(packet))['source_snapshot_id'],'separate-source-prefix')
        with self.assertRaises(ValueError):_parse_review(clock(packet,pin='0'*64))
        with self.assertRaises(ValueError):_parse_review(clock(packet,source='other-source'))
        bad=dict(packet,members=packet['members'][:-1])
        with self.assertRaises(ValueError):_parse_review(clock(bad))
        bad=dict(packet,methods=[*packet['methods'][:-1],packet['methods'][0]])
        with self.assertRaises(ValueError):_parse_review(clock(bad))
        print('V2_COMPLETE_REVIEW_BINDINGS_TEST_ONLY')
