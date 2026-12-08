"""Ekstrakcja regułowa (zapasowa, bez LLM): z tekstu CV, listu motywacyjnego i opinii buduje „surowy” rekord kandydata.
Wartości są zapisane tak, jak w dokumentach (z literówkami, różnymi formatami dat i telefonów) – czyszczenie robi dopiero cleaning.py."""
import re
from resolver import SL

UN = str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzACELNOSZZ")
def compact(s): return re.sub(r"[^a-z]", "", s.lower().translate(UN))

HEAD = {}
for sec, keys in {"profil": ["profil", "omnie", "podsumowanie", "podsumowaniezawodowe"],
  "doswiadczenie": ["doswiadczenie", "doswiadczeniezawodowe", "przebiegkariery", "przebiegkarierzawodowej", "przebiegkarieryzawodowej", "praca"],
  "wyksztalcenie": ["wyksztalcenie", "edukacja", "wyksztalceniiszkolenia"],
  "umiejetnosci": ["umiejetnosci", "kompetencje", "wiedza"],
  "projekty": ["projekty", "realizowaneprojektyinzynierskie"],
  "inne": ["dodatkowe", "dodatkowo", "inne", "jezykiinne", "jezyki", "jezykiicertyfikaty", "jezykicertyfikaty"],
  "kontakt": ["kontakt"]}.items():
    for k in keys: HEAD[k] = sec

MIES = {"stycznia": 1, "lutego": 2, "marca": 3, "kwietnia": 4, "maja": 5, "czerwca": 6, "lipca": 7, "sierpnia": 8, "września": 9, "października": 10, "listopada": 11, "grudnia": 12}
MIES_NOM = {"styczeń": 1, "luty": 2, "marzec": 3, "kwiecień": 4, "maj": 5, "czerwiec": 6, "lipiec": 7, "sierpień": 8, "wrzesień": 9, "październik": 10, "listopad": 11, "grudzień": 12}
_M = "|".join(MIES)
DATE_RX = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2}[./]\d{1,2}[./]\d{2,4}|\d{1,2}\s+(?:%s)\s+\d{4}(?:\s*r\.?|\s+roku)?|(?:%s)\s+\d{4}|(?:%s)\s+\d{4}" % (_M, "|".join(MIES_NOM), _M), re.I)
EMAIL_RX = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RX = re.compile(r"(?:\+\s?48[\s-]?|0048)?\(?\d{3}\)?[\s-]?\d{3}[\s-]?\d{3}")
LEVEL_RX = re.compile(r"(poziom\s+ekspercki|ekspercki|bardzo\s+dobry|średnio-?zaawansowany|średniozaawansowany|zaawansowany|dobry|podstawowy)", re.I)
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])")

def level_norm(t):
    t = re.sub(r"\s+", " ", t.lower().replace("poziom ", "")).strip()
    return "średniozaawansowany" if t.startswith("średnio") else t

def split_sections(text):
    sec, cur, out = "naglowek", None, {"naglowek": []}
    for ln in text.split("\n"):
        first = ln.split("\t")[0]
        if compact(first) in HEAD and len(first) < 40:
            cur = HEAD[compact(first)]; out.setdefault(cur, [])
            rest = "\t".join(ln.split("\t")[1:])
            if rest.strip(): out[cur].append(rest)
        elif compact(ln) in HEAD and len(ln) < 40:
            cur = HEAD[compact(ln)]; out.setdefault(cur, [])
        else:
            out.setdefault(cur or "naglowek", []).append(ln)
    return out

# ---------------------------------------------------------------- umiejętności
def parse_skills(lines):
    """Lista wpisów {nazwa_surowa, poziom_tekst, wpis}. Plakietki rozdziela tabulator, a w układzie redakcyjnym znak „·”."""
    pieces = []
    for ln in lines:
        for seg in re.split(r"\t|\s·\s", ln):
            seg = seg.strip()
            if not seg: continue
            if pieces and (pieces[-1].rstrip().endswith(("–", "-", "—")) or pieces[-1].count("(") > pieces[-1].count(")")
                           or re.match(r"^(poziom|ekspercki|dobry|zaawansowany|podstawowy|bardzo)\b", seg, re.I) and not LEVEL_RX.search(pieces[-1])):
                pieces[-1] += " " + seg
            else:
                pieces.append(seg)
    out = []
    for p in pieces:
        main = p; lv = None
        m = LEVEL_RX.search(p)
        if m: lv = level_norm(m.group(1)); main = (p[:m.start()] + p[m.end():])
        pm = re.match(r"^\s*Podstawy\s+(.*)$", main)
        if pm: main = pm.group(1); lv = lv or "podstawowy"
        paren = re.findall(r"\(([^)]*)\)", main)
        main = re.sub(r"\([^)]*\)", " ", main)
        main = re.sub(r"[–—]+|\s-\s", " ", main).strip(" ,;:-")
        items = [x.strip() for x in re.split(r",|;|/|\s+i\s+", main) if x.strip()]
        for it in items:
            out.append({"nazwa_surowa": it, "poziom_tekst": lv, "wpis": p})
        for pr in paren:                       # zawartość nawiasów: dodatkowe technologie bez poziomu
            for it in [x.strip() for x in pr.split(",") if x.strip()]:
                out.append({"nazwa_surowa": it, "poziom_tekst": None, "wpis": p, "w_nawiasie": True})
    return out

# ---------------------------------------------------------------- CV
def extract_cv(text):
    sec = split_sections(text)
    flat = " ".join(l.replace("\t", " ") for l in text.split("\n"))
    r = {"email": None, "telefon": None, "nazwa_wiersz": None}
    m = EMAIL_RX.search(flat); r["email"] = m.group() if m else None
    m = next((x for x in PHONE_RX.finditer(flat) if len(re.sub(r"\D", "", x.group())) in (9, 11)), None)
    r["telefon"] = m.group().strip() if m else None
    r["sekcje"] = {k: [l.replace("\t", " ") for l in v] for k, v in sec.items()}
    r["technologie"] = parse_skills(sec.get("umiejetnosci", []))
    edu = " ".join(sec.get("wyksztalcenie", [])).replace("\t", " ")
    em = re.search(r"(tytuł magistra inżyniera|mgr inż\.?|inż\.|dr\b)", edu)
    r["poziom_wyksztalcenia"] = em.group(1) if em else None
    km = re.search(r"(Automatyka i Robotyka|Mechatronika|Informatyka|Mechanika i Budowa Maszyn|Elektronika)", edu, re.I)
    r["kierunek_studiow"] = km.group(1) if km else (re.search(r"Politechnika|AGH|Uniwersytet|UTP|ZUT", edu) and "inny")
    r["jezyk_angielski_cefr"] = (re.search(r"Angielski:\s*([ABC][12])", flat) or [None, None])[1]
    r["certyfikat_ros"] = (re.search(r"Certyfikat:\s*(ROS[^.;]*?\(\d{4}\))", flat) or [None, None])[1]
    r["certyfikat_iso26262"] = "Functional Safety Professional (ISO 26262)" if re.search(r"Functional Safety Professional\s*\(?ISO\s*26262", flat) else None
    r["uprawnienia_sep"] = "SEP" if re.search(r"Uprawnienia SEP", flat) else None
    r["prawo_jazdy_kat_b"] = (re.search(r"Prawo jazdy kat\.?\s*(B)", flat) or [None, None])[1]
    pub = re.search(r"Publikacje:?\s*\(?(\d+)", flat)
    r["liczba_publikacji"] = pub.group(1) if pub else ("1" if re.search(r"Publikacja na", flat) else None)
    wy = [int(x) for x in re.findall(r"(\d+)\s+wyjazd", flat)]
    r["liczba_testow_poligonowych"] = str(max(wy)) if wy else None
    kn = re.search(r"na zawodach", flat)
    r["konkursy_robotyczne"] = ("uczestnik" if kn else None)
    r["doswiadczenie_safety_critical"] = "przemyslowe" if re.search(r"ASIL|Safety Case", " ".join(sec.get("doswiadczenie", []) + sec.get("projekty", []))) else None
    return r

# ---------------------------------------------------------------- LM
SIGN = re.compile(r"(?:Z poważaniem|Z wyrazami szacunku|Pozdrawiam serdecznie|Pozdrawiam),\s*(?P<imie>[^,]+),\s*(?:nr\s+)?tel(?:efon|\.)?\.?\s*(?P<tel>.+?)\s*$", re.S)

def extract_lm(text):
    flat = re.sub(r"\s+", " ", text.replace("\t", " "))
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    r = {"imie_nazwisko": None, "telefon": None, "email": None, "rola": None, "data_listu": None, "dostepnosc_od": None,
         "okres_wypowiedzenia": None, "praca_w_weekendy": None}
    m = SIGN.search(" ".join(lines[-3:]))
    if m: r["imie_nazwisko"], r["telefon"] = m.group("imie").strip(), m.group("tel").strip()
    m = EMAIL_RX.search(flat); r["email"] = m.group() if m else None
    m = re.search(r"stanowisko\s+(.+?)(?:\s{2,}|$)", lines[next((i for i, l in enumerate(lines) if "stanowisko" in l), 0)]) if any("stanowisko" in l for l in lines[:8]) else None
    r["rola"] = m.group(1).strip() if m else None
    m = next((DATE_RX.search(l) for l in lines[:6] if DATE_RX.search(l)), None)
    r["data_listu"] = m.group() if m else None
    body = flat[flat.find("Dotyczy"):] if "Dotyczy" in flat else flat
    cand = re.search(r"(?:Mogę|mogę|Jestem|jestem|Dostępność|dostępn\w+)[^.]*?\bod\s+(" + DATE_RX.pattern + r")", body, re.I) or re.search(r"\bod\s+(" + DATE_RX.pattern + r")", body, re.I)
    r["dostepnosc_od"] = cand.group(1).strip() if cand else None
    m = re.search(r"(\d+)[- ]dniow\w*\s+okres\w*\s+wypowiedzenia", body) or re.search(r"wypowiedzenia wynosi\s+(\d+)\s+dni", body) \
        or re.search(r"((?:trzy|dwu)?miesięczn\w*)\s+okres\w*\s+wypowiedzenia", body)
    r["okres_wypowiedzenia"] = m.group(1) if m else None
    r["praca_w_weekendy"] = "weekend" if re.search(r"prac\w+ w weekend", body) else None
    r["tekst"] = body
    return r

# ---------------------------------------------------------------- opinie
POS = ["polecam", "bardzo dobr", "wyróżni", "rzetelny", "rzetelna", "solidn", "filar", "jednym z najlepszych", "doskonal", "wzorem", "z pełnym przekonaniem",
       "z całym przekonaniem", "bez zastrzeżeń", "dotrzymywane", "zawsze dotrzymuje", "samodzieln", "starannie", "bardzo dobrze", "pozytywnie", "cenię", "najlepszych",
       "godn", "niezawodn", "odpowiedzialn", "kluczowych osób", "świetn", "lojaln"]
NEG = ["niestety", "zastrzeże", "braki", "brakuje", "nie potrafił", "nie potrafiła", "nie znał", "nie znała", "nie rozumiał", "nie rozumiała", "nie opanował", "nie opanowała", "nie umiał", "nie umiała", "potrzebowała wzoru", "dopiero na początku", "nie powierzał", "lecz ", "trudności", "kłopot", "problem",
       "opóźni", "wątpliwości", "nie nazwałbym", "uparty", "uparta", "poprawiać", "przepisywać", "zbyt późno", "napięć", "konflikt", "niekompletn", "lakoniczn",
       "nie informowa", "wymagał ciągłej", "wymagała", "nigdy nie", "przekraczała terminy", "często nie", "nie przyjmował", "nie spełniał", "źródłem konfliktów", "nie była na poligonie", "narzucała"]
NEU = ["nie zgłaszał problemów", "bez wyraźnych", "zgodne z oczekiwaniami", "nie mam wiedzy", "nie umiem ocenić", "nie mogę ocenić", "informacyjny", "informacyjn", "bez rekomendacji", "nie stanowi rekomendacji", "ani polecić, ani odradzić",
       "przeciętn", "bez wyróżnień", "nie znam szczegółów", "nie widziałem", "nie wiem", "poprawn", "w średnim przedziale", "bez rekomendowania", "bez odradzania",
       "nie mam informacji", "nie dysponuję", "nie umiem", "nie obserwowałam", "nie mam podstaw", "nie mam wiedzy", "nie miałam okazji", "nie miałem okazji"]
HDR = re.compile(r"^(Od:|Do:|Data:|Temat:|OPINIA O KANDYDACIE|Dotyczy:|Notatka\s|Dzień dobry|w odpowiedzi na prośbę|Pozdrawiam|Z poważaniem)", re.I)

def sentences(text):
    return [s.strip() for p in text.split("\n") for s in SENT_SPLIT.split(p) if s.strip()]

def extract_opinion(text):
    lines = [l.replace("\t", " ").strip() for l in text.split("\n") if l.strip()]
    flat = " ".join(lines)
    r = {"autor": None, "data": None}
    r["autor"] = None
    for ln in lines:
        m = re.match(r"Od:\s*(.+)$", ln) or re.search(r"autor:\s*(.+)$", ln)
        if m: r["autor"] = m.group(1).strip(); break
    if not r["autor"]:
        for i, ln in enumerate(lines):
            if ln.startswith("Z poważaniem") and i + 1 < len(lines): r["autor"] = lines[i + 1]; break
    if r["autor"] and r["autor"].startswith("Pozdrawiam"): r["autor"] = None
    d = DATE_RX.search(flat); r["data"] = d.group() if d else None
    body_lines = [l for l in lines if not HDR.match(l)]
    body = " ".join(body_lines)
    if r["autor"]: body = body.replace(r["autor"], " ")
    b = body.lower()
    pos, neg, neu = (sum(b.count(x) for x in L) for L in (POS, NEG, NEU))
    neu_w = neu * 2
    if neu_w >= 2 and neu_w >= abs(pos - neg) + 1: lab = "neutral"
    elif neg > pos: lab = "negative"
    elif pos > neg: lab = "positive"
    else: lab = "neutral"
    r["sentyment"] = lab
    r["sentyment_score"] = round((pos - neg) / (pos + neg + neu + 1), 2)
    r["zdania_krytyczne"] = [s for s in sentences(body) if any(x in s.lower() for x in NEG)] if lab == "negative" else []
    r["wnioski"] = (f"Opinia negatywna: wskazano {len(r['zdania_krytyczne'])} zdań krytycznych dotyczących kompetencji lub zachowań kandydata." if lab == "negative" else None)
    r["tekst"] = body
    return r

NAME_W = r"[A-ZŁŚŻŹĆŃÓĄĘ][a-ząćęłńóśźżA-ZŁŚŻŹĆŃÓĄĘ'-]+"
NAME_RX = re.compile(r"\b(" + NAME_W + r" " + NAME_W + r")\b")
NOT_NAME = re.compile(r"curriculum|vitae|inżynier|engineer|specjalist|programist|konstruktor|architekt|developer|robot|systemy|profil|kontakt|umiejętn|doświadcz|wykszta|cv\b|opinia|referencje", re.I)

def _fallback_name(texts, cv_text):
    for k in sorted(texts):
        if k.startswith("O"):
            m = re.search(r"(?:Dotyczy kandydata|Osoba oceniana|Dotyczy|Kandydat\w*|Rekomendacja dla)\s*:?\s*(" + NAME_W + r" " + NAME_W + r")", texts[k])
            if m: return m.group(1)
    for ln in [l.strip() for l in cv_text.replace("\t", " ").split("\n") if l.strip()][:6]:
        ln = re.sub(r"^(?:CV|Curriculum Vitae)\s*[–-]\s*", "", ln)
        if len(ln.split()) in (2, 3) and not NOT_NAME.search(ln) and not re.search(r"\d|@", ln) and ln.replace(" ", "").replace("-", "").isalpha():
            return " ".join(w.capitalize() for w in ln.split())
    lines = [l.strip() for l in cv_text.split("\n") if l.strip()][:3]
    if len(lines) >= 2 and all(re.fullmatch(NAME_W, x) for x in lines[:2]) and not NOT_NAME.search(lines[0] + " " + lines[1]):
        return lines[0] + " " + lines[1]
    return None

ROLE_RX = [("inzynier_safety_iso26262", r"ISO ?26262|HARA|FMEA|safety|bezpieczeństw\w+ funkcjonaln"), ("inzynier_elektronik_embedded", r"embedded|firmware|PCB|mikrokontroler|STM32|elektronik"),
           ("konstruktor_mechanik", r"konstruktor|SolidWorks|CATIA|\bCAD\b|\bMES\b|mechanik"), ("inzynier_percepcji_ai", r"percepcj|computer vision|wizj\w+ komputer|lidar|uczenia maszyn|deep learning"),
           ("inzynier_integracji_i_testow_poligonowych", r"integracj\w+ i test|testów poligon|testy poligon|inżynier integracji"), ("inzynier_ros", r"\bROS ?2?\b|nawigacj|SLAM")]

def _fallback_role(cv_text):
    head = " ".join(l for l in cv_text.split("\n")[:8])
    for scope in (head, cv_text):
        best = max(((len(re.findall(rx, scope, re.I)), key) for key, rx in ROLE_RX), default=(0, None))
        if best[0]: return best[1]
    return None

def extract_candidate(texts):
    """texts: {'CV': str, 'LM': str, 'O1'..'On': str} -> surowy rekord."""
    cv = extract_cv(texts["CV"]); lm = extract_lm(texts["LM"])
    ops = {k: extract_opinion(texts[k]) for k in sorted(texts) if re.fullmatch(r"O\d", k)}
    if not lm["imie_nazwisko"]: lm["imie_nazwisko"] = _fallback_name(texts, texts["CV"])
    lm["rola_zapas"] = _fallback_role(texts["CV"])
    if not lm["rola"]: lm["rola"] = lm["rola_zapas"]
    if not lm["telefon"] and cv["telefon"]: lm["telefon"] = cv["telefon"]
    return {"cv": cv, "lm": lm, "opinie": ops}
