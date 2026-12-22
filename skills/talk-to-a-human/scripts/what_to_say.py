#!/usr/bin/env python3
"""The exact words to get a human customer service agent, by channel and situation, citing California's AB 1609.

Situations:
  chat      a chatbot or virtual assistant in a web or app chat
  phone     an automated phone menu or voice bot
  hold      you reached a person but have been on hold too long
  callback  they offer a callback or appointment instead of a person now
  bot       you can't tell if you're talking to a bot
  refused   the bot or menu won't let you ask for a person
  email     you only have email or a web form (no 15-minute clock)

Examples:
  what_to_say.py chat --company Comcast
  what_to_say.py hold --minutes 22
  what_to_say.py callback --asked "2027-01-05 09:14"
Not legal advice. The skill can't place calls; it tells you what to say and when.
"""
import argparse
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import humanlib as H  # noqa: E402

SITUATIONS = ["chat", "phone", "hold", "callback", "bot", "refused", "email"]
CITE = "California Business and Professions Code section 22627"


def lines_for(situation, company=None, minutes=None, asked=None, total=None, today=None):
    co = company or "your company"
    s = situation
    say, tips = [], []
    if s == "chat":
        say = [
            "Agent",
            "I want to talk to a human customer service agent, please.",
            ("Under %s, %s must let me ask for a customer service agent and make a good-faith effort to connect me "
             "within 15 minutes, or give me a specific appointment time within one business day. I'm asking for an "
             "agent now." % (CITE, co)),
        ]
        tips = [
            "Type the first line on its own. Most chat systems hand off on 'agent', 'representative' or 'human'.",
            "If the bot answers with a help article or asks you to rephrase, send the second line, then the third.",
            "Note the time you first asked (`wait_log.py add request`), or screenshot the chat: the 15 minutes start then.",
            "Save the chat transcript before you close the window (most chats offer 'email transcript' or 'download').",
        ]
    elif s == "phone":
        say = [
            "Representative.",
            "Agent.",
            "I'd like to speak to a customer service agent.",
            ("I'm asking to be connected to a customer service agent, as %s requires. Please connect me or give me "
             "a callback time within one business day." % CITE),
        ]
        tips = [
            "Say 'Representative' or 'Agent' at the first prompt; if it doesn't work, press 0 or say it again. "
            "For company-specific menu shortcuts, GetHuman (gethuman.com) keeps lists.",
            "Covered companies must accept a 'commonly understood' command, menu choice or spoken request (22627(a)).",
            "Log the moment you ask: `wait_log.py add request --channel phone`. Use your phone's call log for the "
            "start and end times.",
            "California needs everyone's consent to record a call (Penal Code 632). Take notes instead, or ask the agent first.",
        ]
    elif s == "hold":
        mins = H.fmt_minutes(minutes) if minutes else "[how long]"
        say = [
            ("I've been on hold for %s. Under %s, %s should make a good-faith effort not to keep me on hold more than "
             "15 minutes at a time after I'm connected, or more than an hour in total. Can you help me now, or set a "
             "specific time to call me back?" % (mins, CITE, co)),
        ]
        tips = [
            "Log each hold: `wait_log.py add hold` when it starts and `wait_log.py add resume` when the person is back.",
            "Ask for the agent's name or ID and a reference number before any transfer.",
        ]
        if total:
            tips.append("Your total hold so far: %s (limit 1 hour)." % H.fmt_minutes(total))
    elif s == "callback":
        deadline = None
        if asked:
            t = H.parse_when(asked)
            if not t:
                H.die("can't read --asked %r" % asked)
            deadline = H.next_business_day_end(t)
        say = [
            "A callback is fine if it's a specific time. What exact date and time will an agent call me?",
            ("The law gives me a specific appointment time within one business day of my request%s. Please book one "
             "in that window." % (" (by the %s)" % H.day_end_text(deadline) if deadline else "")),
            "Please confirm the time, the number you'll call, and a reference number.",
        ]
        tips = [
            "A vague 'someone will reach out in 24 to 48 hours' isn't a specific appointment time (22627(b)(1)(B)).",
            "Log it: `wait_log.py add appointment --appointment \"YYYY-MM-DD HH:MM\"`. If nobody calls, log "
            "`wait_log.py add missed`.",
        ]
    elif s == "bot":
        say = ["Am I talking to a person or an automated assistant?"]
        tips = [
            "A large business must never say its chatbot is a human, and must say it's a bot when you could be misled "
            "(22626). If it claims to be human and later turns out to be a bot, log it: `wait_log.py add bot_claimed_human`.",
        ]
    elif s == "refused":
        say = [
            ("I've asked for a person and this system won't connect me. %s requires a simple way to ask for a customer "
             "service agent on every channel during business hours. Please connect me to an agent." % CITE),
        ]
        tips = [
            "Try the other live channels (phone, chat, app) too, and note which ones refused.",
            "Log it: `wait_log.py add no_human_option --note \"chat loops back to articles\"`.",
            "Check the time: the duty applies during the company's regular business hours (22625(i)).",
        ]
    elif s == "email":
        say = ["Please have a customer service agent call me, or tell me a specific time one can."]
        tips = [
            "Email, web forms and voicemail don't start the 15-minute clock (22627(e)(1)). For a fast answer, use "
            "the company's live chat or phone line and ask for an agent there.",
            "A company with phone support must post its customer service number clearly on its website (22627(d)).",
        ]
    else:
        H.die("unknown situation %r" % s)
    today = today or dt.date.today()
    if today < H.EFFECTIVE:
        say = [x.replace(CITE, CITE + " (in effect January 1, 2027)").replace("Under ", "Starting January 1, 2027, under ", 1)
               if CITE in x else x for x in say]
        tips.insert(0, "The law takes effect January 1, 2027. Until then the company doesn't have to follow it, so "
                       "don't say it's breaking the law; asking for a person still often works.")
    return {"situation": s, "company": company, "say": say, "tips": tips, "law": H.LAW, "checked": H.CHECKED,
            "in_effect": today >= H.EFFECTIVE}


def render(r):
    out = ["# What to say (%s)" % r["situation"], ""]
    for i, line in enumerate(r["say"], 1):
        out.append("%d. \"%s\"" % (i, line))
    out += ["", "## Tips", ""] + ["- " + t for t in r["tips"]]
    out += ["", "_Not legal advice. Rules: %s, checked %s._" % (r["law"], r["checked"])]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("situation", nargs="?", choices=SITUATIONS)
    ap.add_argument("--situation", dest="situation_flag", choices=SITUATIONS, help="same as the positional situation")
    ap.add_argument("--company", help="company name, used in the wording")
    ap.add_argument("--minutes", type=float, help="for 'hold': minutes on hold so far")
    ap.add_argument("--total", type=float, help="for 'hold': total minutes on hold since you were connected")
    ap.add_argument("--asked", help="for 'callback': when you first asked for a person (YYYY-MM-DD HH:MM)")
    ap.add_argument("--date", help="today's date, YYYY-MM-DD (default today); before 2027-01-01 the wording says the law is coming")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    situation = a.situation or a.situation_flag
    if not situation:
        H.die("give a situation: " + ", ".join(SITUATIONS))
    today = None
    if a.date:
        today = H.parse_date(a.date)
        if not today:
            H.die("can't read --date %r" % a.date)
    r = lines_for(situation, a.company, a.minutes, a.asked, a.total, today)
    H.emit(r, a.json, render(r))
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):  # Windows pipes default to cp1252, which can't print emoji
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
