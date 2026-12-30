"""Independent dynamic model native projection and neutral auxiliary SQLite."""
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import pandas as pd
from src.production.structure.automatic import calculate_automatic_structure
from src.production.structure.reviewer import review_automatic_structure
from src.production.structure.full_fusion_audit import audit_full_fused_candidate_roles
from src.production.structure.formal_obstacle_v2_producer import _construct
from src.production.structure.formal_raw_role_auxiliary import dynamic_model_for_draft
from src.production.structure.formal_raw_role_state import _persist,read_raw_role_observation
from tests.test_production_structure_event_identity import nested_synthetic_frames
from src.production.structure.formal_obstacle_v2 import digest

class AuxiliaryRoleStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fr,fin,end=nested_synthetic_frames()
        cls.frames={t:f.assign(instrument_id='SYNTHETIC_AUX_OBSERVATION') for t,f in fr.items()}
        cls.fin=fin.assign(instrument_id='SYNTHETIC_AUX_OBSERVATION')
        cls.outputs=[]
        for cut in cls.frames['D1'].index[-2:]:
            d=calculate_automatic_structure(cls.frames,cut,event_frame=cls.fin,include_raw_evidence=True)
            r=review_automatic_structure(cls.frames,cut,instrument_id='SYNTHETIC_AUX_OBSERVATION',event_frame=cls.fin,detected=d)
            f=audit_full_fused_candidate_roles(cls.frames,cls.fin,cut,d,instrument_id='SYNTHETIC_AUX_OBSERVATION')
            root={'source_id':'synthetic','instrument_id':'SYNTHETIC_AUX_OBSERVATION','execution_timeframe':'D1',
                  'rules_hash':digest([]),'market_as_of':str(cut),'decision_at':str(cut),'registry_known_at':str(cut)}
            cls.outputs.append(_construct(d,r,f,{},lane='SYNTHETIC_ONLY',root_fields=root,frames=cls.frames))
    def test_native_projection_reobservation_same_original_version(self):
        a,b=self.outputs
        aa={x.stable_id:x for x in a.raw_roles if dynamic_model_for_draft(x) is not None}
        bb={x.stable_id:x for x in b.raw_roles if dynamic_model_for_draft(x) is not None}
        common=[i for i in aa.keys()&bb.keys() if dynamic_model_for_draft(aa[i])==dynamic_model_for_draft(bb[i])
                and aa[i].bounds!=bb[i].bounds and aa[i].stars==bb[i].stars]
        print('DYNAMIC_EVIDENCE_COUNTS',len(aa),len(bb),'COMMON_MOVING_MODELS',len(common),{m:sum(aa[i].method==m for i in common)for m in ('trendline','channel')})
        self.assertTrue(common)
        k=common[0];x,y=aa[k],bb[k]
        self.assertNotEqual(x.bounds,y.bounds)
        self.assertIsNone(dynamic_model_for_draft(replace(y,bounds=(y.bounds[0]+1,y.bounds[1]+1))))
        w=dict(y.auxiliary_witness);w['projected_at']='2050-01-01T00:00:00+00:00';w['proof_sha256']=digest({j:v for j,v in w.items() if j!='proof_sha256'})
        self.assertIsNone(dynamic_model_for_draft(replace(y,auxiliary_witness=w)))
        with TemporaryDirectory() as td:
            p=Path(td)/'state.sqlite'
            # Real independently computed synthetic source; isolated single
            # chosen role for version protocol, no inventory coverage claim.
            obs1=_persist(p,replace(a,raw_roles=(x,)),'s',observed_at='2025-03-01T00:00:00+00:00',lane='SYNTHETIC_ONLY')
            obs2=_persist(p,replace(b,raw_roles=(y,)),'s',observed_at='2025-03-02T00:00:00+00:00',lane='SYNTHETIC_ONLY')
            read1=read_raw_role_observation(p,obs1['observation_id'],k,known_by='2025-03-02T00:00:00+00:00')
            read2=read_raw_role_observation(p,obs2['observation_id'],k,known_by='2025-03-02T00:00:00+00:00')
            self.assertEqual((read1['version'],read2['version']),(1,1))
            self.assertNotEqual(read1['reviewed_raw']['bounds'],read2['reviewed_raw']['bounds'])
            self.assertEqual(read1['role']['dynamic_model'],read2['role']['dynamic_model'])
            self.assertFalse(read2['formal_role_ready'])
    def test_neutral_density_and_unknown_auxiliary_no_directional_version(self):
        a=self.outputs[1]
        density=next(d for d in a.raw_roles if d.method=='density' and d.auxiliary_witness and d.auxiliary_witness['kind']=='DENSITY_NEUTRAL_SNAPSHOT_ONLY')
        self.assertEqual(density.current_role,'both')
        self.assertFalse(density.auxiliary_witness['directional_A_origin'])
        with TemporaryDirectory() as td:
            p=Path(td)/'state.sqlite'
            obs=_persist(p,replace(a,raw_roles=(density,)),'s',observed_at='2025-03-01T00:00:00+00:00',lane='SYNTHETIC_ONLY')
            self.assertEqual(obs['versioned_roles'],0)
            read=read_raw_role_observation(p,obs['observation_id'],density.stable_id,known_by='2025-03-01T00:00:00+00:00')
            self.assertEqual(read['status'],'LOCAL_AUXILIARY_OBSERVATION_ONLY')
            self.assertIsNone(read['version']);self.assertFalse(read['formal_role_ready'])
            self.assertIsNone(dynamic_model_for_draft(density))
