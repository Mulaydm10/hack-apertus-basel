# Features: from Q&A bot to customer-care agent

Status: **planned**. Written 4 Dec 2026. Nothing below is built yet unless marked done.

## What CSS asked for (challenge deck, slides 4, 13, 14, 17)
1. Understands spoken Swiss German (other languages are a bonus). *Speech session, in progress.*
2. Answers with sources. **Done.**
3. Asks a clarifying question when a request is unclear. **Done.**
4. No recommendations on policies or franchise choice. **Done.**
5. No invented answers; gives a next step instead. **Done.**
6. No medical advice; refers to the 24/7 medical line. **Done.**

Constraint: runs in CSS's sovereign Phönix environment, Apertus only.

## What css.ch already offers ("Schnell erledigt → Selber erledigen")
Source: https://www.css.ch/de/privatkunden/schnell-erledigt/selber-erledigen.html

Every task has three ways in: a **web form without login** (8-digit customer number plus date of birth, then
the steps Starten → Erfassen → Senden → Erledigt, protected by reCAPTCHA), **myCSS** (login, e.g.
`my.css.ch/entry/profile/address-mutation`), or the **phone line 0844 277 277** (Mon–Fri 8–18, about 3 min wait).

| Group | Forms |
|---|---|
| Etwas melden (report something) | New address, accident, civil status, payout account, death |
| Versicherung anpassen (change your insurance) | Franchise, insurance model, family doctor, accident cover, pause basic insurance (military service) |
| Bestellung & Download (order or download) | Tax statement, tax statement for a deceased person, insurance confirmation, insurance card, copy of the policy |
| myCSS | Submit bills, check benefits ("Was zahlt die CSS?") |

Rules found on the pages, which the agent can use as verified facts:
- **Franchise:** a decrease must be reported by the last working day of November, an increase by the last
  working day of December. The change applies from 1 January.
- **Address change:** the premium can change at the new place of residence, and a new policy follows.

## What we add: a voice agent that gets things done
**Gap:** css.ch has the forms, but the customer has to find the right one, understand the deadline and type
everything in. On the phone, the service centre does this by hand (8–18 only).

### F1 Task finder ("live navigation")
The caller says what they need in their own words ("I moved", "I want a higher franchise", "I need my tax
statement"). The agent names the right css.ch task, says whether it is still possible now (deadline check
in code), lists what the caller will need (customer number, date of birth, new address), and opens or links
the exact page. The page is shown next to the call in the /app page.

### F2 Guided form filling
The agent asks for the form's fields one at a time by voice, validates each in code (date, postcode,
amount, deadline) and reads everything back for confirmation. Output: a filled summary the customer pastes
or confirms on the real form or in myCSS. **The agent never submits for the customer.** The form's
reCAPTCHA and login stay with the customer.

Priority flows:
1. **Change franchise.** Deadline logic plus the no-recommendation rule; a strong demo for 4 December
   (increase still possible until the last working day of December, decrease no longer).
2. **Report new address.** Simple fields; mentions the premium and new-policy consequence.
3. **Submit a bill / "Was zahlt die CSS?"** Uses the 2 sample bills from the challenge data and our
   calculator.
4. **Cancellation letter for a change of insurer.** Generated as a PDF to sign, with the 30 November
   deadline check.

### F3 Handover with a filled summary
Anything the agent cannot do goes to a human (ops console) with the task, the fields collected so far and
the open question, so the advisor does not start from zero.

### Rules
- Nothing is sent to CSS systems. We have no access, and pretending otherwise hurts "feasibility".
- Personal data (customer number, date of birth, address) stays in the form summary only. It is redacted
  before any Apertus call and never stored in traces.
- Everything is read back before output. A deadline comes from code, never from the model.

## Build order (deadline Sat 5 Dec, 14:30)
1. Task catalogue (tasks, fields, deadlines, URLs) as data, plus task-finder routing. Small and testable.
2. F2 form-filling state machine for "change franchise", then "new address".
3. "Erledigen" section in /app: the task card shows fields filling in live while the caller talks.
4. F3 handover summary in the ops console.
5. Bill flow on the sample bills, if time allows.
