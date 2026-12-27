import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from src.research_simplified import hybrid_drive_probe as p
class Probe(unittest.TestCase):
    def record(self):
        return {'schema':p.SCHEMA,'scope':p.SCOPE,'folder_id':'synthetic-folder','client_id':'test.apps.googleusercontent.com',
                'client_secret':'fake','refresh_token':'fake','created_at_utc':'synthetic'}
    def test_validate_scope(self):
        raw=self.record();self.assertEqual(p.credential_record(json.dumps(raw).encode()),raw)
        raw['scope']='https://www.googleapis.com/auth/drive';self.assertRaises(PermissionError,p.credential_record,json.dumps(raw).encode())
    def test_refresh_scope_only(self):
        c=self.record();reply={'token_type':'Bearer','scope':p.SCOPE,'expires_in':300,'access_token':'synthetic-token'}
        self.assertEqual(p.refresh(c,lambda body:reply),'synthetic-token')
        self.assertRaises(PermissionError,p.refresh,c,lambda body:{**reply,'scope':'other'})
    def test_probe_never_exports_ids_and_restart_pin(self):
        c=self.record();raw=b'{"lane":"SYNTHETIC_ONLY"}';h=p.sha256(raw).hexdigest()
        with patch.object(p,'immutable_create_probe',return_value={'status':'SYNTHETIC_CONFLICT_OBSERVED_ONLY','slot':'private-id','winner_sha256':h,'within_60s':True,'API_authorization':False}),patch.object(p,'Drive')as d:
            t=lambda _:{'token_type':'Bearer','scope':p.SCOPE,'expires_in':300,'access_token':'test'}
            result,receipt=p.execute(c,authorized=True,token_request=t)
            self.assertNotIn('slot',result);self.assertNotIn('folder_id',result)
            self.assertEqual(receipt['slot'],'private-id');d.return_value._child.return_value=raw
            result,rr=p.execute(c,recovery=receipt,authorized=True,token_request=t)
            self.assertTrue(result['byte_exact']);self.assertFalse(result['API_authorization']);self.assertIsNone(rr)
            with self.assertRaises(PermissionError):p.execute(c,recovery={**receipt,'folder_id':'other'},authorized=True,token_request=t)
