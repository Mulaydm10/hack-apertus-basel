import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from normalize import normalize, normalize_detail  # noqa: E402

CASES = [
    ("Mini Franchise isch drühundert Franke", "Mini Franchise isch 300 Franken"),
    ("e Rächnig vo tuusig Franke", "e Rächnig vo 1000 Franken"),
    ("d Franchise isch zwöiehalb tuusig", "d Franchise isch 2500"),
    ("füfzg Stutz", "50 Franken"),
    ("drü hundert füfzg Franke", "350 Franken"),
    ("zwöitusig füfhundert Franke", "2500 Franken"),
    ("Arztrechnung über 1’000 Franken", "Arztrechnung über 1000 Franken"),
    ("eine Rechnung von 1.000 Franken", "eine Rechnung von 1000 Franken"),
    ("1'500 Franken", "1500 Franken"),
    ("zehn Prozent Selbstbehalt", "10 Prozent Selbstbehalt"),
    ("il faut payer dix pour cent de quote-part", "il faut payer 10 pour cent de quote-part"),
    ("une facture de deux cents francs", "une facture de 200 francs"),
    ("septante francs", "70 francs"),
    ("quatre-vingts francs", "80 francs"),
    ("nonante-cinq francs", "95 francs"),
    ("Meine Franchise ist 300, nei, 500 Franke", "Meine Franchise ist 500 Franken"),
    ("d Franchise isch drühundert äh nei füfhundert Franke", "d Franchise isch 500 Franken"),
    # must NOT change
    ("Ich bin ein Kunde und habe eine Frage", "Ich bin ein Kunde und habe eine Frage"),
    ("Es isch ei Rechnig cho", "Es isch ei Rechnig cho"),
    ("Grüezi, ich ha e Frag zur Franchise", "Grüezi, ich ha e Frag zur Franchise"),
    ("J'ai un problème avec une facture", "J'ai un problème avec une facture"),
    ("Der Wert ist 1.5 Prozent", "Der Wert ist 1.5 Prozent"),
    ("Achtung, das ist wichtig", "Achtung, das ist wichtig"),
    ("Im Januar hatte ich einen zweiten Termin", "Im Januar hatte ich einen zweiten Termin"),
]

def test_cases():
    bad = [(i, o, normalize(i)) for i, o in CASES if normalize(i) != o]
    assert not bad, "\n".join(f"{i!r} -> {g!r} (want {o!r})" for i, o, g in bad)

def test_correction_reported():
    d = normalize_detail("Meine Franchise ist 300, nei, 500 Franke")
    assert d["corrections"] == [("300", "500")] and d["numbers"] == [500.0]

def test_official_transcripts_numbers_unchanged():
    import json
    rows = json.load(open(Path(__file__).resolve().parents[1] / "context/elevenlabs_baseline.json"))
    for r in rows:
        assert normalize(r["heard"]).count("300") >= r["heard"].count("300")
