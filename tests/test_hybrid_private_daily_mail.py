"""All SMTP/Drive effects are synthetic local fixtures; no external calls."""
from datetime import datetime,timezone
from pathlib import Path
import tempfile,unittest,time,smtplib
from unittest.mock import patch
from src.research_simplified import hybrid_private_daily_mail as mail,hybrid_simple_backup as b
DAY="2027-01-02"
PIN="a"*64
TEXT=f"""GDT私人中文日报 {DAY}
完整私人日报回执SHA256：{PIN}
合成测试不是实际报告；覆盖UNKNOWN
===== 全球市场 =====
A榜 TOP10（正式机会）：UNKNOWN
B榜 TOP10（参考机会）：UNKNOWN
1. 虚构；评分 75；正式净RR UNKNOWN
   条件路径 参考入场 100；参考保护 98；毛RR UNKNOWN
Attention TOP10（独立关注）：UNKNOWN
===== ETF =====
A榜 TOP10（正式机会）：UNKNOWN
B榜 TOP10（参考机会）：UNKNOWN
Attention TOP10（独立关注）：UNKNOWN
""".encode()
ENV={"GDT_PRIVATE_MAIL_SENDER":"test@gmail.com","GDT_PRIVATE_MAIL_APP_PASSWORD":"abcdefghijklmnop","GDT_PRIVATE_MAIL_RECIPIENTS":'["second@example.invalid","first@example.invalid","third@example.invalid","fourth@example.invalid"]',"GDT_PRIVATE_MAIL_PIN_KEY":"0"*64,"GDT_PRIVATE_MAIL_FIRST_DAY":DAY}
class FakeSMTP:
    sent=[]
    mode="ok"
    def __init__(self,host,port,**kw):
        assert (host,port)==("smtp.gmail.com",465) and kw["context"].check_hostname
        if self.mode=="connect":raise OSError("fake")
    def login(self,*a):pass
    def send_message(self,m,from_addr,to_addrs):
        self.sent.append((m,from_addr,to_addrs))
        if self.mode=="unknown":raise OSError("fake acceptance unknown")
        return {}
    def close(self):pass
class MailTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.store=b.LocalStore(Path(self.tmp.name).resolve())
        FakeSMTP.sent=[];FakeSMTP.mode="ok";self.cfg=mail.config(ENV)
        self.seed()
    def tearDown(self):self.tmp.cleanup()
    def seed(self):
        direct=b.PREFIX+"daily-view-"+DAY+".zh.txt";self.store.put_text(direct,TEXT)
        base=DAY+"-test"; key=base+"-daily-view.zh.txt"
        s=b.canonical({"day":DAY,"status":"PRIVATE_REPORT_READY","M5":"LOCKED","publication":"BLOCKED_PRIVATE_ONLY","report":{"private_report_receipt_sha256":PIN}})
        ch=b.sha(s);self.store.put(b.PREFIX+"chunk-"+ch,s)
        m={"schema":"GDT_SIMPLE_BACKUP_V1","created":"20270102T000000000000Z","files":{key:{"sha256":b.sha(TEXT),"bytes":len(TEXT)},base+".run-summary.json":{"sha256":ch,"bytes":len(s),"segments":[[ch,len(s)]]}}}
        mr=b.canonical(m);name=b.PREFIX+"manifest-"+m["created"]+"-"+b.sha(mr);self.store.put(name,mr)
        r={"schema":"GDT_PRIVATE_DAILY_VIEW_READBACK_V1","day":DAY,"direct_name":direct,"view_bytes":len(TEXT),"view_sha256":b.sha(TEXT),"M5":"LOCKED","publication":"BLOCKED_PRIVATE_ONLY","synthetic":False,"source":{"kind":"COMMITTED_VIEW_MANIFEST","name":name,"sha256":b.sha(mr),"view_key":key},"first_verified_utc":datetime.now(timezone.utc).isoformat()}
        self.store.put(b.PREFIX+"daily-view-"+DAY+"-readback.json",b.canonical({**r,"receipt_sha256":b.sha(b.canonical(r))}))
    def send(self):return mail.deliver(self.store,DAY,self.cfg,smtp_factory=FakeSMTP)
    def test_separate_messages_and_exact_body_html(self):
        self.assertEqual(self.send(),["SMTP_ACCEPTED_NOT_INBOX_VERIFIED"]*4)
        self.assertEqual(len(FakeSMTP.sent),4)
        for m,sender,recipients in FakeSMTP.sent:
            self.assertEqual(len(recipients),1);self.assertEqual(str(m["To"]),recipients[0]);self.assertNotIn("Bcc",m);self.assertNotIn("Cc",m)
            self.assertEqual(m.get_body().get_content(),TEXT.decode())
            a=list(m.iter_attachments());self.assertEqual(len(a),1)
            body=a[0].get_payload(decode=True).decode()
            self.assertIn("正式净RR UNKNOWN",body);self.assertIn("参考入场 100",body);self.assertIn("展开原简明日报",body)
        names=self.store.names(b.PREFIX+"mail-")
        self.assertEqual(len(names),9)
        for name in names:self.assertNotIn(b"example.invalid",self.store.get(name))
        self.assertEqual(self.send(),["PREVIOUS_ATTEMPT_NO_RETRANSMIT"]*4)
        self.assertEqual(len(FakeSMTP.sent),4)
    def test_unknown_is_never_replayed_even_changed_recipient_or_key(self):
        FakeSMTP.mode="unknown"
        self.assertEqual(self.send(),["SMTP_ACCEPTANCE_UNKNOWN_NO_RETRANSMIT"]*4)
        self.cfg=mail.config({**ENV,"GDT_PRIVATE_MAIL_RECIPIENTS":'["changed@example.invalid","new@example.invalid","first@example.invalid","third@example.invalid"]',"GDT_PRIVATE_MAIL_PIN_KEY":"1"*64})
        FakeSMTP.mode="ok"
        self.assertEqual(mail.deliver_bounded(self.store,DAY,self.cfg,smtp_factory=FakeSMTP),["MAIL_BLOCKED_REPORT_PRESERVED"]*4)
        self.assertEqual(len(FakeSMTP.sent),4)
    def test_no_intent_on_connect_failure_then_safe_explicit_retry(self):
        FakeSMTP.mode="connect"
        self.assertEqual(self.send(),["MAIL_BLOCKED_OR_UNKNOWN_CHECK_PRIVATE_LEDGER"]*4)
        self.assertEqual(self.store.names(b.PREFIX+"mail-"),[b.PREFIX+"mail-"+DAY+"-roster.json"])
        FakeSMTP.mode="ok"
        self.assertEqual(self.send(),["SMTP_ACCEPTED_NOT_INBOX_VERIFIED"]*4)
    def test_one_transient_connect_retry_only(self):
        class Flaky(FakeSMTP):
            calls=0
            def __init__(self,*a,**kw):
                type(self).calls+=1
                if type(self).calls==1:raise TimeoutError("fixture transient")
                super().__init__(*a,**kw)
        self.assertEqual(mail.deliver(self.store,DAY,self.cfg,smtp_factory=Flaky),["SMTP_ACCEPTED_NOT_INBOX_VERIFIED"]*4)
        self.assertEqual(Flaky.calls,5)
        self.assertEqual(len(FakeSMTP.sent),4)
    def test_report_pin_required_and_no_first_day_replay(self):
        (self.store.root/(b.PREFIX+"daily-view-"+DAY+"-readback.json")).unlink()
        with self.assertRaises(Exception):self.send()
        with self.assertRaises(ValueError):mail.deliver(self.store,"2027-01-01",self.cfg,smtp_factory=FakeSMTP)
        self.assertFalse(FakeSMTP.sent)
        self.assertFalse(mail.day_enabled("2027-01-01",ENV))
        self.assertTrue(mail.day_enabled(DAY,ENV))
    def test_one_refused_and_one_unknown_never_block_later_recipients(self):
        class Mixed(FakeSMTP):
            def send_message(self,m,from_addr,to_addrs):
                self.sent.append((m,from_addr,to_addrs))
                if to_addrs[0].startswith("first@"):raise smtplib.SMTPRecipientsRefused({to_addrs[0]:(550,b"fixture")})
                if to_addrs[0].startswith("second@"):raise OSError("fixture unknown")
                return {}
        self.assertEqual(mail.deliver_bounded(self.store,DAY,self.cfg,smtp_factory=Mixed),[
            "SMTP_REFUSED_NO_RETRANSMIT","SMTP_ACCEPTED_NOT_INBOX_VERIFIED",
            "SMTP_ACCEPTANCE_UNKNOWN_NO_RETRANSMIT","SMTP_ACCEPTED_NOT_INBOX_VERIFIED"])
        self.assertEqual(len(FakeSMTP.sent),4)
        self.assertEqual(self.send(),["PREVIOUS_ATTEMPT_NO_RETRANSMIT"]*4)
        self.assertEqual(len(FakeSMTP.sent),4)
    def test_crash_after_intent_prevents_replay_and_recovers_remaining_slots(self):
        class FixtureCrash(BaseException):pass
        class Crash(FakeSMTP):
            def send_message(self,*a,**kw):
                raise FixtureCrash()
        with self.assertRaises(FixtureCrash):mail.deliver(self.store,DAY,self.cfg,smtp_factory=Crash)
        self.assertEqual(self.send(),["PREVIOUS_ATTEMPT_NO_RETRANSMIT"]+["SMTP_ACCEPTED_NOT_INBOX_VERIFIED"]*3)
        self.assertEqual(len(FakeSMTP.sent),3)
    def test_timeout_after_intent_isolates_slot_and_preserves_other_three(self):
        class Slow(FakeSMTP):
            def send_message(self,m,from_addr,to_addrs):
                if to_addrs[0].startswith("first@"):time.sleep(1)
                return super().send_message(m,from_addr,to_addrs)
        start=time.monotonic()
        self.assertEqual(mail.deliver_bounded(self.store,DAY,self.cfg,seconds=.35,smtp_factory=Slow),[
            "MAIL_SLOT_TIMEOUT_CHECK_PRIVATE_LEDGER_NO_RETRANSMIT"]+["SMTP_ACCEPTED_NOT_INBOX_VERIFIED"]*3)
        self.assertLess(time.monotonic()-start,.35)
        self.assertEqual(self.send(),["PREVIOUS_ATTEMPT_NO_RETRANSMIT"]*4)
        self.assertEqual(len(FakeSMTP.sent),3)
    def test_preconnect_failure_slot_does_not_block_later_three(self):
        class FirstFail(FakeSMTP):
            calls=0
            def __init__(self,*a,**kw):
                type(self).calls+=1
                if type(self).calls<=2:raise TimeoutError("fixture transient")
                super().__init__(*a,**kw)
        self.assertEqual(mail.deliver_bounded(self.store,DAY,self.cfg,smtp_factory=FirstFail),[
            "MAIL_BLOCKED_OR_UNKNOWN_CHECK_PRIVATE_LEDGER"]+["SMTP_ACCEPTED_NOT_INBOX_VERIFIED"]*3)
        self.assertEqual(FirstFail.calls,5)
        self.assertEqual(self.send(),["SMTP_ACCEPTED_NOT_INBOX_VERIFIED"]+["PREVIOUS_ATTEMPT_NO_RETRANSMIT"]*3)
        self.assertEqual(len(FakeSMTP.sent),4)
    def test_changed_roster_after_partial_crash_blocks_all_and_reorder_is_stable(self):
        class FixtureCrash(BaseException):pass
        class Crash(FakeSMTP):
            def send_message(self,*a,**kw):raise FixtureCrash()
        with self.assertRaises(FixtureCrash):mail.deliver(self.store,DAY,self.cfg,smtp_factory=Crash)
        changed=mail.config({**ENV,"GDT_PRIVATE_MAIL_RECIPIENTS":'["aaa@example.invalid","first@example.invalid","second@example.invalid","third@example.invalid"]'})
        self.assertEqual(mail.deliver_bounded(self.store,DAY,changed,smtp_factory=FakeSMTP),["MAIL_BLOCKED_REPORT_PRESERVED"]*4)
        self.assertFalse(FakeSMTP.sent)
        self.cfg=mail.config({**ENV,"GDT_PRIVATE_MAIL_RECIPIENTS":'["third@example.invalid","fourth@example.invalid","first@example.invalid","second@example.invalid"]'})
        self.assertEqual(self.send(),["PREVIOUS_ATTEMPT_NO_RETRANSMIT"]+["SMTP_ACCEPTED_NOT_INBOX_VERIFIED"]*3)
    def test_legacy_unbound_intent_fails_closed(self):
        self.store.put(b.PREFIX+"mail-"+DAY+"-slot1-intent.json",b"persisted_intent")
        self.assertEqual(mail.deliver_bounded(self.store,DAY,self.cfg,smtp_factory=FakeSMTP),["MAIL_BLOCKED_REPORT_PRESERVED"]*4)
        self.assertFalse(FakeSMTP.sent)
    def test_shared_budget_limits_and_preserves_report(self):
        self.assertEqual(mail.MAX_MAIL_SECONDS,240)
        self.assertEqual(mail.MAX_SHARED_SECONDS+4*mail.MAX_SLOT_SECONDS,240)
        self.assertEqual(mail.deliver_bounded(self.store,DAY,self.cfg,seconds=241,smtp_factory=FakeSMTP),["MAIL_DEADLINE_UNAVAILABLE_REPORT_PRESERVED"]*4)
        with patch.object(mail,"verified_view",side_effect=lambda *a:time.sleep(1)):
            self.assertEqual(mail.deliver_bounded(self.store,DAY,self.cfg,seconds=.1,smtp_factory=FakeSMTP),["MAIL_SHARED_TIMEOUT_REPORT_PRESERVED"]*4)
        self.assertFalse(FakeSMTP.sent)
    def test_env_mail_secrets_removed_before_core(self):
        env={**ENV,"GDT_ENABLE_PRIVATE_MAIL":"true"}
        self.assertIsNotNone(mail.take_config_env(env))
        self.assertFalse(any(k in env for k in ("GDT_PRIVATE_MAIL_SENDER","GDT_PRIVATE_MAIL_APP_PASSWORD","GDT_PRIVATE_MAIL_RECIPIENTS","GDT_PRIVATE_MAIL_PIN_KEY")))
    def test_config_rejects_duplicate_and_bad_addresses(self):
        for x in ('["same@example.invalid","same@example.invalid","a@example.invalid","b@example.invalid"]',
                  '["a@example.invalid","b@example.invalid\\nX:evil","c@example.invalid","d@example.invalid"]',
                  '["one@example.invalid","two@example.invalid"]',
                  '["one@example.invalid","two@example.invalid","three@example.invalid"]',
                  '["a@example.invalid","b@example.invalid","c@example.invalid","d@example.invalid","e@example.invalid"]',
                  '["a.b@gmail.com","ab+tag@googlemail.com","c@example.invalid","d@example.invalid"]',
                  '["a..b@example.invalid","b@example.invalid","c@example.invalid","d@example.invalid"]'):
            with self.assertRaises(ValueError):mail.config({**ENV,"GDT_PRIVATE_MAIL_RECIPIENTS":x})
class PipelineOrder(unittest.TestCase):
    def test_hook_after_durable_commit_before_extras_even_on_failure(self):
        from tests.test_hybrid_personal_daily import PersonalDaily
        from src.research_simplified import hybrid_personal_daily as d,hybrid_personal_expansion_after_report as ar
        f=PersonalDaily();f.setUp();self.addCleanup(f.doCleanups)
        seen=[]
        def hook(day):
            self.assertIsNotNone(b.latest(f.store,d.DATA))
            seen.append("mail");raise ValueError("fixture only")
        def expansion(*args,**kwargs):
            seen.append("extras");return {"status":"fixture"}
        def commit():seen.append("committed")
        with patch.object(ar,"advance",expansion):
            out=d.run(f.root/"first",f.store,lambda:None,now=f.now,allow_new=True,capture=f.capture,scan=f.scan,
                archive_report=lambda o,r:list(o.iterdir()),report_committed=commit,private_mail=hook,advance_registered_expansion=True)
        self.assertEqual(seen,["committed","mail","extras"])
        self.assertEqual(out["status"],"PRIVATE_DAILY_COMPLETE")
        self.assertEqual(out["private_mail"],["MAIL_BLOCKED_REPORT_PRESERVED"])
        seen.clear()
        with patch.object(d,"_resume_committed_expansion",expansion):
            out=d.run(f.root/"second",f.store,lambda:None,now=f.now,capture=f.capture,scan=f.scan,
                archive_report=lambda o,r:list(o.iterdir()),private_mail=hook,advance_registered_expansion=True)
        self.assertEqual(seen,["mail","extras"]);self.assertEqual(out["status"],"ALREADY_COMPLETE_CLOUD_BACKUP")
        self.assertEqual(f.calls,1)
if __name__=="__main__":unittest.main()
