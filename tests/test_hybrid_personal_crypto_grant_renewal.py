"""Exact retained Crypto pages under explicit renewed review; synthetic transport."""
from datetime import datetime,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from copy import deepcopy
import base64,json,sqlite3,unittest
from hashlib import sha256
from tests.test_hybrid_personal_crypto import CryptoFake,grant
from tests.test_hybrid_personal_metadata_expansion import MetaFake
from src.collectors import hybrid_personal_expansion_rights as r,hybrid_personal_crypto as crypto
from src.research_simplified import hybrid_simple_backup as b

class Many(CryptoFake):
    def send(self,path,params,key):
        raw,t=super().send(path,params,key)
        if path=='/time_series':
            z=json.loads(raw);d=params['interval']=='1day';fmt='%Y-%m-%d' if d else '%Y-%m-%d %H:%M:%S';step=timedelta(days=1) if d else timedelta(hours=4)
            lo=datetime.fromisoformat(params['start_date']);hi=datetime.fromisoformat(params['end_date'])
            z['values']=[dict(datetime=(lo+step*i).strftime(fmt),open='1.10',high='1.20',low='1.00',close='1.11') for i in range(int((hi-lo)/step)+1)]
            raw=json.dumps(z).encode()
        return raw,t

def payload(f,scope,prior=None,*,review_prior=True):
    g=deepcopy(grant(f)[0]);g['scopes']['G15']=scope
    provider=b'SYNTHETIC_EXACT_BINANCE_ACCOUNT_PROOF';retention=b'SYNTHETIC_EXPLICIT_PRIVATE_RETENTION_REVIEW'
    digest=lambda x:sha256(x).hexdigest()
    g['provider_entitlement_evidence_sha256']=digest(provider);g['retention_evidence_sha256']=digest(retention)
    wanted={'schema':'GDT_EXPANSION_INDEPENDENT_REVIEW_V1','decision':'APPROVED_PRIVATE_PRICE_AND_RETENTION','provider':g['provider'],'account_plan':g['account_plan'],'account_binding':g['account_binding'],'provider_entitlement_evidence_sha256':digest(provider),'retention_evidence_sha256':digest(retention),'scopes':g['scopes'],'valid_until_utc':g['valid_until_utc']}
    old=None
    if prior is not None:
        old=base64.b64decode(prior['grant_b64']);refs={digest(old):['G15']}
        g['retained_crypto_grants']=refs
        if review_prior:wanted['retained_crypto_grants']=refs
    review=json.dumps(wanted).encode();g['independent_review_evidence_sha256']=digest(review)
    pack={'schema':'GDT_PRIVATE_EXPANSION_REGISTRATION_V1',**{k:base64.b64encode(v).decode() for k,v in zip(('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'),(json.dumps(g).encode(),provider,retention,review))}}
    if old is not None:pack['prior_grants_b64']={digest(old):base64.b64encode(old).decode()}
    return pack

class CryptoGrantRenewal(unittest.TestCase):
    def put(self,root,name,pack,clock):
        store=b.LocalStore(root/name);store.put(r.REGISTRY_NAME,json.dumps(pack).encode());return r.private_registration(store,clock)
    def test_expired_incremental_grant_retention_disjoint_tail(self):
        with TemporaryDirectory() as d:
            root=Path(d);state=root/'state';state.mkdir(mode=0o700)
            f=Many();f.t=f.t.replace(hour=1,minute=3)-timedelta(days=4)
            m=MetaFake();m.t=f.t;m.run(str(state),metadata_batch='catalog');f.t=m.t+timedelta(seconds=61)
            first=self.put(root,'first',payload(f,crypto.scope_spec('G15')),f.t);first_pin=first[1]
            self.assertEqual(f.run(str(state),crypto_price=True,registered_expansion=first)['actual_requests'],3)
            f.t+=timedelta(days=1);old=payload(f,crypto.incremental_scope('G15',first_pin));registered=self.put(root,'old',old,f.t)
            first_incr=f.run(str(state),crypto_price=True,crypto_incremental=True,registered_expansion=registered)
            self.assertEqual(first_incr['actual_requests'],3)
            prior_tail={p['interval']:p['end_date'] for _,route,p in f.calls if route=='/time_series'}
            f.t+=timedelta(days=3)
            with self.assertRaisesRegex(ValueError,'EXPANSION_RIGHTS_INVALID'):self.put(root,'expired',old,f.t)
            new_scope=crypto.incremental_scope('G15',first_pin)
            absent=self.put(root,'absent',payload(f,new_scope),f.t)
            before=len(f.calls)
            self.assertEqual(f.run(str(state),crypto_price=True,crypto_incremental=True,registered_expansion=absent)['status'],'CRYPTO_NO_PENDING_INCREMENTAL')
            self.assertEqual(len(f.calls),before)
            with closing(sqlite3.connect(state/'current-product.sqlite')) as db:
                with self.assertRaisesRegex(ValueError,'CRYPTO_INCREMENTAL_GRANT_BINDING'):crypto.load_source(db,'G15','D1',absent,f.t)
            current=payload(f,new_scope,old)
            renewed=self.put(root,'renewed',current,f.t)
            with closing(sqlite3.connect(state/'current-product.sqlite')) as db:
                self.assertEqual(crypto.admitted_assets(db,renewed,f.t),('G15',))
                for tf in ('D1','H4'):self.assertEqual(len(crypto.load_source(db,'G15',tf,renewed,f.t)['receipt_sha256s']),2)
            before=len(f.calls)
            new=f.run(str(state),crypto_price=True,crypto_incremental=True,registered_expansion=renewed)
            self.assertEqual(new['status'],'CRYPTO_INCREMENTAL_CAPTURED');self.assertEqual(new['actual_requests'],3)
            tails=[p for _,route,p in f.calls[before:] if route=='/time_series']
            self.assertEqual(len(tails),2);self.assertTrue(all(p['start_date']>prior_tail[p['interval']] for p in tails))
            with closing(sqlite3.connect(state/'current-product.sqlite')) as db:
                for tf in ('D1','H4'):
                    self.assertEqual(len(crypto.load_source(db,'G15',tf,renewed,f.t)['receipt_sha256s']),3)
                self.assertEqual({x[0] for x in db.execute('SELECT grant_sha256 FROM crypto_incremental_reads')},{registered[1],renewed[1]})
                db.execute("UPDATE crypto_incremental_reads SET rows_json='[]' WHERE period='D1' AND grant_sha256=?",(registered[1],));db.commit()
                with self.assertRaisesRegex(ValueError,'CRYPTO_RAW_NORMALIZED_OR_WARMUP'):crypto.load_source(db,'G15','D1',renewed,f.t)
    def test_wrong_proof_review_and_first_root_rejected(self):
        with TemporaryDirectory() as d:
            root=Path(d);f=Many();first='1'*64
            old=payload(f,crypto.incremental_scope('G15',first));f.t+=timedelta(days=3);scope=crypto.incremental_scope('G15',first)
            wrong=payload(f,scope,old);wrong['prior_grants_b64']={k:base64.b64encode(b'wrong').decode() for k in wrong['prior_grants_b64']}
            with self.assertRaisesRegex(ValueError,'EXPANSION_RETAINED_GRANT_PIN'):self.put(root,'bad',wrong,f.t)
            with self.assertRaisesRegex(ValueError,'EXPANSION_REVIEW_BINDING'):self.put(root,'badreview',payload(f,scope,old,review_prior=False),f.t)
            with self.assertRaisesRegex(ValueError,'EXPANSION_RETAINED_ACCOUNT_SCOPE'):self.put(root,'badroot',payload(f,crypto.incremental_scope('G15','2'*64),old),f.t)
            missing=payload(f,scope,old);missing.pop('prior_grants_b64')
            with self.assertRaisesRegex(ValueError,'EXPANSION_RETAINED_EVIDENCE'):self.put(root,'missing',missing,f.t)
