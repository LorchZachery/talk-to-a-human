# Real-input round 1 (2026-12-19)

A fresh agent followed SKILL.md on five scenarios with messy inputs it wrote itself (pipe-separated and
"Name (time):" transcripts, an Excel CSV with BOM and extra columns, a phone narrative, live logging across midnight,
coverage questions for Kaiser, Experian, 24 Hour Fitness, Amazon from Denver, AT&T Fiber). All the numbers it checked
by hand were right. Fixed, each with a regression test in `tests/test_skill.py` (class Regressions):

- scripts failed under `python3 -I` (script folder not on sys.path)
- `Date | Speaker | text` transcripts misread (PM dropped, today's date used); month-name dates weren't detected
- speaker names containing "ai"/"auto" (Kai, Autumn) treated as bots, giving a false 22626(a) finding
- no warning when no customer lines or no request were found (now suggests `--me`)
- `add --at 00:05` after a 23:58 event went to the earlier day
- New Year's Day observed on Dec 31 missed; CA-only holidays on a Saturday no longer moved to Friday
- vague callback with no person was only a "check"; now a possible violation of 22627(b)(1); "missed" with no
  appointment no longer says an appointment was missed, and the complaint says "No one called back as promised"
- tip used a wrong flag (`--at-appointment`)
- `Date/Time` column and separate Date + Time columns rejected
- `--address Colorado/CO/denver` read as unknown
- hospitals now ask whether the call is about health care (`--health-care`); Kaiser is a health plan (DMHC)
- national banks: OCC (helpwithmybank.gov) instead of DFPI; parent-revenue claim removed
- duplicate notes; transcript reader exit code 1 on findings; untimed "Chat ended" line becomes an end event;
  late-night requests with no `--hours` get a note
