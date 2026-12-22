#!/usr/bin/env python3
"""Check whether California's AB 1609 'right to a human' rules likely cover a company and your situation.

Reads the words of Cal. Bus. & Prof. Code 22625-22629 (in effect January 1, 2027): a business with more than
$500 million gross annual revenue nationally, a customer whose account address is in California, goods or paid
services (not a free tier), and none of the exemptions (CPUC-regulated phone or water service, hospitals for
health care communications, consumer reporting agencies, business-only lines).

Examples:
  check_company.py --company "Comcast" --address ca --paid yes --channel chat
  check_company.py --company "Acme Gym" --revenue unknown --address ca --paid yes
  check_company.py --list            # companies the skill knows
Not legal advice.
"""
import argparse
import datetime as dt
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import humanlib as H  # noqa: E402

SECTORS = ["retail", "services", "telecom", "energy-utility", "water", "credit-bureau", "financial", "insurance",
           "hospital", "health-plan", "pharmacy", "airline", "public-agency", "other"]

TRI = {"yes": "yes", "y": "yes", "true": "yes", "ca": "yes", "california": "yes", "over": "yes",
       "no": "no", "n": "no", "false": "no", "other": "no", "under": "no",
       "unknown": "unknown", "?": "unknown", "": "unknown", None: "unknown"}


def tri(v):
    return TRI.get((v or "").strip().lower() if isinstance(v, str) else v, "unknown")


STATES = {"al": "alabama", "ak": "alaska", "az": "arizona", "ar": "arkansas", "co": "colorado", "ct": "connecticut",
          "de": "delaware", "dc": "district of columbia", "fl": "florida", "ga": "georgia", "hi": "hawaii", "id": "idaho",
          "il": "illinois", "in": "indiana", "ia": "iowa", "ks": "kansas", "ky": "kentucky", "la": "louisiana",
          "me": "maine", "md": "maryland", "ma": "massachusetts", "mi": "michigan", "mn": "minnesota",
          "ms": "mississippi", "mo": "missouri", "mt": "montana", "ne": "nebraska", "nv": "nevada",
          "nh": "new hampshire", "nj": "new jersey", "nm": "new mexico", "ny": "new york", "nc": "north carolina",
          "nd": "north dakota", "oh": "ohio", "ok": "oklahoma", "or": "oregon", "pa": "pennsylvania",
          "ri": "rhode island", "sc": "south carolina", "sd": "south dakota", "tn": "tennessee", "tx": "texas",
          "ut": "utah", "vt": "vermont", "va": "virginia", "wa": "washington", "wv": "west virginia",
          "wi": "wisconsin", "wy": "wyoming", "pr": "puerto rico"}
CA_CITIES = {"los angeles", "san diego", "san jose", "san francisco", "fresno", "sacramento", "long beach", "oakland",
             "bakersfield", "anaheim", "santa ana", "riverside", "stockton", "irvine", "chula vista", "fremont",
             "san bernardino", "modesto", "fontana", "oxnard", "moreno valley", "huntington beach", "glendale",
             "santa clarita", "garden grove", "oceanside", "rancho cucamonga", "ontario", "santa rosa", "elk grove",
             "corona", "lancaster", "palmdale", "salinas", "pomona", "hayward", "escondido", "sunnyvale", "torrance",
             "pasadena", "orange", "fullerton", "roseville", "visalia", "concord", "thousand oaks", "simi valley",
             "santa clara", "vallejo", "victorville", "berkeley", "palo alto", "santa barbara", "santa monica",
             "burbank", "san mateo", "redding", "chico", "davis", "san luis obispo", "santa cruz", "eureka"}


def tri_address(v):
    """Is the account address in California? yes for CA, California, a ', CA' address or a large California city;
    no for 'other', 'no' or another state's name or code; unknown for anything else (a bare city elsewhere)."""
    t = re.sub(r"\s+", " ", (v or "").strip().lower().replace(".", ""))
    if t in ("", "?", "unknown", "not sure", "dont know", "don't know"):
        return "unknown"
    if t in ("ca", "california", "yes", "y", "true") or "california" in t or re.search(r"(,|\s)ca(\s+\d{5}(-\d{4})?)?$", t):
        return "yes"
    if t in ("no", "n", "false", "other", "outside california", "not california"):
        return "no"
    # another state wins over a California city name ("Glendale, AZ", "Ontario, OR")
    last = re.split(r"[,\s]+", re.sub(r"\s+\d{5}(-\d{4})?$", "", t))[-1]
    if t in STATES or t in STATES.values() or ("," in t or " " in t) and last in STATES \
            or any(t.endswith(s) for s in STATES.values()):
        return "no"
    if t in CA_CITIES or t.split(",")[0].strip() in CA_CITIES:
        return "yes"
    return "unknown"


def check(company=None, revenue=None, address=None, paid=None, sector=None, channel=None, date=None,
          business_line=False, phone_service=None, health_care=None):
    date = date or dt.date.today()
    found, maybe = (None, [])
    if company:
        found, maybe = H.find_company(company)
    sector = (sector or (found or {}).get("sector") or "other").lower()
    chan = H.norm_channel(channel) if channel else None
    rows, blockers, unknowns, cautions = [], [], [], []

    def row(test, answer, effect, cite):
        rows.append({"test": test, "answer": answer, "effect": effect, "cite": cite})

    # 0. in effect?
    if date < H.EFFECTIVE:
        row("Law in effect", "not yet (starts 2027-01-01)", "Nothing is required before January 1, 2027.", "Stats. 2026 ch. 733")
        cautions.append("The law starts January 1, 2027. Before then, use the words anyway; most companies honor them.")
    else:
        row("Law in effect", "yes (since 2027-01-01)", "ok", "Stats. 2026 ch. 733")

    # 1. revenue
    rv = tri(revenue)
    if rv == "unknown" and found and found.get("revenue_over_500m"):
        rv = "yes"
        src = "yes (%s is far above $500M: public filings)" % found["name"]
    else:
        src = {"yes": "yes (you said so)", "no": "no (you said so)", "unknown": "unknown"}[rv]
    if rv == "no":
        blockers.append("revenue")
    elif rv == "unknown":
        unknowns.append("Does the company make more than $500 million a year in revenue nationally? Search "
                        "'<company> annual revenue' (10-K, press, Wikipedia). The test is the revenue of the business "
                        "you deal with; for a brand of a bigger company, check which company runs the service.")
    row("Over $500M gross annual revenue nationally", src,
        {"yes": "ok", "no": "Not a 'large private business': not covered.", "unknown": "Need to check."}[rv], "22625(g)")

    # 2. private business
    if sector == "public-agency":
        blockers.append("public")
        row("Private business", "no (public agency)", "Covers a large *private* business only.", "22625(g)")

    # 3. California account address
    ad = tri_address(address)
    if ad == "no":
        blockers.append("address")
    elif ad == "unknown":
        unknowns.append("Is the address on your account in California? The law goes by the account address, "
                        "not where you are when you call. (Pass --address ca, or the state.)")
    row("Account address in California", ad,
        {"yes": "ok", "no": "Not a 'customer' under the law: not covered.", "unknown": "Need to check."}[ad], "22625(b)")

    # 4. goods or paid services
    p = (paid or "").strip().lower()
    if p in ("goods", "product", "purchase", "order"):
        row("Goods or paid services", "goods (a purchase)", "ok: help with goods counts.", "22627(a)")
    elif p in ("free", "free-tier", "freemium", "free tier"):
        blockers.append("free")
        row("Goods or paid services", "free tier", "Free services (even with an upgrade offer) aren't 'services': not covered.", "22625(j)")
    else:
        pv = tri(p)
        if pv == "no":
            blockers.append("free")
        elif pv == "unknown":
            unknowns.append("Is this about something you bought or pay for (purchase, subscription, fee)? "
                            "A free account isn't covered.")
        row("Goods or paid services", pv,
            {"yes": "ok", "no": "Free services aren't covered.", "unknown": "Need to check."}[pv], "22625(j), 22627(a)")

    # 5. exemptions
    if business_line:
        blockers.append("b2b")
        row("General customer line", "no (business-only line)", "Exclusive business lines are exempt.", "22628(g)(2)")
    if sector == "credit-bureau":
        blockers.append("cra")
        row("Exemption", "consumer reporting agency", "Credit bureaus are fully exempt.", "22628(g)(4)")
    elif sector == "water":
        blockers.append("water")
        row("Exemption", "CPUC water service (General Order 103-A)", "Exempt if the utility follows the CPUC water rules.", "22628(g)(1)")
    elif sector == "telecom":
        ps = tri(phone_service) if phone_service is not None else "unknown"
        if ps == "yes":
            blockers.append("telecom")
            row("Exemption", "phone service under CPUC General Order 133", "Exempt if the carrier follows the CPUC telecom rules.", "22628(g)(1)")
        elif ps == "no":
            row("Exemption", "telecom company, but not phone service (internet, TV, device)", "The telecom exemption covers phone service only, so this likely stays covered.", "22628(g)(1)")
        else:
            unknowns.append("Is this about phone (voice) service, or internet, TV or a device? Phone service under the "
                            "CPUC's General Order 133 is exempt; the rest likely isn't.")
            row("Exemption", "telecom company", "Phone service may be exempt; internet/TV likely not.", "22628(g)(1)")
    elif sector == "hospital":
        hc = tri(health_care) if health_care is not None else "unknown"
        if hc == "yes":
            blockers.append("hospital")
            row("Exemption", "hospital, about care/appointments/billing/insurance", "Exempt for health care communications.", "22628(g)(3)")
        elif hc == "no":
            row("Exemption", "hospital, but not about health care", "The hospital exemption covers health care communications only.", "22628(g)(3)")
        else:
            unknowns.append("Is the call to the hospital about care, appointments, billing or insurance (exempt), or "
                            "about something else?")
            row("Exemption", "hospital", "Exempt for health care communications.", "22628(g)(3)")
    elif sector == "pharmacy" and not found:
        cautions.append("A pharmacy under Board of Pharmacy rule 16 CCR 1707.2 can meet the rule by calling you back "
                        "within one business hour instead of connecting you in 15 minutes.")
    elif sector == "airline" and not found:
        cautions.append("Federal law (Airline Deregulation Act) can preempt state rules about airline service, so "
                        "this law may not reach airlines. File with the U.S. DOT as well.")
    elif sector == "financial" and not found:
        cautions.append("National banks can argue federal law limits state rules. The CFPB takes complaints too "
                        "(and the OCC, helpwithmybank.gov, for national banks).")

    # 6. channel
    if chan in H.NO_CLOCK_CHANNELS:
        cautions.append("Email, web forms and voicemail don't start the 15-minute clock (22627(e)(1)). Use the "
                        "company's phone line or live chat and ask for an agent there.")
        row("Channel", chan, "Covered channel, but no 15-minute duty here.", "22627(e)(1)")
    elif chan and chan != "unknown":
        row("Channel", chan, "ok: the 'ask for a human' feature must work on every customer service platform.", "22627(a)")

    if found and found.get("note") and found["note"] not in cautions:
        cautions.append(found["note"])
    if ad == "no":
        cautions.append("The legal duties protect customers with a California account address. The same words "
                        "still often work; they just aren't backed by this law for you.")
    seen = set()
    cautions = [c for c in cautions if not (c in seen or seen.add(c))]

    if blockers:
        verdict = "likely not covered"
    elif unknowns:
        verdict = "possibly covered"
    else:
        verdict = "likely covered"
    if date < H.EFFECTIVE and verdict != "likely not covered":
        verdict += " from 2027-01-01"

    return {
        "company": company, "matched": (found or {}).get("name"), "did_you_mean": [m["name"] for m in maybe][:8],
        "sector": sector, "channel": chan, "date": date.isoformat(), "verdict": verdict,
        "tests": rows, "questions": unknowns, "notes": cautions, "blockers": blockers,
        "duties_if_covered": [
            "A simple way to ask for a person (a word like 'agent', a menu choice, or a spoken request) on every "
            "customer service channel, during regular business hours (22627(a)).",
            "A good-faith effort to connect you with a person within 15 minutes of asking, or a specific appointment "
            "time within one business day when a person will call or connect with you (22627(b)).",
            "After you reach a person: no single hold over 15 minutes, and no more than 1 hour of hold and "
            "escalation queues in total (22627(c)).",
            "Never claiming a chatbot is a human, and saying it's a bot if you could be misled (22626).",
            "Posting its customer service phone number clearly on its website, if it has phone support (22627(d)).",
        ],
        "law": H.LAW, "checked": H.CHECKED, "disclaimer": H.DISCLAIMER,
    }


def render(r):
    out = ["# Does AB 1609 cover this?", ""]
    who = r["matched"] or r["company"] or "this company"
    out.append("**%s: %s.**" % (who, r["verdict"]))
    if r["company"] and not r["matched"]:
        out.append("")
        if r["did_you_mean"]:
            out.append("Not sure which company you mean: " + ", ".join(r["did_you_mean"]) + ". Re-run with the exact name.")
        else:
            out.append("%s isn't in the skill's list of large companies, so revenue needs checking (`--revenue`)." % r["company"])
    out += ["", H.md_table(["Test", "Answer", "Effect", "Law"], [[t["test"], t["answer"], t["effect"], t["cite"]] for t in r["tests"]])]
    if r["questions"]:
        out += ["", "## Still to answer", ""] + ["- " + q for q in r["questions"]]
    if r["notes"]:
        out += ["", "## Notes", ""] + ["- " + n for n in r["notes"]]
    if "not covered" not in r["verdict"]:
        out += ["", "## What a covered company owes you", ""] + ["- " + d for d in r["duties_if_covered"]]
    out += ["", "_%s_" % r["disclaimer"]]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--company", help="company or brand name")
    ap.add_argument("--revenue", help="over / under / unknown: more than $500M a year nationally (default: from the list, else unknown)")
    ap.add_argument("--address", help="ca / other / unknown: is your account address in California")
    ap.add_argument("--paid", help="yes / goods / free-tier / no / unknown: something you bought or pay for")
    ap.add_argument("--sector", choices=SECTORS, help="override the company's sector")
    ap.add_argument("--channel", help="phone, chat, app, text, social, email, form or voicemail")
    ap.add_argument("--phone-service", help="for telecom companies: yes if this is about phone (voice) service, no for internet/TV/device")
    ap.add_argument("--health-care", help="for hospitals: yes if the call is about care, appointments, billing or insurance")
    ap.add_argument("--business-line", action="store_true", help="a business-to-business or employee-only line")
    ap.add_argument("--date", help="date of the contact, YYYY-MM-DD (default today)")
    ap.add_argument("--list", action="store_true", help="list the companies the skill knows, by sector")
    ap.add_argument("--json", action="store_true", help="print JSON")
    a = ap.parse_args(argv)
    if a.list:
        comps = H.load_companies()
        if a.json:
            H.emit(comps, True, "")
            return 0
        rows = [[c["name"], c["sector"], ", ".join(c.get("aliases", []))] for c in sorted(comps, key=lambda c: (c["sector"], c["name"]))]
        print(H.md_table(["Company", "Sector", "Also known as"], rows))
        return 0
    if not a.company and not a.revenue:
        H.die("give --company (or --revenue for a company not in the list); see --help")
    d = None
    if a.date:
        d = H.parse_date(a.date)
        if not d:
            H.die("can't read --date %r (use YYYY-MM-DD)" % a.date)
    r = check(a.company, a.revenue, a.address, a.paid, a.sector, a.channel, d, a.business_line, a.phone_service, a.health_care)
    H.emit(r, a.json, render(r))
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):  # Windows pipes default to cp1252, which can't print emoji
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
