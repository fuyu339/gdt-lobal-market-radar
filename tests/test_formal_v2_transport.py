from dataclasses import asdict,replace
import json,os,tempfile,unittest
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch
from src.production.integration import formal_v2_transport as t
from src.production.structure.formal_obstacle_v2 import Member,PERIODS
from tests.test_formal_v2_reverse_kernels import universe,H,pa_fixture,add_meta,case,typed
from src.production.integration.pa_adapter import historical_prefix_digests

def serialize(x,omit=()):
    d=asdict(x)
    for k in omit:d.pop(k,None)
    return d

def quotes(x):
    d=serialize(x,('quotes',));d['quotes']=[{'at':str(k),'bid':float(r.bid),'ask':float(r.ask)}for k,r in x.quotes.iterrows()];return d

def raw(x):return json.dumps(x,default=str,allow_nan=False).encode()

def pa_packet():
    f,a,h,c,i,cut,arc,cost=pa_fixture.PATypedExecutionClock().fixture(100.45);at=h.signal_as_of
    f['H4']=add_meta([(101.,101.2,100.8,101.)]*300,at,'H4');a={**a,'periods':{**a['periods'],'H4':{'approved':True,'source_id':'synthetic_source'}}}
    h=replace(h,prior_prefix_digests=historical_prefix_digests(f,h.prior_as_of),signal_prefix_digests=historical_prefix_digests(f,at));z=h.zone;o=h.obstacles[0]
    origin=Member(z.zone_id,z.zone_version,'horizontal',z.timeframe,z.kind,True,str(z.created_at),str(z.confirmed_at),str(z.confirmed_at),(z.zone_lower,z.zone_upper),H,('origin',),z.zone_stars)
    target=Member(o.obstacle_id,1,'density',h.execution_timeframe,o.kind,True,str(o.created_at),str(o.confirmed_at),str(o.confirmed_at),(o.lower,o.upper),H,('target',),o.stars)
    u=universe(f,at,a['instrument_id'],h.snapshot_id,h.execution_timeframe,origin,target)
    packet={'schema':t.PACKET_SCHEMA,'lane':'SYNTHETIC_ONLY','strategy':'PA','universe':asdict(u),'clocks':{},'signal_idx':i,'direction':'long','context':asdict(c),'historical':serialize(replace(h,obstacles=()),('prior_clock','signal_clock')),'as_of':str(cut),'quote_archive':quotes(arc),'timed_cost':asdict(cost)}
    return packet,f,a

def g_packet():
    req,_=case('G1');p=req.quote.quote.reference_price;req,_=typed(req,[(p-.02,p),(p-.02,p)])
    b=req.frame.bars;at=req.obstacles.as_of;z=req.zone.zone;o=req.obstacles.obstacles[0]
    f={k:add_meta([(101.,101.2,100.8,101.)]*5,at,k)for k in PERIODS if k!=req.frame.timeframe};f[req.frame.timeframe]=b
    zc=str(b.index[z.frozen_idx]);oc=str(b.index[o.available_idx]);origin=Member(z.zone_id,z.version,'horizontal',z.period,z.role,True,zc,zc,zc,(z.lower,z.upper),H,('origin',),z.stars);target=Member(o.obstacle_id,1,'density',req.frame.timeframe,o.role,True,oc,oc,oc,(o.lower,o.upper),H,('target',),o.stars)
    u=universe(f,at,req.frame.instrument_id,req.frame.snapshot_id,req.frame.timeframe,origin,target)
    r=serialize(req,('approved_structure_frames','synthetic_fixture','synthetic_scoped_receipt'));r['frame'].pop('bars');r['zone'].pop('clock');r['obstacles'].pop('clock');r['obstacles']['obstacles']=[];r['quote'].pop('confirmation_clock');r['quote']['quote_archive']=quotes(req.quote.quote_archive)
    return {'schema':t.PACKET_SCHEMA,'lane':'SYNTHETIC_ONLY','strategy':'G','universe':asdict(u),'clocks':{},'g_request':r},f,{'instrument_id':req.frame.instrument_id}

class TestTransport(unittest.TestCase):
    def test_typed_pa_and_g_dispatch_never_actual(self):
        for fn in (pa_packet,g_packet):
            x,f,a=fn();p=t.materialize_synthetic(raw(x),f,a);out=p.dispatch();self.assertEqual(out['status'],'SYNTHETIC_KERNEL_RUN',out);self.assertIsNone(out['formal_net_RR']);self.assertFalse(out['source_authority_verified'])
    def test_reject_actual_and_caller_frames_or_clocks(self):
        x,f,a=g_packet();x['g_request']['frame']['bars']=[]
        with self.assertRaisesRegex(ValueError,'FORMAL_TYPED_UNKNOWN_FIELD'):t.materialize_synthetic(raw(x),f,a)
        x['lane']='ACTUAL_REVIEW_ONLY'
        with self.assertRaisesRegex(ValueError,'FORMAL_SYNTHETIC_SCOPE'):t.materialize_synthetic(raw(x),f,a)
    def test_external_trust_and_malformed_private(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            root=Path(tmp);x,f,a=pa_packet();packet=raw(x)
            def write(name,b):p=root/name;p.write_bytes(b);p.chmod(0o600)
            write('request.json',packet);write('trust.json',raw({'schema':t.TRUST_SCHEMA,'requests':{'request.json':{'packet_sha256':'a'*64,'reviews':{}}}}))
            with patch.object(t,'_approved_current_source')as source:
                with self.assertRaisesRegex(ValueError,'FORMAL_ACTUAL_PACKET_UNREGISTERED'):
                    with t.load_actual_evidence(root):pass
                source.assert_not_called()
            write('trust.json',raw({'schema':t.TRUST_SCHEMA,'requests':{'request.json':{'packet_sha256':sha256(packet).hexdigest(),'reviews':{}}}}))
            with self.assertRaisesRegex(ValueError,'FORMAL_REQUEST_LANE'):
                with t.load_actual_evidence(root):pass
            os.chmod(root/'request.json',0o644)
            with self.assertRaisesRegex(ValueError,'FORMAL_PRIVATE_FILE_MODE'):
                with t.load_actual_evidence(root):pass
        with self.assertRaisesRegex(ValueError,'FORMAL_JSON_DUPLICATE_KEY'):t._json(b'{"a":1,"a":2}')
        with self.assertRaisesRegex(ValueError,'FORMAL_JSON_NONFINITE'):t._json(b'{"a":NaN}')
