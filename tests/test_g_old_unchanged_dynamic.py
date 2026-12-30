"""Frozen old dynamic model on unchanged native projection only, no actual source grant."""
import unittest
from dataclasses import replace
import pandas as pd
from src.production.structure.formal_obstacle_v2 import DynamicProjection,Member,digest,verify
from src.production.integration.g_original_version_replay import _old_origin_member,_member_binding,rehearse_fixed_original_version_adapter
from tests.test_g_old_version_native_adapter import fixture
from tests.test_formal_obstacle_v2 import H,rows

def model(method,at,idx=40):
    a=((1,'2019-12-20T00:00:00Z',61.),(2,'2019-12-21T00:00:00Z',62.),(3,'2019-12-22T00:00:00Z',63.))
    if method=='channel':
        # Original recognition includes native parallel opposite edge.
        a=a+((4,'2019-12-23T00:00:00Z',69.),(5,'2019-12-24T00:00:00Z',70.))
    off=5. if method=='channel'else 0.;inter=60.+off
    r={'method':method,'slope_per_period':1.,'parallel_offset':off,
       'anchor_time_price_confirmations':tuple(('support'if j<3 else'resistance',i,t,v,t)for j,(i,t,v)in enumerate(a)),
       'actual_publication_verified':False,'formal_role_or_version_verified':False}
    r['recognition_sha256']=digest(r)
    return DynamicProjection(a,1.,inter,inter,idx,str(at),(inter+idx,inter+idx),
        digest([a,1.,inter,inter,1,r['recognition_sha256']]),1,'2020-03-01T00:00:00Z',r)

class OldUnchangedDynamicTest(unittest.TestCase):
    def test_same_native_projection_model_or_new_native_bar_boundary_not_equivalent(self):
        s,f,u,r,z=fixture();t=f['D1'].index[41]
        for method in ('trendline','channel'):
            d=model(method,t)
            m=Member(s.zone_id,1,method,'W1','support',True,'2019-12-24T00:00:00Z','2019-12-24T00:00:00Z','2019-12-24T00:00:00Z',d.projected_bounds,H,('a','b'),4.,dynamic=d)
            root=replace(u.root,market_as_of=str(t))
            self.assertIs(_old_origin_member(m,s,root),m)
            t2=f['D1'].index[42];same=replace(m,dynamic=replace(d,projected_at=str(t2)))
            self.assertEqual(_member_binding(m),_member_binding(_old_origin_member(same,s,replace(root,market_as_of=str(t2)))))
            shift=model(method,t2,idx=41);changed=replace(m,dynamic=shift,bounds=shift.projected_bounds)
            self.assertNotEqual(_member_binding(m),_member_binding(_old_origin_member(changed,s,replace(root,market_as_of=str(t2)))))
            for invalid in (replace(m,dynamic=None),replace(m,role='both'),replace(m,version=2),replace(m,method='density',dynamic=None),replace(m,method='fibonacci',dynamic=None)):
                with self.assertRaises(ValueError):_old_origin_member(invalid,s,root)
        print('TRENDLINE CHANNEL SAME NATIVE PROJECTION ONLY; MOVING INDEX/BOUNDS DIFFERENT AND ADJUNCTS REJECTED')

    def test_old_unchanged_trendline_native_original_g_trigger(self):
        s,f,u,r,z=fixture();z=replace(z,lower=100.,upper=100.,period='W1',stars=4.5)
        d=model('trendline',u.root.market_as_of)
        origin=Member(s.zone_id,1,'trendline','W1','support',True,str(f['D1'].index[40]),str(f['D1'].index[40]),str(f['D1'].index[40]),d.projected_bounds,H,('origin',),4.5,dynamic=d)
        u=rows(replace(u,members=(origin,)+tuple(m for m in u.members if m.stable_id!=s.zone_id)))
        self.assertTrue(verify(u)[0])
        # Native frozen kernel still executes exact point geometry; model
        # is not reprojected at the future entry or relative to wall clock.
        r=replace(r,zone=replace(r.zone,zone=replace(z,frozen_idx=44)))
        out=rehearse_fixed_original_version_adapter(s,f,u,r,original_zone=z)
        self.assertEqual(out['native_execution_status'],'SYNTHETIC_KERNEL_RUN',out)
        self.assertEqual(out['event'].signal_idx,45)
        self.assertFalse(out['native_execution_result']['source_authority_verified'])
        self.assertIsNone(out['formal_trade_eligible'])
        print('UNCHANGED NATIVE TRENDLINE OLD ORIGINAL G REAL SYNTHETIC KERNEL NO ACTUAL GRANT')
