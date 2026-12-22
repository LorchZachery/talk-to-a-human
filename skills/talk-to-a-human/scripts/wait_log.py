#!/usr/bin/env python3
"""Log a customer service wait and check it against California's AB 1609 time limits.

Commands:
  add EVENT        append a timestamped event to the log (default human-wait-log.csv), now or --at TIME
  report LOG       check a log: time to reach a person (15 min), callback window (1 business day),
                   holds after connection (15 min each, 60 min total), bot claims, refused requests
  from-transcript  turn a saved chat transcript with timestamps into a log you can check and fix

Events:
  start            you contacted the company (give --channel phone/chat/app/email/form/...)
  request          you asked for a human agent (the 15-minute clock starts here)
  connected        a human agent joined or answered
  hold / resume    put on hold after connection / the agent came back
  transfer         sent to another queue (counts as waiting until the next 'connected')
  appointment      they gave a specific callback time (--appointment "YYYY-MM-DD HH:MM")
  vague_callback   they promised a callback with no specific time
  callback         the agent called you back (counts as connected)
  missed           the appointment time passed and nobody called
  bot_claimed_human  a bot said it was a person
  no_human_option  the system wouldn't let you ask for a person
  disconnected     the call or chat dropped
  end              you hung up or the chat ended

Examples:
  wait_log.py add start --channel chat
  wait_log.py add request
  wait_log.py add connected --at "2027-01-05 09:41"
  wait_log.py report human-wait-log.csv --hours "Mon-Fri 08:00-20:00"
  wait_log.py from-transcript chat.txt --date 2027-01-05 --out human-wait-log.csv
Not legal advice. Times are your local (California) time.
"""
import argparse
import csv
import datetime as dt
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import humanlib as H  # noqa: E402

EVENTS = ["start", "request", "connected", "hold", "resume", "transfer", "appointment", "vague_callback",
          "callback", "missed", "bot_claimed_human", "no_human_option", "disconnected", "end"]
EVENT_ALIASES = {
    "asked": "request", "ask": "request", "requested": "request", "human": "request", "agent": "request",
    "joined": "connected", "connect": "connected", "answered": "connected", "person": "connected",
    "on_hold": "hold", "on-hold": "hold", "held": "hold", "back": "resume", "unhold": "resume", "off_hold": "resume",
    "transferred": "transfer", "escalated": "transfer", "escalation": "transfer",
    "appt": "appointment", "scheduled": "appointment", "callback_scheduled": "appointment",
    "called_back": "callback", "no_show": "missed", "no-show": "missed",
    "bot_said_human": "bot_claimed_human", "refused": "no_human_option", "no_option": "no_human_option",
    "dropped": "disconnected", "hung_up": "end", "hangup": "end", "closed": "end", "contact": "start",
}
FIELDS = ["time", "event", "channel", "note", "appointment"]
DEFAULT_LOG = "human-wait-log.csv"


def norm_event(e):
    e = (e or "").strip().lower().replace(" ", "_")
    e = EVENT_ALIASES.get(e, e)
    return e if e in EVENTS else None


# ---------------------------------------------------------------- reading and writing

def read_text(path):
    """UTF-8 (with or without BOM), UTF-16 (Excel 'Unicode text'), else Windows-1252 (Excel on Windows)."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        H.die("no file at %s" % path)
    except IsADirectoryError:
        H.die("%s is a folder, not a file" % path)
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def read_log(path):
    """Read a log CSV. Returns (events, problems). Events are sorted by time; ties keep file order."""
    events, problems = [], []
    text = read_text(path)
    with io.StringIO(text) as f:
        sample = f.read(4096)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        head = sample.splitlines()[0] if sample else ""
        if getattr(dialect, "delimiter", ",") not in head:
            # the sniffer guesses wrong on short logs with ragged rows: go by the header line
            best = max(",;\t", key=head.count)
            dialect = type("D", (csv.excel,), {"delimiter": best if head.count(best) else ","})
        reader = csv.DictReader(f, dialect=dialect)
        if not reader.fieldnames:
            return [], ["the log is empty"]
        cols = {(c or "").strip().lower(): c for c in reader.fieldnames}
        tcol = (cols.get("time") or cols.get("timestamp") or cols.get("when") or cols.get("datetime")
                or cols.get("date/time") or cols.get("date time") or cols.get("date_time"))
        dcol = cols.get("date") if tcol and tcol != cols.get("date") else None
        ecol = cols.get("event") or cols.get("what") or cols.get("type")
        if not tcol or not ecol:
            return [], ["need 'time' and 'event' columns; found: %s" % ", ".join(reader.fieldnames)]
        last_date = last_time = None
        for i, r in enumerate(reader, start=2):
            raw_t, raw_e = (r.get(tcol) or "").strip(), (r.get(ecol) or "").strip()
            if dcol and (r.get(dcol) or "").strip() and raw_t:
                raw_t = "%s %s" % (r[dcol].strip(), raw_t)
            if not raw_t and not raw_e:
                continue
            t = H.parse_when(raw_t, last_date)
            if t is not None and last_time is not None and t < last_time and H.parse_time_of_day(raw_t):
                # a bare time earlier than the last one: the wait went past midnight
                t += dt.timedelta(days=1)
            ev = norm_event(raw_e)
            if t is None:
                problems.append("line %d: can't read time %r" % (i, raw_t))
                continue
            if ev is None:
                problems.append("line %d: unknown event %r (use one of: %s)" % (i, raw_e, ", ".join(EVENTS)))
                continue
            last_date, last_time = t.date(), t
            appt = None
            if r.get(cols.get("appointment", ""), None):
                appt = H.parse_when(r[cols["appointment"]], t.date())
                if appt is None:
                    problems.append("line %d: can't read appointment time %r" % (i, r[cols["appointment"]]))
            events.append({"time": t, "event": ev, "channel": H.norm_channel(r.get(cols.get("channel", ""), "") or "") if r.get(cols.get("channel", ""), "") else "",
                           "note": (r.get(cols.get("note", ""), "") or "").strip(), "appointment": appt, "line": i})
    events.sort(key=lambda e: (e["time"], e["line"]))
    return events, problems


def append_event(path, event, at=None, channel="", note="", appointment=None):
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    delim, lead = ",", ""
    if not new:
        text = read_text(path)
        first = text.splitlines()[0] if text.strip() else ""
        if first.count(";") > first.count(","):
            delim = ";"  # keep a log saved by Excel in a semicolon locale readable
        if not text.endswith(("\n", "\r")):
            lead = "\r\n" if "\r\n" in text else "\n"  # no final line break: don't glue rows together
    with open(path, "a", newline="", encoding="utf-8") as f:
        f.write(lead)
        w = csv.writer(f, delimiter=delim)
        if new:
            w.writerow(FIELDS)
        w.writerow([H.fmt(at) if at.second == 0 else at.strftime("%Y-%m-%d %H:%M:%S"), event, channel or "", note or "",
                    H.fmt(appointment) if appointment else ""])


# ---------------------------------------------------------------- analysis

def minutes(a, b):
    return (b - a).total_seconds() / 60.0


def analyze(events, hours=None, now=None):
    """Check a list of events against 22626 and 22627. Returns a dict with episodes, holds, findings."""
    findings, notes = [], []
    if not events:
        return {"episodes": [], "holds": [], "findings": [], "notes": ["no events"], "first_request": None}
    end_time = now or events[-1]["time"]
    channel = next((e["channel"] for e in events if e["channel"]), "")
    pharmacy = False

    def find(sev, rule, text, cite, at=None):
        findings.append({"severity": sev, "rule": rule, "text": text, "cite": cite, "at": H.fmt(at) if at else ""})

    # walk the events as a little state machine
    state = "idle"          # idle -> waiting (asked, not yet connected) -> connected -> holding -> connected ...
    episodes, holds = [], []
    ep = None
    hold_start = None
    total_hold = 0.0
    contact = 1
    totals = {}            # contact number -> hold minutes (holds from separate calls are never added together)
    prev_t = None
    ended_contact = False

    def add_hold(start, end, kind):
        m = minutes(start, end)
        holds.append({"start": start, "end": end, "minutes": m, "kind": kind, "contact": contact})
        totals[contact] = totals.get(contact, 0.0) + m

    for e in events:
        ev, t = e["event"], e["time"]
        if e["channel"]:
            channel = e["channel"]
        if ev == "start":
            if state != "idle":
                # a new contact with no end logged for the last one: close it at its last event
                if state == "waiting":
                    ep["ended"] = prev_t
                    ep["closed_by"] = "no end logged"
                elif state == "holding" and hold_start is not None:
                    add_hold(hold_start, prev_t, "hold (no end logged)")
                    hold_start = None
                notes.append("No end was logged for the contact before %s; it was closed at its last event (%s)."
                             % (H.fmt(t), H.fmt(prev_t)))
                state = "idle"
        if (ev == "start" or ended_contact) and prev_t is not None and holds and holds[-1]["contact"] == contact:
            contact += 1
        ended_contact = False
        if ev == "request" and state in ("idle", "waiting"):
            if state == "idle":
                ep = {"asked": t, "channel": channel, "connected": None, "appointment": None, "vague": False,
                      "missed": False, "closed_by": None, "requests": 1}
                episodes.append(ep)
                state = "waiting"
            else:
                ep["requests"] += 1
        elif ev in ("connected", "callback"):
            if state == "waiting":
                ep["connected"] = t
                ep["closed_by"] = ev
            elif state == "holding" and hold_start is not None:
                add_hold(hold_start, t, "transfer/hold")
                hold_start = None
            elif state == "idle" and ev == "callback" and ep is not None and ep.get("appointment"):
                late = minutes(ep["appointment"], t)
                ep["callback_at"] = t
                if late > H.CONNECT_LIMIT_MIN:
                    find("check", "appointment kept",
                         "The callback came at %s, %s after the appointment time (%s)."
                         % (H.fmt(t), H.fmt_minutes(late), H.fmt(ep["appointment"])), "22627(b)(1)(B)", t)
            state = "connected"
        elif ev in ("hold", "transfer"):
            if state == "connected":
                hold_start = t
                state = "holding"
        elif ev == "resume":
            if state == "holding" and hold_start is not None:
                add_hold(hold_start, t, "hold")
                hold_start = None
                state = "connected"
        elif ev == "appointment":
            if ep is not None:
                ep["appointment"] = e["appointment"]
                ep["appointment_given_at"] = t
                if e["appointment"] is None:
                    ep["vague"] = True
            if state == "waiting":
                ep["closed_by"] = "appointment"
                if e["appointment"] is None:
                    ep["ended"] = t  # no time given: the wait for a person ended here, not at the last event
                state = "idle"
        elif ev == "vague_callback":
            if ep is not None:
                ep["vague"] = True
                ep["vague_note"] = e["note"]
            if state == "waiting":
                ep["closed_by"] = "vague_callback"
                ep["ended"] = t
                state = "idle"
        elif ev == "missed":
            if ep is not None:
                ep["missed"] = True
                if ep.get("appointment"):
                    find("possible violation", "appointment kept",
                         "Nobody called at the appointment time (%s)." % H.fmt(ep["appointment"]), "22627(b)(1)(B)", t)
                else:
                    notes.append("Nobody called back as promised (%s). With no specific appointment time, the issue is "
                                 "the missing appointment, not a missed one." % H.fmt(t))
        elif ev == "bot_claimed_human":
            find("possible violation", "bot pretending to be human",
                 "A chatbot said it was a person%s." % (": " + e["note"] if e["note"] else ""), "22626(a)", t)
        elif ev == "no_human_option":
            find("possible violation", "way to ask for a person",
                 "No way to ask for a person on this channel%s." % (": " + e["note"] if e["note"] else ""), "22627(a)", t)
        elif ev in ("disconnected", "end"):
            if state == "waiting":
                ep["ended"] = t
                ep["closed_by"] = ev
                state = "idle"
            elif state == "holding" and hold_start is not None:
                add_hold(hold_start, t, "hold (ended)")
                hold_start = None
                state = "idle"
            else:
                state = "idle"
            ended_contact = True
        if "pharmac" in (e["note"] or "").lower():
            pharmacy = True
        prev_t = t

    # anything still open at the end
    if state == "waiting":
        ep["ended"] = end_time
        ep["closed_by"] = "still waiting"
    if state == "holding" and hold_start is not None:
        add_hold(hold_start, end_time, "hold (still on hold)")
    total_hold = max(totals.values()) if totals else 0.0

    # judge each episode
    for i, ep in enumerate(episodes, 1):
        asked = ep["asked"]
        ch = ep["channel"] or "unknown"
        label = "Request %d (%s, %s)" % (i, H.fmt(asked), ch)
        if ch in H.NO_CLOCK_CHANNELS:
            ep["result"] = "no 15-minute duty on %s" % ch
            notes.append("%s: email, web forms and voicemail don't start the 15-minute clock (22627(e)(1))." % label)
            continue
        ih = H.in_hours(asked, hours)
        hol = H.holiday_name(asked.date())
        if ih is False:
            ep["result"] = "outside business hours"
            notes.append("%s was outside the company's regular business hours%s. The duty to "
                         "offer a person applies during regular business hours, which exclude holidays (22625(i), 22627(a))." % (label, " (%s)" % hol if hol else ""))
            continue
        if ih is None and (asked.weekday() >= 5 or not dt.time(8, 0) <= asked.time() <= dt.time(20, 0)):
            notes.append("%s was %s. The duty applies during the company's regular business hours; give --hours "
                         "if you know them." % (label, "on a weekend" if asked.weekday() >= 5 else "early or late in the day"))
        if ep["connected"]:
            w = minutes(asked, ep["connected"])
            ep["wait_minutes"] = round(w, 1)
            if w > H.CONNECT_LIMIT_MIN and not ep.get("appointment"):
                ep["result"] = "connected after %s" % H.fmt_minutes(w)
                find("possible violation", "reach a person in 15 minutes",
                     "%s: a person joined after %s, more than 15 minutes, and no appointment was offered first."
                     % (label, H.fmt_minutes(w)), "22627(b)(1)(A)", asked)
            else:
                ep["result"] = "connected in %s" % H.fmt_minutes(w)
        elif ep.get("appointment"):
            limit = H.next_business_day_end(asked)
            ep["appointment_deadline"] = H.day_end_text(limit)
            if ep["appointment"] > limit:
                ep["result"] = "appointment too late"
                find("possible violation", "appointment within one business day",
                     "%s: the callback was set for %s, after the end of the next business day (%s)."
                     % (label, H.fmt(ep["appointment"]), H.day_end_text(limit)), "22627(b)(1)(B)", asked)
            else:
                ep["result"] = "appointment for %s" % H.fmt(ep["appointment"])
            given = ep.get("appointment_given_at")
            if given and minutes(asked, given) > H.CONNECT_LIMIT_MIN:
                notes.append("%s: the appointment was only offered after %s of waiting." % (label, H.fmt_minutes(minutes(asked, given))))
        else:
            w = minutes(asked, ep.get("ended") or end_time)
            ep["wait_minutes"] = round(w, 1)
            how = {"still waiting": "still waiting", "vague_callback": "only a vague callback promise",
                   "disconnected": "the call or chat dropped", "end": "you gave up"}.get(ep["closed_by"], ep["closed_by"])
            ep["result"] = "no person after %s (%s)" % (H.fmt_minutes(w), how)
            if w > H.CONNECT_LIMIT_MIN:
                find("possible violation", "reach a person in 15 minutes",
                     "%s: no person after %s (%s), and no specific appointment time was offered."
                     % (label, H.fmt_minutes(w), how), "22627(b)(1)", asked)
            elif ep["closed_by"] == "vague_callback":
                find("possible violation", "specific appointment time",
                     "%s: no person was connected, and they promised a callback with no specific time%s. The law "
                     "asks for a person within 15 minutes or a specific appointment time within one business day."
                     % (label, ep.get("vague_note") and " (%s)" % ep["vague_note"] or ""), "22627(b)(1)", asked)
            else:
                notes.append("%s: %s after %s; under 15 minutes, so no finding." % (label, how, H.fmt_minutes(w)))
        if ep.get("vague") and ep.get("closed_by") != "vague_callback" and not ep.get("appointment"):
            notes.append("%s: a vague callback promise isn't a specific appointment time." % label)

    for h in holds:
        if h["minutes"] > H.HOLD_LIMIT_MIN:
            find("possible violation", "hold over 15 minutes",
                 "Hold from %s to %s lasted %s after you were connected (limit 15 minutes at a time)."
                 % (H.fmt(h["start"]), H.fmt(h["end"]), H.fmt_minutes(h["minutes"])), "22627(c)", h["start"])
    for c, tot in sorted(totals.items()):
        if tot > H.TOTAL_HOLD_LIMIT_MIN:
            first_hold = next(h["start"] for h in holds if h["contact"] == c)
            find("possible violation", "total hold over 1 hour",
                 "Holds and transfer queues after connection on the contact starting %s add up to %s (limit 1 hour "
                 "total)." % (H.fmt(first_hold), H.fmt_minutes(tot)), "22627(c)", first_hold)
    if pharmacy:
        notes.append("Pharmacies under 16 CCR 1707.2 can meet the rule by returning a call within one business hour (22627(b)(2)).")
    first = episodes[0]["asked"] if episodes else None
    if not episodes:
        notes.append("No 'request' event: log the moment you asked for a person, or the 15-minute check can't run.")
    if first and first.date() < H.EFFECTIVE:
        notes.append("These events are before January 1, 2027, when the law starts. Findings show what would be a "
                     "problem once it's in effect.")
        for f in findings:
            if f["severity"] == "possible violation":
                f["severity"] = "would be a possible violation from 2027"
    return {"episodes": [{k: (H.fmt(v) if isinstance(v, dt.datetime) else v) for k, v in ep.items()} for ep in episodes],
            "holds": [{"start": H.fmt(h["start"]), "end": H.fmt(h["end"]), "minutes": round(h["minutes"], 1), "kind": h["kind"],
                       "contact": h["contact"]} for h in holds],
            "hold_totals": {str(c): round(v, 1) for c, v in sorted(totals.items())},
            "total_hold_minutes": round(total_hold, 1), "findings": findings, "notes": notes,
            "first_request": H.fmt(first) if first else None, "channel": channel}


def render_report(events, res, problems):
    out = ["# Wait check (AB 1609)", ""]
    n = sum(1 for f in res["findings"] if "violation" in f["severity"])
    if n:
        out.append("**%d possible problem%s found.** These are readings of the law's words; the company only has to "
                   "make a good-faith effort, and a prosecutor decides." % (n, "" if n == 1 else "s"))
    else:
        out.append("**No time-limit problems found in this log.**")
    out += ["", "## Timeline", "", H.md_table(["Time", "Event", "Channel", "Note"],
            [[H.fmt(e["time"]), e["event"] + (" (for %s)" % H.fmt(e["appointment"]) if e.get("appointment") else ""), e["channel"], e["note"]] for e in events])]
    if res["episodes"]:
        out += ["", "## Requests for a person", "", H.md_table(["Asked", "Channel", "Result"],
                [[ep["asked"], ep.get("channel") or "", ep.get("result", "")] for ep in res["episodes"]])]
    if res["holds"]:
        out += ["", "## Holds after connection", "", H.md_table(["From", "To", "Minutes", "Kind"],
                [[h["start"], h["end"], h["minutes"], h["kind"]] for h in res["holds"]]),
                "", "Total: %s (limit 60 min)." % H.fmt_minutes(res["total_hold_minutes"])]
    if res["findings"]:
        out += ["", "## Findings", "", H.md_table(["Severity", "Rule", "What happened", "Law"],
                [[f["severity"], f["rule"], f["text"], f["cite"]] for f in res["findings"]])]
    if res["notes"]:
        out += ["", "## Notes", ""] + ["- " + x for x in res["notes"]]
    if problems:
        out += ["", "## Lines skipped", ""] + ["- " + p for p in problems]
    if n:
        out += ["", "Next: `draft_complaint.py LOG --company NAME` drafts a complaint to the California Attorney General."]
    out += ["", "_%s_" % H.DISCLAIMER]
    return "\n".join(out)


# ---------------------------------------------------------------- transcripts

TS_PATTERNS = [
    # Jan 12, 2027 9:12:03 PM | Agent Kelly | text   /  2027-01-12 21:14:15 | Maria | text
    re.compile(r"^\s*(?P<ts>[^|]{4,40}?)\s*\|\s*(?P<who>[^|]{1,60}?)\s*\|\s*(?P<text>.*)$"),
    # [10:02 AM] Name: text   /  (10:02:11) Name: text
    re.compile(r"^\s*[\[(]\s*(?P<ts>[^\]\)]{3,40}?)\s*[\])]\s*[-:]?\s*(?P<who>[^:]{1,60}?)\s*:\s*(?P<text>.*)$"),
    # 2027-01-05 10:02:11 Name: text  /  1/5/2027, 10:02 AM - Name: text (WhatsApp-like)
    re.compile(r"^\s*(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{1,2}:\d{2}(?::\d{2})?|\d{1,2}/\d{1,2}/\d{2,4},?\s+\d{1,2}:\d{2}(?::\d{2})?\s*(?:[AaPp]\.?[Mm]\.?)?)\s*[-–:]?\s*(?P<who>[^:]{1,60}?)\s*:\s*(?P<text>.*)$"),
    # 10:02 AM Name: text   /  10:02 - Name: text
    re.compile(r"^\s*(?P<ts>\d{1,2}:\d{2}(?::\d{2})?\s*(?:[AaPp]\.?[Mm]\.?)?)\s*[-–|]?\s*(?P<who>[^:]{1,60}?)\s*:\s*(?P<text>.*)$"),
    # Name (10:02 AM): text   /  Name 10:02 AM: text
    re.compile(r"^\s*(?P<who>[^:(\[]{1,60}?)\s*[\[(]?\s*(?P<ts>\d{1,2}:\d{2}(?::\d{2})?\s*(?:[AaPp]\.?[Mm]\.?)?)\s*[\])]?\s*:\s*(?P<text>.*)$"),
]
SYSTEM_TS = re.compile(r"^\s*[\[(]?\s*(?P<ts>\d{1,2}:\d{2}(?::\d{2})?\s*(?:[AaPp]\.?[Mm]\.?)?)\s*[\])]?\s*[-–]?\s*(?P<text>.+)$")

ASK_RE = re.compile(r"\b(agent|human|representative|rep\b|real person|live person|actual person|a person|someone real|"
                    r"operator|supervisor|manager|speak (?:to|with) (?:a|an|some)one|talk (?:to|with) (?:a|an|some)one)\b", re.I)
JOIN_RE = re.compile(r"(has joined|joined the (?:chat|conversation)|is now (?:connected|chatting)|you(?:'re| are) now "
                     r"(?:chatting|connected) with|connected (?:you )?(?:with|to) (?:an? )?(?:live )?(?:agent|specialist|"
                     r"representative|advisor|person)|\bmy name is\b|\bthis is \w+ (?:from|with)\b)", re.I)
HOLD_RE = re.compile(r"(place you on (?:a brief )?hold|placing you on hold|put you on hold|please hold|on hold\b|"
                     r"one moment while i|bear with me|let me check)", re.I)
TRANSFER_RE = re.compile(r"\b(transfer(?:ring)?|escalat(?:e|ing)|connect you (?:to|with) (?:another|the right|a different))\b", re.I)
RESUME_RE = re.compile(r"(thank(?:s| you) for (?:holding|waiting|your patience)|i'?m back|sorry for the wait)", re.I)
WAIT_RE = re.compile(r"(wait time is|estimated wait|all (?:of )?our (?:agents|representatives) are (?:currently )?busy|"
                     r"you are (?:number )?\d+ in (?:the )?(?:line|queue)|someone will be with you)", re.I)
END_RE = re.compile(r"(\bchat (?:has |was )?(?:ended|closed)\b|has left the (?:chat|conversation)|conversation (?:has been |was )?"
                    r"(?:closed|ended)|(?:chat|call|session|conversation) (?:was |has been )disconnected|^disconnected\b|"
                    r"^(?:the )?(?:chat|session) (?:is )?(?:over|ended)\b)", re.I)
CLAIM_HUMAN_RE = re.compile(r"\b(?:i'?m|i am) (?:a |an )?(?:real|live|actual|human) (?:person|human|agent|representative)\b|"
                            r"\bi'?m not a (?:bot|robot)\b|\bi am not a (?:bot|robot)\b|\bi'?m (?:a )?human\b", re.I)
BOT_WHO = re.compile(r"((?:\b|chat)bot\b|\bvirtual\b|\bassistant\b|\bautomated\b|\bsystem\b|^ai\b|\bai (?:agent|assistant|helper)\b)", re.I)
ME_WHO = re.compile(r"^(you|me|customer|visitor|guest|user)$", re.I)


def parse_transcript(text, date, me=None):
    """Return (events, classified lines). Heuristic: read the printed table and fix the CSV where it guessed wrong."""
    me_re = re.compile(r"^(%s)$" % re.escape(me), re.I) if me else ME_WHO
    lines_out, events = [], []
    state = "idle"
    last_t = None
    cur_date = date
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = None
        for pat in TS_PATTERNS:
            m = pat.match(line)
            if m and H.parse_when(m.group("ts"), cur_date):
                break
            m = None
        who, msg = None, line
        if m:
            t = H.parse_when(m.group("ts"), cur_date)
            who, msg = m.group("who").strip(), m.group("text").strip()
        else:
            sm = SYSTEM_TS.match(line)
            t = H.parse_when(sm.group("ts"), cur_date) if sm else None
            if sm and t:
                msg = sm.group("text").strip()
            else:
                t = None
        if t is None:
            # a line with no time continues the previous message, unless it says the chat ended
            if last_t and END_RE.search(line) and state != "idle":
                events.append({"time": last_t, "event": "end", "channel": "chat", "note": line[:80], "appointment": None, "line": len(lines_out)})
                lines_out.append({"time": H.fmt(last_t), "who": "(system, no time)", "text": line[:100], "event": "end"})
                state = "idle"
            continue
        if last_t and t < last_t - dt.timedelta(hours=12):
            t += dt.timedelta(days=1)   # crossed midnight
        cur_date = t.date()
        last_t = t
        is_me = bool(who and me_re.match(who))
        is_bot = bool(who and not is_me and BOT_WHO.search(who))
        ev = None
        if is_me:
            if ASK_RE.search(msg) and state in ("idle", "waiting"):
                ev = "request"
                state = "waiting"
            elif re.search(r"are you (?:a )?(?:bot|robot|human|real|person|ai)\b", msg, re.I):
                ev = None
        else:
            if END_RE.search(msg):
                ev = "end"
                state = "idle"
            elif state == "waiting" and not is_bot and (JOIN_RE.search(msg) or (who and not BOT_WHO.search(who) and not WAIT_RE.search(msg))):
                ev = "connected"
                state = "connected"
            elif state == "connected" and TRANSFER_RE.search(msg):
                ev = "transfer"
                state = "holding"
            elif state == "connected" and HOLD_RE.search(msg):
                ev = "hold"
                state = "holding"
            elif state == "holding" and (RESUME_RE.search(msg) or (who and not is_bot and JOIN_RE.search(msg))):
                ev = "resume" if not JOIN_RE.search(msg) else "connected"
                state = "connected"
            elif state == "holding" and who and not is_bot:
                ev = "resume"
                state = "connected"
            if is_bot and CLAIM_HUMAN_RE.search(msg):
                events.append({"time": t, "event": "bot_claimed_human", "channel": "chat", "note": msg[:80], "appointment": None, "line": len(lines_out)})
        if ev:
            events.append({"time": t, "event": ev, "channel": "chat", "note": ("%s: %s" % (who, msg) if who else msg)[:80],
                           "appointment": None, "line": len(lines_out)})
        lines_out.append({"time": H.fmt(t), "who": who or "(system)", "text": msg[:100], "event": ev or ""})
    if events and events[0]["event"] != "start":
        first_t = H.parse_when(lines_out[0]["time"]) if lines_out else events[0]["time"]
        events.insert(0, {"time": first_t, "event": "start", "channel": "chat", "note": "transcript starts", "appointment": None, "line": -1})
    elif not events and lines_out:
        events.append({"time": H.parse_when(lines_out[0]["time"]), "event": "start", "channel": "chat", "note": "transcript starts", "appointment": None, "line": -1})
    return events, lines_out


def transcript_warnings(lines, me):
    w = []
    if not any(l["who"] not in ("(system)", "(system, no time)") and ME_WHO.match(l["who"] or "") for l in lines) and not me:
        names = sorted({l["who"] for l in lines if not l["who"].startswith("(")})
        w.append("No lines from you were recognized (looked for You, Me, Customer, Visitor, Guest, User). Speakers "
                 "found: %s. Re-run with --me \"Your Name\"." % ", ".join(names[:8]))
    if not any(l["event"] == "request" for l in lines):
        w.append("No request for a person was found, so the 15-minute check couldn't run. Add a 'request' row to the "
                 "log at the time you asked.")
    return w


def write_log(path, events):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for e in events:
            w.writerow([e["time"].strftime("%Y-%m-%d %H:%M:%S") if e["time"].second else H.fmt(e["time"]), e["event"],
                        e.get("channel", ""), e.get("note", ""), H.fmt(e["appointment"]) if e.get("appointment") else ""])


# ---------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    a1 = sub.add_parser("add", help="append an event")
    a1.add_argument("event")
    a1.add_argument("--log", default=DEFAULT_LOG)
    a1.add_argument("--at", help="time of the event (default now): 'YYYY-MM-DD HH:MM', or 'HH:MM' for the log's last day (today for a new log)")
    a1.add_argument("--channel", default="")
    a1.add_argument("--note", default="")
    a1.add_argument("--appointment", help="for 'appointment': the promised callback time")
    a1.add_argument("--json", action="store_true")
    a2 = sub.add_parser("report", help="check a log")
    a2.add_argument("log", nargs="?", default=DEFAULT_LOG)
    a2.add_argument("--hours", help="the company's customer service hours, e.g. 'Mon-Fri 08:00-20:00; Sat 09:00-17:00'")
    a2.add_argument("--now", help="treat this as the current time for an open wait (default: the last event, or now if the log is from today)")
    a2.add_argument("--json", action="store_true")
    a3 = sub.add_parser("from-transcript", help="turn a timestamped chat transcript into a log")
    a3.add_argument("transcript")
    a3.add_argument("--date", help="date of the chat if the transcript only has times (YYYY-MM-DD)")
    a3.add_argument("--me", help="your name as it appears in the transcript (default: You/Me/Customer/Visitor)")
    a3.add_argument("--out", help="write the log CSV here (default: print only)")
    a3.add_argument("--hours")
    a3.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "add":
        ev = norm_event(a.event)
        if not ev:
            H.die("unknown event %r; use one of: %s" % (a.event, ", ".join(EVENTS)))
        base, last = dt.date.today(), None
        if a.at and os.path.exists(a.log):
            prior, _ = read_log(a.log)
            if prior:
                last = prior[-1]["time"]
                base = last.date()   # a bare time continues the log's last day
        at = H.parse_when(a.at, base) if a.at else dt.datetime.now().replace(microsecond=0)
        if at and last and H.parse_time_of_day(a.at) and at < last:
            # a bare time: same day (an earlier step logged late) or the next day (just after midnight),
            # whichever is closer to the last event
            nxt = at + dt.timedelta(days=1)
            if (nxt - last) < (last - at):
                at = nxt
        if at is None:
            H.die("can't read --at %r" % a.at)
        appt = None
        if a.appointment:
            appt = H.parse_when(a.appointment, at.date())
            if appt is None:
                H.die("can't read --appointment %r" % a.appointment)
        append_event(a.log, ev, at, H.norm_channel(a.channel) if a.channel else "", a.note, appt)
        events, _ = read_log(a.log)
        res = analyze(events, now=at)
        msg = "Logged %s at %s in %s." % (ev, H.fmt(at), a.log)
        open_ep = [ep for ep in res["episodes"] if ep.get("closed_by") == "still waiting"]
        if open_ep:
            w = open_ep[-1].get("wait_minutes", 0)
            msg += " Waiting for a person: %s so far%s." % (H.fmt_minutes(w), " (over 15 minutes)" if w > 15 else "")
        if res["holds"] and res["holds"][-1]["kind"].startswith("hold"):
            msg += " Total hold since connected: %s." % H.fmt_minutes(res["total_hold_minutes"])
        H.emit({"logged": ev, "time": H.fmt(at), "log": a.log, "status": res}, a.json, msg)
        return 0

    if a.cmd == "report":
        if not os.path.exists(a.log):
            H.die("no log at %s (start one with: wait_log.py add start --channel chat)" % a.log)
        events, problems = read_log(a.log)
        if not events:
            H.die("no events read from %s: %s" % (a.log, "; ".join(problems) or "empty"))
        try:
            hours = H.parse_hours(a.hours)
        except ValueError as e:
            H.die(str(e))
        now = None
        if a.now:
            now = H.parse_when(a.now, events[-1]["time"].date())
            if now is None:
                H.die("can't read --now %r" % a.now)
        elif events[-1]["event"] not in ("end", "disconnected", "connected") and events[-1]["time"].date() == dt.date.today():
            now = max(dt.datetime.now().replace(microsecond=0), events[-1]["time"])
        res = analyze(events, hours, now)
        res["problems"] = problems
        H.emit({**res, "events": [{**e, "time": H.fmt(e["time"]), "appointment": H.fmt(e["appointment"]) if e["appointment"] else ""} for e in events]},
               a.json, render_report(events, res, problems))
        return 1 if any("violation" in f["severity"] for f in res["findings"]) else 0

    if a.cmd == "from-transcript":
        d = H.parse_date(a.date) if a.date else None
        if a.date and not d:
            H.die("can't read --date %r" % a.date)
        text = read_text(a.transcript)
        if d is None and not re.search(r"\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4}|[A-Z][a-z]{2,8}\.? \d{1,2},? \d{4}", text):
            H.die("the transcript has times but no dates; give --date YYYY-MM-DD")
        events, lines = parse_transcript(text, d or dt.date.today(), a.me)
        if not lines:
            H.die("found no timestamped lines; the transcript needs a time on each message (e.g. '[10:02 AM] Agent: ...')")
        if a.out:
            if os.path.exists(a.out) and os.path.getsize(a.out):
                H.die("%s already exists; give another --out so your log isn't overwritten" % a.out)
            write_log(a.out, events)
        try:
            hours = H.parse_hours(a.hours)
        except ValueError as e:
            H.die(str(e))
        res = analyze(events, hours)
        warns = transcript_warnings(lines, a.me)
        md = ["# Transcript read", ""] + ["**Warning:** " + w_ + "\n" for w_ in warns] + [
              "Guessed events from %d timestamped lines. **Check the Event column**; fix the log CSV where it guessed "
              "wrong, then run `wait_log.py report`." % len(lines), "",
              H.md_table(["Time", "Who", "Text", "Event"], [[l["time"], l["who"], l["text"], l["event"]] for l in lines])]
        if a.out:
            md += ["", "Wrote %s." % a.out]
        md += ["", render_report(events, res, [])]
        H.emit({"lines": lines, "events": [{**e, "time": H.fmt(e["time"])} for e in events], "report": res, "out": a.out,
                "warnings": warns}, a.json, "\n".join(md))
        return 1 if any("violation" in f["severity"] for f in res["findings"]) else 0

    ap.print_help()
    return 2


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):  # Windows pipes default to cp1252, which can't print emoji
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
