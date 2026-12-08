"""Reguły walidacyjne: sprzeczności logiczne CV/LM vs opinia negatywna oraz niespójności danych między dokumentami."""
import re
from resolver import SL
from rule_extract import UN, compact

STRONG = re.compile(r"nie (potrafi|znał|znała|rozumiał|rozumiała|opanowa|umiał|umiała)|nigdy nie|braki w podstaw|poważne braki|trudności z podstaw|nie znając|"
                    r"przeoczać podstawowe|kłopot z obsługą|nie nazwałbym|nie była na poligonie", re.I)
GROUP = {"C/C++": "C++"}

def _plain(s): return s.lower().translate(UN)

def topics(text, resolver):
    """Tematy (kanoniczne terminy ze słownika + pojęcia dziedzinowe) występujące w tekście."""
    found = {c for _, c, m, _, _ in resolver.find_terms(text)}
    p = _plain(text)
    for temat, wzorce in SL["pojecia_dziedzinowe"].items():
        if any(w in p for w in wzorce): found.add(temat)
    return found

def _first_sentence_with(text, topic, resolver):
    for s in re.split(r"(?<=[.!?])\s+", text.replace("\n", " ")):
        if topic in topics(s, resolver): return s.strip()
    return ""

def build_claims(raw, tech, resolver):
    """Deklaracje kandydata: temat -> lista {zrodlo, poziom, cytat}. Źródła: lista umiejętności, opis CV, list motywacyjny."""
    claims = {}
    def add(t, z, lv, q): claims.setdefault(t, []).append({"zrodlo": z, "poziom": lv, "cytat": q})
    for e in tech:
        if e["nazwa"]: add(e["nazwa"], "CV (umiejętności)", e["poziom_tekst"], e["wpis"])
        elif e.get("poziom_tekst") and "integracj" in e["nazwa_surowa"].lower(): add("integracja sprzętu i oprogramowania", "CV (umiejętności)", e["poziom_tekst"], e["wpis"])
    for sec, lines in raw["cv"]["sekcje"].items():
        if sec in ("umiejetnosci", "naglowek", "kontakt"): continue
        txt = " ".join(lines)
        for t in topics(txt, resolver): add(t, f"CV ({sec})", None, _first_sentence_with(txt, t, resolver) or txt[:120])
    lm = raw["lm"]["tekst"]
    for t in topics(lm, resolver): add(t, "LM", None, _first_sentence_with(lm, t, resolver))
    return claims

def contradictions(raw, tech, resolver, opinie_clean):
    """Flagi: temat krytykowany w opinii negatywnej a deklarowany w CV/LM."""
    claims = build_claims(raw, tech, resolver); flags = []
    for ok, op in opinie_clean.items():
        if op["sentyment"] != "negative": continue
        for sent in op["zdania_krytyczne"]:
            strong = bool(STRONG.search(sent))
            for t in topics(sent, resolver):
                cl = claims.get(t) or claims.get(GROUP.get(t, ""), [])
                if not cl: continue
                best = sorted(cl, key=lambda c: (c["poziom"] is None, c["zrodlo"] != "CV (umiejętności)"))[0]
                has_level = best["poziom"] is not None
                if strong: typ, waga = "SPRZECZNOSC_CV_OPINIA", "wysoka"
                elif best["zrodlo"] == "LM" or has_level: typ, waga = "SPRZECZNOSC_CV_OPINIA", "srednia"
                else: typ, waga = "UWAGA_KRYTYKA", "niska"
                lvl = f" (poziom: {best['poziom']})" if has_level else ""
                flags.append({"typ": typ, "waga": waga, "temat": t, "status": "wymaga_weryfikacji",
                    "deklaracja": {"zrodlo": best["zrodlo"], "poziom": best["poziom"], "cytat": best["cytat"]},
                    "opinia": {"plik": ok, "autor": op.get("autor"), "cytat": sent},
                    "opis": f"Kandydat deklaruje „{t}” ({best['zrodlo']}{lvl}), a opinia negatywna ({ok}) krytykuje tę kompetencję."})
    seen, out = set(), []
    for f in flags:                      # bez duplikatów (ten sam temat i ta sama opinia)
        k = (f["temat"], f["opinia"]["plik"], f["typ"])
        if k not in seen: seen.add(k); out.append(f)
    return out

def consistency_flags(raw, raw_profile, clean_profile):
    """Niespójności danych między dokumentami: kontakt, formaty dat, brak polskich znaków, daty niepełne."""
    from cleaning import norm_phone, norm_date
    fl = []
    cv, lm = raw["cv"], raw["lm"]
    p1, p2 = norm_phone(cv["telefon"]), norm_phone(lm["telefon"])
    if p1 and p2 and p1 != p2: fl.append({"typ": "NIEZGODNY_TELEFON", "waga": "wysoka", "opis": f"Różne numery telefonu w CV ({cv['telefon']}) i LM ({lm['telefon']})."})
    elif cv["telefon"] and lm["telefon"] and cv["telefon"] != lm["telefon"]:
        fl.append({"typ": "NIEJEDNOLITY_FORMAT", "waga": "niska", "opis": f"Ten sam numer zapisany w różnych formatach: „{cv['telefon']}” (CV) i „{lm['telefon']}” (LM)."})
    if cv["email"] and lm["email"] and cv["email"].lower() != lm["email"].lower():
        fl.append({"typ": "NIEZGODNY_EMAIL", "waga": "wysoka", "opis": "Różne adresy e-mail w CV i LM."})
    formaty = set()
    for k, v in [("LM", lm["data_listu"])] + [(k, o["data"]) for k, o in raw["opinie"].items()]:
        if v: formaty.add(re.sub(r"[A-Za-zĄ-ż]+", "M", re.sub(r"\d", "9", v)))
    if len(formaty) > 1: fl.append({"typ": "NIEJEDNOLITY_FORMAT", "waga": "niska", "opis": f"Daty w dokumentach zapisane w {len(formaty)} różnych formatach."})
    st = norm_date(lm["dostepnosc_od"])[1]
    if st == "niepelna": fl.append({"typ": "NIEPELNA_DATA", "waga": "niska", "opis": f"Data dostępności niepełna („{lm['dostepnosc_od']}”) – nie uzupełniono dnia."})
    for nazwa, txt in [("LM", lm["tekst"])] + [(k, o["tekst"]) for k, o in raw["opinie"].items()]:
        if len(re.findall("[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]", txt)) > 5:
            for s in re.split(r"(?<=[.!?])\s+", txt):
                if len(s) > 60 and not re.search("[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]", s):
                    fl.append({"typ": "BRAK_POLSKICH_ZNAKOW", "waga": "niska", "opis": f"Zdanie w {nazwa} bez polskich znaków diakrytycznych: „{s[:70]}…”"}); break
    return fl
