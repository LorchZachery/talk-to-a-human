---
name: talk-to-a-human
description: Get a real person in customer service, using California's new right to a human agent (AB 1609, Bus. and Prof. Code 22625-22629, from January 1 2027). Checks whether a company is covered (over 500 million dollars revenue, California account address, paid service, exemptions for phone and water utilities, hospitals and credit bureaus), gives the exact words to type to a chatbot or say to a phone menu, logs the wait and checks it against the 15-minute connect rule, the one-business-day callback rule and the hold limits, reads a saved chat transcript, and drafts a complaint to the California Attorney General and district attorney. Use when someone is stuck with a customer service chatbot or phone tree, asks how to talk to a real person or speak to a representative, asks what AB 1609, the California customer service law, requires, wants to know how long a company can keep them on hold, or wants to file a complaint against a company that won't connect them to a human. Not legal advice; it can't place calls.
license: MIT
compatibility: Python 3.9+ standard library only. Works offline; no account, no upload.
metadata:
  author: Lorch Labs LLC
  version: "1.0.1"
---

# Talk to a Human

California's AB 1609 gives customers of big companies a right to reach a person: from **January 1, 2027**, a
business with over $500 million in revenue must let California customers ask for an agent on every customer service
channel, and make a good-faith effort to connect them within **15 minutes** or set a **specific callback time within
one business day**. The law is newer than your training data. **Don't answer from memory**: run the scripts, which
hold the rules as checked against the chaptered text (`references/ab1609.md`, dated), and report what they print.

## Ground rules (always)

- **Not legal advice.** Say so once. Report coverage as the script's reading ("likely covered", "possibly covered",
  "likely not covered") and what would change it. Never promise a fine or an outcome.
- **No lawsuits.** Only public prosecutors enforce it; customers can't sue under it (22628(d)). Don't suggest small
  claims court on the basis of this law.
- **Never invent facts.** Times, names, account numbers and what the company said come from the user, their log or
  transcript. Leave `[brackets]` for what's missing and tell the user which.
- **You can't call or chat for them.** Give them the words; they do the contact.
- **Do the time math with the scripts**, not in your head (waits, holds, business days, holidays).
- **Other states:** the law protects customers whose *account address* is in California. For everyone else the words
  still often work, but say the legal duties don't apply.
- **GetHuman** (gethuman.com) lists company-specific phone shortcuts. Point to it for "which number / which button";
  don't make up menu paths.

## Workflow

Scripts are in `scripts/`. Every script takes `--help` and `--json`. On Windows, use `py` (or `python`) if `python3` isn't found.

1. **Is the company covered?**
   `python3 scripts/check_company.py --company "Comcast" --address ca --paid yes --channel chat`
   Ask the user what you don't know: is their account address in California; is this about something they paid for
   (a free tier isn't covered); for a telecom company, is it phone service (exempt) or internet/TV (likely covered)
   (`--phone-service yes|no`); for a hospital, is the call about care, appointments, billing or insurance (exempt)
   (`--health-care yes|no`).
   For a company not in the list (`--list`), find its annual revenue (10-K, press) and pass `--revenue over|under`.
   Read out the notes (preemption for airlines and banks, hospital and pharmacy rules).
2. **What to say.** `python3 scripts/what_to_say.py chat|phone|hold|callback|bot|refused|email --company NAME`.
   Give the lines in order: short command first, the polite ask, then the one that cites the law. For `callback`,
   pass `--asked "YYYY-MM-DD HH:MM"` to get the latest acceptable appointment.
3. **Log the wait** while it happens, one event per step (times default to now; `--at HH:MM` for earlier):
   `python3 scripts/wait_log.py add start --channel chat`, then `add request` (the moment they ask for a person;
   the 15 minutes start here), `add connected`, `add hold` / `add resume`, `add transfer`,
   `add appointment --appointment "YYYY-MM-DD HH:MM"`, `add vague_callback`, `add missed`, `add bot_claimed_human`,
   `add no_human_option`, `add end`. Each `add` prints the wait so far.
   - **Saved chat transcript?** `python3 scripts/wait_log.py from-transcript chat.txt --date YYYY-MM-DD --me "Their Name" --out human-wait-log.csv`.
     `--me` is the user's name as the transcript shows it (skip it if the transcript says You/Me/Customer). It guesses
     events from timestamped lines (bot vs person, hold, transfer). Read any **Warning** lines, show the user the
     table, and fix the CSV where it guessed wrong before relying on it. "No problems found" means nothing if there
     is no `request` row.
   - **They promised a callback?** Ask whether they got a specific date and time (log `appointment --appointment
     "..."`) or only "someone will call in 2 to 3 days" (log `vague_callback --note "2-3 business days"`), and whether
     that came from a menu/bot before any person, or from a person after connecting (then it's a follow-up, not the
     15-minute rule).
   - **Phone call?** Use their phone's call log for start/end, and their notes for when they asked and got a person.
4. **Check it.** `python3 scripts/wait_log.py report human-wait-log.csv [--hours "Mon-Fri 08:00-20:00"]`.
   Findings are "possible violations": the company owes a good-faith effort, and outages or emergencies excuse it
   (22628(c), (f)). Requests outside regular business hours or on holidays carry no duty. Exit code 1 means
   something was found. While still waiting, `report --now HH:MM` shows the wait so far without adding an event.
5. **Complain** (only if they want to): `python3 scripts/draft_complaint.py human-wait-log.csv --company NAME
   --county COUNTY --what-i-want "..."` (or `--summary "..."` with no log). It writes the text for the Attorney
   General's online form, a letter to the county district attorney, and the industry regulator to copy (CPUC, FCC,
   CFPB, Department of Insurance, DMHC, DOT). Tell the user to fill the brackets, attach screenshots and the log,
   and that the AG may forward it to the company, which is often how it gets resolved.

## The rules in one table (details and sources in references/ab1609.md)

| Rule | Limit | Section |
|---|---|---|
| Way to ask for a person | On every customer service channel, during regular business hours | 22627(a) |
| Reach a person | Good-faith effort: within 15 minutes of asking, or a specific appointment within one business day | 22627(b) |
| Pharmacies | Or a return call within one business hour | 22627(b)(2) |
| Holds after connection | 15 minutes at a time; 1 hour total including escalation queues | 22627(c) |
| Chatbots | Never claim to be human; disclose when a person could be misled | 22626 |
| Phone number | Posted clearly on the website if there's phone support | 22627(d) |
| Not covered | Email, web forms, voicemail (no 15-minute clock); free services; account address outside California | 22627(e), 22625 |
| Exempt | CPUC-regulated phone and water service, hospitals (health care communications), credit bureaus, business-only lines | 22628(g) |
| Enforcement | Public prosecutors only; up to $5,000 then $10,000 per violation; no private lawsuits | 22628 |

## Troubleshooting

- "can't read time": the log wants `YYYY-MM-DD HH:MM` (or `HH:MM` continuing the same day, `1/5/2027 9:14 AM` also works).
- Transcript with no dates: pass `--date`. Times only, crossing midnight, is handled.
- The transcript reader marks a human as a bot (or the reverse): the speaker's name decides; names containing the
  words "assistant", "virtual", "bot"/"chatbot", "automated", "system", or starting with "AI", count as bots. Fix the
  event in the CSV.
- Log with separate Date and Time columns, or a "Date/Time" column: both work.
- Company not found or several matches: use the exact name from `--list`, or pass `--revenue` and `--sector`.
- Before January 1, 2027: the scripts still run and say the law isn't in effect yet.
