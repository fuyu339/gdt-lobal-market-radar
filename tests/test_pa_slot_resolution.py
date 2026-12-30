"""One original PA signal, all eight paths. Synthetic only."""
from copy import deepcopy
from dataclasses import replace
from unittest import TestCase
import pandas as pd
from tests.test_pa_historical_lifecycle_bridge import fixture,append,step
from tests.test_pa_e1_lifecycle_bridge import quote_decision
from src.production.integration.pa_historical_lifecycle import birth_pa_paths,replay_pa_closes,_seal
from src.production.integration.pa_e1_lifecycle import replay_pa_e1
from src.production.integration.pa_slot_resolution import resolve_pa_slot,PATHS
from src.production.integration.automatic_strategy import QuoteArchiveInput


class PASlotResolutionTests(TestCase):
    def full(self):
        f,a,h,c,s=fixture();h=replace(h,obstacles=(replace(h.obstacles[0],lower=102.6,upper=102.8),))
        b=birth_pa_paths(f,a,s,c,h,synthetic_fixture=True)
        sig=f['D1'].index[-1];k=sig+pd.Timedelta(minutes=10)
        q=pd.DataFrame({'bid':[100.13,100.13],'ask':[100.15,100.15]},index=[sig+pd.Timedelta(minutes=2),k])
        one=quote_decision(f,c,sig,k,q);ds=[one];ss=[];ff=f
        for i in range(1,8):
            ff=append(ff,[100.3,103.4 if i>=6 else 100.4,100.1,100.3]);end=ff['D1'].index[-1]
            q=q.copy();q.loc[end]=[100.13,100.15]
            ss.append(step(ff));ds.append(quote_decision(ff,c,sig,end,q,calendar=ss[-1].calendar))
        rs={x:replay_pa_closes(f,a,s,c,h,tuple(ss),path_id=x,synthetic_fixture=True)for x in ('E2','E5','E6','E7')}
        rs['E1']=replay_pa_e1(f,a,s,c,h,tuple(ds),synthetic_fixture=True)
        return b,rs,ff,a,s,ds[-1]

    def test_all_eight_terminal_or_original_geometric_exclusion_no_seventh_revival(self):
        b,r,ff,a,s,d=self.full()
        def resolve(rs):
            return resolve_pa_slot(b,rs,{},ff['D1'],a,s,d.quote_archive,d.context,
                decision_at=d.known_at,cutoff=d.known_at,synthetic_fixture=True)
        got=resolve(r)
        self.assertTrue(got['technical_slot_complete'],got)
        self.assertEqual(set(got['paths']),PATHS)
        self.assertEqual(got['paths']['E1']['state'],'COMPLETED')
        self.assertTrue(all(got['paths'][x]['state']=='EXPIRED' for x in ('E2','E5','E6','E7')))
        self.assertTrue(all(got['paths'][x]['state']=='INAPPLICABLE' for x in ('E3_BODY','E3_RANGE','E4')))
        self.assertEqual(r['E1']['observations'][-1]['signal_age_completed_bars'],6)
        self.assertIsNone(got['formal_eligible']);self.assertFalse(got['live_inventory_ready'])
        missing=dict(r);missing.pop('E5')
        self.assertFalse(resolve(missing)['technical_slot_complete'])
        censored=dict(r);censored['E5']={'status':'NOT_RUN','reason':'QUOTE_MISSING'}
        self.assertFalse(resolve(censored)['technical_slot_complete'])
        fake=deepcopy(r);ev=fake['E5']['event'];ev['event_id']='FAKE'
        old=fake['E5'];fake['E5']=_seal({k:v for k,v in old.items()if k!='bridge_sha256'})
        self.assertEqual(resolve(fake)['paths']['E5']['state'],'UNKNOWN')
        self.assertFalse(resolve_pa_slot(b,r,{},ff['D1'],a,s,d.quote_archive,d.context,
            decision_at=d.known_at,cutoff=d.known_at)['technical_slot_complete'])

    def test_wait_requires_complete_archive_without_post_signal_quote(self):
        f,a,h,c,s=fixture();h=replace(h,obstacles=(replace(h.obstacles[0],lower=102.6,upper=102.8),))
        b=birth_pa_paths(f,a,s,c,h,synthetic_fixture=True)
        sig=f['D1'].index[-1];k=sig+pd.Timedelta(minutes=10)
        q=pd.DataFrame({'bid':[100.38],'ask':[100.40]},index=[sig])
        qa=QuoteArchiveInput(q,'G04','D1','synthetic_source','SYNTHETIC',sig,k,k,True,True)
        ctx=replace(c,quote=replace(c.quote,buy=100.40,sell=100.38,observed_at=sig),path_references={},analysis_cutoff=k)
        def resolve(ar):
            return resolve_pa_slot(b,{}, {},f['D1'],a,s,ar,ctx,decision_at=k,cutoff=k,synthetic_fixture=True)
        r=resolve(qa)
        self.assertTrue(r['technical_slot_complete'],r)
        self.assertEqual(r['paths']['E1']['state'],'WAIT_ENTRY');self.assertIsNone(r['paths']['E1']['event_id'])
        self.assertFalse(resolve(replace(qa,complete_verified=False))['technical_slot_complete'])
        self.assertFalse(resolve(replace(qa,quotes=pd.DataFrame({'bid':[100.38],'ask':[100.40]},index=[k])))['technical_slot_complete'])
