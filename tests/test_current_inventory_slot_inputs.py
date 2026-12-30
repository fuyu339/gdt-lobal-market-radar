"""Selector protocol only; deliberately non-authoritative typed local fixtures."""
from dataclasses import replace
from types import SimpleNamespace as N
from unittest import TestCase
from pathlib import Path
import pandas as pd
from src.production.structure.formal_obstacle_v2 import Root,Universe,digest
from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence
from src.production.integration.formal_v2_transport import PreparedRequest
from src.production.integration.historical_inventory import CandidateSlot
from src.production.integration.current_inventory_producer import _Group,_catalog_clocks
from src.production.integration.current_inventory_slot_inputs import assemble_slot_inputs,_matches

class SlotInputs(TestCase):
    def setUp(self):
        self.h=digest([]);self.i=pd.date_range('2025-01-01',periods=32,tz='UTC');self.frames={tf:pd.DataFrame({'source_id':'fixture'},index=self.i) for tf in ['D1','H4','W1','MN']}
        self.asset={'instrument_id':'G18','required_execution':['D1'],'symbol':'TEST'}
        self.cs={}
        for j,t in enumerate(self.i):
            root=Root('logical','G18','D1',t.isoformat(),t.isoformat(),t.isoformat(),t.isoformat(),'candidate-only',self.h,
                      tuple((tf,self.h)for tf in self.frames),tuple((tf,self.h)for tf in self.frames),self.h,'ACTUAL_REVIEW_ONLY')
            self.cs[('D1',t.isoformat())]=V2SnapshotClockEvidence(Universe(root,(),(),(),()),Path('/test/source.sqlite'),N(), 'scope',t,b'not_actual',self.h,f'physical-{j}')
        self.prior,self.signal,self.confirm=map(self.clock,(27,28,29))
        self.slot=CandidateSlot('slot','G','G18','logical','D1',self.i[28].isoformat(),self.h,'long','G1',28,28,self.i[27].isoformat(),
                               self.h,self.h,dict(self.prior.universe.root.prefix_digests),dict(self.signal.universe.root.prefix_digests),'rawzone',1,'freeze')
        self.current=self.packet(31);self.group=_Group(self.asset,'logical',self.h,self.i[-1],self.i[-1],(self.current,),self.current,self.frames,'physical-31')
        self.req={'requirements_verified':True,'slots':(self.slot,)}
    def clock(self,j):return self.cs['D1',self.i[j].isoformat()]
    def packet(self,j):
        return PreparedRequest(self.signal.universe,{tf:f.iloc[:j+1] for tf,f in self.frames.items()},self.asset,'G',
            request=N(path='G1',cutoff=self.i[j],market_as_of=self.i[j],
             zone=N(zone=N(zone_id='rawzone',version=1,frozen_idx=27),proof_id='freeze',as_of=self.i[27],clock=self.prior),
             obstacles=N(signal_index=28,as_of=self.i[28],clock=self.signal),quote=N(confirmation_clock=self.confirm)),
             db_path=Path('/test/source.sqlite'),registry_scope='scope',current_source_snapshot_id=f'physical-{j}')
    def assemble(self,packets):
        return assemble_slot_inputs(self.group,self.req,named_requests=packets,catalog_clocks=self.cs,
                                    root=Path('/fixture'),pa_index={},freshness=None)
    def test_exact_two_distinct_physical_sources_and_current_slot(self):
        p=self.packet(30)
        self.assertTrue(_matches(p,self.slot,self.group,self.cs))
        result=self.assemble({'history.json':p,'current.json':self.current})
        self.assertEqual(len(result),1)
        self.assertEqual(result[0].prepared_requests,(p,self.current))
        self.assertIs(result[0].prepared,self.current)
        self.assertEqual(result[0].prepared_requests[0].current_source_snapshot_id,'physical-30')
        self.assertEqual(result[0].prepared_requests[1].universe.root.snapshot_id,'logical')
        self.assertIsNone(result[0].freshness_evidence)
    def test_missing_wrong_future_duplicate_and_wrong_identity(self):
        p=self.packet(30)
        self.assertEqual(self.assemble({'current.json':self.current}),())
        self.assertEqual(self.assemble({'history.json':p,'dup.json':p,'current.json':self.current}),())
        self.assertEqual(self.assemble({'history.json':replace(p,current_source_snapshot_id='wrong'),'current.json':self.current}),())
        self.assertFalse(_matches(replace(p,request=N(**{**vars(p.request),'cutoff':self.i[-1]+pd.Timedelta(days=1)})),self.slot,self.group,self.cs))
        self.assertFalse(_matches(replace(p,universe=replace(p.universe,root=replace(p.universe.root,snapshot_id='wrong'))),self.slot,self.group,self.cs))
        self.assertFalse(_matches(p,replace(self.slot,zone_id='other'),self.group,self.cs))
    def test_all_32_immutable_historical_clocks_are_required(self):
        archived=[]
        for j in range(0,32,2):
            q=self.packet(30)
            q.request=N(zone=N(clock=self.clock(j)),obstacles=N(clock=self.clock(j+1)),quote=N(confirmation_clock=self.confirm))
            archived.append(q)
        # Empty current path list for this math-only selector control:
        g=replace(self.group,requests=())
        self.assertEqual(_catalog_clocks(g,tuple(archived)),self.cs)
        with self.assertRaisesRegex(ValueError,'CLOCKS_INCOMPLETE'):_catalog_clocks(g,tuple(archived[:-1]))
    def test_pa_explicit_owner_index_requires_matching_packet_and_e1_same_close(self):
        t=self.i[28];now=t+pd.Timedelta(hours=1)
        frames={tf:f.iloc[:29] for tf,f in self.frames.items()}
        p=PreparedRequest(self.signal.universe,frames,self.asset,'PA',28,'long',
            historical=N(zone=N(zone_id='rawzone',zone_version=1),pattern_name='PINBAR',instrument_id='G18',
             snapshot_id='logical',execution_timeframe='D1',prior_as_of=self.i[27],signal_as_of=t,
             prior_clock=self.prior,signal_clock=self.signal),as_of=now,
             db_path=Path('/test/source.sqlite'),registry_scope='scope',current_source_snapshot_id='physical-28')
        slot=replace(self.slot,method='PA',rule='PINBAR')
        group=replace(self.group,decision_at=now,market_as_of=t,requests=(p,),primary=p,frames=frames,source_snapshot_id='physical-28')
        req={'requirements_verified':True,'slots':(slot,)}
        def run(idx):
            return assemble_slot_inputs(group,req,named_requests={'current.json':p},catalog_clocks=self.cs,
                    root=Path('/fixture'),pa_index=idx,freshness=None)
        self.assertEqual(run({}),())
        self.assertEqual(run({'slot':{'current':'wrong.json','paths':{}}}),())
        self.assertEqual(run({'slot':{'current':'current.json','paths':{'E2':['current.json']}}}),())
        result=run({'slot':{'current':'current.json','paths':{'E1':['current.json']}}})
        self.assertEqual(len(result),1)
        self.assertIsNone(result[0].pa_component.path_packets['E1'][0].calendar)
        self.assertIs(result[0].pa_path_requests['E1'][0],p)
        self.assertIsNone(result[0].freshness_evidence)

    def test_short_contiguous_g_prefix_is_only_terminal_replay_input(self):
        p=self.packet(30);r=self.assemble({'history.json':p})
        self.assertEqual(len(r),1);self.assertEqual(r[0].prepared_requests,(p,))
        self.assertIsNone(r[0].prepared);self.assertIsNone(r[0].freshness_evidence)
        # A later packet skipping the first closed step is never a prefix.
        self.assertEqual(self.assemble({'current.json':self.current}),())
        print('ONLY_CONTIGUOUS_PREFIX_OFFERED_TO_INDEPENDENT_TERMINAL_PROOF_NOT_CURRENT_AUTHORITY')
