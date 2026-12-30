"""Synthetic transport/private local store: FX grant renewal only; no real rights."""
from datetime import datetime,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import base64,json,sqlite3,unittest
from contextlib import closing
from tests.test_hybrid_personal_batch import Fake
from tests.test_hybrid_personal_metadata_expansion import MetaFake
from tests.test_hybrid_personal_expansion_daily import policy
from src.collectors import hybrid_personal_expansion_rights as r
from src.research_simplified import hybrid_personal_core as core,hybrid_simple_backup as b

class Many(Fake):
    def send(self,path,params,key):
        raw,t=super().send(path,params,key)
        if path=='/time_series' and params['symbol']=='GBP/CAD':
            obj=json.loads(raw);d=params['interval']=='1day'
            step=timedelta(days=1) if d else timedelta(hours=4)
            fmt='%Y-%m-%d' if d else '%Y-%m-%d %H:%M:%S'
            end=datetime.fromisoformat(params['end_date']);start=datetime.fromisoformat(params['start_date'])
            obj['values']=[{'datetime':(end-step*n).strftime(fmt),'open':'1.1','high':'1.2','low':'1.0','close':'1.11'} for n in range(min(250,int((end-start)/step)+1)-1,-1,-1)]
            raw=json.dumps(obj).encode()
        return raw,t

def renewal(root,now,prior,*,old_raw=None,review_refs=True,scope=('G31',)):
    store=b.LocalStore(root/'candidate')
    payload=policy(root,now,store,scope)
    grant=json.loads(base64.b64decode(payload['grant_b64']))
    previous=base64.b64decode(prior['grant_b64'])
    pin=sha256(previous).hexdigest();refs={pin:['G31']}
    grant['retained_fx_grants']=refs
    review=json.loads(base64.b64decode(payload['review_evidence_b64']))
    if review_refs:review['retained_fx_grants']=refs
    raw_review=json.dumps(review).encode()
    grant['independent_review_evidence_sha256']=sha256(raw_review).hexdigest()
    payload.update(grant_b64=base64.b64encode(json.dumps(grant).encode()).decode(),review_evidence_b64=base64.b64encode(raw_review).decode(),prior_grants_b64={pin:base64.b64encode(old_raw if old_raw is not None else previous).decode()})
    return payload

class FXGrantRenewal(unittest.TestCase):
    def put(self,root,payload,name):
        store=b.LocalStore(root/name);store.put(r.REGISTRY_NAME,json.dumps(payload).encode());return store
    def test_prior_capture_reauthorization_and_disjoint_tail(self):
        with TemporaryDirectory() as d:
            root=Path(d);state=root/'state';state.mkdir(mode=0o700)
            f=Many();f.t=f.t.replace(hour=1,minute=3)-timedelta(days=4)
            m=MetaFake();m.t=f.t;m.run(str(state),metadata_batch='1')
            f.t=m.t+timedelta(seconds=61);old=policy(root,f.t,b.LocalStore(root/'old'))
            oldreg=r.private_registration(self.put(root,old,'prior'),f.t)
            initial=f.run(str(state),price_batch='1',registered_expansion=oldreg)
            self.assertEqual(initial['status'],'PERSONAL_CAPTURE_COMPLETE');self.assertEqual(initial['actual_requests'],3)
            before={p['interval']:(p['start_date'],p['end_date']) for _,route,p in f.calls if route=='/time_series'}
            prior_pin=oldreg[1]
            f.t+=timedelta(days=4)
            with self.assertRaisesRegex(ValueError,'EXPANSION_RIGHTS_INVALID'):r.private_registration(self.put(root,old,'expired'),f.t)
            without=policy(root,f.t,b.LocalStore(root/'without'))
            no_prior=r.private_registration(self.put(root,without,'not-retained'),f.t)
            with closing(sqlite3.connect(state/'current-product.sqlite')) as db,closing(sqlite3.connect(state/'personal-quota.sqlite')) as q:
                self.assertEqual(r.admitted_assets(db,q,no_prior),())
                with self.assertRaisesRegex(ValueError,'EXPANSION_CAPTURE_BINDING'):core.load_source(db,'G31','D1',registered_expansion=no_prior,analysis_at=f.t)
            payload=renewal(root,f.t,old)
            renewed=r.private_registration(self.put(root,payload,'renewed'),f.t)
            self.assertNotEqual(renewed[1],prior_pin)
            with closing(sqlite3.connect(state/'current-product.sqlite')) as db,closing(sqlite3.connect(state/'personal-quota.sqlite')) as q:
                self.assertEqual(r.admitted_assets(db,q,renewed),('G31',))
                for period in ('D1','H4'):
                    self.assertEqual(len(core.load_source(db,'G31',period,registered_expansion=renewed,analysis_at=f.t)['frame']),250)
            idx=len(f.calls)
            result=f.run(str(state),assets=('G18',),registered_expansion=renewed)
            self.assertEqual(result['status'],'PERSONAL_CAPTURE_COMPLETE')
            tail=[p for _,route,p in f.calls[idx:] if route=='/time_series' and p['symbol']=='GBP/CAD']
            self.assertEqual(len(tail),2)
            self.assertTrue(all(p['start_date']>before[p['interval']][1] for p in tail),tail)
            with closing(sqlite3.connect(state/'current-product.sqlite')) as db,closing(sqlite3.connect(state/'personal-quota.sqlite')) as q:
                self.assertEqual(r.admitted_assets(db,q,renewed),('G31',))
                caps=[json.loads(x[0]) for x in db.execute("SELECT c.receipt_json FROM captures c JOIN attempts a USING(scope_id) WHERE a.asset='G31'")]
                self.assertEqual({x['expansion_rights_sha256'] for x in caps},{prior_pin,renewed[1]})
                for period in ('D1','H4'):
                    self.assertGreater(len(core.load_source(db,'G31',period,registered_expansion=renewed,analysis_at=f.t)['frame']),250)
                db.execute("UPDATE rows SET c='99' WHERE scope_id=(SELECT scope_id FROM attempts WHERE asset='G31' LIMIT 1)")
                self.assertEqual(r.admitted_assets(db,q,renewed),())
    def test_prior_grant_blob_and_current_review_required(self):
        with TemporaryDirectory() as d:
            root=Path(d);f=Fake();old=policy(root,f.t,b.LocalStore(root/'old'));f.t+=timedelta(days=4)
            payload=renewal(root,f.t,old,old_raw=b'wrong')
            with self.assertRaisesRegex(ValueError,'EXPANSION_RETAINED_GRANT_PIN'):r.private_registration(self.put(root,payload,'bad'),f.t)
            payload=renewal(root,f.t,old,review_refs=False)
            with self.assertRaisesRegex(ValueError,'EXPANSION_REVIEW_BINDING'):r.private_registration(self.put(root,payload,'badreview'),f.t)
            old_wrong=dict(old);old_wrong_grant=json.loads(base64.b64decode(old['grant_b64']));old_wrong_grant['account_binding']='0'*64
            old_wrong['grant_b64']=base64.b64encode(json.dumps(old_wrong_grant).encode()).decode()
            payload=renewal(root,f.t,old_wrong)
            with self.assertRaisesRegex(ValueError,'EXPANSION_RETAINED_ACCOUNT_SCOPE'):r.private_registration(self.put(root,payload,'wrongaccount'),f.t)
            payload=renewal(root,f.t,old);payload.pop('prior_grants_b64')
            with self.assertRaisesRegex(ValueError,'EXPANSION_RETAINED_EVIDENCE'):r.private_registration(self.put(root,payload,'missing'),f.t)
