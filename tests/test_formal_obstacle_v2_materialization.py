"""Typed assembly math; actual source and independent review never mocked."""
from dataclasses import replace,asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import json,hashlib,os
from src.production.structure.formal_obstacle_v2 import Root,Member,Fusion,Exclusion,MethodEvidence,PERIODS,METHODS,digest,verify
from src.production.structure.formal_obstacle_v2_producer import V2CandidateInputs,RawRoleDraft,FusionDraft
from src.production.structure.formal_obstacle_v2_materialization import synthetic_materialize,materialize_actual_v2_clock,SCHEMA
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest
from src.production.structure.registry import ZoneRegistry

class Materialization(TestCase):
    def control(self):
        h=digest([]);clock='2025-01-02T00:00:00+00:00'
        r=Root('logical','SYNTHETIC_TYPED','D1',clock,clock,clock,clock,'reg',h,
            tuple((p,h)for p in PERIODS),tuple((p,h)for p in PERIODS),h)
        members=tuple(Member(i,1,'horizontal','D1','support',True,clock,clock,clock,b,h,(e,),3.)
                      for i,b,e in (('raw1',(10.,11.),'r1'),('raw2',(11.,12.),'r2')))
        raws=tuple(RawRoleDraft(m.stable_id,'D1','horizontal',h,'VERIFIED_HORIZONTAL',h,m.bounds,m.role,
                   clock,clock,clock,m.reaction_ids,3.,'fused-only',99,None,None,None) for m in members)
        excl=Exclusion('raw3','D1','horizontal','FIXTURE_CUTOFF_EXCLUSION',h)
        f=Fusion('fused1',('raw1','raw2'),(10.,12.),'support',digest([asdict(m)for m in members]),h,('r1','r2'),None)
        fd=FusionDraft('fused1',('raw1','raw2'),(10.,12.),'support',h,('r1','r2'),None,None,True,True,'candidate1',99)
        methods=[]
        for p,m in ((p,m)for p in PERIODS for m in METHODS):
            ids=('raw1','raw2','raw3') if (p,m)==('D1','horizontal') else ()
            methods.append(MethodEvidence(p,m,digest(list(ids)),digest([asdict(excl)]if ids else []),h,
                              'UNRESOLVED' if ids else 'AUDITED_EMPTY',ids,(),('raw3',) if ids else ()))
        rf={**asdict(r),'raw_geometry_complete':True}
        inp=V2CandidateInputs('SYNTHETIC_ONLY','PARTIAL_REVIEWED_INPUTS','synthetic math',rf,tuple(methods),(excl,),raws,(fd,))
        return inp,r,members,f
    def test_complete_independent_typed_members_and_fusions(self):
        i,r,m,f=self.control()
        u=synthetic_materialize(i,r,m,(f,))
        self.assertTrue(verify(u)[0])
        self.assertEqual(len(u.methods),28)
        self.assertEqual(len(u.members),2)
        self.assertEqual(u.members[0].version,1)
        self.assertNotEqual(u.members[0].version,99)
        self.assertEqual(u.proof_digest,synthetic_materialize(i,r,tuple(reversed(m)),(f,)).proof_digest)
    def test_missing_or_tampered_role_fusion_and_unreviewed_actual_refused(self):
        i,r,m,f=self.control()
        for members,fusions in ((m[:-1],(f,)),(m,()),((replace(m[0],role='resistance'),m[1]),(f,)),(m,(replace(f,ledger=('r1','fake')),))):
            with self.assertRaises(ValueError):synthetic_materialize(i,r,members,fusions)
        with self.assertRaises(ValueError):synthetic_materialize(i,replace(r,lane='ACTUAL_REVIEW_ONLY'),m,(f,))
        with self.assertRaises(ValueError):synthetic_materialize(replace(i,root_fields={**i.root_fields,'raw_geometry_complete':False}),r,m,(f,))
    def test_actual_missing_external_pin_or_approved_source_never_admits(self):
        i,r,m,f=self.control()
        with TemporaryDirectory() as d:
            root=Path(d);os.chmod(root,0o700)
            def write(name,obj):
                b=json.dumps(obj,sort_keys=True,separators=(',',':')).encode()
                p=root/name;p.write_bytes(b);p.chmod(0o600);return hashlib.sha256(b).hexdigest()
            p=write('request-completion.json',{'schema':SCHEMA,'members':[asdict(x)for x in m],'fusions':[asdict(f)],
                'review_file':'review-completion.json','raw_observation_refs':{}})
            review=write('review-completion.json',{'schema':'GDT_V2_INDEPENDENT_FORMAL_REVIEW_V1','reviewed_at':r.actual_verified_at})
            write('trust.json',{'schema':'GDT_PRIVATE_FORMAL_V2_TRUST_V1','requests':{}})
            q=ActualAttentionRequest(root/'no-source.sqlite','missing','G18','D1',r.market_as_of,r.decision_at)
            with ZoneRegistry(root/'registry.sqlite') as reg:
                params=dict(registry=reg,registry_scope='scope',logical_snapshot_id='logical',registry_known_at=r.registry_known_at)
                result=materialize_actual_v2_clock(root,'request-completion.json',q,**params)
                self.assertEqual(result['status'],'UNKNOWN');self.assertIsNone(result['clock'])
                write('trust.json',{'schema':'GDT_PRIVATE_FORMAL_V2_TRUST_V1','requests':{'request-completion.json':{'packet_sha256':p,'reviews':{'completion':review}}}})
                result=materialize_actual_v2_clock(root,'request-completion.json',q,**params)
                self.assertEqual(result['status'],'UNKNOWN');self.assertIsNone(result['clock'])
                self.assertFalse(result['formal_obstacle_set_verified'])
            self.assertFalse((root/'no-source.sqlite').exists())
