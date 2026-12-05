# Copy of speech/src/bernese_text.py for the Vercel bundle (speech/ is not shipped). Do not edit here; re-copy when the original changes.
"""Standard German bot answer -> Bärndütsch text for the Bern voice (TTS step 1, EXP-S019).

Uses Apertus (the project's runtime LLM) only to rewrite wording; it never computes. Number lock: the set of
numbers in the output must equal the set in the input (money comes only from calculator.py), and the output must
not be much longer/shorter than the input. If any check fails -> None, and the caller speaks Standard German.

API: `async to_bernese(text) -> str | None` (never raises). Key read at runtime from ../.env (LLM_*), never printed.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import httpx

_ENV = Path(__file__).resolve().parents[2] / ".env"

PROMPT = """Übersetze die Antwort eines Krankenkassen-Kundendienstes von Hochdeutsch in Stadtberner Berndeutsch (Bärndütsch).
Pflicht:
- Höflichkeitsform immer mit "Dir / Öich / Öie" (nie "du", "dini", "Sie" oder "Ihnen").
- Typisch Berndeutsch schreiben: "nid" (nicht "nöd"), "u" (für "und", nicht "ond"), "si/sy" (sind, nicht "send"),
  "isch", "o" (auch), "gäng", "öppe", "chöit", "wei", "wäre", "nachhär", "zersch", "d Rächnig", "Franke",
  l-Vokalisierung wie "aui" (alle), "wöu" (weil), "viu" (viel). "Mitarbeiterin" bleibt "Mitarbeiterin", "Frau" = "Frou".
- Bedeutung exakt beibehalten. Personen, Rollen und Handlungen nicht verändern.
- Alles übersetzen, auch Höflichkeitsfloskeln. Kein einziger hochdeutscher Satz darf übrig bleiben.
- Alle Zahlen genau so als Ziffern übernehmen (z. B. 300, 1000, 10 %). Keine Zahl ändern, weglassen oder hinzufügen.
- Fachwörter bleiben: Franchise, Selbstbehalt, Prämie, Grundversicherung, Zusatzversicherung, CSS.
- Nichts hinzufügen, nichts weglassen. Gib nur den berndeutschen Text aus.

So tönt echtes gesprochenes Berndeutsch (Stilproben aus ArchiMob via statworx/swiss-dialects, CC-BY-NC-4.0; nicht übersetzen):
- u när auso bin ig vo erlach uf arbärg gfare das isch ja fasch e tagreis gsi
- het er gäng gseit mir tüe nid räche
- das er abwisend gsi isch aber i ha gäng gseit i ha nüt
- de dienscht mit den internierte das isch eso gsi mir hei ke ggormateriau me gha
- grösser gsii isch aus ig u de het me de i de ortsweer gäng en aute

Beispiele:
Hochdeutsch: Guten Tag. Sie bezahlen zuerst die Franchise von 300 Franken, danach 10 % Selbstbehalt.
Berndeutsch: Grüessech. Dir zalet zersch d Franchise vo 300 Franke, nachhär 10 % Selbstbehalt.
Hochdeutsch: Das kann ich Ihnen leider nicht sagen, weil ich Ihre Daten nicht sehe. Bitte bleiben Sie am Apparat.
Berndeutsch: Das chan i Öich leider nid säge, wöu i Öiji Date nid gseh. Blibet bitte am Apparat.
Hochdeutsch: Wenn alle Rechnungen bezahlt sind, ist der Fall erledigt und Sie müssen nichts mehr tun.
Berndeutsch: We aui Rächnige zalt sy, isch dä Fau erlediget u Dir müesst nüt meh mache.

Hochdeutsch: {text}
Berndeutsch:"""


PROMPT_ZH = """Übersetze die Antwort eines Krankenkassen-Kundendienstes von Hochdeutsch in Zürichdeutsch (Züritüütsch).
Pflicht:
- Höflichkeitsform mit "Sie / Ihne / Ihri" (nie "du").
- Typisch Zürichdeutsch schreiben: "nöd" (nicht), "und", "sind", "isch", "au" (auch), "öppis", "chönd", "händ", "gsi",
  "zerscht", "nachher", "d Rächnig", "Franke", "Grüezi", "merci vilmal".
- Bedeutung exakt beibehalten. Alles übersetzen. Kein hochdeutscher Satz darf übrig bleiben.
- Alle Zahlen genau so als Ziffern übernehmen (z. B. 300, 1000, 10 %). Keine Zahl ändern, weglassen oder hinzufügen.
- Fachwörter bleiben: Franchise, Selbstbehalt, Prämie, Grundversicherung, Zusatzversicherung, CSS.
- Gib nur den zürichdeutschen Text aus.

Beispiele:
Hochdeutsch: Guten Tag. Sie bezahlen zuerst die Franchise von 300 Franken, danach 10 % Selbstbehalt.
Züritüütsch: Grüezi. Sie zahled zerscht d Franchise vo 300 Franke, nachher 10 % Selbstbehalt.
Hochdeutsch: Das kann ich Ihnen leider nicht sagen, weil ich Ihre Daten nicht sehe. Bitte bleiben Sie am Apparat.
Züritüütsch: Das chan ich Ihne leider nöd säge, wil ich Ihri Date nöd gseh. Bliibed Sie bitte am Apparat.

Hochdeutsch: {text}
Züritüütsch:"""

PROMPT_LU = """Übersetze die Antwort eines Krankenkassen-Kundendienstes von Hochdeutsch in Luzerndeutsch (Innerschweizer Dialekt).
Pflicht:
- Höflichkeitsform mit "Sie / Ihne / Ihri" (nie "du").
- Typisch Luzerndeutsch schreiben: "ned" (nicht), "ond" (und), "esch" (ist), "send" (sind), "au" (auch), "öppis",
  "chönd", "händ", "mönd" (müssen), "gsi", "zerscht", "nachher", "d Rächnig", "Franke", "Grüessech", "merci vellmol",
  "ech" (ich), "vell" (viel), "wüu" (weil).
- Bedeutung exakt beibehalten. Alles übersetzen. Kein hochdeutscher Satz darf übrig bleiben.
- Alle Zahlen genau so als Ziffern übernehmen (z. B. 300, 1000, 10 %). Keine Zahl ändern, weglassen oder hinzufügen.
- Fachwörter bleiben: Franchise, Selbstbehalt, Prämie, Grundversicherung, Zusatzversicherung, CSS.
- Gib nur den luzerndeutschen Text aus.

Beispiele:
Hochdeutsch: Guten Tag. Sie bezahlen zuerst die Franchise von 300 Franken, danach 10 % Selbstbehalt.
Luzerndeutsch: Grüessech. Sie zahled zerscht d Franchise vo 300 Franke, nachher 10 % Selbstbehalt.
Hochdeutsch: Das kann ich Ihnen leider nicht sagen, weil ich Ihre Daten nicht sehe. Bitte bleiben Sie am Apparat.
Luzerndeutsch: Das chan ech Ihne leider ned säge, wüu ech Ihri Date ned gseh. Blybed Sie bitte am Apparat.
Hochdeutsch: Wenn alle Rechnungen bezahlt sind, ist der Fall erledigt und Sie müssen nichts mehr tun.
Luzerndeutsch: Wenn alli Rächnige zahlt send, esch de Fall erlediget ond Sie mönd nüüt meh mache.

Hochdeutsch: {text}
Luzerndeutsch:"""


PROMPT_BS = """Übersetze die Antwort eines Krankenkassen-Kundendienstes von Hochdeutsch in Baseldeutsch (Baseldytsch).
Pflicht:
- Höflichkeitsform mit "Sie / Ihne / Ihri" (nie "du").
- Typisch Baseldytsch schreiben: anlautendes k bleibt "k" (nicht "ch"): "kaa" (kann), "kai" (kein), "kaufe", "Kind";
  "ai" statt "ei" ("zwai", "laider", "allai", "Wait"), "nit" (nicht), "und", "sinn" (sind), "isch", "au" (auch),
  "gsi", "goot" (geht), "zerscht", "nochhär", "d Rächnig", "Frangge", "Grüessech", "merci vylmool", "y" für langes i
  ("blyybe", "Zyt", "myy").
- Bedeutung exakt beibehalten. Alles übersetzen. Kein hochdeutscher Satz darf übrig bleiben.
- Alle Zahlen genau so als Ziffern übernehmen (z. B. 300, 1000, 10 %). Keine Zahl ändern, weglassen oder hinzufügen.
- Fachwörter bleiben: Franchise, Selbstbehalt, Prämie, Grundversicherung, Zusatzversicherung, CSS.
- Gib nur den baseldeutschen Text aus.

Beispiele:
Hochdeutsch: Guten Tag. Sie bezahlen zuerst die Franchise von 300 Franken, danach 10 % Selbstbehalt.
Baseldytsch: Grüessech. Sie zahle zerscht d Franchise vo 300 Frangge, nochhär 10 % Selbstbehalt.
Hochdeutsch: Das kann ich Ihnen leider nicht sagen, weil ich Ihre Daten nicht sehe. Bitte bleiben Sie am Apparat.
Baseldytsch: Das kaa ich Ihne laider nit sage, will ich Ihri Date nit gseh. Blyybe Sie bitte am Apparat.
Hochdeutsch: Wenn alle Rechnungen bezahlt sind, ist der Fall erledigt und Sie müssen nichts mehr tun.
Baseldytsch: Wenn alli Rächnige zahlt sinn, isch dr Fall erledigt und Sie miend nüt meh mache.

Hochdeutsch: {text}
Baseldytsch:"""

DIALECTS = {"bern": (PROMPT, "Berndeutsch|Bärndütsch"), "zh": (PROMPT_ZH, "Züritüütsch|Zürichdeutsch"),
            "lu": (PROMPT_LU, "Luzerndeutsch|Luzärndütsch"), "bs": (PROMPT_BS, "Baseldeutsch|Baseldytsch")}


def _cfg() -> tuple[str, str | None, str]:
    env = dict(os.environ)
    if _ENV.exists():
        for line in _ENV.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return (env.get("LLM_BASE_URL", "https://gateway.keera.ch/api/v1").rstrip("/"), env.get("LLM_API_KEY"),
            os.environ.get("BERNESE_MODEL", env.get("LLM_NAME", "apertus-v1-5-70b")))


# Safe one-to-one word swaps (non-Bernese / Standard German form -> Bernese). Whole words only, case kept for "Dir".
SWAPS = {"Dini": "Öiji", "Dine": "Öiji", "Ich": "I", "ond": "u", "und": "u", "send": "sy", "sind": "sy", "nöd": "nid", "nicht": "nid", "ich": "i", "dini": "Öiji",
         "dine": "Öiji", "dis": "Öies", "dich": "Öich", "Dich": "Öich", "Ihnen": "Öich", "Ihre": "Öiji", "Ihr": "Öie",
         "Sie": "Dir", "auch": "o", "einer": "ere", "einem": "em"}


# Same idea for Luzern / Basel: Standard German leftovers seen in EXP-S029 samples -> dialect form (whole words).
DIALECT_SWAPS = {
    "lu": {"Einen": "En", "einen": "en", "Eine": "E", "einer": "ere", "Bei": "Bi", "bei": "bi", "Ich": "Ech",
           "ich": "ech", "und": "ond", "nicht": "ned", "nöd": "ned", "ist": "esch", "sind": "send", "auch": "au",
           "empfohle": "empfäle", "insgesamt": "insgsamt"},
    "bs": {"Einen": "Ai", "einen": "ai", "Eine": "Ai", "Ei": "Ai", "einer": "ere", "Bei": "By", "bei": "by",
           "ondereiner": "und ere", "ond": "und", "nicht": "nit", "nöd": "nit", "ned": "nit", "Chind": "Kind",
           "chan": "kaa", "für": "fir", "auch": "au", "Ihrer": "Ihrere", "empfale": "empfähle"},
}


def dialectify(t: str, dialect: str) -> str:
    sw = DIALECT_SWAPS.get(dialect)
    if not sw:
        return t
    return re.sub(r"\b(" + "|".join(sorted(sw, key=len, reverse=True)) + r")\b", lambda m: sw[m.group(1)], t)


def bernify(t: str) -> str:
    return re.sub(r"\b(" + "|".join(sorted(SWAPS, key=len, reverse=True)) + r")\b",
                  lambda m: SWAPS.get(m.group(1), SWAPS.get(m.group(1).lower(), m.group(1))), t)


def numbers(t: str) -> list[str]:
    t = re.sub(r"(\d)['’ .](\d{3})(?!\d)", r"\1\2", t)
    return sorted(x.replace(",", ".") for x in re.findall(r"\d+(?:[.,]\d+)?", t))


def check(src: str, out: str) -> str | None:
    """Reason the rewrite is rejected, or None if it is safe to speak."""
    if numbers(src) != numbers(out):
        return f"numbers changed {numbers(src)} -> {numbers(out)}"
    r = len(out) / max(len(src), 1)
    if not 0.6 <= r <= 1.6:
        return f"length ratio {r:.2f}"
    return None


def chunks(text: str, max_chars: int = 160) -> list[str]:
    """Split into sentence groups so they can be translated in parallel (latency = slowest chunk, not the sum).
    List markers like "1." and abbreviations stay attached to the following sentence."""
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    merged: list[str] = []
    for p in parts:
        if merged and (len(merged[-1]) < 25 or re.fullmatch(r"(\d+\.|z\. ?B\.|bzw\.|ca\.)", merged[-1].split()[-1])):
            merged[-1] += " " + p
        else:
            merged.append(p)
    out: list[str] = []
    for p in merged:
        if out and len(out[-1]) + len(p) < max_chars:
            out[-1] += " " + p
        else:
            out.append(p)
    return out


async def _one(c: httpx.AsyncClient, base: str, key: str, model: str, text: str, dialect: str = "bern") -> str:
    prompt, label = DIALECTS[dialect]
    body = {"model": model, "temperature": 0, "max_tokens": 400,
            "messages": [{"role": "user", "content": prompt.format(text=text)}]}
    r = await c.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {key}"}, json=body)
    r.raise_for_status()
    out = (r.json()["choices"][0]["message"].get("content") or "").strip().strip('"').strip()
    out = re.sub(rf"^({label})\s*:\s*", "", out, flags=re.I)
    out = out.splitlines()[0] if "\n\n" in out else out
    return bernify(out) if dialect == "bern" else dialectify(out, dialect)


async def to_bernese_detail(text: str, dialect: str = "bern") -> dict:
    """Parallel per-chunk rewrite; every chunk must pass the number lock, else the whole answer stays Standard German.
    dialect: "bern" (Bärndütsch), "zh" (Züritüütsch), "lu" (Luzerndeutsch) or "bs" (Baseldytsch)."""
    import asyncio
    base, key, model = _cfg()
    if not key or not text:
        return {"text": None, "reason": "no key or empty text"}
    try:
        src = chunks(text)
        async with httpx.AsyncClient(timeout=20) as c:
            outs = await asyncio.gather(*[_one(c, base, key, model, s, dialect) for s in src])
        for s, o in zip(src, outs):
            why = check(s, o)
            if why:
                return {"text": None, "raw": " ".join(outs), "reason": f"chunk rejected: {why}", "model": model,
                        "chunks": len(src)}
        out = " ".join(outs)
        return {"text": out, "raw": out, "reason": None, "model": model, "chunks": len(src)}
    except Exception as e:  # noqa: BLE001
        return {"text": None, "reason": type(e).__name__}


async def to_bernese(text: str) -> str | None:
    return (await to_bernese_detail(text))["text"]


# ---- Numbers for the VOICE only (after the number lock; the screen keeps digits). Piper's German phonemizer would
# say "dreihundert"; Bernese says "drühundert". ----
_U = {1: "eis", 2: "zwöi", 3: "drü", 4: "vier", 5: "föif", 6: "sächs", 7: "sibe", 8: "acht", 9: "nün", 10: "zäh",
      11: "euf", 12: "zwöuf", 13: "drizäh", 14: "vierzäh", 15: "füfzäh", 16: "sächzäh", 17: "sibezäh", 18: "achtzäh",
      19: "nünzäh"}
_T = {2: "zwänzg", 3: "drissg", 4: "vierzg", 5: "füfzg", 6: "sächzg", 7: "sibezg", 8: "achtzg", 9: "nünzg"}
_UE = {1: "eine", 2: "zwöie", 3: "drüe", 4: "viere", 5: "füfe", 6: "sächse", 7: "sibene", 8: "achte", 9: "nüne"}
_H = {1: "", 2: "zwöi", 3: "drü", 4: "vier", 5: "föif", 6: "sächs", 7: "sibe", 8: "acht", 9: "nün"}
# Spoken number words per dialect: units, tens, unit-before-tens, hundreds prefix, words for 0 / 1000 / "Prozent".
# "bern" is the LOCKED Bern voice setting (EXP-S027); lu/bs are written in the same style.
NUM = {
    "bern": (_U, _T, _UE, _H, "nuu", "tuusig", "Prozänt"),
    "lu": ({**_U, 9: "nüün", 11: "elf", 12: "zwölf", 19: "nüünzäh"}, {**_T, 9: "nüünzg"},
           {**_UE, 9: "nüüne"}, {**_H, 9: "nüün"}, "null", "tuusig", "Prozänt"),
    "bs": ({1: "ais", 2: "zwai", 3: "drei", 4: "viier", 5: "fimf", 6: "sächs", 7: "siibe", 8: "acht", 9: "nyyn",
            10: "zää", 11: "elf", 12: "zwelf", 13: "dryzää", 14: "viirzää", 15: "fuffzää", 16: "sächzää",
            17: "siibezää", 18: "achtzää", 19: "nyynzää"},
           {2: "zwanzg", 3: "dryssg", 4: "viirzg", 5: "fuffzg", 6: "sächzg", 7: "siibezg", 8: "achtzg", 9: "nyynzg"},
           {1: "aine", 2: "zwaie", 3: "dreie", 4: "viere", 5: "fimfe", 6: "sächse", 7: "siibene", 8: "achte", 9: "nyyne"},
           {1: "", 2: "zwai", 3: "drei", 4: "viier", 5: "fimf", 6: "sächs", 7: "siibe", 8: "acht", 9: "nyyn"},
           "null", "dausig", "Prozänt"),
}


def bernese_number(n: int, dialect: str = "bern") -> str:
    U, T, UE, H, zero, thousand, _pc = NUM.get(dialect, NUM["bern"])
    if n == 0:
        return zero
    out = ""
    if n >= 1000:
        k, n = divmod(n, 1000)
        out += ("" if k == 1 else bernese_number(k, dialect)) + thousand
    if n >= 100:
        h, n = divmod(n, 100)
        out += H[h] + "hundert"
    if n:
        if n < 20:
            out += U[n]
        else:
            t, u = divmod(n, 10)
            out += (UE[u] if u else "") + T[t]
    return out


def speak_numbers(t: str, dialect: str = "bern") -> str:
    """'10 % von 370 Franken, 2.5' -> 'zäh Prozänt vo drühundertsibezg Franke, zwöi Komma föif' (voice text)."""
    num = lambda n: bernese_number(n, dialect)
    t = re.sub(r"(\d)\s*%", r"\1 " + NUM.get(dialect, NUM["bern"])[6], t)
    t = re.sub(r"(\d+)[.,](\d+)", lambda m: f"{num(int(m.group(1)))} Komma "
               + " ".join(num(int(d)) for d in m.group(2)), t)
    return re.sub(r"\d+", lambda m: num(int(m.group(0))) if len(m.group(0)) <= 6 else m.group(0), t)


# ---- Dynamic short phrases (greeting, filler, switch announcement), EXP-S022. Generated fresh by Apertus in the
# current voice's language; guarded (one line, no digits, short, no advice words) with a fixed fallback. ----
_NAMES = {"bern": "Stadtberner Berndeutsch, Höflichkeitsform «Dir»", "zh": "Zürichdeutsch, Höflichkeitsform «Sie»",
          "lu": "Luzerndeutsch, Höflichkeitsform «Sie»", "bs": "Baseldytsch, Höflichkeitsform «Sie»",
          "hd": "Hochdeutsch, Höflichkeitsform «Sie»"}
_ASK = {
    "greeting": "Begrüsse eine anrufende Person freundlich und kurz am Telefon (1 Satz, höchstens 20 Wörter). Du bist "
                "ein KI-Assistent für Fragen zur Grundversicherung (Franchise, Selbstbehalt). Frage, wie du helfen kannst.",
    "filler": "Die anrufende Person hat gesagt: «{context}». Sag in einem kurzen Satz (höchstens 14 Wörter), dass du kurz "
              "nachschaust, und nimm das Thema in zwei, drei Wörtern auf. Gib KEINE Antwort, keine Empfehlung, keine Zahl.",
    "switch": "Du merkst am Dialekt, dass die anrufende Person aus Bern kommt. Sag ihr in einem kurzen, herzlichen Satz "
              "(höchstens 16 Wörter), dass du ab jetzt Berndeutsch mit ihr sprichst.",
}
FALLBACK = {
    ("greeting", "hd"): "Grüezi, hier ist der KI-Assistent für Fragen zur Grundversicherung. Wie kann ich helfen?",
    ("greeting", "zh"): "Grüezi, da isch de KI-Assistent für Frage zur Grundversicherig. Wie chan ich Ihne hälfe?",
    ("greeting", "bern"): "Grüessech, hie isch dr KI-Assistänt für Frage zur Grundversicherig. Wie chan i Öich häufe?",
    ("greeting", "lu"): "Grüessech, do esch de KI-Assistänt för Froge zor Grundversicherig. Wie chan ech Ihne hälfe?",
    ("greeting", "bs"): "Grüessech, do isch dr KI-Assistänt fir Froge zur Grundversicherig. Wie kaa ich Ihne hälfe?",
    ("filler", "lu"): "En Momänt, ech luege schnäll noo.",
    ("filler", "bs"): "Ai Momänt, ich lueg das schnäll noo.",
    ("filler", "hd"): "Einen Moment bitte, ich schaue das kurz nach.",
    ("filler", "zh"): "En Momänt, ich lueg das schnäll noo.",
    ("filler", "bern"): "Momänt, i luege schnäu nache.",
    ("switch", "bern"): "Aha, Dir chömet vo Bärn. De reden i jitz Bärndütsch mit Öich.",
}
_BAD = re.compile(r"\d|empfehl|empfäl|rate ich|würde ich|diagnos", re.I)


async def phrase(kind: str, dialect: str = "hd", context: str = "") -> dict:
    """-> {"text", "dynamic": bool, "reason"}. Never raises; falls back to the fixed sentence."""
    dialect = dialect if dialect in _NAMES else "hd"
    fb = FALLBACK.get((kind, dialect)) or FALLBACK.get((kind, "hd"), "")
    base, key, model = _cfg()
    if not key or kind not in _ASK:
        return {"text": fb, "dynamic": False, "reason": "no key/kind"}
    # generate in Standard German (reliable), then translate with the same dialect pipeline as the answers
    ask = _ASK[kind].format(context=re.sub(r"\d", "", context)[:200]) + (
        " Sprache: Hochdeutsch, Höflichkeitsform «Sie». Antworte nur mit dem Satz, ohne Anführungszeichen.")
    try:
        async with httpx.AsyncClient(timeout=6) as c:
            r = await c.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {key}"},
                             json={"model": model, "temperature": 0.8, "max_tokens": 60,
                                   "messages": [{"role": "user", "content": ask}]})
        r.raise_for_status()
        out = (r.json()["choices"][0]["message"].get("content") or "").strip().strip('"«»').strip()
        out = out.splitlines()[0].strip() if out else ""
        if out and not _BAD.search(out) and dialect in DIALECTS:
            out = (await to_bernese_detail(out, dialect))["text"] or ""
        if not out or len(out) > 170 or len(out.split()) < 3 or _BAD.search(out):
            return {"text": fb, "dynamic": False, "reason": f"guard: {out[:60]!r}"}
        return {"text": out, "dynamic": True, "reason": None}
    except Exception as e:  # noqa: BLE001
        return {"text": fb, "dynamic": False, "reason": type(e).__name__}
