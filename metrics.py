"""Metryki jakości bazy przed i po czyszczeniu: Kompletność, Poprawność formatu, Spójność."""
import re
from jsonschema import Draft202012Validator, FormatChecker
from schema_tools import leaf_paths

# pola, które dokumenty (CV, LM, opinie) mogą zawierać – tylko dla nich liczona jest kompletność
POLA_DOK = {("dane_podstawowe","identyfikacja","imie_nazwisko"), ("dane_podstawowe","identyfikacja","id_kandydata"), ("dane_podstawowe","kontakt","email"),
 ("dane_podstawowe","kontakt","telefon"), ("dane_podstawowe","zatrudnienie","rola_docelowa"), ("wyksztalcenie_i_uprawnienia","wyksztalcenie","poziom_wyksztalcenia"),
 ("wyksztalcenie_i_uprawnienia","wyksztalcenie","kierunek_studiow"), ("wyksztalcenie_i_uprawnienia","wyksztalcenie","jezyk_angielski_cefr"),
 ("twarde_kompetencje_techniczne","oprogramowanie","ros2"), ("twarde_kompetencje_techniczne","oprogramowanie","cpp"), ("twarde_kompetencje_techniczne","oprogramowanie","python"),
 ("twarde_kompetencje_techniczne","mechanika_i_elektronika","cad_3d"), ("twarde_kompetencje_techniczne","mechanika_i_elektronika","mes_wytrzymalosc"),
 ("twarde_kompetencje_techniczne","mechanika_i_elektronika","systemy_wbudowane"), ("twarde_kompetencje_techniczne","bezpieczenstwo_funkcjonalne","fmea_hara_iso26262"),
 ("dyspozycyjnosc_i_mobilnosc","czas_pracy","okres_wypowiedzenia_dni"), ("dyspozycyjnosc_i_mobilnosc","czas_pracy","dostepnosc_od")}

def _leaf_validator(schema, path):
    c, l1, f = path
    return Draft202012Validator(schema["properties"][c]["properties"][l1]["properties"][f], format_checker=FormatChecker())

def kompletnosc(profile, polaset=POLA_DOK):
    vals = [profile[c][l1][f] for c, l1, f in sorted(polaset)]
    return sum(v is not None for v in vals), len(vals)

def poprawnosc(profile, schema):
    """Udział wartości niebędących null, które spełniają schemat (typ, enum, zakres, wzorzec, format)."""
    ok = tot = 0
    for path in leaf_paths(schema):
        v = profile[path[0]][path[1]][path[2]]
        if v is None: continue
        tot += 1; ok += _leaf_validator(schema, path).is_valid(v)
    return ok, tot

def poprawnosc_technologii(tech, po=False):
    """Udział rozpoznanych pozycji listy umiejętności zapisanych w formie kanonicznej.
    Mianownik jest wspólny dla pomiaru przed i po (pozycje rozpoznane w słowniku); przed = zapis taki, jak w CV, po = zapis po korekcie."""
    rozp = [t for t in tech if t["nazwa"]]
    return sum((t["nazwa"] == t["nazwa"]) if po else (t["nazwa_surowa"].strip() == t["nazwa"]) for t in rozp), len(rozp)

def spojnosc_tozsamosci(raw, profile_raw_or_clean, clean):
    """Zgodność danych identyfikacyjnych między dokumentami (imię i nazwisko, e-mail, telefon): ile z 3 kontroli zaliczono."""
    from cleaning import norm_phone, norm_name
    cv, lm = raw["cv"], raw["lm"]; ok = 0
    nm_cv = profile_raw_or_clean["dane_podstawowe"]["identyfikacja"]["imie_nazwisko"]
    ok += (nm_cv == (norm_name(lm["imie_nazwisko"]) if clean else lm["imie_nazwisko"]))
    ok += ((cv["email"] or "").lower() == (lm["email"] or "").lower() if clean else cv["email"] == lm["email"])
    ok += ((norm_phone(cv["telefon"]) == norm_phone(lm["telefon"])) if clean else (cv["telefon"] == lm["telefon"]))
    return ok, 3
