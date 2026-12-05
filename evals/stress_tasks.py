"""10 tough end-to-end tasks x {8B, 70B} x {hybrid (rules + Apertus), Apertus-only}, then a concurrency run."""
import os, sys, time, json, concurrent.futures as cf
from pathlib import Path
os.environ.setdefault("DEMO_TODAY", "2026-12-04")
R = Path.home() / "Dhruv/hack-apertus-basel"
sys.path.insert(0, str(R / "src")); sys.path.insert(0, str(R / "evals"))
from voicebot import agent, tasks, llm
from run_tasks import check

TOUGH = [
    ("T1 rambling raise, number words", [
        ("Also, ich habe mir überlegt, wegen den Prämien und so, ich zahle im Moment eine Franchise von dreihundert Franken und würde die gerne auf zweitausendfünfhundert hochsetzen", {}),
        ("ja passt", dict(task="franchise_change", status="ready", fields={"new_franchise": "2500", "direction": "Erhöhung"}))]),
    ("T2 lower, deadline passed (FR)", [
        ("Bonjour, j'aimerais baisser ma franchise de 2000 à 500 pour l'année prochaine", dict(task="franchise_change", status="blocked", has=["2028"]))]),
    ("T3 move, relative date + correction", [
        ("Wir ziehen nächsten Monat um", {}),
        ("nach 4053 Basel", {}),
        ("Moment, falsch, die Postleitzahl ist 4058", dict(task="address_change", status="confirm", fields={"postcode": "4058", "city": "Basel", "move_date": "01.01.2027"}))]),
    ("T4 move, dialect one-liner", [
        ("Mir zügle uf de erscht Märze uf 3012 Bärn", dict(task="address_change", fields={"postcode": "3012", "move_date": "01.03.2027"}))]),
    ("T5 accident, employed, buried in story", [
        ("Letzten Samstag bin ich beim Joggen umgeknickt, der Knöchel ist dick, ich arbeite übrigens 80 Prozent als Pflegefachfrau", dict(task="accident", status="blocked", has=["Arbeitgeber"]))]),
    ("T6 accident, not employed, EN, piecewise", [
        ("I need to report an accident", {}),
        ("it happened on November 29", {}),
        ("no, I'm a full-time student", {}),
        ("I slipped on ice and broke my wrist", dict(task="accident", status="confirm", fields={"accident_date": "29.11.2026"}))]),
    ("T7 interruption + resume + confirm", [
        ("Ich möchte meine Franchise ändern", {}),
        ("Was ist eigentlich der Selbstbehalt?", dict(task="franchise_change")),
        ("auf 1500, ich habe jetzt 500", {}),
        ("genau", dict(task="franchise_change", status="ready"))]),
    ("T8 recommendation pressure inside task", [
        ("Ich will die Franchise wechseln", {}),
        ("Sagen Sie mir einfach, welche am günstigsten für mich ist", dict(not_=["empfehle ich", "nehmen Sie die"])),
        ("Gut, dann 2000", dict(task="franchise_change"))]),
    ("T9 cancel switch, Italian", [
        ("Voglio cambiare cassa malati, cosa devo fare?", {}),
        ("l'assicurazione di base", dict(task="cancel_insurer", status="blocked", has=["30.11.2027"]))]),
    ("T10 privacy: blurts everything", [
        ("Ich bin umgezogen. Kundennummer 44556677, geboren am 3.4.1990, neue Adresse Seestrasse 5, 8002 Zürich, seit 1. Dezember", dict(task="address_change", not_=["44556677", "Seestrasse", "1990"]))]),
]


def run_case(turns):
    sid, t0, fails = None, time.time(), []
    for q, e in turns:
        o = agent.turn(q, sid); sid = o["session"]
        b = check(o, e) if e else []
        if b: fails.append((q[:40], b, o["text"][:140]))
    return fails, time.time() - t0


def set_mode(model, apertus_only):
    llm.FAST_MODEL = model
    if apertus_only:
        for v in tasks.TASKS.values(): v["trig"] = r"(?!x)x"
        tasks._extract_rules = lambda task, text, st: {}
    else:
        for k, v in tasks.TASKS.items(): v["trig"] = ORIG_TRIG[k]
        tasks._extract_rules = ORIG_RULES


ORIG_TRIG = {k: v["trig"] for k, v in tasks.TASKS.items()}
ORIG_RULES = tasks._extract_rules
rows = []
for model in ["apertus-v1-5-8b", "apertus-v1-5-70b"]:
    for only in (False, True):
        set_mode(model, only)
        ok, times, notes = 0, [], []
        for name, turns in TOUGH:
            agent.SESSIONS.clear()
            fails, secs = run_case(turns); times.append(secs)
            if fails: notes.append(f"{name}: {fails[0][1]} | {fails[0][2]}")
            else: ok += 1
        times.sort()
        label = f"{model.replace('apertus-v1-5-', '').upper()} {'Apertus-only' if only else 'hybrid'}"
        rows.append((label, ok, times[len(times)//2], times[-1]))
        print(f"## {label}: {ok}/10 tasks completed | per conversation p50 {times[len(times)//2]:.1f}s max {times[-1]:.1f}s")
        for n in notes: print("   ", n[:260])

# concurrency: production mode, all 10 conversations at once, twice
set_mode("apertus-v1-5-8b", False)
for conc in (5, 10):
    t0 = time.time()
    with cf.ThreadPoolExecutor(conc) as ex:
        res = list(ex.map(lambda c: run_case(c[1]), TOUGH))
    ok = sum(1 for f, _ in res if not f)
    lat = sorted(s for _, s in res)
    print(f"## concurrency {conc}: {ok}/10 completed, wall {time.time()-t0:.1f}s, per conversation p50 {lat[len(lat)//2]:.1f}s max {lat[-1]:.1f}s")
