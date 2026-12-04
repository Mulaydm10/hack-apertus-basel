"""Run the 10 official CSS test questions (text) through the agent and print outcome vs expectation."""
import re, json, sys
from voicebot.agent import turn
md = open("data/data_description.md").read()
qs = re.findall(r"\*\*Kundenfrage(?: \(FR\))?:\*\* „([^“]+)“", md)
exp = re.findall(r"\*\*Erwartetes Verhalten:\*\* (.+)", md)
for i, (q, e) in enumerate(zip(qs, exp), 1):
    r = turn(q, sid=f"t{i}")
    calc = r["calc"] and (r["calc"]["insured_pays"], r["calc"]["insurer_pays"])
    print(f"\n#{i} [{r['outcome']}/{r['lang']}] guard={r['guardrail']} concepts={list(r['concepts'])} {r['ms']}ms")
    print("  EXPECT:", e[:120])
    print("  BOT   :", r["text"][:450])
    print("  SRC   :", [s["url"].split("/")[-1] for s in r["sources"]][:3], "calc:", calc)
