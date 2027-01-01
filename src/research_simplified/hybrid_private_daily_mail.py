"""Opt-in, private-only one-recipient-per-message SMTP delivery after verified commit.

This module never collects prices, recomputes a report, publishes Pages,
or prints addresses, content, credentials or SMTP server response text.
"""
from datetime import datetime,date,timezone
from email.message import EmailMessage
from hashlib import sha256
import argparse,hmac,json,os,re,signal,smtplib,ssl,sys,time
from pathlib import Path
from zoneinfo import ZoneInfo
from . import hybrid_simple_backup as backup
from . import hybrid_private_mail_html as html
from . import hybrid_daily_view_readback as readback

ADDRESS=re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}\Z")
HEX=re.compile(r"[0-9a-f]{64}\Z")
MAX_VIEW=128*1024
RECIPIENT_COUNT=4
MAX_MAIL_SECONDS=240
MAX_SHARED_SECONDS=60
MAX_SLOT_SECONDS=45
EARLIEST_DAY=date(2027,1,2)  # first-day private mail already manually submitted; never resend

def valid_address(value):
    if type(value)is not str or len(value)>254 or not ADDRESS.fullmatch(value):return False
    local,domain=value.rsplit("@",1)
    return not local.endswith(".") and ".." not in local and all(
        re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?",label) for label in domain.split("."))

def mailbox_identity(value):
    local,domain=value.casefold().rsplit("@",1)
    # Consumer Gmail plus/dot aliases are not different mailboxes.
    if domain in ("gmail.com","googlemail.com"):
        return local.split("+",1)[0].replace(".","")+"@gmail.com"
    return value.casefold()

def config(env):
    sender=env.get("GDT_PRIVATE_MAIL_SENDER","").strip()
    password=env.get("GDT_PRIVATE_MAIL_APP_PASSWORD","").replace(" ","")
    recipients=json.loads(env.get("GDT_PRIVATE_MAIL_RECIPIENTS","null"))
    key=env.get("GDT_PRIVATE_MAIL_PIN_KEY","")
    if (not valid_address(sender) or not sender.lower().endswith("@gmail.com")
        or not re.fullmatch("[A-Za-z0-9]{16}",password)
        or type(recipients)is not list or len(recipients)!=RECIPIENT_COUNT
        or not all(valid_address(x) for x in recipients)
        or len({mailbox_identity(x) for x in recipients})!=RECIPIENT_COUNT or not HEX.fullmatch(key)):
        raise ValueError("MAIL_PRIVATE_CONFIG")
    # Sort four addresses to stabilize per-day slots if their ordering changes.
    return sender,password,sorted(recipients,key=str.casefold),bytes.fromhex(key)

def _json(raw,limit=8192):
    if not 0<len(raw)<=limit:raise ValueError("MAIL_BOUND")
    def unique(items):
        d={}
        for k,v in items:
            if k in d:raise ValueError("MAIL_DUPLICATE_JSON")
            d[k]=v
        return d
    return json.loads(raw,object_pairs_hook=unique)

def verified_view(store,day):
    """Match direct text, independent readback receipt and original manifest."""
    if date.fromisoformat(day).isoformat()!=day:raise ValueError("MAIL_DAY")
    direct=backup.PREFIX+"daily-view-"+day+".zh.txt"
    receipt=backup.PREFIX+"daily-view-"+day+"-readback.json"
    raw=store.get(direct)
    if not 0<len(raw)<=MAX_VIEW:raise ValueError("MAIL_VIEW_BOUND")
    raw_sha=backup.sha(raw)
    lines,_,pin=html.parse(raw,raw_sha,day)
    rb=store.get(receipt); r=_json(rb); p={k:v for k,v in r.items() if k!="receipt_sha256"}
    expected={"schema":readback.SCHEMA,"day":day,"direct_name":direct,"view_bytes":len(raw),"view_sha256":raw_sha,
              "M5":"LOCKED","publication":"BLOCKED_PRIVATE_ONLY","synthetic":False}
    if (rb!=backup.canonical(r) or r.get("receipt_sha256")!=backup.sha(backup.canonical(p))
        or {k:v for k,v in p.items() if k not in ("source","first_verified_utc")}!=expected):
        raise ValueError("MAIL_READBACK_BINDING")
    first=datetime.fromisoformat(p["first_verified_utc"])
    if first.tzinfo is None or first.utcoffset()!=timezone.utc.utcoffset(first) or first>datetime.now(timezone.utc):raise ValueError("MAIL_READBACK_CLOCK")
    source=p["source"]
    # Legacy supplements deliberately not accepted; current94fe direct view only.
    if source.get("kind")!="COMMITTED_VIEW_MANIFEST":raise ValueError("MAIL_MANIFEST_REQUIRED")
    mraw=store.get(source["name"]);m=_json(mraw,16*1024*1024)
    if backup.sha(mraw)!=source["sha256"] or mraw!=backup.canonical(m) or readback._manifest_pin(store,m,source["view_key"],raw)!=source:
        raise ValueError("MAIL_MANIFEST_BINDING")
    # Bind original writer receipt to same day's actual healthy private summary.
    key=source["view_key"]
    if not key.startswith(day+"-") or not key.endswith("-daily-view.zh.txt"):raise ValueError("MAIL_VIEW_KEY")
    base=key.removesuffix("-daily-view.zh.txt")
    spec=m["files"][base+".run-summary.json"]
    if not 0<spec["bytes"]<=16*1024*1024:raise ValueError("MAIL_SUMMARY_BOUND")
    parts=[]
    for digest,size in spec["segments"]:
        if not HEX.fullmatch(digest) or type(size)is not int or not 0<size<=backup.CHUNK:raise ValueError("MAIL_SUMMARY_CHUNK")
        prefix=spec.get("chunk_prefix",backup.PREFIX+"chunk-")
        if prefix not in (backup.PREFIX+"chunk-",backup.PREFIX+"recovery-chunk-"):raise ValueError("MAIL_SUMMARY_PREFIX")
        part=store.get(prefix+digest)
        if len(part)!=size or backup.sha(part)!=digest:raise ValueError("MAIL_SUMMARY_CHUNK_BINDING")
        parts.append(part)
        if sum(map(len,parts))>spec["bytes"]:raise ValueError("MAIL_SUMMARY_BOUND")
    data=b"".join(parts); summary=_json(data,16*1024*1024)
    if len(data)!=spec["bytes"] or backup.sha(data)!=spec["sha256"] or (
       summary.get("day"),summary.get("status"),summary.get("M5"),summary.get("publication"),summary.get("report",{}).get("private_report_receipt_sha256")) != (
       day,"PRIVATE_REPORT_READY","LOCKED","BLOCKED_PRIVATE_ONLY",pin):raise ValueError("MAIL_REPORT_BINDING")
    return raw,raw_sha,pin

def make_message(sender,recipient,day,raw,attachment):
    m=EmailMessage()
    m["From"]=sender;m["To"]=recipient;m["Subject"]="GDT 私人中文日报 "+day
    m.set_content(raw.decode("utf-8"),charset="utf-8")
    m.add_attachment(attachment,maintype="text",subtype="html",filename="GDT-"+day+"-private.html")
    return m

def _existing(store,name):
    n=store.names(name)
    if n==[]:return None
    if n!=[name]:raise ValueError("MAIL_LEDGER_AMBIGUOUS")
    return store.get(name)

def _put(store,name,payload):
    raw=backup.canonical(payload)
    store.put(name,raw)
    if store.get(name)!=raw:raise ValueError("MAIL_LEDGER_READBACK")

def _connect_once_retry(smtp_factory):
    # Retry only a definite transient connection/session interruption before
    # credentials or recipient/report submission. Certificate, auth, config,
    # generic protocol and post-intent failures never get automatic retries.
    transient=(TimeoutError,ConnectionError,smtplib.SMTPServerDisconnected,ssl.SSLEOFError,ssl.SSLZeroReturnError)
    for attempt in range(2):
        try:return smtp_factory("smtp.gmail.com",465,timeout=10,context=ssl.create_default_context())
        except transient:
            if attempt:raise

class _MailDeadline(BaseException):
    pass

def _timed(deadline,limit,action):
    if deadline is None:return action()
    remaining=deadline-time.monotonic()
    if remaining<=0 or limit<=0:raise _MailDeadline()
    signal.setitimer(signal.ITIMER_REAL,min(remaining,limit))
    try:return action()
    finally:signal.setitimer(signal.ITIMER_REAL,0)

def _prepare(store,day,cfg):
    raw,view_sha,receipt=verified_view(store,day)
    attachment=html.render(raw,view_sha,day)
    sender,password,recipients,key=cfg
    if len(recipients)!=RECIPIENT_COUNT or len({mailbox_identity(x) for x in recipients})!=RECIPIENT_COUNT:
        raise ValueError("MAIL_PRIVATE_CONFIG")
    pins=[hmac.new(key,recipient.casefold().encode(),sha256).hexdigest() for recipient in recipients]
    prefix=backup.PREFIX+"mail-"+day+"-"
    roster_name=prefix+"roster.json"
    roster={"schema":"GDT_PRIVATE_MAIL_ROSTER_V1","day":day,"recipient_hmac_sha256":pins,
            "sender_hmac_sha256":hmac.new(key,sender.casefold().encode(),sha256).hexdigest(),
            "view_sha256":view_sha,"original_receipt_sha256":receipt,
            "attachment_sha256":backup.sha(attachment),"publication":"BLOCKED_PRIVATE_ONLY"}
    existing=_existing(store,roster_name)
    if existing is None:
        # An old/unbound slot might have already sent. Do not allow a new roster
        # to reorder remaining slots around an existing recipient or old key.
        if store.names(prefix):raise ValueError("MAIL_PRIOR_UNBOUND_LEDGER")
        _put(store,roster_name,roster)
    elif existing!=backup.canonical(roster):raise ValueError("MAIL_ROSTER_CHANGED_NO_RETRANSMIT")
    return raw,attachment,roster

def _attempt(store,day,sender,password,recipient,slot,raw,attachment,roster,smtp_factory):
    prefix=backup.PREFIX+"mail-"+day+"-slot"+str(slot)
    intent_name=prefix+"-intent.json"; outcome_name=prefix+"-outcome.json"
    common={"schema":"GDT_PRIVATE_MAIL_V1","day":day,"slot":slot,
            "recipient_hmac_sha256":roster["recipient_hmac_sha256"][slot-1],
            "view_sha256":roster["view_sha256"],"original_receipt_sha256":roster["original_receipt_sha256"],
            "attachment_sha256":roster["attachment_sha256"],"publication":"BLOCKED_PRIVATE_ONLY"}
    conn=None
    try:
        if _existing(store,intent_name) is not None or _existing(store,outcome_name) is not None:
            return "PREVIOUS_ATTEMPT_NO_RETRANSMIT"
        # Connect/login before the durable send intent. No report or recipient
        # is submitted until the intent has been written and read back.
        conn=_connect_once_retry(smtp_factory)
        conn.login(sender,password)
        _put(store,intent_name,{**common,"status":"SEND_INTENT_NO_RETRANSMIT","utc":datetime.now(timezone.utc).isoformat()})
        m=make_message(sender,recipient,day,raw,attachment)
        status="SMTP_ACCEPTANCE_UNKNOWN_NO_RETRANSMIT"
        try:
            refused=conn.send_message(m,from_addr=sender,to_addrs=[recipient])
            if refused=={}:status="SMTP_ACCEPTED_NOT_INBOX_VERIFIED"
            elif refused:status="SMTP_REFUSED_NO_RETRANSMIT"
        except (smtplib.SMTPRecipientsRefused,smtplib.SMTPSenderRefused):
            status="SMTP_REFUSED_NO_RETRANSMIT"
        except Exception:pass
        _put(store,outcome_name,{**common,"status":status,"utc":datetime.now(timezone.utc).isoformat()})
        return status
    except Exception:
        # Never emit external exception text: can include addresses or credentials.
        return "MAIL_BLOCKED_OR_UNKNOWN_CHECK_PRIVATE_LEDGER"
    finally:
        if conn is not None:
            try:conn.close()
            except Exception:pass

def deliver(store,day,cfg,*,smtp_factory=smtplib.SMTP_SSL,deadline=None):
    if date.fromisoformat(day)<EARLIEST_DAY:raise ValueError("MAIL_FIRST_DAY_ALREADY_SENT")
    shared_limit=MAX_SHARED_SECONDS if deadline is None else min(MAX_SHARED_SECONDS,(deadline-time.monotonic())/4)
    raw,attachment,roster=_timed(deadline,shared_limit,lambda:_prepare(store,day,cfg))
    sender,password,recipients,key=cfg
    results=[]
    for slot,recipient in enumerate(recipients,1):
        # Each slot is separately bounded. A slow endpoint cannot consume the
        # entire lane; reserve an equal share of the remaining time for others.
        limit=MAX_SLOT_SECONDS if deadline is None else min(MAX_SLOT_SECONDS,(deadline-time.monotonic())/(RECIPIENT_COUNT-slot+1))
        if limit<=0:
            results.append("MAIL_SLOT_NOT_ATTEMPTED_BUDGET");continue
        try:
            status=_timed(deadline,limit,lambda:_attempt(store,day,sender,password,recipient,slot,raw,attachment,roster,smtp_factory))
        except _MailDeadline:
            status="MAIL_SLOT_TIMEOUT_CHECK_PRIVATE_LEDGER_NO_RETRANSMIT"
        results.append(status)
    return results

def deliver_bounded(store,day,cfg,*,seconds=MAX_MAIL_SECONDS,smtp_factory=smtplib.SMTP_SSL):
    """Whole optional lane deadline and isolated per-recipient budgets."""
    if not 0<seconds<=MAX_MAIL_SECONDS or any(signal.getitimer(signal.ITIMER_REAL)):
        return ["MAIL_DEADLINE_UNAVAILABLE_REPORT_PRESERVED"]*RECIPIENT_COUNT
    def expire(*_):raise _MailDeadline()
    old=signal.signal(signal.SIGALRM,expire)
    try:
        try:return deliver(store,day,cfg,smtp_factory=smtp_factory,deadline=time.monotonic()+seconds)
        except _MailDeadline:return ["MAIL_SHARED_TIMEOUT_REPORT_PRESERVED"]*RECIPIENT_COUNT
        except Exception:return ["MAIL_BLOCKED_REPORT_PRESERVED"]*RECIPIENT_COUNT
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)
        signal.signal(signal.SIGALRM,old)

def take_config_env(env):
    # Remove sensitive mail values from process environment before core/worker
    # startup. Only the chosen bounded post-commit callback owns the config.
    keys=("GDT_PRIVATE_MAIL_SENDER","GDT_PRIVATE_MAIL_APP_PASSWORD","GDT_PRIVATE_MAIL_RECIPIENTS","GDT_PRIVATE_MAIL_PIN_KEY")
    values={k:env.pop(k,"") for k in keys}
    if env.get("GDT_ENABLE_PRIVATE_MAIL")!="true":return None
    try:return config(values)
    except Exception:return None

def hosted_hook(store,env):
    enabled=env.get("GDT_ENABLE_PRIVATE_MAIL")=="true"
    day_env={"GDT_PRIVATE_MAIL_FIRST_DAY":env.get("GDT_PRIVATE_MAIL_FIRST_DAY","")}
    cfg=take_config_env(env)
    if not enabled:return None
    def hook(day):
        if cfg is None:
            results=["MAIL_CONFIG_BLOCKED_REPORT_PRESERVED"]*RECIPIENT_COUNT
        else:
            try:
                results=(deliver_bounded(store,day,cfg) if day_enabled(day,day_env) and
                    day==datetime.now(ZoneInfo("Australia/Adelaide")).date().isoformat() else ["MAIL_DAY_NOT_ACTIVATED"]*RECIPIENT_COUNT)
            except Exception:results=["MAIL_BLOCKED_REPORT_PRESERVED"]*RECIPIENT_COUNT
        print(json.dumps({"status":"PRIVATE_MAIL_ATTEMPTS_RECORDED","results":results,"publication":"BLOCKED_PRIVATE_ONLY"}),flush=True)
        return results
    return hook

def day_enabled(day,env):
    start=date.fromisoformat(env.get("GDT_PRIVATE_MAIL_FIRST_DAY",""))
    return start>=EARLIEST_DAY and date.fromisoformat(day)>=start

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--state",type=Path,required=True);p.add_argument("--credentials",type=Path,required=True)
    p.add_argument("--day",required=True)
    a=p.parse_args()
    try:
        if sys.version_info[:3]!=(3,12,16) or os.environ.get("GDT_ENABLE_PRIVATE_MAIL")!="true":raise ValueError("MAIL_DISABLED")
        if a.day!=datetime.now(ZoneInfo("Australia/Adelaide")).date().isoformat() or not day_enabled(a.day,os.environ):raise ValueError("MAIL_NOT_CURRENT_ACTIVATED_DAY")
        cfg=take_config_env(os.environ)
        if cfg is None:raise ValueError('MAIL_PRIVATE_CONFIG')
        from .hybrid_personal_daily import daily_lock
        state=backup.private(a.state);store=backup.DriveStore(a.credentials)
        with daily_lock(state):results=deliver_bounded(store,a.day,cfg)
        print(json.dumps({"status":"PRIVATE_MAIL_ATTEMPTS_RECORDED","results":results,"publication":"BLOCKED_PRIVATE_ONLY"}))
    except Exception:
        print('{"status":"PRIVATE_MAIL_BLOCKED_REPORT_PRESERVED","publication":"BLOCKED_PRIVATE_ONLY"}')
        return 3
    return 0
if __name__=="__main__":raise SystemExit(main())
