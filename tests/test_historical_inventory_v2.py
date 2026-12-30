"""Seven-method historical requirement enumeration, synthetic only."""
import unittest
from dataclasses import asdict,replace
import pandas as pd
from tests.test_formal_obstacle_v2 import rows,H
from src.production.data.pipeline import load_config
from src.production.structure.formal_obstacle_v2 import (Root,Universe,Member,DynamicProjection,Fusion,ImpulseOriginEvidence,verify,digest,PERIODS,_rows)
from src.production.structure.formal_replay import _availability_digests
from src.production.pa import ObstacleEvidence
from src.production.integration.formal_v2_clock import V2VerifiedSnapshot,V2Zone
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.integration.historical_inventory_v2 import rehearse_v2_requirements,enumerate_actual_v2_requirements
from src.production.integration.historical_inventory import _digest

def fixture():
    asset=next(x for x in load_config()[0]['instruments'] if x['instrument_id']=='G15')
    # Use the original single execution scope for a bounded synthetic rehearsal.
    asset=dict(asset,required_execution=['D1'])
    end=pd.Timestamp('2026-01-01T00:00Z');periods={'MN':('MS',40),'W1':('7D',80),'D1':('D',100),'H4':('4h',400)}
    frames={}
    for tf,(freq,n) in periods.items():
        ix=pd.date_range(end=end,periods=n,freq=freq)
        st=ix-pd.tseries.frequencies.to_offset(freq)
        frames[tf]=pd.DataFrame({'bar_start':st,'bar_end':ix,'published_at':ix,'open':100.,'high':101.,'low':99.,'close':100.,'is_closed':1,
            'instrument_id':asset['instrument_id'],'source_id':'SYNTHETIC_SOURCE','timeframe':tf},index=ix)
    # Latest pinbar plus an engulfing pair (no lookback beyond prior cutoff).
    f=frames['D1'];f.iloc[-3,f.columns.get_indexer(['open','high','low','close'])]=[102,102.2,99.8,100]
    f.iloc[-2,f.columns.get_indexer(['open','high','low','close'])]=[99,103.2,98.8,103]
    f.iloc[-1,f.columns.get_indexer(['open','high','low','close'])]=[103,103.2,99,103.1]
    f.iloc[-1,f.columns.get_loc('published_at')]=end+pd.Timedelta(minutes=1)
    c=end+pd.Timedelta(minutes=2);clocks={}
    for i,t in enumerate(f.index[-32:]):
        market=t.isoformat();decision=(t+pd.Timedelta(minutes=1)).isoformat() if t==end else market
        old=(t-pd.Timedelta(days=10)).isoformat();older=(t-pd.Timedelta(days=20)).isoformat()
        prefix={k:v.loc[v.index<=t] for k,v in frames.items()}
        r=Root('fixture',asset['instrument_id'],'D1',market,decision,decision,decision,'fixture-registry',H,
             tuple(historical_prefix_digests(prefix,t).items()),tuple(_availability_digests(prefix,t,pd.Timestamp(decision)).items()),H)
        def mem(id,m,period,role,price,stars,parent=None,dyn=None,imp=None):
            p=(price,price+0.2)
            if dyn is not None:p=dyn.projected_bounds
            return Member(id,1,m,period,role,True,older,old,old,p,H,(id+'-r1',id+'-r2'),stars,parent,H if parent else None,dyn,None,imp)
        anchors=((1,older,102.),(2,old,102.))
        def dynamic(price):
            a=tuple((j,k,price) for j,k,_ in anchors)
            return DynamicProjection(a,0.,price,price,3,market,(price,price),digest([a,0.,price,price,1]),1,market)
        base=mem('base','horizontal','W1','support',100.,4.)
        resist=mem('resist','horizontal','W1','resistance',104.,4.)
        impulse=ImpulseOriginEvidence('5c1b000f7b3da422a1ab0ea4d5e075153ff8f932e970ce34ee9ccb2cdf78d983',H,H,('impulse-r1','impulse-r2'))
        m=(base,resist,mem('density','density','W1','both',101.,4.),mem('trend','trendline','MN','support',100.,4.,dyn=dynamic(100.1)),
           mem('channel','channel','W1','resistance',104.,4.,dyn=dynamic(104.1)),mem('gap','gap','D1','support',100.1,4.,'base'),
           mem('impulse','impulse_origin','D1','support',100.1,4.,'base',imp=impulse),
           mem('fib','fibonacci','W1','support',100.1,None))
        fusion=Fusion('fused-base',('base','fib'),(100.,100.3),'support',
              digest([asdict(m[0]),asdict(m[-1])]),H,tuple([*m[0].reaction_ids,*m[-1].reaction_ids]),4.)
        # Use exact floating representation from members.
        fusion=replace(fusion,bounds=(min(m[0].bounds[0],m[-1].bounds[0]),max(m[0].bounds[1],m[-1].bounds[1])))
        u=rows(Universe(r,(),m,(),(fusion,)));assert verify(u)[0],verify(u)
        zones=tuple(V2Zone(x.stable_id,x.version,x.period,x.role,*x.bounds,x.stars,True,x.created_at,x.confirmed_at,x.parent_id,4. if x.parent_id else None,(x.method,))
                    for x in m if x.method!='fibonacci')
        obs=tuple(ObstacleEvidence(id,*b,role,conf,cre,True,True,s,'support_resistance' if k=='horizontal' else k)
                 for id,b,role,s,k,conf,cre in _rows(u))
        clocks[('D1',market)]=V2VerifiedSnapshot(u,u.proof_digest,zones,obs,{},None,None)
    return frames,asset,c,clocks

class TestHistoricalInventoryV2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.frames,cls.asset,cls.cutoff,cls.snapshots=fixture()
    def run_case(self,clocks=None,frames=None):
        return rehearse_v2_requirements(self.frames if frames is None else frames,self.asset,snapshot_id='fixture',cutoff=self.cutoff,rules_hash=H,
                                        synthetic_snapshots=self.snapshots if clocks is None else clocks)
    def test_all_seven_frozen_role_scope_and_exact_slots(self):
        result=self.run_case()
        self.assertEqual(result['status'],'SYNTHETIC_V2_REQUIREMENTS_REHEARSED_ONLY',result['reasons'])
        self.assertFalse(result['requirements_verified']);self.assertFalse(result['actual_source_verified'])
        self.assertFalse(result['formal_exhaustive']);self.assertFalse(result['live_inventory_ready'])
        self.assertEqual(len(result['cutoffs']),30)
        self.assertEqual({s.zone_id for s in result['slots'] if s.method=='G'},{'base','resist','trend','channel','gap','impulse'})
        self.assertEqual(sum(s.method=='G' for s in result['slots']),360)
        self.assertTrue(any(s.rule=='PINBAR' for s in result['slots']))
        self.assertTrue(any(s.rule=='ENGULFING' and s.signal_idx-s.pattern_start_idx==1 for s in result['slots']))
        self.assertTrue(all(s.slot_id==_digest([s.method,s.instrument_id,s.snapshot_id,s.timeframe,s.cutoff,s.rules_hash,s.direction,s.rule,s.prior_as_of,s.zone_id,s.zone_version])for s in result['slots']))
        print('30_CUTOFFS_360_G_REQUIREMENTS_ALL_SEVEN_METHODS_FIB_AND_NEUTRAL_NO_A_ORIGIN_LATE_FINAL_PUBLICATION_OK_SYNTHETIC_ONLY')
    def test_missing_wrong_cutoff_and_unpublished_prior(self):
        c=dict(self.snapshots);k=next(iter(c));del c[k]
        self.assertIn('EXACT_32_CUTOFF',self.run_case(c)['reasons'][0])
        c=dict(self.snapshots);k=next(iter(c));s=c[k];r=s.universe.root;late=(pd.Timestamp(r.market_as_of)+pd.Timedelta(minutes=1)).isoformat()
        c[k]=replace(s,universe=replace(s.universe,root=replace(r,decision_at=late,actual_verified_at=late,registry_known_at=late)))
        self.assertIn('NOT_KNOWN_BY_CONSUMING_BAR',self.run_case(c)['reasons'][0])
        c=dict(self.snapshots);k=next(iter(c));s=c[k];c[k]=replace(s,universe=replace(s.universe,methods=s.universe.methods[:-1]))
        self.assertIn('TYPED_COMPLETE_SNAPSHOT_REQUIRED',self.run_case(c)['reasons'][0])
        print('MISSING_CUTOFF_DELAY_PAST_NEXT_BAR_AND_INCOMPLETE_METHOD_REJECTED')
    def test_synthetic_cannot_be_actual_and_prefix_changed(self):
        from src.production.data.pipeline import load_config
        a=next(x for x in load_config()[0]['instruments'] if x['instrument_id']=='G15')
        # Real actual clock interfaces require canonical execution scope;
        # missing map rejected before any actual source read.
        out=enumerate_actual_v2_requirements(self.frames,a,snapshot_id='fixture',cutoff=self.cutoff,rules_hash=H,catalog_clocks=self.snapshots)
        self.assertFalse(out['requirements_verified']);self.assertFalse(out['actual_source_verified'])
        # Exact clock-map shape with a real typed object but no actual source,
        # registry or approved proof. It must enter actual verification and fail.
        from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence
        ss=next(iter(self.snapshots.values()))
        missing=V2SnapshotClockEvidence(replace(ss.universe,root=replace(ss.universe.root,lane='ACTUAL_REVIEW_ONLY')),
                                       '/nonexistent-gdt.sqlite',None,'unverified',ss.universe.root.registry_known_at,b'',H)
        clocks={(tf,t.isoformat()):missing for tf in a['required_execution'] for t in self.frames[tf].index[-32:]}
        result=enumerate_actual_v2_requirements(self.frames,a,snapshot_id='fixture',cutoff=self.cutoff,rules_hash=H,catalog_clocks=clocks)
        self.assertIn('ACTUAL_SOURCE_REGISTRY_CALENDAR_UNVERIFIED',result['reasons'][0])
        self.assertFalse(result['requirements_verified'])
        f={k:v.copy() for k,v in self.frames.items()};f['D1'].iloc[-1,f['D1'].columns.get_loc('close')]=103.15
        self.assertIn('PREFIX_OR_AVAILABILITY',self.run_case(frames=f)['reasons'][0])
        print('ACTUAL_CLOCK_SCOPE_OR_SOURCE_ABSENT_AND_CHANGED_PREFIX_REJECTED')
