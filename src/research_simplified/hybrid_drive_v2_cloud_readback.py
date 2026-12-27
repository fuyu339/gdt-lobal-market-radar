"""Independent hosted V2 readback only.  No Drive writes, no market authority."""
import hmac
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from time import monotonic

from . import hybrid_drive_immutable as d
from . import hybrid_drive_probe as p
from . import hybrid_drive_probe_v2 as v

REPO = "fuyu339/gdt-lobal-market-radar"
REF = "refs/heads/public-ci/v4.2-code"
OWNER = "fuyu339"
SECRETS = (
    "GDT_DRIVE_OAUTH_JSON", "GDT_DRIVE_EXPECTED_FOLDER_ID",
    "GDT_DRIVE_V2_PIN_JSON", "GDT_DRIVE_V2_PIN_SHA256",
    "GDT_DRIVE_V2_OBSERVATION_JSON", "GDT_DRIVE_V2_OBSERVATION_SHA256",
)
ENVIRONMENT = "gdt-drive-synthetic-probe"
WORKFLOW = ".github/workflows/gdt-drive-v2-independent-readback.yml"


def _proof(status, **kw):
    return dict(status=status, probe_only=True, API_authorization=False,
                market_API_calls=0, drive_write_calls=0, actual_market=False,
                market_scan="NOT_RUN", publication="NOT_RUN", M5="LOCKED",
                formal_trade_eligible=False, original_contention="UNKNOWN",
                original_60s="UNKNOWN", **kw)


def _need(ok):
    if not ok:
        raise PermissionError("READBACK_GUARD_REJECTED")


def _sha(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def _id(value):
    return isinstance(value, str) and re.fullmatch("[A-Za-z0-9_-]{10,200}", value) is not None


def _pinned(env, key, digest_key):
    raw = env.get(key, "").encode()
    expected = env.get(digest_key, "")
    _need(0 < len(raw) <= 4096 and _sha(expected)
          and hmac.compare_digest(d.sha(raw), expected))
    obj = json.loads(raw)
    _need(type(obj) is dict and raw == d.canonical(obj))
    return obj


def _runner_guard(env):
    sha = env.get("GITHUB_SHA", "")
    _need(env.get("GITHUB_ACTIONS") == "true"
          and env.get("RUNNER_ENVIRONMENT") == "github-hosted"
          and env.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
          and env.get("GITHUB_REPOSITORY") == REPO
          and env.get("GITHUB_REF") == REF
          and env.get("GITHUB_ACTOR") == OWNER
          and env.get("GITHUB_TRIGGERING_ACTOR") == OWNER
          and env.get("GITHUB_WORKFLOW_REF") == REPO + "/" + WORKFLOW + "@" + REF
          and env.get("GITHUB_WORKFLOW_SHA") == sha
          and env.get("REVIEWED_COMMIT") == sha
          and re.fullmatch("[0-9a-f]{40}", sha) is not None)


def _validated(env):
    folder = env.get("GDT_DRIVE_EXPECTED_FOLDER_ID")
    _need(_id(folder))
    raw = env.get("GDT_DRIVE_OAUTH_JSON", "").encode()
    _need(0 < len(raw) <= 16384)
    c = p.credential_record(raw)
    _need(c["folder_id"] == folder and c["scope"] == p.SCOPE)
    pin = _pinned(env, "GDT_DRIVE_V2_PIN_JSON", "GDT_DRIVE_V2_PIN_SHA256")
    v.verify_pin(pin, folder)
    _need(_id(pin["slot"]) and pin["slot"] != folder)
    obs = _pinned(env, "GDT_DRIVE_V2_OBSERVATION_JSON", "GDT_DRIVE_V2_OBSERVATION_SHA256")
    fields = {"schema", "folder_id", "slot", "pin_sha256", "winner_sha256",
              "object_version", "byte_exact", "contention_proved", "within_60s",
              "API_authorization", "M5"}
    _need(set(obs) == fields and obs["schema"] == v.RECOVERY_SCHEMA
          and obs["folder_id"] == folder and obs["slot"] == pin["slot"]
          and obs["pin_sha256"] == d.sha(d.canonical(pin))
          and obs["winner_sha256"] in [x["sha256"] for x in pin["contenders"]]
          and type(obs["object_version"]) is str
          and re.fullmatch("[1-9][0-9]{0,18}", obs["object_version"]) is not None
          and obs["byte_exact"] is True and obs["contention_proved"] is False
          and obs["within_60s"] is None and obs["API_authorization"] is False
          and obs["M5"] == "LOCKED")
    return c, pin, obs


def _oauth_request(body):
    """Fixed token endpoint; no proxy/redirect or OAuth scope broadening."""
    q = urllib.request.Request(p.TOKEN_URL, data=body, method="POST",
                               headers={"Accept": "application/json",
                                        "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({}), d.NoRedirect()).open(q, timeout=20) as r:
        _need(r.status == 200)
        raw = r.read(65537)
        _need(len(raw) <= 65536)
        return json.loads(raw)


def _refresh_same_scope(c, request):
    # Match actual V1 diagnostic's exact normalized same-scope gate,
    # not the older strict case-dependent raw token_type check.
    body = urllib.parse.urlencode({"client_id":c["client_id"],
        "client_secret":c["client_secret"], "refresh_token":c["refresh_token"],
        "grant_type":"refresh_token"}).encode()
    result = request(body)
    token = result.get("access_token")
    _need(isinstance(token,str) and 0<len(token)<8192
          and not any(ord(x)<32 for x in token)
          and type(result.get("expires_in")) is int and result["expires_in"]>=60
          and isinstance(result.get("token_type"),str) and result["token_type"].lower()=="bearer"
          and type(result.get("scope")) is str and result["scope"].split()==[p.SCOPE])
    return token


def _transport(token):
    def send(method, path, body=None, ctype=None):
        # Invoked only behind exact-route guard; no proxies/redirect.
        _need(method == "GET" and body is None and ctype is None)
        _need(isinstance(token, str) and token and not any(ord(x) < 32 for x in token))
        q = urllib.request.Request(d.ROOT + path, method="GET", headers={
            "Accept": "application/json", "Authorization": "Bearer " + token})
        with urllib.request.build_opener(urllib.request.ProxyHandler({}), d.NoRedirect()).open(q, timeout=20) as r:
            raw = r.read(d.MAX + 1)
            _need(len(raw) <= d.MAX)
            return r.status, raw
    return send


def run(env, *, token_request=None, drive_request=None, clock=monotonic):
    """Validates every pin before OAuth. Only exact folder and pinned V2 GETs."""
    stage = "HOST_AUTHORIZATION"
    try:
        _runner_guard(env)
        stage = "LOCAL_SECRET_PINS"
        c, pin, obs = _validated(env)
        start = clock()
        stage = "OAUTH_REFRESH_SAME_SCOPE"
        token = _refresh_same_scope(c, token_request or _oauth_request)
        folder, slot = c["folder_id"], pin["slot"]
        base = "/drive/v3/files/"
        fields = "?fields=" + urllib.parse.quote(d.FIELDS, safe=",")
        permissions = "/permissions?fields=nextPageToken,permissions(type,role,deleted)&pageSize=100"
        child_fields="?fields="+urllib.parse.quote(d.CHILD_FIELDS,safe=",")
        allowed = {base + folder + fields, base + folder + permissions,
                   base + slot + child_fields, base + slot + permissions, base + slot + "?alt=media"}
        transport = drive_request or _transport(token)
        def deadline():
            _need(0 <= clock()-start <=60)
        def request(method, path, body=None, ctype=None):
            _need(method == "GET" and path in allowed and body is None and ctype is None)
            deadline();r=transport(method, path, body, ctype);deadline()
            return r
        stage = "PINNED_V2_METADATA_MEDIA_VERSION"
        def confirm(recovered):
            _need(d.canonical(recovered) == d.canonical(obs))
            return "INDEPENDENT_EXACT_OBSERVATION"
        # A pinned child ACL is inspected separately, without listing.
        status,body=request("GET",base+slot+permissions)
        _need(status==200 and len(body)<=d.MAX)
        acl=json.loads(body)
        rows=acl.get("permissions")
        _need(type(rows)is list and len(rows)==1 and not acl.get("nextPageToken")
              and rows[0].get("role")=="owner" and rows[0].get("type")=="user"
              and rows[0].get("deleted") is not True)
        result = v.recover(d.Drive(lambda: token, folder, request), pin,
                           authorized=True, record_observation=confirm,clock=clock,check=deadline)
        elapsed = clock() - start
        stage = "CURRENT_READBACK_60S"
        _need(0 <= elapsed <= 60 and result.get("byte_exact") is True
              and result.get("version_verified") is True
              and result.get("recovery_receipt_status") == "INDEPENDENT_EXACT_OBSERVATION")
        return 0, _proof("V2_HOSTED_INDEPENDENT_READBACK_OK",
                         byte_exact=True, version_verified=True,
                         private_pin_and_observation_hash_verified=True,
                         current_read_within_60s=True,
                         elapsed_seconds=round(elapsed, 6))
    except Exception:
        return 3, _proof("V2_HOSTED_READBACK_BLOCKED_OR_UNKNOWN", stage=stage)


def main():
    env = dict(os.environ)
    for name in SECRETS:
        os.environ.pop(name, None)
    rc, result = run(env)
    print(json.dumps(result, sort_keys=True))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
