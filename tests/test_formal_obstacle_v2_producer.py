"""Independent role-input computation, not actual source authority."""
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from src.production.structure.formal_obstacle_v2 import Root, MethodEvidence, Exclusion, PERIODS, METHODS, digest, verify
from src.production.structure.formal_obstacle_v2_producer import (_construct, synthetic_typed_completion, produce_actual_v2_role_inputs)
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest
from src.production.structure.registry import ZoneRegistry
from src.production.structure.automatic import calculate_automatic_structure
from src.production.structure.reviewer import review_automatic_structure
from src.production.structure.full_fusion_audit import audit_full_fused_candidate_roles, _hash
from tests.test_production_structure_event_identity import nested_synthetic_frames

class RoleInputTests(unittest.TestCase):
    def test_actual_detector_review_produces_exact_inputs_not_formal(self):
        frames,finest,market=nested_synthetic_frames()
        frames={t:x.assign(instrument_id='SYNTHETIC_PRODUCER') for t,x in frames.items()};finest=finest.assign(instrument_id='SYNTHETIC_PRODUCER')
        detector=calculate_automatic_structure(frames,market,event_frame=finest,include_raw_evidence=True)
        review=review_automatic_structure(frames,market,instrument_id='SYNTHETIC_PRODUCER',event_frame=finest,detected=detector)
        full=audit_full_fused_candidate_roles(frames,finest,market,detector,instrument_id='SYNTHETIC_PRODUCER')
        inputs=_construct(detector,review,full,{},lane='SYNTHETIC_ONLY',root_fields={})
        self.assertEqual(len(inputs.methods),28)
        self.assertEqual({i for x in inputs.methods for i in x.raw_ids},
                        {z.zone_id for rr in detector['raw_method_evidence'].values() for zs in rr.values() for z in zs})
        self.assertGreater(len(inputs.raw_roles),0)
        self.assertGreater(len(inputs.fusions),0)
        self.assertTrue(all(x.raw_formal_version is None and x.historical_role_known_at is None for x in inputs.raw_roles))
        self.assertIsNone(inputs.universe)
        self.assertFalse(inputs.formal_obstacle_set_verified)
        self.assertTrue(any(x.disposition=='UNRESOLVED' for x in inputs.methods))
        for x in inputs.methods:
            self.assertEqual(x.review_reference,_hash([next(row for row in review.method_results if row[:2]==(x.period,x.method))]))
        ra={x['zone_id']:x for x in review.candidate_receipts}
        for ex in inputs.exclusions:
            self.assertEqual(ex.proof_digest,_hash(ra[ex.raw_id]))
        self.assertRaises(ValueError,_construct,detector,replace(review,proof_digest='0'*64),full,{},lane='SYNTHETIC_ONLY',root_fields={})
        print('INDEPENDENT_CANDIDATE_INPUT_COUNTS',len(inputs.methods),len(inputs.raw_roles),len(inputs.exclusions),len(inputs.fusions))

    def test_synthetic_complete_protocol_and_tamper(self):
        h=digest([]);clock='2025-01-01T00:00:00+00:00'
        root=Root('syn','SYNTHETIC_ROLE_PROTOCOL','D1',clock,clock,clock,clock,'reg',h,
                  tuple((p,h)for p in PERIODS),tuple((p,h)for p in PERIODS),h)
        exclusion=Exclusion('raw1','D1','horizontal','SYNTHETIC_PROVED_EXCLUSION',h)
        rows=tuple(MethodEvidence(p,m,digest(['raw1'] if (p,m)==('D1','horizontal') else []),h,h,
                   'COMPLETE_VERIFIED_SET' if (p,m)==('D1','horizontal') else 'AUDITED_EMPTY',
                   ('raw1',) if (p,m)==('D1','horizontal') else (),(),()) for p in PERIODS for m in METHODS)
        u=synthetic_typed_completion(root,rows,(),(exclusion,),())
        self.assertTrue(verify(u)[0])
        with self.assertRaises(ValueError):
            synthetic_typed_completion(root,rows,(),(),())
        with self.assertRaises(ValueError):
            synthetic_typed_completion(replace(root,lane='ACTUAL_REVIEW_ONLY'),rows,(),(exclusion,),())

    def test_actual_missing_source_does_not_create_universe(self):
        with TemporaryDirectory() as d:
            db=Path(d)/'absent.sqlite'
            q=ActualAttentionRequest(db,'none','G18','D1','2025-01-01T00:00:00+00:00','2025-01-01T00:00:00+00:00')
            result=produce_actual_v2_role_inputs(q,registry=ZoneRegistry(Path(d)/'registry.sqlite'),registry_scope='scope',logical_snapshot_id='logic',registry_known_at='2025-01-01T00:00:00+00:00')
            self.assertEqual(result.status,'UNKNOWN')
            self.assertFalse(result.formal_obstacle_set_verified)
            self.assertIsNone(result.universe)
            self.assertFalse(db.exists())

if __name__=='__main__':unittest.main()
