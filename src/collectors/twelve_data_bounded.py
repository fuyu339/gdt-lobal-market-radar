"""Twelve Data request planning and source-specific QA (no client or credential).

Provider access, licence and data qualification are separate gates. This code
does not register, authenticate or transmit anything. UTC cut and source clocks
are conservative to avoid accessing locked observations or falsely granting NY17.
"""
from dataclasses import dataclass
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal, InvalidOperation

CORE=("EUR/USD","GBP/USD","USD/JPY","AUD/USD","EUR/GBP")
METADATA_SYMBOLS=CORE+("XAU/USD",)
ENDPOINT="https://api.twelvedata.com"
ROW_LIMIT=5000
CUT=datetime(2022,1,1,tzinfo=timezone.utc)
PERIOD={"1h":timedelta(hours=1),"4h":timedelta(hours=4)}
@dataclass(frozen=True)
class Window:
    symbol:str
    interval:str
    start_date:str
    end_date:str
    timezone:str|None
    def parameters(self):
        x={"symbol":self.symbol,"interval":self.interval,"start_date":self.start_date,
           "end_date":self.end_date,"outputsize":ROW_LIMIT}
        if self.timezone:x["timezone"]=self.timezone
        return x

def metadata_preflight():
    """No current quote, latest price or output data in these proposals."""
    return ([{"path":"/symbol_search","params":{"symbol":x,"show_plan":"true"}} for x in METADATA_SYMBOLS]+
            [{"path":"/earliest_timestamp","params":{"symbol":x,"interval":i}}
             for x in METADATA_SYMBOLS for i in ("1day","1h","4h")])

def windows(symbol,interval):
    """Conservative prospective QA windows, not a formal research data grant.

    XAU/USD requires separately verified entitlement before a price request,
    so even this static Basic request planner emits no gold price window.
    No implicit end date, relative period, arbitrary user dates or unbounded
    history. Native daily bars have an exchange-local date, not a NY17 close.
    """
    if symbol not in CORE:raise ValueError("BASIC_HISTORICAL_SYMBOL_NOT_VERIFIED_FOR_PLAN")
    if interval=="1day":
        # Reserve the final native label pending source close/availability QA.
        # This does not modify the frozen eligible dataset or imply a holiday.
        first,last=date(2010,1,1),date(2021,12,30)
        result=[]
        while first<=last:
            end=min(first+timedelta(days=ROW_LIMIT-1),last)
            result.append(Window(symbol,interval,str(first),str(end),None))
            first=end+timedelta(days=1)
        return tuple(result)
    if interval not in PERIOD:raise ValueError("INTERVAL_NOT_ALLOWED")
    start=datetime(2019,9,20,tzinfo=timezone.utc);delta=PERIOD[interval]
    latest_start=CUT-delta-timedelta(seconds=1)
    result=[]
    fmt="%Y-%m-%d %H:%M:%S"
    while start<=latest_start:
        end=min(start+ROW_LIMIT*delta-timedelta(seconds=1),latest_start)
        result.append(Window(symbol,interval,start.strftime(fmt),end.strftime(fmt),"UTC"))
        start=end+timedelta(seconds=1)
    return tuple(result)

def qa_response(response,window):
    """Read only an already-authorized, explicitly requested response.

    Verify scope and *all timestamps first*, then OHLC. A valid geometry
    receipt is not a complete calendar, release/vintage, quote-side or
    formal strategy receipt. No synthetic fill/price adjustments here.
    """
    if window not in windows(window.symbol,window.interval):raise ValueError("UNREGISTERED_WINDOW")
    m=response.get("meta",{});v=response.get("values")
    if (response.get("status")!="ok" or m.get("symbol")!=window.symbol
        or m.get("interval")!=window.interval or not isinstance(v,list) or not 0<len(v)<=ROW_LIMIT):
        raise ValueError("SOURCE_METADATA_OR_ROW_COUNT_INVALID")
    stamps=[]
    for row in v:
        raw=row["datetime"]
        if window.interval=="1day":
            day=date.fromisoformat(raw)
            if day.isoformat()!=raw or not date.fromisoformat(window.start_date)<=day<=date.fromisoformat(window.end_date):
                raise ValueError("DAILY_DATE_OUTSIDE_PROSPECTIVE_QA_WINDOW")
            # No known vendor clock supplied as a formal closing proof;
            # conservative upper day bound was fixed before data access.
            stamps.append(day)
        else:
            fmt="%Y-%m-%d %H:%M:%S"
            stamp=datetime.strptime(raw,fmt).replace(tzinfo=timezone.utc)
            begin=datetime.strptime(window.start_date,fmt).replace(tzinfo=timezone.utc)
            end=datetime.strptime(window.end_date,fmt).replace(tzinfo=timezone.utc)
            if stamp.strftime(fmt)!=raw or not begin<=stamp<=end or stamp+PERIOD[window.interval]>=CUT:
                raise ValueError("INTRADAY_TIMESTAMP_OUTSIDE_PROSPECTIVE_QA_WINDOW")
            stamps.append(stamp)
    if len(set(stamps))!=len(stamps):raise ValueError("DUPLICATE_OR_CONFLICTING_TIMESTAMP")
    for row in v:
        try:o,h,l,c=(Decimal(str(row[k])) for k in ("open","high","low","close"))
        except (InvalidOperation,KeyError,TypeError,ValueError):raise ValueError("OHLC_ABSENT_OR_NONNUMERIC")
        if not all(x.is_finite() and x>0 for x in (o,h,l,c)) or not (l<=min(o,c)<=max(o,c)<=h):
            raise ValueError("OHLC_ENVELOPE_INVALID")
    return {"status":"BOUNDED_GEOMETRY_QA_ONLY","row_count":len(stamps),
        "first":str(min(stamps)),"last":str(max(stamps)),
        "quote":"SINGLE_SOURCE_COMPOSITE_OHLC_NOT_VERIFIED_BID_ASK",
        "timezone_metadata":m.get("exchange_timezone"),"calendar":"UNKNOWN",
        "data_actual_known_at":"UNKNOWN","formal_OHLC":False,"formal_research":False,
        "actual_fill":"NOT_RUN","actual_cost":"NOT_RUN","M5":"LOCKED"}
