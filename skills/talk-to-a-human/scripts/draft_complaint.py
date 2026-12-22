#!/usr/bin/env python3
"""Draft a complaint about a company that wouldn't connect you to a human, under California's AB 1609.

Only public prosecutors (the Attorney General, district attorneys, some city attorneys) can enforce the law; it
gives customers no right to sue (22628). So the draft goes to the California Attorney General's consumer
complaint form, with a copy you can send to your county district attorney's consumer protection unit, plus the
other agency that regulates the company's industry when there is one.

Examples:
  draft_complaint.py human-wait-log.csv --company "Comcast" --county "Alameda"
  draft_complaint.py --company "Acme Fitness" --summary "Chat bot never offered an agent" --what-i-want "Cancel my membership"
Fill the [brackets]. The draft never invents facts: everything comes from your log and the options you give.
Not legal advice.
"""
import argparse
import datetime as dt
import re
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import humanlib as H  # noqa: E402
import wait_log  # noqa: E402

AGENCIES = {
    "telecom": ("CPUC Consumer Affairs Branch for phone service, or the FCC for internet and TV", "cpuc.ca.gov, fcc.gov/complaints"),
    "water": ("California Public Utilities Commission, Consumer Affairs Branch", "cpuc.ca.gov"),
    "energy-utility": ("California Public Utilities Commission, Consumer Affairs Branch", "cpuc.ca.gov"),
    "credit-bureau": ("Consumer Financial Protection Bureau", "consumerfinance.gov/complaint"),
    "financial": ("Consumer Financial Protection Bureau (for a national bank also the OCC, helpwithmybank.gov; for a state-licensed lender the DFPI, dfpi.ca.gov)", "consumerfinance.gov/complaint"),
    "insurance": ("California Department of Insurance", "insurance.ca.gov"),
    "health-plan": ("California Department of Managed Health Care Help Center", "dmhc.ca.gov"),
    "hospital": ("California Department of Public Health (facility complaints)", "cdph.ca.gov"),
    "airline": ("U.S. Department of Transportation, Aviation Consumer Protection", "transportation.gov/airconsumer"),
}


def first_person(text):
    """Findings are written to the user ('you'); the complaint is in the user's voice."""
    text = re.sub(r"^Request \d+ \(([^,]+), [^)]*\): ", r"After I asked for a person at \1, ", text)
    for a, b in (("after you were connected", "after I was connected"), ("you gave up", "I gave up"),
                 ("still waiting", "I was still waiting"), ("A person joined", "a person joined"),
                 ("a person joined", "a person joined")):
        text = text.replace(a, b)
    return text


def build(company, events=None, hours=None, county=None, account=None, summary=None, want=None, name=None,
          channel=None, sector=None, skipped=None, today=None):
    found, _ = H.find_company(company) if company else (None, [])
    company_name = (found or {}).get("name") or company or "[company]"
    sector = sector or (found or {}).get("sector")
    res = wait_log.analyze(events, hours) if events else None
    findings = [f for f in (res or {}).get("findings", []) if f["severity"] != "check"]
    checks = [f for f in (res or {}).get("findings", []) if f["severity"] == "check"]
    first = (res or {}).get("first_request")
    chan = channel or (res or {}).get("channel") or "[phone / chat / app]"
    warnings = []
    when = H.parse_when(first).date() if first else (today or dt.date.today())
    before_law = when < H.EFFECTIVE
    if before_law:
        warnings.append("This happened before January 1, 2027, when AB 1609 takes effect, so it can't be a violation "
                        "of it. Send a complaint only about other problems (billing, a broken promise), or wait and "
                        "use the law for contacts from 2027 on.")
    if skipped:
        warnings.append("%d line%s of the log couldn't be read and %s left out of the timeline: %s"
                        % (len(skipped), "" if len(skipped) == 1 else "s", "was" if len(skipped) == 1 else "were",
                           "; ".join(skipped[:5])))

    timeline = []
    if events:
        for e in events:
            line = "%s  %s" % (H.fmt(e["time"]), {
                "start": "Contacted %s by %s." % (company_name, e["channel"] or chan),
                "request": "Asked to speak with a human customer service agent.",
                "connected": "A human agent joined.",
                "callback": "An agent called back.",
                "hold": "Placed on hold.",
                "resume": "Agent returned from hold.",
                "transfer": "Transferred to another queue.",
                "appointment": "Offered a callback appointment%s." % (" for %s" % H.fmt(e["appointment"]) if e["appointment"] else ""),
                "vague_callback": "Told someone would call back, with no specific time.",
                "missed": "No one called back at the promised time." if any(x["event"] == "appointment" and x["appointment"] for x in events) else "No one called back as promised.",
                "bot_claimed_human": "The chat assistant said it was a person.",
                "no_human_option": "The system gave no way to reach a person.",
                "disconnected": "The call/chat was disconnected.",
                "end": "The contact ended.",
            }[e["event"]])
            if e["note"]:
                line += " (%s)" % e["note"]
            timeline.append(line)

    problems = [first_person(f["text"]) + " (Cal. Bus. & Prof. Code %s)" % f["cite"] for f in findings + checks]
    if not problems and summary:
        problems = [summary]

    desc = []
    desc.append("I am a California customer of %s%s. My account address is in California%s." % (
        company_name, " (account %s)" % account if account else " (account [number])",
        ", %s County" % county if county else ""))
    if first:
        desc.append("On %s I contacted %s by %s and asked to speak with a human customer service agent." % (first, company_name, chan))
    if summary:
        desc.append(summary.strip().rstrip(".") + ".")
    if problems and problems != [summary]:
        desc.append("What happened, from my notes:")
        desc += ["- " + p for p in problems]
    desc.append("California Business and Professions Code section 22627 (AB 1609, %s January 1, 2027) requires "
                % ("taking effect" if before_law else "in effect since") +
                "a business with more than $500 million in annual revenue to let customers ask for a customer service "
                "agent on every customer service channel during regular business hours, to make a good-faith effort to "
                "connect them within 15 minutes or give a specific appointment time within one business day, and to "
                "limit holds after connection to 15 minutes at a time and one hour in total. Section 22626 bars "
                "representing a chatbot as a human.")
    desc.append("I am asking the Attorney General's office to review this under section 22628, which lets public "
                "prosecutors enforce these rules.")
    if timeline:
        desc.append("Timeline:")
        desc += ["- " + t for t in timeline]

    want_text = want or "[what you want: to reach a person, a refund, a cancellation, a fix]"
    who = name or "[your name]"

    letter = [
        "[Date]", "",
        "Consumer Protection Unit", "Office of the District Attorney, %s County" % (county or "[county]"), "[address from the DA's website]", "",
        "Re: %s, failure to connect a customer to a human agent (Cal. Bus. & Prof. Code 22626-22627)" % company_name, "",
        "To the Consumer Protection Unit:", "",
    ] + [p for p in desc if not p.startswith("I am asking the Attorney General")] + [
        "",
        "I am asking your office, as a public prosecutor under section 22628(a), to review this conduct. I have also "
        "filed a complaint with the California Attorney General. I can provide screenshots, call logs and transcripts.",
        "", "What I want: " + want_text, "", "Sincerely,", who, "[address]", "[phone] / [email]",
    ]

    other = AGENCIES.get(sector or "")
    steps = [
        "File online with the California Attorney General: %s (or call the Public Inquiry Unit, %s). Paste the "
        "'Describe your complaint' text below." % (H.AG_COMPLAINT_URL, H.AG_PHONE),
        "Optional: mail or email the letter to your county district attorney's consumer protection unit (search "
        "'%s County district attorney consumer protection'). Some city attorneys (Los Angeles, San Diego, San "
        "Francisco, San Jose) also take consumer complaints." % (county or "[your]"),
    ]
    if other:
        steps.append("Also file with the %s (%s): it regulates this industry and often gets a faster response." % other)
    steps.append("Attach your evidence: the wait log, screenshots with times, the chat transcript, your phone's call "
                 "log, and any reference numbers.")
    steps.append("The Attorney General may forward your complaint to the company for a response. That's normal and "
                 "often how it gets fixed.")
    return {
        "company": company_name, "sector": sector, "findings": findings, "checks": checks, "warnings": warnings,
        "matched_company": bool(found),
        "ag_form": {"url": H.AG_COMPLAINT_URL, "company": company_name, "describe_complaint": "\n".join(desc),
                    "desired_resolution": want_text, "date_of_transaction": first or "[date]"},
        "da_letter": "\n".join(letter), "steps": steps, "brackets_left": sorted(set(
            s for s in re.findall(r"\[[^\]]+\]", "\n".join(desc + letter + [want_text, first or "[date]"])))),
        "disclaimer": H.DISCLAIMER,
    }


def render(r):
    out = ["# Complaint draft: %s" % r["company"], ""]
    for w in r["warnings"]:
        out += ["**Warning:** " + w, ""]
    if r["findings"]:
        out.append("Based on your log, %d possible problem%s:" % (len(r["findings"]), "" if len(r["findings"]) == 1 else "s"))
        out += ["- %s (%s)" % (f["text"], f["cite"]) for f in r["findings"]]
    else:
        out.append("No time-limit problem came from a log. The draft uses your summary; make sure it says what rule was broken.")
    out += ["", "## Where to send it", ""] + ["%d. %s" % (i, s) for i, s in enumerate(r["steps"], 1)]
    f = r["ag_form"]
    out += ["", "## Attorney General form: 'Describe your complaint'", "", "```", f["describe_complaint"], "```",
            "", "**Desired resolution:** " + f["desired_resolution"], "", "**Date of transaction:** " + f["date_of_transaction"],
            "", "## Letter to the district attorney", "", "```", r["da_letter"], "```"]
    if r["brackets_left"]:
        out += ["", "Fill these before sending: " + ", ".join(r["brackets_left"])]
    out += ["", "_%s_" % r["disclaimer"]]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log", nargs="?", help="wait log CSV from wait_log.py (optional)")
    ap.add_argument("--company", required=True)
    ap.add_argument("--county", help="your California county, for the district attorney letter")
    ap.add_argument("--account", help="account or order number")
    ap.add_argument("--summary", help="what happened, in your words (used with or without a log)")
    ap.add_argument("--what-i-want", dest="want", help="the outcome you want")
    ap.add_argument("--name", help="your name for the letter signature (stays on your computer)")
    ap.add_argument("--channel", help="phone, chat, app ... if there's no log")
    ap.add_argument("--sector", help="override the company's sector")
    ap.add_argument("--hours", help="the company's customer service hours, as in wait_log.py report")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    events = None
    if a.log:
        events, problems = wait_log.read_log(a.log)
        if not events:
            H.die("no events in %s: %s" % (a.log, "; ".join(problems)))
    if not events and not a.summary:
        H.die("give a wait log or --summary describing what happened")
    skipped = problems if a.log else []
    try:
        hours = H.parse_hours(a.hours)
    except ValueError as e:
        H.die(str(e))
    r = build(a.company, events, hours, a.county, a.account, a.summary, a.want, a.name, a.channel, a.sector, skipped)
    if events and not r["findings"] and not r["checks"] and not a.summary:
        H.die("the log shows no problem under AB 1609 (no wait over the limits, no bot claiming to be human, no "
              "refused request), so there's nothing to complain about under this law. If something else went wrong, "
              "describe it with --summary.", 1)
    H.emit(r, a.json, render(r))
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):  # Windows pipes default to cp1252, which can't print emoji
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
