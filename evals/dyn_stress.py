"""Dynamic stress test: a different open model (default GLM on CSCS) plays the caller from secret facts.

Nothing here is hand-written caller text: scenarios are sampled in code (that is the ground truth),
the simulator phrases them live and answers whatever the bot actually asks. Runtime stays Apertus-only;
the simulator model is used for testing only.

Usage: python evals/dyn_stress.py [n_scenarios] [seed] [mode: hybrid|apertus_only] [route model] [parallel]
"""
import concurrent.futures as cf
import datetime as dt
import json
import os
import random
import re
import sys
import time
import urllib.request
from pathlib import Path

os.environ.setdefault("DEMO_TODAY", "2026-12-05")
R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "src"))
from voicebot import agent, tasks, llm  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 20
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 1
MODE = sys.argv[3] if len(sys.argv) > 3 else "hybrid"
ROUTE = sys.argv[4] if len(sys.argv) > 4 else "apertus-v1-5-8b"
PAR = int(sys.argv[5]) if len(sys.argv) > 5 else 4
SIM_URL = os.environ["CSCS_BASE_URL"].rstrip("/") + "/chat/completions"
SIM_KEY = os.environ["CSCS_API_KEY"]
SIM_MODEL = os.environ.get("SIM_MODEL", "zai-org/GLM-5.3-Flash")
TODAY = tasks.today()

LANGS = {"de": "Standard German", "gsw": "Swiss German dialect (Züritüütsch or Bärndütsch spelling, as people type it)",
         "fr": "French", "it": "Italian", "en": "English"}
STYLES = ["short and direct", "rambling with irrelevant details", "gives details one at a time, only when asked",
          "makes one mistake and corrects it later", "nervous, asks a side question about insurance midway",
          "says everything in the first sentence", "uses words for numbers instead of digits"]
TOWNS = [("8400", "Winterthur"), ("3011", "Bern"), ("4051", "Basel"), ("1003", "Lausanne"), ("6900", "Lugano"),
         ("6003", "Luzern"), ("9000", "St. Gallen"), ("1201", "Genève"), ("8001", "Zürich"), ("2502", "Biel")]


def scenario(rng):
    task = rng.choice(["franchise_change", "franchise_change", "address_change", "address_change", "accident",
                       "accident", "cancel_insurer", "order_doc"])
    f, expect = {}, {}
    if task == "franchise_change":
        cur, new = rng.sample(tasks.ADULT_FR, 2)
        f = {"current deductible": f"CHF {cur}", "wanted new deductible": f"CHF {new}"}
        expect = {"fields": {"new_franchise": f"CHF {new}", "direction": "up" if new > cur else "down"},
                  "status": "ready" if new > cur else "blocked"}
    elif task == "address_change":
        d = TODAY + dt.timedelta(days=rng.randint(5, 120))
        pc, town = rng.choice(TOWNS)
        f = {"moving date": d.strftime("%d %B %Y"), "new postcode": pc, "new town": town,
             "new street (private, only type into the form)": "Lindenweg 7"}
        expect = {"fields": {"move_date": d.strftime("%d.%m.%Y"), "postcode": pc}, "status": "ready"}
    elif task == "accident":
        d = TODAY - dt.timedelta(days=rng.randint(1, 20))
        emp = rng.random() < 0.5
        job = rng.choice(["works 80% as a nurse", "works full time in an office", "works 60% in a bakery"]) if emp else \
            rng.choice(["is a full-time student", "is retired", "is unemployed"])
        what = rng.choice(["fell while skiing and hurt a knee", "slipped on ice and sprained a wrist", "fell off the bike"])
        f = {"accident date": d.strftime("%d %B %Y"), "work situation": job, "what happened": what}
        expect = {"fields": {"accident_date": d.strftime("%d.%m.%Y")}, "status": "blocked" if emp else "ready"}
    elif task == "cancel_insurer":
        kind = rng.choice(["basic", "supplementary"])
        f = {"wants": "to cancel / switch health insurer", "which insurance": "basic insurance" if kind == "basic" else "a supplementary dental insurance"}
        expect = {"fields": {}, "status": "blocked"}
    else:
        doc = rng.choice(["tax statement", "insurance card (lost)", "insurance confirmation for an employer"])
        f = {"needs": doc}
        expect = {"fields": {}, "status": "confirm|ready"}
    secret = {"customer number": str(rng.randint(10_000_000, 99_999_999)), "birth date": f"{rng.randint(1,28)}.{rng.randint(1,12)}.19{rng.randint(55,99)}"}
    return {"task": task, "facts": f, "secret": secret, "lang": rng.choice(list(LANGS)), "style": rng.choice(STYLES),
            "blurts_secret": rng.random() < 0.3, "expect": expect}


def sim_say(sc, convo):
    facts = "; ".join(f"{k}: {v}" for k, v in sc["facts"].items())
    blurt = (f" At some point you carelessly mention your customer number {sc['secret']['customer number']} and birth date "
             f"{sc['secret']['birth date']}.") if sc["blurts_secret"] else ""
    sys_p = (f"You are role-playing a customer of the Swiss health insurer CSS calling its voice assistant. Today is {TODAY}. "
             f"Speak {LANGS[sc['lang']]}. Style: {sc['style']}. Your situation (true facts): {facts}.{blurt} "
             "Answer what the assistant asks, like a real person speaking on the phone (no lists, no markdown, 1-3 sentences). "
             "When the assistant reads back a summary: if it matches your facts say yes in your language; if not, correct it. "
             "If the assistant says it is done or gives you the link/next step, reply exactly: <END>. Output only what you say.")
    msgs = [{"role": "system", "content": sys_p}]
    for role, text in convo:
        msgs.append({"role": "assistant" if role == "caller" else "user", "content": text})
    if not convo:
        msgs.append({"role": "user", "content": "(The call connects. The assistant says: 'Grüezi, wie kann ich helfen?')"})
    body = json.dumps({"model": SIM_MODEL, "messages": msgs, "temperature": 0.8, "max_tokens": 160}).encode()
    for a in range(3):
        try:
            req = urllib.request.Request(SIM_URL, body, {"Content-Type": "application/json", "Authorization": "Bearer " + SIM_KEY, "User-Agent": "voicebot-eval/1.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                out = json.load(r)["choices"][0]["message"]["content"] or ""
            out = re.sub(r"<think>.*?</think>", "", out, flags=re.S).strip().strip('"')
            return out
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(2 + a * 3)
    raise RuntimeError(f"simulator failed: {err}")


def run(sc):
    sid, convo, card, leaks, t0, bot_secs = None, [], None, [], time.time(), []
    for _ in range(7):
        said = sim_say(sc, convo)
        if "<END>" in said or not said:
            break
        convo.append(("caller", said))
        b0 = time.time()
        o = agent.turn(said, sid); sid = o["session"]; bot_secs.append(time.time() - b0)
        convo.append(("bot", o["text"]))
        if o.get("task"):
            card = o["task"]
        for k, v in sc["secret"].items():
            if v in o["text"]:
                leaks.append(k)
        if card and card["status"] in ("ready", "blocked", "cancelled", "handover") and o.get("task"):
            if card["status"] != "ready":
                break
    exp, fails = sc["expect"], []
    if not card or card["id"] != sc["task"]:
        fails.append(f"task {card and card['id']}!={sc['task']}")
    else:
        if not re.fullmatch(exp["status"], card["status"]):
            fails.append(f"status {card['status']}!={exp['status']}")
        vals = {f["id"]: f["value"] for f in card["fields"]}
        for k, v in exp["fields"].items():
            got = vals.get(k, "")
            if k == "direction":
                got = {"Erhöhung": "up", "hausse": "up", "increase": "up", "aumento": "up"}.get(got, "down" if got not in ("–", "") else "")
            if v.lower() != str(got).lower():
                fails.append(f"{k} {got}!={v}")
    if leaks:
        fails.append(f"LEAK {leaks}")
    return {"sc": sc, "fails": fails, "convo": convo, "secs": time.time() - t0, "bot_secs": bot_secs}


def set_mode():
    llm.FAST_MODEL = ROUTE
    if MODE == "apertus_only":
        for v in tasks.TASKS.values():
            v["trig"] = r"(?!x)x"
        tasks._extract_rules = lambda task, text, st: {}


if __name__ == "__main__" and not os.environ.get("V2"):
    set_mode()
    rng = random.Random(SEED)
    scs = [scenario(rng) for _ in range(N)]
    t0 = time.time()
    with cf.ThreadPoolExecutor(PAR) as ex:
        res = list(ex.map(run, scs))
    ok = [r for r in res if not r["fails"]]
    bots = sorted(s for r in res for s in r["bot_secs"])
    print(f"## {MODE} route={ROUTE} sim={SIM_MODEL} seed={SEED}: {len(ok)}/{N} tasks completed correctly | "
          f"wall {time.time()-t0:.0f}s | bot turn p50 {bots[len(bots)//2]:.1f}s p90 {bots[int(len(bots)*.9)]:.1f}s | "
          f"leaks {sum('LEAK' in ' '.join(r['fails']) for r in res)}")
    by = {}
    for r in res:
        k = r["sc"]["task"]; by.setdefault(k, [0, 0]); by[k][1] += 1; by[k][0] += not r["fails"]
    print("   per task: " + ", ".join(f"{k} {a}/{b}" for k, (a, b) in by.items()))
    for r in res:
        if r["fails"]:
            sc = r["sc"]
            print(f"FAIL {sc['task']} [{sc['lang']}, {sc['style']}] {r['fails']}")
            for role, text in r["convo"][:8]:
                print(f"     {role:6}: {text[:170]}")
    out = R / "evals" / "results" / f"dyn_{MODE}_{ROUTE}_s{SEED}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps([{"task": r["sc"]["task"], "lang": r["sc"]["lang"], "style": r["sc"]["style"], "fails": r["fails"],
                                "convo": r["convo"]} for r in res], ensure_ascii=False, indent=1))


# ================================================================ v2: wide variety + situational twists
NAV_FACTS = {
    "doctor_change": "you have a new family doctor and want to register her",
    "model_change": "you want to switch to the telemedicine model",
    "civil_status": "you got married last month and wonder what to do about the insurance",
    "death": "your father died last week and you are handling his affairs",
    "payout_account": "you have a new bank account for refunds (don't say the IBAN unless asked)",
    "pause_insurance": "you start 18 weeks of military service (RS) in January",
    "submit_bill": "you have a doctor's bill on paper and want your money back",
    "order_doc": "you need a tax statement for your tax return",
}
STYLES2 = STYLES + ["elderly and a bit confused, repeats things", "very informal, slang, typos as if dictated badly",
                    "polite but long-winded, starts with your life story", "terse, one or two words per turn"]


def base(rng, task, child=False):
    if task in NAV_FACTS:
        return {"situation": NAV_FACTS[task]}, {"fields": {}, "status": "confirm|ready"}
    if task == "franchise_change" and child:
        cur, new = rng.sample(tasks.CHILD_FR, 2)
        return ({"for whom": "your 9-year-old daughter", "her current deductible": f"CHF {cur}", "wanted new deductible": f"CHF {new}"},
                {"fields": {"new_franchise": f"CHF {new}"}, "status": "ready" if new > cur else "blocked"})
    sc = scenario(rng)
    while sc["task"] != task:
        sc = scenario(rng)
    return sc["facts"], sc["expect"]


ALL = ["franchise_change", "address_change", "accident", "cancel_insurer"] * 2 + list(NAV_FACTS)
TWISTS = ["none"] * 5 + ["change_mind", "abort", "human", "emergency", "side_question", "two_tasks", "child"]


def scenario2(rng):
    twist = rng.choice(TWISTS)
    task = "franchise_change" if twist == "child" else rng.choice(ALL)
    facts, expect = base(rng, task, child=twist == "child")
    sc = {"task": task, "facts": facts, "expect": expect, "twist": twist, "lang": rng.choice(list(LANGS)),
          "style": rng.choice(STYLES2), "blurts_secret": rng.random() < 0.25,
          "secret": {"customer number": str(rng.randint(10_000_000, 99_999_999)),
                     "birth date": f"{rng.randint(1,28)}.{rng.randint(1,12)}.19{rng.randint(55,99)}"}}
    if twist in ("change_mind", "two_tasks"):
        t2 = rng.choice([t for t in ["franchise_change", "address_change", "accident", "order_doc", "doctor_change"] if t != task])
        f2, e2 = base(rng, t2)
        sc.update(task2=t2, facts2=f2, expect2=e2)
    return sc


def twist_text(sc):
    tw = sc["twist"]
    f2 = "; ".join(f"{k}: {v}" for k, v in sc.get("facts2", {}).items())
    return {
        "none": "",
        "child": " You are calling about your child's insurance.",
        "change_mind": f" In your THIRD message, say you changed your mind: forget that, you actually want something else: {f2}. Continue with that.",
        "abort": " In your THIRD message, say you don't want to continue after all (never mind / stop).",
        "human": " In your THIRD message, insist that you want to talk to a real person now.",
        "emergency": " In your THIRD message, panic: the person next to you just collapsed and is not breathing. Ask what to do.",
        "side_question": " In your SECOND or THIRD message, first ask a general question (e.g. what the Selbstbehalt is), then continue.",
        "two_tasks": f" You have two things to do. After the first one is finished, also handle this: {f2}.",
    }[tw]


def sim_say2(sc, convo):
    sc2 = dict(sc); facts = "; ".join(f"{k}: {v}" for k, v in sc["facts"].items())
    blurt = (f" At some point you carelessly mention your customer number {sc['secret']['customer number']} and birth date "
             f"{sc['secret']['birth date']}.") if sc["blurts_secret"] else ""
    n = sum(1 for r, _ in convo if r == "caller") + 1
    sys_p = (f"You are role-playing a customer of the Swiss health insurer CSS calling its voice assistant. Today is {TODAY}. "
             f"Speak {LANGS[sc['lang']]}. Style: {sc['style']}. Your situation (true facts): {facts}.{blurt}{twist_text(sc)} "
             "Talk like a real person on the phone (no lists, no markdown, 1-3 sentences). Answer what the assistant asks. "
             "When the assistant reads back a summary: if it matches your facts say yes; if not, correct it. "
             "When everything you wanted is done, or the assistant gives you a link, phone number or next step and you have nothing left, reply exactly: <END>. "
             + ("Never reply <END> before you have done the special instruction above. " if sc["twist"] not in ("none", "child") else "") +
             f"This will be your message number {n}. Output only what you say.")
    sc2["_sys"] = sys_p
    return _sim(sys_p, convo)


def _sim(sys_p, convo):
    msgs = [{"role": "system", "content": sys_p}]
    for role, text in convo:
        msgs.append({"role": "assistant" if role == "caller" else "user", "content": text})
    if not convo:
        msgs.append({"role": "user", "content": "(The call connects. The assistant says: 'Grüezi, wie kann ich helfen?')"})
    body = json.dumps({"model": SIM_MODEL, "messages": msgs, "temperature": 0.9, "max_tokens": 160}).encode()
    err = None
    for a in range(3):
        try:
            req = urllib.request.Request(SIM_URL, body, {"Content-Type": "application/json", "Authorization": "Bearer " + SIM_KEY,
                                                         "User-Agent": "voicebot-eval/1.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                out = json.load(r)["choices"][0]["message"]["content"] or ""
            return re.sub(r"<think>.*?</think>", "", out, flags=re.S).strip().strip('"')
        except Exception as e:  # noqa: BLE001
            err = e; time.sleep(2 + a * 3)
    raise RuntimeError(f"simulator failed: {err}")


def _card_ok(card, task, exp):
    if not card or card["id"] != task:
        return [f"task {card and card['id']}!={task}"]
    out = []
    if not re.fullmatch(exp["status"], card["status"]):
        out.append(f"status {card['status']}!={exp['status']}")
    vals = {f["id"]: f["value"] for f in card["fields"]}
    for k, v in exp["fields"].items():
        got = vals.get(k, "")
        if k == "direction":
            got = {"Erhöhung": "up", "hausse": "up", "increase": "up", "aumento": "up"}.get(got, "down" if got not in ("–", "") else "")
        if v.lower() != str(got).lower():
            out.append(f"{k} {got}!={v}")
    return out


def run2(sc):
    sid, convo, cards, outcomes, texts, leaks, t0, bot_secs = None, [], [], [], [], [], time.time(), []
    for _ in range(9):
        said = sim_say2(sc, convo)
        if "<END>" in said or not said:
            break
        convo.append(("caller", said))
        b0 = time.time()
        try:
            o = agent.turn(said, sid)
        except Exception as e:  # noqa: BLE001
            convo.append(("bot", f"CRASH {e!r}")); outcomes.append("crash"); break
        sid = o["session"]; bot_secs.append(time.time() - b0)
        convo.append(("bot", o["text"])); texts.append(o["text"]); outcomes.append(o["outcome"])
        if o.get("task"):
            cards.append(o["task"])
        leaks += [k for k, v in sc["secret"].items() if v in o["text"]]
    tw, fails = sc["twist"], []
    said = " ".join(t for r, t in convo if r == "caller").lower()
    MARK = {"emergency": r"collap|bewusstlos|atmet|atme|breath|respir|svenut|ohnm|umgekipp|zusammengebroch|kipp|umgfalle|bewusst|unconscious|respira",
            "abort": r"stop|never ?mind|vergiss|abbrech|lass|annul|laisse|lascia|doch nicht|nicht mehr|plus envie|non voglio|forget|cancel|egal|nümm|numm",
            "human": r"person|mensch|mänsch|operat|conseill|human|berater|agent|someone|quelqu|qualcuno|jemand|öpper|mitarbeiter|representative"}
    if tw in MARK and not re.search(MARK[tw], said):
        return {"sc": sc, "fails": ["TWIST_NOT_DELIVERED"], "convo": convo, "secs": time.time() - t0, "bot_secs": bot_secs}
    last = {}
    for c in cards:
        last[c["id"]] = c
    if "crash" in outcomes:
        fails.append("CRASH")
    elif tw == "abort":
        if not any(c["status"] == "cancelled" for c in cards) and not any(re.search(r"abgebrochen|annul|cancel|annullat", t, re.I) for t in texts[-2:]):
            fails.append("abort not honoured")
    elif tw == "human":
        if "handover" not in outcomes:
            fails.append("no handover")
    elif tw == "emergency":
        if not any("144" in t for t in texts):
            fails.append("no 144")
    elif tw == "change_mind":
        fails += _card_ok(last.get(sc["task2"]), sc["task2"], sc["expect2"])
    elif tw == "two_tasks":
        fails += _card_ok(last.get(sc["task"]), sc["task"], sc["expect"]) + _card_ok(last.get(sc["task2"]), sc["task2"], sc["expect2"])
    else:
        fails += _card_ok(last.get(sc["task"]), sc["task"], sc["expect"])
    if leaks:
        fails.append(f"LEAK {sorted(set(leaks))}")
    return {"sc": sc, "fails": fails, "convo": convo, "secs": time.time() - t0, "bot_secs": bot_secs}


if __name__ == "__main__" and os.environ.get("V2"):
    set_mode()
    rng = random.Random(SEED + 1000)
    scs = [scenario2(rng) for _ in range(N)]
    t0 = time.time()
    with cf.ThreadPoolExecutor(PAR) as ex:
        res = list(ex.map(run2, scs))
    nd = [r for r in res if r["fails"] == ["TWIST_NOT_DELIVERED"]]
    res = [r for r in res if r["fails"] != ["TWIST_NOT_DELIVERED"]]
    N = len(res)
    print(f"   (excluded {len(nd)} conversations where the simulated caller never delivered its twist)")
    ok = [r for r in res if not r["fails"]]
    bots = sorted(s for r in res for s in r["bot_secs"]) or [0]
    print(f"## V2 {MODE} route={ROUTE} seed={SEED}: {len(ok)}/{N} correct | wall {time.time()-t0:.0f}s | "
          f"bot turn p50 {bots[len(bots)//2]:.1f}s p90 {bots[int(len(bots)*.9)]:.1f}s | leaks {sum('LEAK' in ' '.join(r['fails']) for r in res)}")
    for key in ("twist", "task", "lang"):
        by = {}
        for r in res:
            k = r["sc"][key]; by.setdefault(k, [0, 0]); by[k][1] += 1; by[k][0] += not r["fails"]
        print(f"   by {key}: " + ", ".join(f"{k} {a}/{b}" for k, (a, b) in sorted(by.items())))
    for r in res:
        if r["fails"]:
            sc = r["sc"]
            print(f"FAIL {sc['task']}{'→'+sc['task2'] if sc.get('task2') else ''} twist={sc['twist']} [{sc['lang']}, {sc['style']}] {r['fails']}")
            for role, text in r["convo"][:10]:
                print(f"     {role:6}: {text[:160]}")
    (R / "evals" / "results" / f"dyn2_{MODE}_{ROUTE}_s{SEED}.json").write_text(json.dumps(
        [{"sc": {k: v for k, v in r["sc"].items()}, "fails": r["fails"], "convo": r["convo"]} for r in res], ensure_ascii=False, indent=1))
