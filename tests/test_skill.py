import contextlib
import datetime as dt
import io
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SKILL = os.path.join(ROOT, "skills", "talk-to-a-human")
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import check_company  # noqa: E402
import draft_complaint  # noqa: E402
import humanlib as H  # noqa: E402
import wait_log  # noqa: E402
import what_to_say  # noqa: E402

FX = os.path.join(HERE, "fixtures")


def run(mod, argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            code = mod.main(argv)
        except SystemExit as e:
            code = e.code
    return code, buf.getvalue()


def T(s):
    return dt.datetime.strptime(s, "%Y-%m-%d %H:%M")


def ev(t, e, channel="chat", note="", appt=None):
    return {"time": T(t), "event": e, "channel": channel, "note": note, "appointment": T(appt) if appt else None, "line": 0}


class Dates(unittest.TestCase):
    def test_holidays_2027(self):
        h = H.holidays(2027)
        for d, name in [("2027-01-01", "New Year"), ("2027-02-12", "Lincoln"), ("2027-03-31", "Chavez"),
                        ("2027-07-05", "Independence"), ("2027-09-24", "Native American"),
                        ("2027-11-25", "Thanksgiving"), ("2027-11-26", "after Thanksgiving"), ("2027-12-24", "Christmas")]:
            self.assertIn(dt.date.fromisoformat(d), h, name)

    def test_next_business_day_skips_weekend_and_holiday(self):
        # Friday 2027-01-15 -> Monday is MLK Day (01-18) -> Tuesday 01-19
        self.assertEqual(H.next_business_day_end(T("2027-01-15 16:00")).date(), dt.date(2027, 1, 19))
        self.assertEqual(H.next_business_day_end(T("2027-01-05 09:00")).date(), dt.date(2027, 1, 6))

    def test_parse_when_formats(self):
        self.assertEqual(H.parse_when("1/5/2027 9:14 AM"), T("2027-01-05 09:14"))
        self.assertEqual(H.parse_when("2027-01-05T21:14:00Z"), dt.datetime(2027, 1, 5, 21, 14))
        self.assertEqual(H.parse_when("9:14 pm", dt.date(2027, 1, 5)), T("2027-01-05 21:14"))
        self.assertEqual(H.parse_when("Jan 5, 2027 9:14 AM"), T("2027-01-05 09:14"))
        self.assertIsNone(H.parse_when("13:00 pm", dt.date(2027, 1, 5)))
        self.assertIsNone(H.parse_when("9", dt.date(2027, 1, 5)))

    def test_hours(self):
        h = H.parse_hours("Mon-Fri 08:00-18:00; Sat 9am-1pm")
        self.assertTrue(H.in_hours(T("2027-01-05 09:00"), h))
        self.assertFalse(H.in_hours(T("2027-01-05 19:00"), h))
        self.assertTrue(H.in_hours(T("2027-01-09 12:00"), h))
        self.assertFalse(H.in_hours(T("2027-01-10 12:00"), h))
        self.assertIsNone(H.in_hours(T("2027-01-05 09:00"), None))
        self.assertFalse(H.in_hours(T("2027-11-25 10:00"), None))  # holiday
        with self.assertRaises(ValueError):
            H.parse_hours("weekdays 9-5")


class Coverage(unittest.TestCase):
    def c(self, **kw):
        kw.setdefault("date", dt.date(2027, 2, 1))
        return check_company.check(**kw)

    def test_big_company_covered(self):
        r = self.c(company="Netflix", address="ca", paid="yes", channel="chat")
        self.assertEqual(r["verdict"], "likely covered")

    def test_alias_and_case(self):
        self.assertEqual(self.c(company="xfinity", address="ca", paid="yes", phone_service="no")["matched"], "Comcast")
        self.assertEqual(self.c(company="PG&E", address="ca", paid="yes")["verdict"], "likely covered")

    def test_not_california(self):
        self.assertEqual(self.c(company="Netflix", address="other", paid="yes")["verdict"], "likely not covered")

    def test_free_tier(self):
        self.assertEqual(self.c(company="Spotify", address="ca", paid="free-tier")["verdict"], "likely not covered")

    def test_goods(self):
        self.assertEqual(self.c(company="Target", address="ca", paid="goods")["verdict"], "likely covered")

    def test_exemptions(self):
        self.assertEqual(self.c(company="Equifax", address="ca", paid="yes")["verdict"], "likely not covered")
        self.assertEqual(self.c(company="Cal Water", address="ca", paid="yes")["verdict"], "likely not covered")
        self.assertEqual(self.c(company="AT&T", address="ca", paid="yes", phone_service="yes")["verdict"], "likely not covered")
        self.assertEqual(self.c(company="AT&T", address="ca", paid="yes", phone_service="no")["verdict"], "likely covered")
        self.assertEqual(self.c(company="AT&T", address="ca", paid="yes")["verdict"], "possibly covered")
        self.assertEqual(self.c(company="LADWP", address="ca", paid="yes")["verdict"], "likely not covered")
        self.assertEqual(self.c(company="Netflix", address="ca", paid="yes", business_line=True)["verdict"], "likely not covered")

    def test_unknown_company_needs_revenue(self):
        r = self.c(company="Joe's Corner Gym", address="ca", paid="yes")
        self.assertEqual(r["verdict"], "possibly covered")
        self.assertTrue(any("500 million" in q for q in r["questions"]))
        self.assertEqual(self.c(company="Joe's Corner Gym", revenue="under", address="ca", paid="yes")["verdict"], "likely not covered")
        self.assertEqual(self.c(company="Big Gym Co", revenue="over", address="ca", paid="yes")["verdict"], "likely covered")

    def test_before_effective(self):
        r = self.c(company="Netflix", address="ca", paid="yes", date=dt.date(2026, 12, 20))
        self.assertEqual(r["verdict"], "likely covered from 2027-01-01")

    def test_email_channel_note(self):
        r = self.c(company="Netflix", address="ca", paid="yes", channel="email")
        self.assertTrue(any("15-minute clock" in n for n in r["notes"]))

    def test_airline_preemption_note(self):
        r = self.c(company="Delta", address="ca", paid="yes")
        self.assertTrue(any("Airline Deregulation Act" in n for n in r["notes"]))

    def test_cli_and_list(self):
        code, out = run(check_company, ["--company", "Hulu", "--address", "ca", "--paid", "yes", "--json", "--date", "2027-03-01"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["matched"], "Disney")
        code, out = run(check_company, ["--list"])
        self.assertIn("| Equifax | credit-bureau |", out)

    def test_company_list_is_clean(self):
        comps = H.load_companies()
        self.assertGreater(len(comps), 100)
        keys = {}
        for c in comps:
            for k in [c["name"]] + c["aliases"]:
                kk = H._key(k)
                self.assertIn(keys.get(kk, c["name"]), (c["name"],), "alias %s used by %s and %s" % (k, keys.get(kk), c["name"]))
                keys[kk] = c["name"]
            self.assertIn(c["sector"], check_company.SECTORS)


class WaitAnalysis(unittest.TestCase):
    def test_connect_over_15(self):
        r = wait_log.analyze([ev("2027-01-05 09:00", "request"), ev("2027-01-05 09:20", "connected")])
        self.assertEqual([f["cite"] for f in r["findings"]], ["22627(b)(1)(A)"])

    def test_connect_under_15(self):
        r = wait_log.analyze([ev("2027-01-05 09:00", "request"), ev("2027-01-05 09:14", "connected")])
        self.assertEqual(r["findings"], [])

    def test_exactly_15_is_ok(self):
        r = wait_log.analyze([ev("2027-01-05 09:00", "request"), ev("2027-01-05 09:15", "connected")])
        self.assertEqual(r["findings"], [])

    def test_appointment_in_window(self):
        r = wait_log.analyze([ev("2027-01-05 09:00", "request", "phone"), ev("2027-01-05 09:05", "appointment", "phone", appt="2027-01-06 15:00")])
        self.assertEqual(r["findings"], [])

    def test_appointment_too_late_and_missed(self):
        r = wait_log.analyze([ev("2027-01-08 16:04", "request", "phone"), ev("2027-01-08 16:19", "appointment", "phone", appt="2027-01-12 10:00"),
                              ev("2027-01-12 12:30", "missed", "phone")])
        rules = sorted(f["rule"] for f in r["findings"])
        self.assertEqual(rules, ["appointment kept", "appointment within one business day"])

    def test_friday_appointment_monday_ok(self):
        r = wait_log.analyze([ev("2027-01-08 16:00", "request", "phone"), ev("2027-01-08 16:05", "appointment", "phone", appt="2027-01-11 09:00")])
        self.assertEqual(r["findings"], [])

    def test_holds(self):
        evs = [ev("2027-01-05 09:00", "request"), ev("2027-01-05 09:05", "connected"),
               ev("2027-01-05 09:06", "hold"), ev("2027-01-05 09:22", "resume"),
               ev("2027-01-05 09:23", "transfer"), ev("2027-01-05 09:37", "connected"),
               ev("2027-01-05 09:38", "hold"), ev("2027-01-05 09:52", "resume"),
               ev("2027-01-05 09:53", "hold"), ev("2027-01-05 10:11", "end")]
        r = wait_log.analyze(evs)
        rules = [f["rule"] for f in r["findings"]]
        self.assertEqual(rules.count("hold over 15 minutes"), 2)
        self.assertIn("total hold over 1 hour", rules)
        self.assertEqual(r["total_hold_minutes"], 16 + 14 + 14 + 18)

    def test_email_no_clock(self):
        r = wait_log.analyze([ev("2027-01-05 09:00", "request", "email"), ev("2027-01-07 09:00", "connected", "email")])
        self.assertEqual(r["findings"], [])
        self.assertTrue(any("don't start" in n for n in r["notes"]))

    def test_holiday_and_hours(self):
        r = wait_log.analyze([ev("2027-11-25 11:00", "request", "phone"), ev("2027-11-25 11:40", "end", "phone")])
        self.assertEqual(r["findings"], [])
        h = H.parse_hours("Mon-Fri 08:00-17:00")
        r = wait_log.analyze([ev("2027-01-05 18:00", "request", "phone"), ev("2027-01-05 18:40", "end", "phone")], h)
        self.assertEqual(r["findings"], [])
        r = wait_log.analyze([ev("2027-01-05 16:00", "request", "phone"), ev("2027-01-05 16:40", "end", "phone")], h)
        self.assertEqual(len(r["findings"]), 1)

    def test_never_connected_and_open_wait(self):
        r = wait_log.analyze([ev("2027-01-05 09:00", "request")], now=T("2027-01-05 09:30"))
        self.assertEqual(r["episodes"][0]["closed_by"], "still waiting")
        self.assertEqual(len(r["findings"]), 1)

    def test_vague_callback(self):
        r = wait_log.analyze([ev("2027-01-05 09:00", "request", "phone"), ev("2027-01-05 09:05", "vague_callback", "phone")])
        self.assertEqual([f["rule"] for f in r["findings"]], ["specific appointment time"])

    def test_bot_claim_and_refused(self):
        r = wait_log.analyze([ev("2027-01-05 09:00", "start"), ev("2027-01-05 09:01", "bot_claimed_human"),
                              ev("2027-01-05 09:02", "no_human_option")])
        self.assertEqual(sorted(f["cite"] for f in r["findings"]), ["22626(a)", "22627(a)"])

    def test_second_attempt_is_new_episode(self):
        r = wait_log.analyze([ev("2027-01-05 09:00", "request", "phone"), ev("2027-01-05 09:10", "disconnected", "phone"),
                              ev("2027-01-05 09:30", "request", "phone"), ev("2027-01-05 09:40", "connected", "phone")])
        self.assertEqual(len(r["episodes"]), 2)
        self.assertEqual(r["findings"], [])

    def test_before_law_relabels(self):
        r = wait_log.analyze([ev("2026-12-20 09:00", "request"), ev("2026-12-20 09:40", "connected")])
        self.assertTrue(r["findings"][0]["severity"].startswith("would be"))


class LogFiles(unittest.TestCase):
    def test_phone_fixture(self):
        code, out = run(wait_log, ["report", os.path.join(FX, "phone-callback-log.csv")])
        self.assertEqual(code, 1)
        self.assertIn("after the end of the next business day (end of Monday, 2027-01-11)", out)

    def test_ok_fixture_exit_0(self):
        code, out = run(wait_log, ["report", os.path.join(FX, "chat-ok-log.csv")])
        self.assertEqual(code, 0)
        self.assertIn("No time-limit problems", out)

    def test_semicolon_us_times_aliases(self):
        code, out = run(wait_log, ["report", os.path.join(FX, "semicolon-us-times.csv"), "--json"])
        r = json.loads(out)
        self.assertEqual(r["problems"], [])
        self.assertEqual(sorted(f["cite"] for f in r["findings"]), ["22626(a)", "22627(b)(1)"])

    def test_bad_rows_reported(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "l.csv")
            with open(p, "w") as f:
                f.write("time,event\n2027-01-05 09:00,request\nsoon,connected\n2027-01-05 09:05,teleported\n")
            code, out = run(wait_log, ["report", p, "--json"])
            r = json.loads(out)
            self.assertEqual(len(r["problems"]), 2)

    def test_add_builds_log(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "l.csv")
            run(wait_log, ["add", "start", "--log", p, "--channel", "phone", "--at", "2027-01-05 09:00"])
            run(wait_log, ["add", "asked", "--log", p, "--at", "09:02"])
            code, out = run(wait_log, ["add", "connected", "--log", p, "--at", "09:30", "--json"])
            self.assertEqual(code, 0)
            events, problems = wait_log.read_log(p)
            self.assertEqual([e["event"] for e in events], ["start", "request", "connected"])
            self.assertEqual(events[1]["time"], T("2027-01-05 09:02"))
            code, _ = run(wait_log, ["add", "appointment", "--log", p, "--at", "09:31", "--appointment", "Jan 6, 2027 10:00 AM"])
            self.assertEqual(wait_log.read_log(p)[0][-1]["appointment"], T("2027-01-06 10:00"))
            code, _ = run(wait_log, ["add", "teleport", "--log", p])
            self.assertEqual(code, 2)


class Transcript(unittest.TestCase):
    def test_cable_chat(self):
        with open(os.path.join(FX, "chat-cable-transcript.txt")) as f:
            events, lines = wait_log.parse_transcript(f.read(), dt.date(2027, 1, 5))
        names = [e["event"] for e in events]
        self.assertEqual(names, ["start", "request", "request", "connected", "hold", "resume", "transfer", "connected", "end"])
        r = wait_log.analyze(events)
        self.assertEqual(r["episodes"][0]["wait_minutes"], 27.0)
        self.assertEqual(len([f for f in r["findings"] if f["rule"] == "hold over 15 minutes"]), 2)

    def test_other_formats_and_midnight(self):
        text = ("2027-01-05 23:50:10 Customer: I need a human\n"
                "2027-01-05 23:51:00 Assistant: Our team is busy, someone will be with you shortly\n"
                "00:12 Sam: Hi, my name is Sam\n")
        events, lines = wait_log.parse_transcript(text, dt.date(2027, 1, 5))
        self.assertEqual([e["event"] for e in events], ["start", "request", "connected"])
        self.assertEqual(events[-1]["time"], T("2027-01-06 00:12"))

    def test_bot_claims_human(self):
        text = "[10:00 AM] You: are you a bot?\n[10:00 AM] Support Assistant: No, I'm a real person here to help!\n"
        events, _ = wait_log.parse_transcript(text, dt.date(2027, 1, 5))
        self.assertIn("bot_claimed_human", [e["event"] for e in events])

    def test_me_option(self):
        text = "[10:00 AM] Pat Lee: can I talk to a representative\n[10:20 AM] Alex: Hi, this is Alex from billing\n"
        events, _ = wait_log.parse_transcript(text, dt.date(2027, 1, 5), me="Pat Lee")
        self.assertEqual([e["event"] for e in events], ["start", "request", "connected"])

    def test_cli_needs_date(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "t.txt")
            with open(p, "w") as f:
                f.write("[10:00 AM] You: agent\n")
            code, _ = run(wait_log, ["from-transcript", p])
            self.assertEqual(code, 2)
            out_csv = os.path.join(d, "log.csv")
            code, out = run(wait_log, ["from-transcript", p, "--date", "2027-01-05", "--out", out_csv])
            self.assertEqual(code, 0)
            self.assertTrue(os.path.exists(out_csv))


class Words(unittest.TestCase):
    def test_every_situation(self):
        for s in ["chat", "phone", "hold", "callback", "bot", "refused", "email"]:
            r = what_to_say.lines_for(s, "Netflix", 20, "2027-01-08 16:04", 30, today=dt.date(2027, 2, 1))
            self.assertTrue(r["say"] and r["tips"])
            self.assertTrue(r["in_effect"])
            if s in ("chat", "hold"):
                self.assertTrue(any("Netflix" in x for x in r["say"]), s)

    def test_callback_deadline(self):
        r = what_to_say.lines_for("callback", asked="2027-01-08 16:04")
        self.assertIn("end of Monday, 2027-01-11", r["say"][1])

    def test_chat_cites_law(self):
        r = what_to_say.lines_for("chat", "Comcast", today=dt.date(2027, 2, 1))
        self.assertIn("section 22627", r["say"][2])
        self.assertIn("Comcast", r["say"][2])


class Complaint(unittest.TestCase):
    def test_from_log(self):
        events, _ = wait_log.read_log(os.path.join(FX, "phone-callback-log.csv"))
        r = draft_complaint.build("Verizon", events, county="Fresno", want="A working phone line")
        text = r["ag_form"]["describe_complaint"]
        self.assertIn("Verizon", text)
        self.assertIn("2027-01-08 16:04", text)
        self.assertIn("22627(b)(1)(B)", text)
        self.assertNotIn(" you ", " " + text.replace("You", "") + " ")  # first person only
        self.assertIn("Fresno County", r["da_letter"])
        self.assertTrue(any("cpuc.ca.gov" in s for s in r["steps"]))
        for b in r["brackets_left"]:
            self.assertFalse(re.match(r"\[\d", b), b)

    def test_summary_only(self):
        r = draft_complaint.build("Acme Fitness", None, summary="The chat bot never offered an agent and looped",
                                  channel="chat")
        self.assertIn("never offered an agent", r["ag_form"]["describe_complaint"])
        self.assertIn("[what you want", r["ag_form"]["desired_resolution"])

    def test_cli_requires_input(self):
        code, _ = run(draft_complaint, ["--company", "Netflix"])
        self.assertEqual(code, 2)


class Regressions(unittest.TestCase):
    """Bugs found in the first real-input round (2026-12-19)."""

    def test_runs_isolated(self):
        import subprocess
        for sc in ["check_company.py", "what_to_say.py", "wait_log.py", "draft_complaint.py"]:
            p = subprocess.run([sys.executable, "-I", os.path.join(SKILL, "scripts", sc), "--help"], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, sc + p.stderr)

    def test_pipe_transcript(self):
        text = ("Jan 12, 2027 9:12:03 PM | Spectrum Virtual Assistant | Hi! How can I help?\n"
                "Jan 12, 2027 9:13:10 PM | You | agent please\n"
                "Jan 12, 2027 9:53:40 PM | Agent Kelly | Hi, my name is Kelly\n")
        events, _ = wait_log.parse_transcript(text, dt.date(2027, 1, 12))
        self.assertEqual([e["event"] for e in events], ["start", "request", "connected"])
        self.assertEqual(events[1]["time"], dt.datetime(2027, 1, 12, 21, 13, 10))
        text = "2027-01-12 21:14:15 | You | agent\n2027-01-12 21:20:00 | Maria | hi this is Maria from billing\n"
        events, _ = wait_log.parse_transcript(text, dt.date(2026, 12, 19))
        self.assertEqual(events[1]["time"].date(), dt.date(2027, 1, 12))

    def test_names_with_ai_are_people(self):
        text = ("[9:00 AM] You: human please\n[9:40 AM] Kai: Hi, I'm Kai\n"
                "[9:41 AM] You: are you a bot?\n[9:41 AM] Kai: No, I'm a real person\n")
        events, _ = wait_log.parse_transcript(text, dt.date(2027, 1, 5))
        self.assertNotIn("bot_claimed_human", [e["event"] for e in events])
        self.assertIn("connected", [e["event"] for e in events])

    def test_warn_without_me(self):
        text = "[9:00 AM] Dana Smith: representative\n[9:30 AM] Kelly: Hi, my name is Kelly\n"
        events, lines = wait_log.parse_transcript(text, dt.date(2027, 1, 5))
        w = wait_log.transcript_warnings(lines, None)
        self.assertTrue(any("--me" in x for x in w))

    def test_at_after_midnight(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "l.csv")
            run(wait_log, ["add", "request", "--log", p, "--at", "2027-01-19 23:58"])
            run(wait_log, ["add", "connected", "--log", p, "--at", "00:05"])
            events, _ = wait_log.read_log(p)
            self.assertEqual(events[-1]["time"], T("2027-01-20 00:05"))

    def test_new_year_observed_on_dec_31(self):
        self.assertTrue(H.holiday_name(dt.date(2027, 12, 31)))
        self.assertEqual(H.next_business_day_end(T("2027-12-30 10:00")).date(), dt.date(2028, 1, 3))

    def test_ca_holiday_on_saturday_not_moved(self):
        # Lincoln's Birthday 2028-02-12 is a Saturday: Friday 02-11 stays a business day
        self.assertIsNone(H.holiday_name(dt.date(2028, 2, 11)))

    def test_vague_callback_complaint(self):
        evs = [ev("2027-01-05 09:00", "request", "phone"), ev("2027-01-05 09:06", "vague_callback", "phone", "2-3 business days"),
               ev("2027-01-08 17:00", "missed", "phone")]
        r = draft_complaint.build("Wells Fargo", evs)
        text = r["ag_form"]["describe_complaint"]
        self.assertIn("no specific time", text)
        self.assertNotIn("appointment time.", text)
        self.assertIn("called back as promised", text)
        self.assertTrue(any("helpwithmybank" in s for s in r["steps"]))

    def test_tip_flag(self):
        r = what_to_say.lines_for("callback")
        self.assertTrue(any("--appointment " in t for t in r["tips"]))
        self.assertFalse(any("--at-appointment" in t for t in r["tips"]))

    def test_csv_date_time_columns(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.csv")
            with open(p, "w") as f:
                f.write("Date/Time,Event\n1/5/2027 4:50 PM,request\n1/5/2027 5:20 PM,connected\n")
            self.assertEqual(len(wait_log.read_log(p)[0]), 2)
            p = os.path.join(d, "b.csv")
            with open(p, "w") as f:
                f.write("Date,Time,Event\n1/5/2027,4:50 PM,request\n1/5/2027,5:20 PM,connected\n")
            events, problems = wait_log.read_log(p)
            self.assertEqual(problems, [])
            self.assertEqual(events[1]["time"], T("2027-01-05 17:20"))

    def test_address_names(self):
        for v in ["Colorado", "CO", "Denver, CO"]:
            self.assertEqual(check_company.check("Amazon", address=v, paid="yes", date=dt.date(2027, 2, 1))["verdict"], "likely not covered")
        self.assertEqual(check_company.tri_address("California"), "yes")

    def test_hospital_asks_topic(self):
        c = check_company.check
        self.assertEqual(c("Sutter Health", address="ca", paid="yes", date=dt.date(2027, 2, 1))["verdict"], "possibly covered")
        self.assertEqual(c("Sutter Health", address="ca", paid="yes", health_care="yes", date=dt.date(2027, 2, 1))["verdict"], "likely not covered")
        k = c("Kaiser", address="ca", paid="yes", date=dt.date(2027, 2, 1))
        self.assertEqual(k["sector"], "health-plan")
        self.assertTrue(any("dmhc" in s for s in draft_complaint.build("Kaiser", summary="x")["steps"]))

    def test_no_duplicate_notes(self):
        r = check_company.check("Wells Fargo", address="ca", paid="yes", date=dt.date(2027, 2, 1))
        self.assertEqual(len(r["notes"]), len(set(r["notes"])))

    def test_late_night_note(self):
        r = wait_log.analyze([ev("2027-01-05 23:00", "request", "phone"), ev("2027-01-05 23:40", "end", "phone")])
        self.assertTrue(any("late in the day" in n for n in r["notes"]))


class PonytailRound1(unittest.TestCase):
    """Ponytail review findings (2026-12-20), each reproduced first."""

    def test_no_prefix_match_delta_dental(self):
        self.assertEqual(H.find_company("Delta Dental"), (None, []))
        r = draft_complaint.build("Delta Dental", summary="x")
        self.assertEqual(r["company"], "Delta Dental")
        self.assertEqual(H.find_company("Comcast customer service")[0]["name"], "Comcast")
        self.assertEqual(H.find_company("Netflix, Inc.")[0]["name"], "Netflix")

    def test_at_earlier_step_same_day(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "l.csv")
            run(wait_log, ["add", "connected", "--log", p, "--at", "2027-01-05 10:00"])
            run(wait_log, ["add", "request", "--log", p, "--at", "09:40"])
            events, _ = wait_log.read_log(p)
            self.assertEqual(events[0]["time"], T("2027-01-05 09:40"))

    def test_missing_end_between_contacts(self):
        evs = [ev("2027-01-05 09:00", "start"), ev("2027-01-05 09:01", "request"), ev("2027-01-05 09:05", "connected"),
               ev("2027-01-06 14:00", "start"), ev("2027-01-06 14:00", "request"), ev("2027-01-06 15:00", "connected")]
        r = wait_log.analyze(evs)
        self.assertEqual([e["wait_minutes"] for e in r["episodes"]], [4.0, 60.0])
        self.assertEqual(len([f for f in r["findings"] if f["rule"] == "reach a person in 15 minutes"]), 1)
        evs = [ev("2027-01-05 09:00", "start"), ev("2027-01-05 09:01", "request"),
               ev("2027-01-06 09:00", "start"), ev("2027-01-06 09:00", "request"), ev("2027-01-06 09:04", "connected")]
        r = wait_log.analyze(evs)
        self.assertEqual(r["episodes"][1]["wait_minutes"], 4.0)
        self.assertEqual(r["episodes"][0]["closed_by"], "no end logged")
        self.assertTrue(any("No end was logged" in n for n in r["notes"]))

    def test_holds_per_call(self):
        def call(day):
            return [ev(day + " 09:00", "start"), ev(day + " 09:01", "request"), ev(day + " 09:05", "connected"),
                    ev(day + " 09:06", "hold"), ev(day + " 09:20", "resume"), ev(day + " 09:21", "hold"),
                    ev(day + " 09:35", "resume"), ev(day + " 09:40", "end")]
        r = wait_log.analyze(call("2027-01-05") + call("2027-01-06") + call("2027-01-07"))
        self.assertNotIn("total hold over 1 hour", [f["rule"] for f in r["findings"]])
        self.assertEqual(r["hold_totals"], {"1": 28.0, "2": 28.0, "3": 28.0})
        # same without start events: end still separates calls
        r = wait_log.analyze([e for e in call("2027-01-05") + call("2027-01-06") if e["event"] != "start"])
        self.assertNotIn("total hold over 1 hour", [f["rule"] for f in r["findings"]])

    def test_hours_to_midnight(self):
        h = H.parse_hours("Mon-Fri 8am-12am")
        self.assertTrue(H.in_hours(T("2027-01-05 21:00"), h))
        self.assertFalse(H.in_hours(T("2027-01-05 07:00"), h))
        r = wait_log.analyze([ev("2027-01-05 16:00", "request", "phone"), ev("2027-01-05 16:40", "end", "phone")], h)
        self.assertEqual(len(r["findings"]), 1)
        h = H.parse_hours("Mon-Sun 18:00-02:00")
        self.assertTrue(H.in_hours(T("2027-01-06 01:00"), h))
        self.assertFalse(H.in_hours(T("2027-01-06 03:00"), h))

    def test_before_law_warnings(self):
        r = what_to_say.lines_for("chat", "Comcast", today=dt.date(2026, 12, 20))
        self.assertFalse(r["in_effect"])
        self.assertIn("in effect January 1, 2027", r["say"][2])
        self.assertIn("takes effect January 1, 2027", r["tips"][0])
        r = draft_complaint.build("Comcast", [ev("2026-12-20 09:00", "request"), ev("2026-12-20 09:40", "connected")])
        self.assertTrue(r["warnings"] and "before January 1, 2027" in r["warnings"][0])
        self.assertIn("taking effect January 1, 2027", r["ag_form"]["describe_complaint"])
        r = draft_complaint.build("Comcast", [ev("2027-01-20 09:00", "request"), ev("2027-01-20 09:40", "connected")])
        self.assertEqual(r["warnings"], [])

    def test_minutes_wording(self):
        r = what_to_say.lines_for("hold", minutes=22, today=dt.date(2027, 2, 1))
        self.assertIn("on hold for 22 min.", r["say"][0])
        self.assertNotIn("min minutes", r["say"][0])

    def test_california_cities(self):
        for v in ["Los Angeles", "San Jose, CA", "123 Main St, Fresno, CA 93721", "Oakland, California"]:
            self.assertEqual(check_company.tri_address(v), "yes", v)
        self.assertEqual(check_company.tri_address("Springfield"), "unknown")
        self.assertEqual(check_company.check("Netflix", address="Denver", paid="yes", date=dt.date(2027, 2, 1))["verdict"], "possibly covered")

    def test_disconnected_phrase_not_end(self):
        text = ("[9:00 AM] You: agent\n[9:05 AM] Maria: Hi, my name is Maria. In case we get disconnected, your case is 123.\n"
                "[9:06 AM] Maria: Please hold while I check.\n[9:30 AM] Maria: Thanks for waiting.\n")
        events, _ = wait_log.parse_transcript(text, dt.date(2027, 1, 5))
        self.assertEqual([e["event"] for e in events], ["start", "request", "connected", "hold", "resume"])
        events, _ = wait_log.parse_transcript("[9:00 AM] You: agent\n[9:01 AM] System: The chat has ended.\n", dt.date(2027, 1, 5))
        self.assertEqual(events[-1]["event"], "end")

    def test_live_chat_assistant_is_not_a_claim(self):
        text = "[9:00 AM] Support Assistant: Hi! I'm a live chat assistant here to help.\n"
        events, _ = wait_log.parse_transcript(text, dt.date(2027, 1, 5))
        self.assertNotIn("bot_claimed_human", [e["event"] for e in events])
        text = "[9:00 AM] Support Assistant: Yes, I'm a real person.\n"
        events, _ = wait_log.parse_transcript(text, dt.date(2027, 1, 5))
        self.assertIn("bot_claimed_human", [e["event"] for e in events])

    def test_complaint_reports_skipped_rows(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "l.csv")
            with open(p, "w") as f:
                f.write("time,event\n2027-01-05 09:00,request\nsoon,hold\n2027-01-05 09:40,connected\n")
            code, out = run(draft_complaint, [p, "--company", "Netflix"])
            self.assertEqual(code, 0)
            self.assertIn("1 line of the log couldn't be read", out)

    def test_no_problem_no_letter(self):
        code, out = run(draft_complaint, [os.path.join(FX, "chat-ok-log.csv"), "--company", "Netflix"])
        self.assertEqual(code, 1)
        self.assertNotIn("Attorney General form", out)
        code, out = run(draft_complaint, [os.path.join(FX, "chat-ok-log.csv"), "--company", "Netflix", "--summary", "Refund never arrived"])
        self.assertEqual(code, 0)

    def test_windows_csv_and_bad_path(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "w.csv")
            with open(p, "wb") as f:
                f.write("time,event,note\r\n2027-01-05 09:00,request,caf\xe9 \u2013 billing\r\n2027-01-05 09:40,connected,\r\n".encode("cp1252"))
            events, problems = wait_log.read_log(p)
            self.assertEqual(len(events), 2)
            self.assertIn("caf\xe9", events[0]["note"])
            p16 = os.path.join(d, "u.csv")
            with open(p16, "w", encoding="utf-16") as f:
                f.write("time\tevent\n2027-01-05 09:00\trequest\n")
            self.assertEqual(len(wait_log.read_log(p16)[0]), 1)
            code, _ = run(wait_log, ["report", os.path.join(d, "nope.csv")])
            self.assertEqual(code, 2)
            code, _ = run(draft_complaint, [os.path.join(d, "nope.csv"), "--company", "Netflix"])
            self.assertEqual(code, 2)
            code, _ = run(wait_log, ["from-transcript", d, "--date", "2027-01-05"])
            self.assertEqual(code, 2)

    def test_late_callback(self):
        r = wait_log.analyze([ev("2027-01-05 09:00", "request", "phone"),
                              ev("2027-01-05 09:05", "appointment", "phone", appt="2027-01-06 10:00"),
                              ev("2027-01-06 13:30", "callback", "phone")])
        self.assertTrue(any(f["rule"] == "appointment kept" and "3 h 30 min" in f["text"] for f in r["findings"]))
        r = wait_log.analyze([ev("2027-01-05 09:00", "request", "phone"),
                              ev("2027-01-05 09:05", "appointment", "phone", appt="2027-01-06 10:00"),
                              ev("2027-01-06 10:05", "callback", "phone")])
        self.assertEqual(r["findings"], [])

    def test_public_bodies(self):
        r = check_company.check("UCLA Health", address="ca", paid="yes", date=dt.date(2027, 2, 1))
        self.assertEqual(r["verdict"], "likely not covered")

    def test_company_notes_not_repeated(self):
        import companies
        with open(companies.__file__) as fh:
            self.assertLess(len(fh.read().splitlines()), 220)
        r = check_company.check("Delta", address="ca", paid="yes", date=dt.date(2027, 2, 1))
        self.assertEqual(sum("Airline Deregulation Act" in n for n in r["notes"]), 1)


class Packaging(unittest.TestCase):
    def test_versions_match_and_description(self):
        with open(os.path.join(ROOT, ".claude-plugin", "plugin.json")) as f:
            plugin = json.load(f)
        with open(os.path.join(ROOT, ".claude-plugin", "marketplace.json")) as f:
            market = json.load(f)
        with open(os.path.join(SKILL, "SKILL.md")) as f:
            skill = f.read()
        v = re.search(r'version: "([^"]+)"', skill).group(1)
        self.assertEqual(plugin["version"], v)
        self.assertEqual(market["plugins"][0]["version"], v)
        desc = re.search(r"^description: (.*)$", skill, re.M).group(1)
        self.assertLessEqual(len(desc), 1024)
        self.assertNotRegex(desc, r"[<>]")

    def test_readme_footer(self):
        with open(os.path.join(ROOT, "README.md")) as f:
            last = f.read().rstrip().splitlines()[-1]
        self.assertEqual(last, "<sub>Made by Lorch Labs LLC · [lorchlabs.com](https://lorchlabs.com) · [admin@lorchlabs.com](mailto:admin@lorchlabs.com)</sub>")


class KitReview(unittest.TestCase):
    """Kit ponytail review and audit, 2026-12-21."""

    def test_14_add_keeps_semicolons_and_line_breaks(self):
        with tempfile.TemporaryDirectory() as d:
            log = os.path.join(d, "log.csv")
            with open(log, "w", newline="") as f:
                f.write("time;event;channel\n2027-01-05 09:00;request;chat")
            run(wait_log, ["add", "connected", "--log", log, "--at", "2027-01-05 09:10"])
            with open(log) as f:
                lines = f.read().splitlines()
            self.assertEqual(len(lines), 3)
            self.assertTrue(lines[2].startswith("2027-01-05 09:10;connected"))
            events, problems = wait_log.read_log(log)
            self.assertEqual(problems, [])
            self.assertEqual([e["event"] for e in events], ["request", "connected"])

    def test_15_from_transcript_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "log.csv")
            with open(out, "w") as f:
                f.write("keep me\n")
            code, _ = run(wait_log, ["from-transcript", os.path.join(FX, "chat-cable-transcript.txt"),
                                     "--date", "2027-01-05", "--out", out])
            self.assertNotEqual(code, 0)
            with open(out) as f:
                self.assertEqual(f.read(), "keep me\n")

    def test_16_appointment_without_time_ends_wait(self):
        res = wait_log.analyze([ev("2027-01-05 09:00", "request"), ev("2027-01-05 09:05", "appointment"),
                                ev("2027-01-07 15:00", "end")])
        self.assertFalse(any("15 minutes" in f["text"] and f["severity"].startswith("violation")
                             for f in res["findings"]))

    def test_17_other_state_beats_california_city(self):
        self.assertEqual(check_company.tri_address("Glendale, AZ"), "no")
        self.assertEqual(check_company.tri_address("Ontario, OR"), "no")
        self.assertEqual(check_company.tri_address("Glendale"), "yes")
        self.assertEqual(check_company.tri_address("Glendale, CA"), "yes")

    def test_30_wait_past_midnight(self):
        with tempfile.TemporaryDirectory() as d:
            log = os.path.join(d, "log.csv")
            with open(log, "w") as f:
                f.write("date,time,event\n2027-01-05,23:50,request\n,00:20,connected\n")
            events, problems = wait_log.read_log(log)
            self.assertEqual(problems, [])
            self.assertEqual(events[1]["time"], T("2027-01-06 00:20"))
            res = wait_log.analyze(events)
            self.assertTrue(any("22627(b)(1)" in f["cite"] for f in res["findings"]))


if __name__ == "__main__":
    unittest.main()
