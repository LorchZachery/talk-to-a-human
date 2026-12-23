# Talk to a Human: California AB 1609 Right to a Customer Service Agent

Talk to a Human is a free agent skill for Claude, ChatGPT, Codex and other AI agents that gets you a real person in customer service under AB 1609, California's customer service law from January 1, 2027. Stuck in a chatbot loop or a phone tree? Ask your AI assistant, and it checks whether the law covers the company, gives you the exact words to type or say, logs how long you wait, checks the wait against the law's time limits, and drafts a complaint to the California Attorney General if the company breaks them.

**[Guide and FAQ on lorchlabs.com](https://lorchlabs.com/skills/talk-to-a-human)**

> **Part of the [Business Compliance Kit](https://github.com/LorchZachery/business-compliance-kit).** This skill also ships in the free kit with seven other small-business compliance skills: 1099 contractor sorting, AI hiring notices, app store age laws, Android developer verification, app launch review, California SaaS sales tax and debt collector call rules. Install all eight with `npx skills add LorchZachery/business-compliance-kit`, or connect ChatGPT and other MCP clients to `https://compliance-mcp.lorchlabs.com/mcp`. [Kit guide on lorchlabs.com](https://lorchlabs.com/skills/business-compliance-kit).

From **January 1, 2027**, California's AB 1609 (Business and Professions Code 22625-22629) requires businesses with more than $500 million in revenue to let California customers ask for a human agent on every customer service channel, and to make a good-faith effort to connect them **within 15 minutes** or give a **specific callback time within one business day**. The law is newer than most AI models, so this skill gives the assistant **the rules as checked against the chaptered bill text** and **tested Python scripts** that do the coverage check and the time math.

> **Not legal advice.** The skill reads the words of the law as of the date in [ab1609.md](skills/talk-to-a-human/references/ab1609.md). Only public prosecutors can enforce AB 1609; it gives customers no right to sue. The skill can't place calls for you.

Works with **Claude Code, Claude.ai, ChatGPT, OpenAI Codex, Cursor, GitHub Copilot, Gemini CLI** and any agent that supports the open [Agent Skills](https://agentskills.io) format. The scripts are plain Python 3.9+ with no dependencies and work offline.

## Questions it answers

### How do I talk to a real person in customer service?
In a chat, type **"Agent"** on its own, then "I want to talk to a human customer service agent, please." On the phone, say **"Representative"** or **"Agent"**, or press 0. If that fails, cite the law: "Under California Business and Professions Code section 22627, I'm asking to be connected to a customer service agent." `what_to_say.py` gives the lines for chatbots, phone menus, long holds, callbacks, bots that won't hand off, and email-only companies.

### How do I speak to a representative instead of the automated phone menu?
Say **"Representative"** at the first prompt, or press 0, and repeat it once if the menu asks again. If the menu keeps looping, choose the billing or cancel option, which often reaches a person sooner, and note the time you first asked. From January 1, 2027, a covered company must connect California customers within 15 minutes of that ask or give a specific callback time within one business day. `wait_log.py` logs the wait and tells you if that limit was missed.

### What is California AB 1609, the AI chatbot customer service law?
A 2026 law (Statutes 2026, chapter 733) about customer service chatbots. Large businesses (over $500 million in annual revenue nationally) must not pass off a chatbot as a human, must offer a simple way to ask for a person on every channel during regular business hours, must try to connect you within 15 minutes or book a specific callback within one business day, must keep holds after connection under 15 minutes at a time and 1 hour total, and must post their customer service number on their website.

### Does the law cover my company?
It covers you when the company has more than $500 million in revenue, your **account address** is in California, and the issue is about goods or a service you pay for (a free tier isn't covered). CPUC-regulated phone and water service, hospitals (for health care calls), credit bureaus and business-only lines are exempt. `check_company.py` knows about 140 large companies, including which of their services are exempt.

### How long can a company keep me on hold in California?
Once you've reached a person, a covered company must make a good-faith effort to keep any single hold under **15 minutes** and the total of holds and transfer queues under **1 hour**. Before you reach a person, the limit is 15 minutes from when you ask, unless they give you a specific callback time within one business day.

### Does email or a contact form count?
No. Email, web contact forms and voicemail don't start the 15-minute clock. Use the company's live chat or phone line and ask for an agent there.

### How do I file a complaint against a company that won't let me talk to a human?
Write down when you asked for a person, what the company said and when you reached someone, or save the chat transcript. Then file with the [California Attorney General's consumer complaint form](https://oag.ca.gov/contact/consumer-complaint-against-business-or-company) or call 1-800-952-5225, and send a copy to your county district attorney. `draft_complaint.py` turns your wait log into the complaint text, with the sections of the law that were broken.

### Can I sue a company that won't let me talk to a human?
Not under AB 1609: only the Attorney General, district attorneys and some city attorneys can enforce it, with penalties up to $5,000 and then $10,000 per violation. What you can do is file a complaint. `draft_complaint.py` writes the text for the Attorney General's online form and a letter to your county district attorney, with your timeline and the sections broken, and names the industry regulator to copy (CPUC, FCC, CFPB, Department of Insurance, DMHC, DOT).

## How it compares

GetHuman lists phone numbers and menu shortcuts for each company, and the skill points you there for those. A general chatbot can suggest what to say, but it doesn't know AB 1609's exact rules or do the time math. This skill checks coverage company by company, logs your wait or reads your chat transcript, checks it against the 15-minute, one-business-day and hold limits with weekends and holidays counted, and drafts the Attorney General complaint from your own timeline. It is free, open source and not legal advice.

## Install

```bash
npx skills add LorchZachery/talk-to-a-human
```

Claude Code: `/plugin marketplace add LorchZachery/talk-to-a-human`, then `/plugin install talk-to-a-human`.

## Example

```text
$ python3 scripts/wait_log.py from-transcript chat.txt --date 2027-01-05 --out log.csv
| Asked            | Channel | Result                 |
| 2027-01-05 09:14 | chat    | connected after 27 min |

| Severity           | Rule                         | Law            |
| possible violation | reach a person in 15 minutes | 22627(b)(1)(A) |
| possible violation | hold over 15 minutes         | 22627(c)       |

$ python3 scripts/draft_complaint.py log.csv --company Xfinity --county Alameda
```

## Scripts

| Script | What it does |
|---|---|
| `check_company.py` | Reads the coverage tests (revenue, California account address, paid service, exemptions) for a company and your situation; `--list` shows the companies it knows. |
| `what_to_say.py` | The exact words for a chatbot, phone menu, long hold, callback offer, possible bot, refused request, or email-only company. |
| `wait_log.py` | `add` logs each step as it happens; `report` checks the 15-minute, one-business-day and hold limits; `from-transcript` reads a saved chat with timestamps. |
| `draft_complaint.py` | Attorney General form text, district attorney letter and regulator to copy, from your log or summary. |

## Law covered (checked 2026-12-19)

California AB 1609 (Zbur), Statutes 2026, chapter 733: Business and Professions Code sections 22625-22629, in effect January 1, 2027. Summary and sources in [ab1609.md](skills/talk-to-a-human/references/ab1609.md).

## License

[MIT](LICENSE)

<sub>Made by Lorch Labs LLC · [lorchlabs.com](https://lorchlabs.com) · [admin@lorchlabs.com](mailto:admin@lorchlabs.com)</sub>
