"""Czyszczenie i korekta: ujednolicenie formatów, jawne null dla braków, korekta słownikiem wzorcowym (miary odległości)."""
import re, copy
from resolver import Resolver, SL, poprawa_tekstu
from rule_extract import MIES, MIES_NOM, compact
from similarity import lev_ratio

LEVELS = SL["poziomy"]
FIELD_SKILLS = ["ros2", "cpp", "python", "cad_3d", "mes_wytrzymalosc", "systemy_wbudowane", "fmea_hara_iso26262"]

# ------------------------------------------------------------ normalizacje
def norm_name(raw):
    s = re.sub(r"^[^A-Za-zĄ-ż]+", "", raw or "").strip(); s = re.sub(r"\s+", " ", s)
    return s.title() if s.isupper() else s

def norm_phone(raw):
    d = re.sub(r"\D", "", raw or "")
    if d.startswith("0048"): d = d[4:]
    elif len(d) == 11 and d.startswith("48"): d = d[2:]
    return "+48" + d if len(d) == 9 else None

def norm_date(raw):
    """-> (ISO | None, status). Daty niepełne (sam miesiąc) nie są uzupełniane arbitralnym dniem."""
    if not raw: return None, "brak"
    s = raw.strip().rstrip(".")
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if m: return s, "ok"
    m = re.match(r"^(\d{1,2})[./](\d{1,2})[./](\d{2,4})$", s)
    if m:
        d, mo, y = int(m[1]), int(m[2]), int(m[3]); y += 2000 if y < 100 else 0
        return f"{y:04d}-{mo:02d}-{d:02d}", "ok"
    m = re.match(r"^(\d{1,2})\s+(\w+)\s+(\d{4})(?:\s*r\.?|\s+roku)?$", s, re.I)
    if m and m[2].lower() in MIES: return f"{int(m[3]):04d}-{MIES[m[2].lower()]:02d}-{int(m[1]):02d}", "ok"
    m = re.match(r"^(\w+)\s+(\d{4})$", s)
    if m and (m[1].lower() in MIES or m[1].lower() in MIES_NOM): return None, "niepelna"
    return None, "nierozpoznana"

def norm_role(raw):
    if not raw: return None
    if raw in SL["role"].values(): return raw
    best = max(((lev_ratio(compact(raw), compact(k)), v) for k, v in SL["role"].items()), default=(0, None))
    return best[1] if best[0] >= 85 else None

def norm_edu_level(raw):
    if not raw: return None
    r = raw.lower()
    if r in ("techniczne_srednie", "inzynier", "magister", "doktor"): return r
    return "magister" if ("mgr" in r or "magistr" in r) else "inzynier" if "inż" in r else "doktor" if r.startswith("dr") else None

def norm_kierunek(raw):
    if not raw: return None
    return SL["kierunki"].get(raw.lower(), raw if raw in SL["kierunki"].values() else "inny")

def norm_notice(raw):
    if not raw: return None
    m = re.search(r"\d+", raw)
    if m: return int(m.group())
    r = raw.lower()
    return 90 if r.startswith("trzymies") else 60 if r.startswith("dwumies") else 30 if "miesi" in r else None

# ------------------------------------------------------------ technologie
def resolve_technologie(raw_entries, resolver, korekty=None, kto=""):
    out = []
    for e in raw_entries:
        lv = e.get("poziom_tekst"); num = LEVELS.get(lv) if lv else None
        hits = resolver.znajdz_w_pozycji(e["nazwa_surowa"])
        if not hits:
            out.append({**e, "nazwa": None, "poziom_liczbowy": num, "metoda": None, "wynik": 0}); continue
        for surf, can, met, sc in hits:
            out.append({**e, "nazwa_surowa": surf, "nazwa": can, "poziom_liczbowy": num, "metoda": met, "wynik": sc})
            if korekty is not None and met in ("fuzzy", "slownik_reczny", "synonim", "wielkosc_liter"):
                korekty.append({"pole": "technologie", "przed": surf, "po": can, "metoda": met, "wynik": sc})
    return out

def derive_skill_fields(tech):
    """Pola 1–5 profilu wyprowadzane z wpisów technologii (maksimum z wpisów mających poziom). Brak poziomu = null, bez domyślnych wartości."""
    f = {k: None for k in FIELD_SKILLS + ["doswiadczenie_integracji_sensorow"]}
    for t in tech:
        lv = t.get("poziom_liczbowy")
        if lv is None: continue
        pole = SL["terminy"].get(t["nazwa"] or "", {}).get("pole_profilu")
        if pole in f: f[pole] = max(f[pole] or 0, lv)
        if re.search(r"integracj", t["nazwa_surowa"] + " " + t["wpis"], re.I): f["doswiadczenie_integracji_sensorow"] = max(f["doswiadczenie_integracji_sensorow"] or 0, lv)
    return f

# ------------------------------------------------------------ profil
def _name_variant(cv_lines, name):
    key = compact(name or "")
    for ln in cv_lines:
        if key and compact(ln) == key: return ln.strip()
    return name

def build_profile(raw, tech, cand_id, schema_empty, normalize):
    p = copy.deepcopy(schema_empty); cv, lm = raw["cv"], raw["lm"]
    all_cv = [l for v in cv["sekcje"].values() for l in v]
    name_raw = _name_variant(all_cv, lm["imie_nazwisko"]) or lm["imie_nazwisko"]
    N = (lambda f, x: f(x) if (normalize and x is not None) else x)
    d = p["dane_podstawowe"]
    d["identyfikacja"]["imie_nazwisko"] = N(norm_name, name_raw)
    d["identyfikacja"]["id_kandydata"] = "K-" + cand_id[2:]
    d["kontakt"]["email"] = N(lambda x: x.strip().lower(), cv["email"])
    d["kontakt"]["telefon"] = N(norm_phone, cv["telefon"])
    d["zatrudnienie"]["rola_docelowa"] = N(norm_role, lm["rola"]) if norm_role(lm["rola"]) else N(norm_role, lm.get("rola_zapas"))
    w = p["wyksztalcenie_i_uprawnienia"]
    w["wyksztalcenie"]["poziom_wyksztalcenia"] = N(norm_edu_level, cv["poziom_wyksztalcenia"])
    w["wyksztalcenie"]["kierunek_studiow"] = N(norm_kierunek, cv["kierunek_studiow"])
    w["wyksztalcenie"]["jezyk_angielski_cefr"] = cv["jezyk_angielski_cefr"]
    w["certyfikaty"]["certyfikat_iso26262"] = N(lambda x: "professional", cv["certyfikat_iso26262"])
    w["certyfikaty"]["certyfikat_ros"] = N(lambda x: True, cv["certyfikat_ros"])
    w["uprawnienia"]["uprawnienia_sep"] = N(lambda x: True, cv["uprawnienia_sep"])
    w["uprawnienia"]["prawo_jazdy_kat_b"] = N(lambda x: True, cv["prawo_jazdy_kat_b"])
    f = derive_skill_fields(tech)
    for k, v in (raw.get("llm_pola_umiejetnosci") or {}).items():   # wartości z LLM mają pierwszeństwo, gdy podano
        if v is not None: f[k] = v
    t3 = p["twarde_kompetencje_techniczne"]
    t3["oprogramowanie"].update(ros2=f["ros2"], cpp=f["cpp"], python=f["python"])
    t3["mechanika_i_elektronika"].update(cad_3d=f["cad_3d"], mes_wytrzymalosc=f["mes_wytrzymalosc"], systemy_wbudowane=f["systemy_wbudowane"])
    t3["bezpieczenstwo_funkcjonalne"]["fmea_hara_iso26262"] = f["fmea_hara_iso26262"]
    dm = p["dyspozycyjnosc_i_mobilnosc"]["czas_pracy"]
    dm["okres_wypowiedzenia_dni"] = N(norm_notice, lm["okres_wypowiedzenia"])
    dm["dostepnosc_od"] = N(lambda x: norm_date(x)[0], lm["dostepnosc_od"])
    dm["praca_w_weekendy"] = N(lambda x: True, lm["praca_w_weekendy"])
    dd = p["doswiadczenie_aplikacyjne_i_dorobek"]
    dd["projekty"]["doswiadczenie_safety_critical"] = cv["doswiadczenie_safety_critical"]
    dd["testy_i_integracja"]["liczba_testow_poligonowych"] = N(int, cv["liczba_testow_poligonowych"])
    dd["testy_i_integracja"]["doswiadczenie_integracji_sensorow"] = f["doswiadczenie_integracji_sensorow"]
    dd["dorobek"]["liczba_publikacji"] = N(int, cv["liczba_publikacji"])
    dd["dorobek"]["konkursy_robotyczne"] = cv["konkursy_robotyczne"]
    return p

def log_normalizations(raw_p, clean_p, korekty):
    for c, cd in clean_p.items():
        for l1, ld in cd.items():
            for f, v in ld.items():
                r = raw_p[c][l1][f]
                if r is not None and r != v and not (isinstance(r, (int, float)) and r == v):
                    korekty.append({"pole": f"{c}.{l1}.{f}", "przed": r, "po": v, "metoda": "normalizacja", "wynik": 100.0})
