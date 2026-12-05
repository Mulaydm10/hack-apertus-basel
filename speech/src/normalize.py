"""Transcript normalisation after any recogniser (EXP-S009). Pure Python, no model, < 1 ms.

What it does (and never more):
  * Swiss German / Standard German / French number words -> digits:
      "drühundert" -> 300, "zwöiehalb tuusig" -> 2500, "tuusig" -> 1000, "füfzg" -> 50, "septante" -> 70,
      "deux cents" -> 200, "dix pour cent" -> "10 pour cent". Small numbers (< 13) only become digits when a unit
      follows (Franken, Prozent, %, ...), because "eis", "ein", "un" are usually articles.
  * Swiss thousands formats 1'000 / 1’000 / 1.000 / 1 000 -> 1000 (only exact 3-digit groups; "1.5" stays).
  * Currency words: Franke, Fränkli, Stutz, Stei, Fr., CHF -> "Franken" (de) / "francs" (fr).
  * Self-corrections: "300, nei, 500 Franke" / "300 äh nein 500" / "trois cents, non, cinq cents" -> keeps 500,
    and reports the correction so the agent can confirm.
A number's value is never changed: a word sequence becomes digits only if it parses completely.
"""
from __future__ import annotations

import re
import unicodedata

# ---- lexicon (lowercase, umlauts kept) ----
UNITS = {
    1: ["eins", "eis", "ein", "äis", "eine", "es", "ais"], 2: ["zwei", "zwöi", "zwoi", "zwee", "zwä", "zwo", "zwöie"],
    3: ["drei", "drü", "drüü", "drüi"], 4: ["vier", "vieri", "viere"], 5: ["fünf", "füf", "föif", "füüf", "fünfi"],
    6: ["sechs", "sächs", "sechsi"], 7: ["sieben", "sibe", "siebe", "sibä", "sibni"], 8: ["acht", "achti"],
    9: ["neun", "nün", "nüün", "nüni"], 10: ["zehn", "zäh", "zää", "zähni"], 11: ["elf", "öuf", "elfi", "euf"],
    12: ["zwölf", "zwöuf", "zwölfi"],
}
TEENS = {13: ["dreizehn", "drizäh", "drüzäh"], 14: ["vierzehn", "vierzäh"], 15: ["fünfzehn", "füfzäh", "föifzäh"],
         16: ["sechzehn", "sächzäh"], 17: ["siebzehn", "sibezäh", "siebezäh"], 18: ["achtzehn", "achzäh"],
         19: ["neunzehn", "nünzäh"]}
TENS = {20: ["zwanzig", "zwänzg", "zwänzig", "zwanzg"], 30: ["dreissig", "drissg", "driissg", "dreißig", "drissig"],
        40: ["vierzig", "vierzg"], 50: ["fünfzig", "füfzg", "föifzg", "fuffzg", "füfzig"],
        60: ["sechzig", "sächzg", "sechzg"], 70: ["siebzig", "sibezg", "siebezg", "sibzg"],
        80: ["achtzig", "achzg", "achtzg"], 90: ["neunzig", "nünzg", "nünzig"]}
HUNDRED = ["hundert", "hunderti", "hundrt"]
THOUSAND = ["tausend", "tuusig", "tusig", "tuusend", "tausig", "tuuseg"]
HALF = ["einhalb", "ehalb", "einhalbe", "halb", "ehaub"]  # "zwöiehalb" = 2.5
FR = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9,
      "dix": 10, "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16, "vingt": 20,
      "vingts": 20, "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60, "septante": 70, "huitante": 80,
      "octante": 80, "nonante": 90, "cent": 100, "cents": 100, "mille": 1000}
UNIT_AFTER = re.compile(r"^\s*(franken|franke|fränkli|stutz|stei|chf|fr\.?|francs?|prozent|%|pour\s?cent|percent|"
                        r"rappen|rappe|centimes?)\b", re.I)
CURRENCY_DE = re.compile(r"\b(franke|fränkli|fränkle|stutz|stei)\b", re.I)
NEG = r"(?:nei|nein|nee|näi|non|nä|äh\s+nei|äh\s+nein|ich\s+meine|i\s+mein|pardon|sorry|exgüsi|oder\s+nei)"
CORRECTION = re.compile(r"\b(\d+(?:\.\d+)?)(\s*(?:franken|francs|prozent|%)?)\s*[,.]?\s*(?:äh\s+|euh\s+)?" + NEG +
                        r"\s*[,.]?\s*(?:äh\s+|euh\s+)?(\d+(?:\.\d+)?)", re.I)

_MORPH: list[tuple[str, int, str]] = []  # (morpheme, value, kind)
for v, ws in UNITS.items():
    _MORPH += [(w, v, "u") for w in ws]
for v, ws in TEENS.items():
    _MORPH += [(w, v, "u") for w in ws]
for v, ws in TENS.items():
    _MORPH += [(w, v, "t") for w in ws]
_MORPH += [(w, 100, "h") for w in HUNDRED] + [(w, 1000, "k") for w in THOUSAND] + [(w, 0, "half") for w in HALF]
_MORPH += [("und", 0, "and"), ("e", 0, "and"), ("ä", 0, "and")]
_MORPH.sort(key=lambda m: -len(m[0]))


def _segment(word: str) -> list[tuple[int, str]] | None:
    """Split a (compound) number word into morphemes, e.g. 'drühundertfüfzg' -> [(3,u),(100,h),(50,t)]."""
    out, i = [], 0
    while i < len(word):
        for m, v, k in _MORPH:
            if word.startswith(m, i):
                out.append((v, k)); i += len(m); break
        else:
            return None
    return out


def _value(parts: list[tuple[int, str]]) -> float | None:
    """German numeral grammar: [x tausend] [y hundert] [unit und tens | teen | unit], halves allowed."""
    total, cur, seen = 0.0, 0.0, False
    pending_unit = None
    for v, k in parts:
        if k == "and":
            continue
        seen = True
        if k == "u":
            if pending_unit is not None:
                return None
            pending_unit = v
        elif k == "t":
            cur += v + (pending_unit or 0); pending_unit = None
        elif k == "half":
            cur += (pending_unit or 0) + 0.5; pending_unit = None
        elif k == "h":
            cur = (cur + (pending_unit or 0) or 1) * 100; pending_unit = None
        elif k == "k":
            total += (cur + (pending_unit or 0) or 1) * 1000; cur, pending_unit = 0.0, None
    if not seen:
        return None
    return total + cur + (pending_unit or 0)


def _fr_value(words: list[str]) -> float | None:
    total, cur = 0, 0
    flat = [x for w in words for x in w.split("-") if x]
    merged, k = [], 0
    while k < len(flat):  # "quatre vingt(s)" = 80
        if flat[k] == "quatre" and k + 1 < len(flat) and flat[k + 1] in ("vingt", "vingts"):
            merged.append("quatrevingt"); k += 2
        else:
            merged.append(flat[k]); k += 1
    for w in merged:
        if w == "et":
            continue
        if w == "quatrevingt":
            cur += 80; continue
        if w not in FR:
            return None
        v = FR[w]
        if v == 100:
            cur = (cur or 1) * 100
        elif v == 1000:
            total += (cur or 1) * 1000; cur = 0
        else:
            cur += v
    return total + cur


def _fmt(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def fold_thousands(t: str) -> str:
    return re.sub(r"(?<![\d.,])(\d{1,3})(?:[’'.’  ](\d{3}))+(?![\d])",
                  lambda m: re.sub(r"\D", "", m.group(0)), t)


_TOKEN = re.compile(r"[A-Za-zÀ-ÿ\-]+|\d+(?:[.,]\d+)?|\S")


def words_to_digits(text: str, lang: str | None = None) -> str:
    toks = list(_TOKEN.finditer(text))
    out, i, last = [], 0, 0
    while i < len(toks):
        best = None
        for j in range(min(len(toks), i + 6), i, -1):  # longest run of number words (max 6 tokens)
            words = [t.group(0).lower() for t in toks[i:j]]
            if not all(re.fullmatch(r"[a-zà-ÿ\-]+", w) for w in words):
                continue
            v = None
            if lang != "de":
                v = _fr_value(words)
            if v is None and lang != "fr":
                segs = [_segment(w) for w in words]
                if all(segs):
                    v = _value([p for s in segs for p in s])
            if v is not None and v > 0:
                best = (j, v); break
        if best:
            j, v = best
            prev = toks[i - 1].group(0).lower() if i > 0 else ""
            if prev == "pour" and [t.group(0).lower() for t in toks[i:j]] in (["cent"], ["cents"]):
                i += 1
                continue
            single_small = (j - i == 1 and v < 13)
            after = text[toks[j - 1].end():]
            if single_small and not UNIT_AFTER.match(after):
                best = None
        if best:
            j, v = best
            out.append(text[last:toks[i].start()]); out.append(_fmt(v)); last = toks[j - 1].end(); i = j
        else:
            i += 1
    out.append(text[last:])
    return "".join(out)


def normalize_detail(text: str | None, lang: str | None = None) -> dict:
    """-> {"text", "numbers": [float], "corrections": [(old, new)], "changed": bool}"""
    if not text:
        return {"text": text, "numbers": [], "corrections": [], "changed": False}
    t = unicodedata.normalize("NFC", text)
    t = fold_thousands(t)
    t = words_to_digits(t, lang)
    t = re.sub(r"(\d)\s*%", r"\1 %", t)
    t = CURRENCY_DE.sub("Franken", t)
    t = re.sub(r"\bFr\.\s*(?=\d)", "", t)
    corrections = []

    def _fix(m):
        corrections.append((m.group(1), m.group(3)))
        return m.group(3) + (m.group(2) or "")
    t = CORRECTION.sub(_fix, t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    nums = [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", t)]
    return {"text": t, "numbers": nums, "corrections": corrections, "changed": t != text}


def normalize(text: str | None, lang: str | None = None) -> str | None:
    return normalize_detail(text, lang)["text"] if text else text
