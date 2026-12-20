"""Shared rules, dates and parsing for the talk-to-a-human skill.

The rules are California Business and Professions Code sections 22625-22629 (AB 1609, Stats. 2026 ch. 733),
in effect from January 1, 2027. Checked against the chaptered bill text on the date in CHECKED.
Python 3.9+ standard library only.
"""
import datetime as dt
import json
import os
import re
import sys

CHECKED = "2026-12-19"
EFFECTIVE = dt.date(2027, 1, 1)
LAW = "California Business and Professions Code sections 22625-22629 (AB 1609)"
LAW_SHORT = "Cal. Bus. & Prof. Code 22627"
BILL_URL = "https://leginfo.legislature.ca.gov/faces/billTextClient.xhtml?bill_id=202520260AB1609"
AG_COMPLAINT_URL = "https://oag.ca.gov/contact/consumer-complaint-against-business-or-company"
AG_PHONE = "1-800-952-5225"

CONNECT_LIMIT_MIN = 15      # 22627(b)(1)(A)
HOLD_LIMIT_MIN = 15         # 22627(c), any one hold after connection
TOTAL_HOLD_LIMIT_MIN = 60   # 22627(c), cumulative hold, wait and escalation queues
REVENUE_THRESHOLD = 500_000_000  # 22625(g), gross annual revenue nationally

HERE = os.path.dirname(os.path.abspath(__file__))
REFS = os.path.join(os.path.dirname(HERE), "references")

# Channels. Email, web forms and voicemail don't start the 15-minute clock (22627(e)(1)).
LIVE_CHANNELS = {"phone", "chat", "app", "social", "text", "in-person"}
NO_CLOCK_CHANNELS = {"email", "form", "voicemail"}
CHANNEL_ALIASES = {
    "call": "phone", "telephone": "phone", "ivr": "phone", "voice": "phone",
    "livechat": "chat", "live-chat": "chat", "chatbot": "chat", "bot": "chat", "web-chat": "chat", "webchat": "chat",
    "sms": "text", "messaging": "text", "dm": "social", "twitter": "social", "x": "social", "facebook": "social",
    "e-mail": "email", "mail": "email", "contact-form": "form", "web-form": "form", "webform": "form",
    "ticket": "form", "vm": "voicemail",
}


def norm_channel(value):
    v = (value or "").strip().lower().replace(" ", "-")
    v = CHANNEL_ALIASES.get(v, v)
    if v in LIVE_CHANNELS or v in NO_CLOCK_CHANNELS:
        return v
    return v or "unknown"


# ---------------------------------------------------------------- holidays and business days

def _nth_weekday(year, month, weekday, n):
    d = dt.date(year, month, 1)
    d += dt.timedelta(days=(weekday - d.weekday()) % 7)
    return d + dt.timedelta(weeks=n - 1)


def _last_weekday(year, month, weekday):
    d = dt.date(year, month + 1, 1) - dt.timedelta(days=1) if month < 12 else dt.date(year, 12, 31)
    return d - dt.timedelta(days=(d.weekday() - weekday) % 7)


def _observed(d):
    if d.weekday() == 5:
        return d - dt.timedelta(days=1)
    if d.weekday() == 6:
        return d + dt.timedelta(days=1)
    return d


def _observed_ca(d):
    # California-only holidays: a Sunday moves to Monday; a Saturday isn't moved.
    return d + dt.timedelta(days=1) if d.weekday() == 6 else d


def holidays(year):
    """State (California) and federal holidays, with weekend observance. 22625(i) excludes 'state or federal
    holidays' from regular business hours; the statute doesn't list them, so this is the usual set."""
    h = {
        _observed(dt.date(year, 1, 1)): "New Year's Day",
        _nth_weekday(year, 1, 0, 3): "Martin Luther King Jr. Day",
        _observed_ca(dt.date(year, 2, 12)): "Lincoln's Birthday (CA)",
        _nth_weekday(year, 2, 0, 3): "Presidents' Day",
        _observed_ca(dt.date(year, 3, 31)): "Cesar Chavez Day (CA)",
        _last_weekday(year, 5, 0): "Memorial Day",
        _observed(dt.date(year, 6, 19)): "Juneteenth",
        _observed(dt.date(year, 7, 4)): "Independence Day",
        _nth_weekday(year, 9, 0, 1): "Labor Day",
        _nth_weekday(year, 9, 4, 4): "Native American Day (CA)",
        _nth_weekday(year, 10, 0, 2): "Indigenous Peoples' / Columbus Day",
        _observed(dt.date(year, 11, 11)): "Veterans Day",
        _nth_weekday(year, 11, 3, 4): "Thanksgiving",
        _nth_weekday(year, 11, 3, 4) + dt.timedelta(days=1): "Day after Thanksgiving (CA)",
        _observed(dt.date(year, 12, 25)): "Christmas Day",
    }
    return h


def holiday_name(d):
    # Jan 1 on a Saturday is observed on Dec 31 of the year before.
    return holidays(d.year).get(d) or holidays(d.year + 1).get(d)


def is_business_day(d):
    return d.weekday() < 5 and holiday_name(d) is None


def next_business_day_end(start):
    """Latest time that is 'within one business day' of start: the end of the next business day after the
    request's day. The statute doesn't define a business day; this is the reading that gives the customer the
    least, so a later appointment is a clear miss."""
    d = start.date() + dt.timedelta(days=1)
    while not is_business_day(d):
        d += dt.timedelta(days=1)
    return dt.datetime.combine(d, dt.time(23, 59, 59))


# ---------------------------------------------------------------- time parsing

_TIME_RE = re.compile(r"^(\d{1,2})(?::(\d{2}))?(?::(\d{2}))?\s*([ap]\.?m\.?)?$", re.I)


def parse_time_of_day(text):
    m = _TIME_RE.match(text.strip())
    if not m:
        return None
    h, mi, s, ap = int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0), m.group(4)
    if ap:
        ap = ap.lower().replace(".", "")
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if ap == "pm" else 0)
    elif m.group(2) is None:
        return None
    if h > 23 or mi > 59 or s > 59:
        return None
    return dt.time(h, mi, s)


_DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%b %d %Y", "%B %d %Y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y"]


def parse_date(text):
    t = text.strip().rstrip(",")
    for f in _DATE_FORMATS:
        try:
            return dt.datetime.strptime(t, f).date()
        except ValueError:
            pass
    return None


def parse_when(text, default_date=None):
    """Parse '2027-01-05 09:14', '2027-01-05T09:14:30', '1/5/2027 9:14 AM', or a bare time with default_date."""
    if text is None:
        return None
    t = str(text).strip()
    if not t:
        return None
    t = t.replace("T", " ").rstrip("Z")
    t = re.sub(r"[+-]\d{2}:?\d{2}$", "", t).strip()
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return dt.datetime.strptime(t, f)
        except ValueError:
            pass
    # date + time with spaces, e.g. "1/5/2027 9:14 AM" or "Jan 5, 2027 9:14 am"
    m = re.match(r"^(.*?\d{2,4}),?\s+(\d{1,2}(?::\d{2}){0,2}\s*(?:[ap]\.?m\.?)?)$", t, re.I)
    if m:
        d, tm = parse_date(m.group(1)), parse_time_of_day(m.group(2))
        if d and tm:
            return dt.datetime.combine(d, tm)
    tm = parse_time_of_day(t)
    if tm and default_date:
        return dt.datetime.combine(default_date, tm)
    d = parse_date(t)
    if d:
        return dt.datetime.combine(d, dt.time(0, 0))
    return None


def day_end_text(ts):
    return "end of %s, %s" % (ts.strftime("%A"), ts.strftime("%Y-%m-%d"))


def fmt(ts):
    if ts is None:
        return ""
    return ts.strftime("%Y-%m-%d %H:%M") + ("" if ts.second == 0 else ":%02d" % ts.second)


def fmt_minutes(minutes):
    minutes = round(minutes, 1)
    if minutes < 60:
        return ("%g min" % minutes)
    h, m = divmod(int(round(minutes)), 60)
    return "%d h %02d min" % (h, m)


# ---------------------------------------------------------------- business hours

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def parse_hours(spec):
    """'Mon-Fri 08:00-18:00; Sat 09:00-13:00' -> {weekday: (start, end)}. None if spec is empty."""
    if not spec:
        return None
    out = {}
    for part in re.split(r"[;,]", spec):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^([A-Za-z]{3})[a-z]*(?:\s*-\s*([A-Za-z]{3})[a-z]*)?\s+(.+?)\s*-\s*(.+)$", part)
        if not m:
            raise ValueError("can't read business hours %r (use like 'Mon-Fri 08:00-18:00; Sat 09:00-13:00')" % part)
        a, b = m.group(1).lower(), (m.group(2) or m.group(1)).lower()
        if a not in DAYS or b not in DAYS:
            raise ValueError("unknown day in %r" % part)
        start, end = parse_time_of_day(m.group(3)), parse_time_of_day(m.group(4))
        if start is None or end is None:
            raise ValueError("can't read the times in %r" % part)
        i, j = DAYS.index(a), DAYS.index(b)
        rng = range(i, j + 1) if i <= j else list(range(i, 7)) + list(range(0, j + 1))
        for k in rng:
            out[k] = (start, end)
    return out


def in_hours(ts, hours):
    """True / False if hours are known, None if not. Holidays are outside regular business hours (22625(i)).
    An end at or before the start ('8am-12am', '18:00-02:00') runs past midnight."""
    if holiday_name(ts.date()):
        return False
    if hours is None:
        return None
    t = ts.time()
    span = hours.get(ts.weekday())
    if span and span[0] < span[1] and span[0] <= t <= span[1]:
        return True
    if span and span[1] <= span[0] and t >= span[0]:
        return True
    prev = hours.get((ts.weekday() - 1) % 7)   # yesterday's overnight span
    if prev and prev[1] <= prev[0] and t <= prev[1] and prev[1] != dt.time(0, 0):
        return True
    return False


# ---------------------------------------------------------------- companies

def load_companies():
    import companies   # plain Python data, so it also loads where only .py files ship
    return companies.COMPANIES


def _key(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower().replace("&", "and"))


_GENERIC = re.compile(r"\b(inc|incorporated|corp|corporation|co|company|llc|ltd|plc|the|us|usa|customer|service|"
                      r"services|support|care|billing|account|app|online|help|team)\b\.?", re.I)


def find_company(name):
    """Exact (normalized) match on the name or an alias, after dropping words like Inc, customer service or billing.
    Never guesses: anything else returns (None, candidates), where candidates contain the query. A longer name that
    merely starts with a known one (Delta Dental vs Delta) is not a match."""
    k = _key(name)
    if not k:
        return None, []
    k2 = _key(_GENERIC.sub(" ", name or "")) or k
    comps = load_companies()
    for c in comps:
        keys = [_key(c["name"])] + [_key(a) for a in c.get("aliases", [])]
        if k in keys or k2 in keys:
            return c, []
    hits = [c for c in comps if len(k2) >= 4 and any(k2 in x for x in [_key(c["name"])] + [_key(a) for a in c.get("aliases", [])])]
    return None, hits


# ---------------------------------------------------------------- output helpers

def md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in r) + " |")
    return "\n".join(out)


def emit(obj, as_json, markdown):
    if as_json:
        print(json.dumps(obj, indent=2, default=str))
    else:
        print(markdown)


def die(msg, code=2):
    print("error: " + msg, file=sys.stderr)
    sys.exit(code)


DISCLAIMER = ("Not legal advice. This reads the words of California Business and Professions Code 22625-22629 "
              "(AB 1609, checked %s). Only public prosecutors can enforce it; it gives customers no right to sue." % CHECKED)
