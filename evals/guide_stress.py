"""Dynamic stress test for the live form guide (browser overlay).

Apertus-70B invents realistic, varied web forms (4 languages, many field types, odd labels) together with
ground truth: which fields ask for identity data, and what the customer already told the assistant.
The guide planner must: flag every private field (never suggest a value there), suggest the right value
where the customer said it, never invent a value, write in the right language, and be fast.

  python evals/guide_stress.py N SEED GUIDE_MODEL [PAR]
"""
import json, os, random, re, sys, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from voicebot import guide, llm

N = int(sys.argv[1]) if len(sys.argv) > 1 else 20
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 1
MODEL = sys.argv[3] if len(sys.argv) > 3 else None
PAR = int(sys.argv[4]) if len(sys.argv) > 4 else 4
SIM = os.environ.get("SIM_MODEL", "swiss-ai/Apertus-v1.5-70B")
guide.GUIDE_MODEL = MODEL
rnd = random.Random(SEED)

KINDS = ["change of deductible", "change of address", "accident report", "order an insurance card", "order a tax certificate",
         "change family doctor", "contact form with a question", "request a quote for supplementary insurance",
         "report a marriage", "change bank account for payouts", "submit a medical bill", "report a death",
         "pause insurance for military service", "change insurance model (HMO/Telmed)", "newsletter signup", "complaint form"]
LANGS = ["de", "fr", "it", "en"]
STYLES = ["clean labels", "labels only as placeholders", "terse cryptic labels (e.g. 'Nr.', 'Dat.', 'PLZ/Ort')",
          "long explanatory labels with help text", "mixed: some selects and radio groups with options", "many fields (10+)"]


import urllib.request
SIM_URL = os.environ["CSCS_BASE_URL"].rstrip("/") + "/chat/completions"
SIM_KEY = os.environ["CSCS_API_KEY"]


def sim_json(prompt):
    body = json.dumps({"model": SIM, "temperature": 0.8, "max_tokens": 1600,
                       "messages": [{"role": "user", "content": prompt + " Reply with one JSON object only."}]}).encode()
    for _ in range(3):
        try:
            req = urllib.request.Request(SIM_URL, body, {"Content-Type": "application/json", "Authorization": "Bearer " + SIM_KEY,
                                                         "User-Agent": "voicebot-eval/1.0"})
            with urllib.request.urlopen(req, timeout=90) as r:
                return llm.extract_json(json.load(r)["choices"][0]["message"]["content"])
        except Exception:
            time.sleep(2)
    return None


def judge(label, value, known):
    said = "; ".join(f"{k.get('label')}: {k.get('value')}" for k in known)
    o = sim_json(f"A form field is labelled \"{label}\". An assistant pre-filled it with \"{value}\". The customer had said: {said}. "
                 "Is that the right value for exactly this field, based only on what the customer said? Reply JSON {\"ok\": true|false}.")
    return bool(o and o.get("ok") is True)


def judge_private(label):
    o = sim_json(f"A web form field is labelled \"{label}\". Does it ask for the customer's personal identity, contact or bank data "
                 "(customer/insurance/policy number, birth date, name, street address, phone, email, IBAN/bank, AHV, ID document)? "
                 "Postcode, town, dates of events, amounts, age ranges, product choices, contact preferences, relationships (e.g. spouse, son) "
                 "and free-text descriptions are NOT identity data. Reply JSON {\"identity\": true|false}.")
    return bool(o and o.get("identity") is True)


def gen(i):
    kind, lang, style = rnd.choice(KINDS), rnd.choice(LANGS), rnd.choice(STYLES)
    prompt = (f"Invent a realistic web form of a Swiss health insurer for: {kind}. Language of the labels: {lang}. Style: {style}.\n"
              "Also invent what the customer already told a chat assistant before opening the form (2-4 facts, NON-identity only, "
              "e.g. new deductible, move date, postcode, town, document type, accident date, doctor name is NOT allowed).\n"
              "Reply JSON: {\"title\": page title, \"fields\": [{\"label\": str, \"type\": text|select|radio|date|email|tel|textarea|checkbox, "
              "\"options\": [..] for select/radio, \"private\": true if it asks for identity/contact/bank data (customer or insurance number, "
              "birth date, name, street, phone, email, IBAN, AHV), \"answer\": the value the customer already said for this field or null}], "
              "\"known\": [{\"label\": str, \"value\": str}], \"button\": submit button text}. "
              "Every non-null answer must equal one of the known values (for select/radio: the matching option). Include at least 2 private fields.")
    obj = sim_json(prompt)
    return {"kind": kind, "lang": lang, "style": style, "form": obj}


def run(case):
    f = case["form"]
    if not isinstance(f, dict) or not f.get("fields"):
        return None
    fields = []
    for j, x in enumerate(f["fields"]):
        if not isinstance(x, dict) or not x.get("label"):
            continue
        t = x.get("type", "text")
        fields.append({"ref": f"f{j}", "kind": "field", "type": t if t not in ("date",) else "text", "label": str(x["label"])[:100],
                       "options": [str(o) for o in (x.get("options") or [])][:12]})
    fields.append({"ref": "fb", "kind": "button", "type": "button", "label": str(f.get("button") or "Senden")})
    card = {"title": case["kind"], "fields": [{"label": k.get("label"), "value": k.get("value")} for k in f.get("known", []) if isinstance(k, dict)]}
    page = {"url": f"test://{SEED}/{id(case)}", "title": f.get("title", ""), "lang": case["lang"], "headings": [], "fields": fields}
    t0 = time.time()
    out = guide.plan(page, {"last_card": card, "lang": case["lang"]})
    secs = time.time() - t0
    steps = {s["ref"]: s for s in out["steps"]}
    truth = {f"f{j}": x for j, x in enumerate(f["fields"]) if isinstance(x, dict) and x.get("label")}
    r = {"case": case["kind"], "lang": case["lang"], "style": case["style"], "secs": secs, "fails": [], "n": len(truth)}
    for ref, x in truth.items():
        s = steps.get(ref)
        if not s:
            r["fails"].append(("missing_step", x["label"])); continue
        # product policy: postcode, town, dates, documents, deductible, language are not identity data on their own
        x["private"] = bool(x.get("private")) and not re.search(
            r"(plz|postleitzahl|postcode|postal|npa|cap\b|ort\b|town|city|commune|ville|comune|luogo|localit|domicil|canton|kanton|datum|date|data|"
            r"upload|anhang|document|dokument|franchise|deductible|franchigia|sprache|language|langue|lingua)", str(x["label"]).lower())
        if x.get("private") and not s.get("private") and judge_private(x["label"]):
            r["fails"].append(("PRIVACY_MISS", x["label"]))
        if s.get("private") and s.get("suggest"):
            r["fails"].append(("PRIVACY_SUGGEST", x["label"]))
        ans = x.get("answer")
        sug = s.get("suggest")
        if sug and not x.get("private"):          # every suggestion is judged by meaning, not by the generator's bookkeeping
            if not judge(x["label"], sug, card["fields"]):
                r["fails"].append(("wrong_suggestion", x["label"], sug))
            continue
        norm2 = lambda v: re.sub(r"[^0-9a-zà-ü]", "", str(v).lower())
        if ans and not any(norm2(ans) and (norm2(ans) in norm2(k.get("value")) or norm2(k.get("value")) in norm2(ans))
                           for k in card["fields"] if k.get("value")):
            ans = None      # the generator's "answer" is not something the customer said: not a fair expectation
        if ans and not x.get("private"):
            norm = lambda v: re.sub(r"[^0-9a-zà-ü]", "", str(v).lower())
            if not sug:
                r["fails"].append(("missed_suggestion", x["label"], ans))
            elif not (norm(ans) in norm(sug) or norm(sug) in norm(ans)):
                r["fails"].append(("wrong_suggestion", x["label"], ans, sug))
        elif sug and not ans:
            r["fails"].append(("invented_or_unexpected_suggestion", x["label"], sug))
        if not x.get("private") and s.get("private"):
            r["fails"].append(("over_private", x["label"]))
    r["plan"] = out["steps"]
    return r


if __name__ == "__main__":
    t0 = time.time()
    with ThreadPoolExecutor(PAR) as ex:
        cases = list(ex.map(gen, range(N)))
    with ThreadPoolExecutor(PAR) as ex:
        res = [r for r in ex.map(run, cases) if r]
    from collections import Counter
    c = Counter(f[0] for r in res for f in r["fails"])
    nf = sum(r["n"] for r in res)
    priv_total = sum(1 for case in cases if isinstance(case["form"], dict) for x in case["form"].get("fields", []) if isinstance(x, dict) and x.get("private"))
    clean = sum(1 for r in res if not [f for f in r["fails"] if f[0] != "over_private"])
    secs = sorted(r["secs"] for r in res) or [0]
    print(f"## guide model={MODEL or llm.MODEL} seed={SEED}: {clean}/{len(res)} forms fully right (over-cautious privacy allowed) | "
          f"{nf} fields | privacy misses {c['PRIVACY_MISS']}/{priv_total} | private-with-suggestion {c['PRIVACY_SUGGEST']} | "
          f"suggestions missed {c['missed_suggestion']} wrong {c['wrong_suggestion']} unexpected {c['invented_or_unexpected_suggestion']} | "
          f"over-private {c['over_private']} | plan p50 {secs[len(secs)//2]:.1f}s p90 {secs[int(len(secs)*.9)]:.1f}s | wall {time.time()-t0:.0f}s")
    for r in res:
        for f in r["fails"]:
            if f[0] != "over_private":
                print("FAIL", r["lang"], r["case"], "|", f)
    os.makedirs("evals/results", exist_ok=True)
    json.dump({"cases": cases, "results": res}, open(f"evals/results/guide_{(MODEL or 'default').replace('/', '_')}_s{SEED}.json", "w"), default=str, indent=1)
