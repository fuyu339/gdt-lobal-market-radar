"""Mock transport and local Store, actual daily collection/readback; no API/Drive."""
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import base64,json,sqlite3,unittest
from unittest.mock import patch
from hashlib import sha256
from tests.test_hybrid_personal_expansion_rights import ExpansionRights
from tests.test_hybrid_personal_metadata_expansion import MetaFake
from tests.test_hybrid_personal_batch import Fake
from tests.test_hybrid_personal_daily import PersonalDaily
from src.collectors import hybrid_personal_expansion_rights as rights,hybrid_personal_collector as c
from src.research_simplified import hybrid_personal_daily as daily,hybrid_personal_core as core,hybrid_simple_backup as b

def policy(d,t,store,scope=('G31',)):
    p,_=ExpansionRights().permit(d,t,scope=scope)
    g=json.loads(p.read_bytes());provider=b'synthetic provider entitlement document';retention=b'synthetic private retention document'
    g['provider_entitlement_evidence_sha256']=sha256(provider).hexdigest();g['retention_evidence_sha256']=sha256(retention).hexdigest()
    review=json.dumps({'schema':'GDT_EXPANSION_INDEPENDENT_REVIEW_V1','decision':'APPROVED_PRIVATE_PRICE_AND_RETENTION','provider':g['provider'],'account_plan':g['account_plan'],'account_binding':g['account_binding'],'provider_entitlement_evidence_sha256':g['provider_entitlement_evidence_sha256'],'retention_evidence_sha256':g['retention_evidence_sha256'],'scopes':g['scopes'],'valid_until_utc':g['valid_until_utc']}).encode()
    g['independent_review_evidence_sha256']=sha256(review).hexdigest()
    obj={'schema':'GDT_PRIVATE_EXPANSION_REGISTRATION_V1',**{k:base64.b64encode(v).decode() for k,v in zip(('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'),(json.dumps(g).encode(),provider,retention,review))}}
    store.put(rights.REGISTRY_NAME,json.dumps(obj).encode());return obj

class ExpansionDaily(unittest.TestCase):
    def test_actual_daily_entry_registered_capture_scan_handoff_and_coverage(self):
        helper=PersonalDaily();helper.setUp();self.addCleanup(helper.doCleanups)
        root,store=helper.root,helper.store;state=root/'first';scan_assets=[]
        class Many(Fake):
            def send(self,path,params,key):
                raw,t=super().send(path,params,key)
                if path=='/time_series' and params['symbol']=='GBP/CAD':
                    obj=json.loads(raw);tf=params['interval'];end=__import__('datetime').datetime.fromisoformat(params['end_date'])
                    if tf=='1day': step=timedelta(days=1);fmt='%Y-%m-%d'
                    else:step=timedelta(hours=4);fmt='%Y-%m-%d %H:%M:%S'
                    start=__import__('datetime').datetime.fromisoformat(params['start_date'])
                    # Only final contiguous bars in bounded request; capture incremental follows.
                    obj['values']=[{'datetime':(end-step*n).strftime(fmt),'open':'1.10','high':'1.20','low':'1.00','close':'1.11'} for n in range(min(250,int((end-start)/step)+1)-1,-1,-1)]
                    raw=json.dumps(obj).encode()
                return raw,t
        f=Many();f.t=f.t.replace(hour=1,minute=3)-timedelta(days=2)
        state.mkdir(mode=0o700);data=state/'data';data.mkdir(mode=0o700)
        m=MetaFake();m.t=f.t;m.run(str(data),metadata_batch='1')
        f.t=m.t+timedelta(seconds=61);policy(root,f.t,store)
        reg=rights.private_registration(store,f.t)
        first=f.run(str(data),price_batch='1',registered_expansion=reg)
        self.assertEqual(first['actual_requests'],3);self.assertEqual(first['status'],'PERSONAL_CAPTURE_COMPLETE')
        with sqlite3.connect(data/daily.DATA) as db:
            # exact private source readback before the daily cycle.
            got=core.load_source(db,'G31','D1',registered_expansion=reg,analysis_at=f.t)
            self.assertEqual(len(got['frame']),250)
            with self.assertRaisesRegex(ValueError,'EXPANSION_READ_NOT_REGISTERED'):core.load_source(db,'G31','D1',analysis_at=f.t)
        # Initial backup fixture keeps the actual captured DB/metadata and a report.
        reports=b.private(state/'reports');p=reports/'previous.json';b.write(p,b'{}')
        daily._set(data,daily._stamp(f.t),'READY_WITH_REPORT');b.publish(state,store,daily.DATA,[p],extra_databases=daily.EXTRA)
        f.t+=timedelta(days=1)
        def scan(root,assets,output,**kwargs):
            scan_assets.extend(assets)
            with sqlite3.connect(root/daily.DATA) as db:
                source=core.load_source(db,'G31','D1',registered_expansion=kwargs['registered_expansion'],analysis_at=f.t)
                self.assertGreater(len(source['frame']),250)
            result=core.run(root,assets,output,registered_expansion=kwargs['registered_expansion'])
            self.assertEqual(result['status'],'PRIVATE_PERSONAL_REPORT_WRITTEN');self.assertIn('G31',{x['asset'] for x in result['scopes']});self.assertEqual(result['formal_net_RR'],'UNKNOWN')
            return result
        with patch.object(c,'now',f.now),patch.object(c.time,'sleep',f.wait),patch.object(c,'_send',f.send):
            result=daily.run(root/'next',store,lambda:'SYNTHETIC_FIXTURE_ONLY',now=f.t,capture=c.collect_batches,scan=scan,archive_report=lambda o,r:list(o.iterdir()),assets=('G18',),enable_registered_expansion=True)
        self.assertEqual(result['status'],'PRIVATE_DAILY_COMPLETE',str(result));self.assertEqual(scan_assets,['G18','G31'])
        self.assertEqual(result['expansion_coverage']['admitted'],['G31'])
        self.assertEqual(len(result['expansion_coverage']['not_run']),6)
    def test_absence_and_bad_review_never_admit(self):
        with TemporaryDirectory() as d:
            root=Path(d);store=b.LocalStore(root/'remote')
            f=Fake()
            self.assertIsNone(rights.private_registration(store,f.t))
            obj=policy(root,f.t,store)
            obj['review_evidence_b64']=base64.b64encode(b'bad review').decode()
            bad=b.LocalStore(root/'bad');bad.put(rights.REGISTRY_NAME,json.dumps(obj).encode())
            with self.assertRaisesRegex(ValueError,'EXPANSION_EVIDENCE_BINDING'):rights.private_registration(bad,f.t)
            self.assertFalse(f.calls)
