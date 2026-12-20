# Ponytail review + audit round 1 (2026-12-20, Mac)

Reports: ~/Projects/lorch-labs/ponytail/talk-to-a-human-{review,audit}.md on the Mac. Tests 62/62, plugin validate OK,
trigger tests 11/12 (the miss was a bad negative case: a vCard question correctly loaded vcf-contacts-converter; replaced).
All findings fixed, each with a test in `tests/test_skill.py` (class PonytailRound1):

Must fix
1. "Delta Dental" matched Delta Air Lines: company lookup is exact now (after dropping Inc, customer service, billing...).
2. `add --at HH:MM` for an earlier step went to tomorrow: picks the same or next day, whichever is nearer the last event.
3. A contact with no end logged swallowed the next one: a new `start` closes it and says so.
4. Holds from separate calls were added together: the 1-hour total is per contact.
5. Hours ending at midnight ("8am-12am") or overnight turned the check off.
6. No warning before 2027-01-01 in the complaint and wording: both now say the law takes effect January 1, 2027.
7. "22 min minutes" wording.
8. "Los Angeles", "San Jose, CA" read as not California: CA cities and ", CA" addresses count; unknown places ask.
9. "in case we get disconnected" ended the chat: end phrases are stricter.

Should fix
- "I'm a live chat assistant" no longer counts as a bot claiming to be human.
- The complaint says which log lines it skipped.
- A log with no problem produces no letter (exit 1) unless `--summary` describes another problem.
- Excel on Windows (cp1252) and UTF-16 CSVs read; a wrong path or a folder gives a clean error.
- A callback more than 15 minutes after the appointment is flagged for checking.
- UCLA Health is a public body (not covered).
- A wording test that could never fail now checks the company name.
- companies.py keeps one note per sector (172 lines, was ~640).
