import unittest,pandas as pd
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_g3456_kernel import PrefixCache,Scope
from src.research_simplified.hybrid_density_roles import density_roles_at
from src.research_simplified import hybrid_nonhorizontal_roles as roles,hybrid_nonhorizontal_candidates as cand
class TestDensityRole(unittest.TestCase):
 def cache(self,sign):
  ix=pd.date_range('2020-01-01',periods=34,tz='UTC');c=[100.03]*25+[101.,100.9,100.8,101.1,101.2,101.3,101.4,101.5,101.6]
  f=pd.DataFrame(dict(open=c,high=[v+.1 for v in c],low=[v-.1 for v in c],close=c,is_closed=True),index=ix);f.loc[ix[27],'low']=100.03
  if sign<0:
   o,h,l,c=(f[k].copy() for k in ('open','high','low','close'));f['open']=200-o;f['high']=200-l;f['low']=200-h;f['close']=200-c
  f.index=pd.date_range('2020-01-01',periods=len(f),freq='4h',tz='UTC')
  s=Scope('SYNTHETIC_DENSITY_H4','SYNTHETIC_FIXTURE','H4',(f.index[-1]+pd.Timedelta(hours=4)).isoformat(),_frame_digest(f)[1]);return PrefixCache(f,s)
 def test_mirror_original_prefix_only(self):
  for sign,role in ((1,'support'),(-1,'resistance')):
   cache=self.cache(sign);before,_=density_roles_at(cache,28,synthetic=True);self.assertFalse(before)
   after,_=density_roles_at(cache,29,synthetic=True);latest,_=density_roles_at(cache,33,synthetic=True)
   self.assertTrue(after and latest);self.assertTrue(all(x.role==role and x.method=='density' and x.formal is None and x.Attention is None and x.historical_actual_known_at is None for x in after))
   self.assertTrue(any(cand.match_pair(p,q,cache,29,33,'long' if sign>0 else 'short') is not None for p in after for q in latest))
   self.assertTrue(all(cand.match_pair(p,q,cache,29,33,'short' if sign>0 else 'long') is None for p in after for q in latest))
 def test_integrated(self):
  for sign,role in ((1,'support'),(-1,'resistance')):
   cache=self.cache(sign);pre=[p for p in cand._at(cache,29,True) if p.method=='density'];summary,cur=roles.current_roles(cache,synthetic=True);now=[p for p in cur if p.method=='density']
   self.assertEqual((len(pre),len(now),summary['role_counts'].get('density')),(5,5,5));self.assertTrue(any(cand.match_pair(p,q,cache,29,33,'long' if sign>0 else 'short') for p in pre for q in now));self.assertTrue(all(p.formal is None and p.Attention is None and p.score is None for p in now))
   with self.assertRaisesRegex(ValueError,'DENSITY_PUBLIC_SYNTHETIC_ONLY'):density_roles_at(cache,29,synthetic=False)
