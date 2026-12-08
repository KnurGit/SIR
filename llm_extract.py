import re
"""Ekstrakcja lokalnym LLM przez Ollama (np. qwen2.5:7b) z wymuszonym formatem wyjściowym (JSON Schema z zajęć 1, 7 kategorii).
Uruchomienie: ollama pull qwen2.5:7b ; ollama serve ;  python pipeline.py --backend ollama --model qwen2.5:7b"""
import json, copy, requests
from jsonschema import Draft202012Validator
from schema_tools import load_schema
from resolver import SL

POZIOMY = list(SL["poziomy"]) + [None]
SYSTEM = ("Jesteś ekstraktorem danych z polskich dokumentów rekrutacyjnych (CV, list motywacyjny, opinie). Odpowiadasz wyłącznie obiektem JSON zgodnym ze schematem. "
          "Zasady: (1) Jeśli informacji nie ma w dokumentach, wpisz null – nie zgaduj, nie wstawiaj średnich ani wartości domyślnych. "
          "(2) Nazwy technologii przepisuj dokładnie tak, jak są w dokumencie, także z literówkami – nie poprawiaj ich. "
          "(3) Poziom umiejętności 1–5 wpisuj tylko, gdy dokument podaje poziom słownie: ekspercki=5, bardzo dobry=4, zaawansowany=4, dobry=3, średniozaawansowany=3, podstawowy=2. "
          "(4) Daty w formacie RRRR-MM-DD tylko dla pełnych dat, telefon w formacie +48XXXXXXXXX.")

def schema_kandydata():
    prof = load_schema(nullable=True); prof = {k: prof[k] for k in ("type", "properties", "required", "additionalProperties", "$defs") if k in prof}
    tech = {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["nazwa", "poziom"],
            "properties": {"nazwa": {"type": "string"}, "poziom": {"enum": POZIOMY}}}}
    prof = copy.deepcopy(prof)
    for l1, pola in (("kontakt", ("email", "telefon")), ("identyfikacja", ("id_kandydata",))):   # te pola wyznacza ekstrakcja regułowa (regex) – model ich nie generuje
        for c in prof["properties"].values():
            if l1 in c["properties"]:
                for f in pola:
                    c["properties"][l1]["properties"].pop(f, None)
                    if f in c["properties"][l1].get("required", []): c["properties"][l1]["required"].remove(f)
    return {"type": "object", "additionalProperties": False, "required": ["profil", "technologie"], "properties": {"profil": prof, "technologie": tech}}

SCHEMA_OPINII = {"type": "object", "additionalProperties": False, "required": ["sentyment", "sentyment_score", "zdania_krytyczne", "wnioski", "autor"],
  "properties": {"sentyment": {"enum": ["positive", "negative", "neutral"]}, "sentyment_score": {"type": "number", "minimum": -1, "maximum": 1},
                 "zdania_krytyczne": {"type": "array", "items": {"type": "string"}}, "wnioski": {"type": ["string", "null"]}, "autor": {"type": ["string", "null"]}}}

def uprosc_schemat(x):
    """Usuwa ograniczenia tekstowe (pattern, format, minLength, maxLength), które psują wymuszone generowanie w małych modelach.
    Poprawność formatu zapewnia późniejsze czyszczenie i walidacja pełnym schematem."""
    if isinstance(x, dict):
        y = {k: uprosc_schemat(v) for k, v in x.items() if k not in ("pattern", "format", "minLength", "maxLength")}
        t = y.get("type")
        if "enum" not in y and (t == "string" or (isinstance(t, list) and "string" in t)): y["maxLength"] = 200   # zabezpieczenie przed nieskończonym tekstem
        return y
    if isinstance(x, list):
        return [uprosc_schemat(v) for v in x]
    return x

def ollama_chat(user, schema, model="qwen2.5:7b", host="http://localhost:11434", retries=1, timeout=300):
    """Jedno wywołanie /api/chat z wymuszonym schematem (pole `format`); walidacja odpowiedzi i ponowienie przy błędzie."""
    schema = uprosc_schemat(schema); val = Draft202012Validator(schema); last = None
    import time; t0 = time.time()
    for proba in range(retries + 1):
        r = requests.post(f"{host}/api/chat", timeout=timeout, json={"model": model, "stream": False, "format": schema,
            "keep_alive": "30m", "options": {"temperature": 0 if proba == 0 else 0.3, "num_ctx": 4096, "num_predict": 2500}, "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]})
        r.raise_for_status()
        try:
            out = json.loads(r.json()["message"]["content"]); err = next(iter(val.iter_errors(out)), None)
            if err is None:
                print(f"   [ollama] odpowiedź w {time.time()-t0:.0f} s", flush=True); return out
            last = f"niezgodność ze schematem: {err.message}"
        except (json.JSONDecodeError, KeyError) as e:
            last = f"błędna odpowiedź: {e}"
            try:
                import os; os.makedirs("wyniki", exist_ok=True)
                open(os.path.join("wyniki", "llm_blad_odpowiedzi.txt"), "a", encoding="utf-8").write("=== " + last + "\n" + r.json().get("message", {}).get("content", "")[:1500] + "\n\n")
            except Exception: pass
            print("   [ollama] odrzucono odpowiedź:", last, flush=True)
        user += f"\n\nPoprzednia odpowiedź była niepoprawna ({last}). Popraw i zwróć poprawny JSON."
    raise RuntimeError(last)

NIM_HOST = "https://integrate.api.nvidia.com/v1"; NIM_MODEL = "nvidia/nemotron-3.5-lightning-30b-a3b"
_nim_bez_guided = set()   # modele, które odrzuciły nvext.guided_json – dla nich schemat trafia do promptu (tryb json_object)

def nim_api_key():
    """Klucz NVIDIA NIM: zmienna środowiskowa NVIDIA_API_KEY (lub NIM_API_KEY), a gdy jej brak – wpis NVIDIA_API_KEY=... w pliku .env obok skryptów."""
    import os
    for n in ("NVIDIA_API_KEY", "NIM_API_KEY"):
        if os.environ.get(n, "").strip(): return os.environ[n].strip()
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8-sig"):
            m = re.match(r"\s*(?:export\s+)?(NVIDIA_API_KEY|NIM_API_KEY)\s*=\s*(.+?)\s*$", line)
            if m and m.group(2).strip("\"'"): return m.group(2).strip("\"'")
    return None

def napraw_wg_schematu(v, sch):
    """Łagodna naprawa odpowiedzi modelu: usuwa nadmiarowe pola, rzutuje typy, ucina zakresy, nieznane wartości enum -> null (gdy dozwolone)."""
    if not isinstance(sch, dict): return v
    if "enum" in sch:
        if v in sch["enum"]: return v
        return None if None in sch["enum"] else v
    t = sch.get("type"); ts = t if isinstance(t, list) else [t]
    if v is None: return v
    if "object" in ts and isinstance(v, dict):
        pr = sch.get("properties", {})
        return {k: napraw_wg_schematu(x, pr[k]) for k, x in v.items() if k in pr or sch.get("additionalProperties", True) is not False}
    if "array" in ts:
        if not isinstance(v, list): v = [v] if v not in ("", None) else []
        v = [napraw_wg_schematu(x, sch.get("items", {})) for x in v]
        return v[:sch["maxItems"]] if "maxItems" in sch else v
    if "string" in ts and not isinstance(v, str):
        if isinstance(v, list): return " ".join(str(x) for x in v)
        if isinstance(v, (int, float)) and not isinstance(v, bool): return str(v)
    if isinstance(v, str) and "maxLength" in sch and len(v) > sch["maxLength"]:
        c = v[:sch["maxLength"]]; k = max(c.rfind(". "), c.rfind("; "))
        v = (c[:k + 1] if k > sch["maxLength"] * 0.5 else c.rstrip()).strip()
    if isinstance(v, list) and "maxItems" in sch: v = v[:sch["maxItems"]]
    if ("number" in ts or "integer" in ts) and isinstance(v, (int, float)) and not isinstance(v, bool):
        if "minimum" in sch: v = max(v, sch["minimum"])
        if "maximum" in sch: v = min(v, sch["maximum"])
        if "integer" in ts and "number" not in ts: v = int(round(v))
    return v

import threading, time as _time
_rl_lock = threading.Lock(); _rl_next = [0.0]
def _rate_limit():
    """Globalny ogranicznik zapytań do NIM (NIM_RPM na minutę, domyślnie 40) – wspólny dla wszystkich wątków."""
    import os
    odstep = 60.0 / float(os.environ.get("NIM_RPM", "40"))
    with _rl_lock:
        t = max(_time.time(), _rl_next[0]); _rl_next[0] = t + odstep
    if t > _time.time(): _time.sleep(t - _time.time())

def nim_chat(user, schema, model=NIM_MODEL, host=NIM_HOST, retries=1, timeout=300):
    """Jedno wywołanie NVIDIA NIM (API zgodne z OpenAI: /chat/completions) z wymuszonym schematem (nvext.guided_json);
    gdy model nie obsługuje guided_json – tryb json_object ze schematem w prompcie. Walidacja odpowiedzi i ponowienie przy błędzie."""
    import time
    key = nim_api_key()
    if not key: raise RuntimeError("brak klucza NVIDIA NIM (ustaw zmienną NVIDIA_API_KEY lub wpisz ją do pliku .env)")
    schema = uprosc_schemat(schema); val = Draft202012Validator(schema); last = None; t0 = time.time()
    url = host.rstrip("/") + "/chat/completions"; proba = 0; limity = 0
    while proba <= retries:
        guided = model not in _nim_bez_guided
        sys_msg = SYSTEM if guided else SYSTEM + "\nSchemat JSON odpowiedzi:\n" + json.dumps(schema, ensure_ascii=False)
        body = {"model": model, "stream": False, "temperature": 0 if proba == 0 else 0.3, "max_tokens": 6000, "chat_template_kwargs": {"enable_thinking": False},
                "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": user}]}
        body.update({"nvext": {"guided_json": schema}} if guided else {"response_format": {"type": "json_object"}})
        _rate_limit()
        r = requests.post(url, timeout=timeout, json=body, headers={"Authorization": "Bearer " + key, "Accept": "application/json"})
        if r.status_code in (429, 500, 502, 503, 504) and limity < 30:   # limit zapytań / chwilowy błąd serwera – czekamy i ponawiamy bez zużywania prób
            limity += 1; czek = min(int(r.headers.get("Retry-After", 0) or 0) or 5 + 2 * limity, 30)
            print(f"   [nim] HTTP {r.status_code}, ponowna próba za {czek} s", flush=True); time.sleep(czek); continue
        if r.status_code in (400, 422) and guided:
            _nim_bez_guided.add(model); print("   [nim] model nie przyjął guided_json – przechodzę na tryb json_object", flush=True); continue
        if r.status_code in (401, 403): raise RuntimeError(f"NVIDIA NIM odrzucił klucz API (HTTP {r.status_code})")
        if not r.ok: raise RuntimeError(f"NVIDIA NIM HTTP {r.status_code}: {r.text[:300]}")
        tresc = ""
        try:
            tresc = r.json()["choices"][0]["message"]["content"] or ""
            m = re.search(r"\{.*\}", tresc, re.S)   # niektóre modele otaczają JSON znacznikami ```json
            out = json.loads(m.group(0) if m else tresc); err = next(iter(val.iter_errors(out)), None)
            if err is not None: out = napraw_wg_schematu(out, schema); err = next(iter(val.iter_errors(out)), None)
            if err is None:
                print(f"   [nim] odpowiedź w {time.time()-t0:.0f} s", flush=True); return out
            last = f"niezgodność ze schematem: {err.message}"
        except (ValueError, KeyError, IndexError, TypeError) as e:
            last = f"błędna odpowiedź: {e}"
            try:
                import os; os.makedirs("wyniki", exist_ok=True)
                open(os.path.join("wyniki", "llm_blad_odpowiedzi.txt"), "a", encoding="utf-8").write("=== " + last + "\n" + tresc[:1500] + "\n\n")
            except Exception: pass
        print("   [nim] odrzucono odpowiedź:", last, flush=True)
        user += f"\n\nPoprzednia odpowiedź była niepoprawna ({last}). Popraw i zwróć poprawny JSON."; proba += 1
    raise RuntimeError(last)

def extract_with_llm(texts, backend="ollama", **kw):
    ollama_chat = nim_chat if backend == "nim" else globals()["ollama_chat"]
    from concurrent.futures import ThreadPoolExecutor
    keys = sorted(x for x in texts if re.fullmatch(r"O\d", x))
    def _op(k):
        return ollama_chat("OPINIA O KANDYDACIE:\n" + texts[k] + "\n\nOceń wydźwięk (sentyment). Dla opinii negatywnej wypisz DOSŁOWNIE zdania krytykujące kompetencje kandydata "
                           "i podaj krótkie wnioski; dla pozostałych zdania_krytyczne=[].", SCHEMA_OPINII, **kw)
    def _kand():
        return ollama_chat("DOKUMENTY KANDYDATA\n=== CV ===\n" + texts["CV"].replace("\t", " ") + "\n=== LIST MOTYWACYJNY ===\n" + texts["LM"] +
                           "\n\nWypełnij profil (7 kategorii cech) i listę technologii z poziomami.", schema_kandydata(), **kw)
    with ThreadPoolExecutor(max_workers=len(keys) + 1) as ex:   # profil i wszystkie opinie jednocześnie
        fk = ex.submit(_kand); fo = {k: ex.submit(_op, k) for k in keys}
        kand = fk.result(); ops = {k: f.result() for k, f in fo.items()}
    return {"kandydat": kand, "opinie": ops}

def merge_llm(raw, llm):
    """Nakłada wyniki LLM na rekord surowy: wartości LLM (nie-null) mają pierwszeństwo, braki uzupełnia ekstrakcja regułowa."""
    p = llm["kandydat"]["profil"]
    g = lambda c, l1, f: p.get(c, {}).get(l1, {}).get(f)
    cv, lm = raw["cv"], raw["lm"]
    def put(d, k, v):
        if v is not None: d[k] = v
    put(cv, "email", g("dane_podstawowe", "kontakt", "email")); put(cv, "telefon", g("dane_podstawowe", "kontakt", "telefon"))
    put(lm, "rola", g("dane_podstawowe", "zatrudnienie", "rola_docelowa"))
    put(cv, "poziom_wyksztalcenia", g("wyksztalcenie_i_uprawnienia", "wyksztalcenie", "poziom_wyksztalcenia"))
    put(cv, "kierunek_studiow", g("wyksztalcenie_i_uprawnienia", "wyksztalcenie", "kierunek_studiow"))
    put(cv, "jezyk_angielski_cefr", g("wyksztalcenie_i_uprawnienia", "wyksztalcenie", "jezyk_angielski_cefr"))
    for f in ("certyfikat_iso26262", "certyfikat_ros"): put(cv, f, g("wyksztalcenie_i_uprawnienia", "certyfikaty", f))
    for f in ("uprawnienia_sep", "prawo_jazdy_kat_b"): put(cv, f, g("wyksztalcenie_i_uprawnienia", "uprawnienia", f))
    cp = g("dyspozycyjnosc_i_mobilnosc", "czas_pracy", "okres_wypowiedzenia_dni"); put(lm, "okres_wypowiedzenia", None if cp is None else str(cp))
    put(lm, "dostepnosc_od", g("dyspozycyjnosc_i_mobilnosc", "czas_pracy", "dostepnosc_od"))
    put(lm, "praca_w_weekendy", "weekend" if g("dyspozycyjnosc_i_mobilnosc", "czas_pracy", "praca_w_weekendy") else None)
    # nazwy technologii: model nie może ich zmieniać – zostają te zapisane w CV dosłownie (parser regułowy), model dokłada tylko wpisy występujące w CV literalnie
    zwart = lambda x: re.sub(r"[^0-9a-ząćęłńóśźż+#]", "", (x or "").lower())
    cv_txt = zwart(" ".join(l for ls in cv["sekcje"].values() for l in ls))
    znane = {zwart(t["nazwa_surowa"]) for t in cv["technologie"]}
    dodane = [{"nazwa_surowa": t["nazwa"], "poziom_tekst": next((k for k, v in SL["poziomy"].items() if v == t["poziom"] and k != "średnio-zaawansowany"), None), "wpis": t["nazwa"]}
              for t in llm["kandydat"]["technologie"] if zwart(t["nazwa"]) and zwart(t["nazwa"]) in cv_txt and zwart(t["nazwa"]) not in znane]
    raw["llm_odrzucone_technologie"] = [t["nazwa"] for t in llm["kandydat"]["technologie"] if zwart(t["nazwa"]) not in cv_txt]
    cv["technologie"] = cv["technologie"] + dodane
    raw["llm_pola_umiejetnosci"] = {f: g("twarde_kompetencje_techniczne", l1, f) for l1, f in [("oprogramowanie", "ros2"), ("oprogramowanie", "cpp"), ("oprogramowanie", "python"),
        ("mechanika_i_elektronika", "cad_3d"), ("mechanika_i_elektronika", "mes_wytrzymalosc"), ("mechanika_i_elektronika", "systemy_wbudowane"), ("bezpieczenstwo_funkcjonalne", "fmea_hara_iso26262")]}
    for k, o in llm["opinie"].items():
        r = raw["opinie"][k]
        r["sentyment_llm"] = o["sentyment"]
        if o["sentyment"] != r["sentyment"]:
            r["sentyment_zrodlo"] = "reguly (niezgodnosc z LLM)"   # przy niezgodności obowiązuje wynik reguł słownikowych; wynik modelu jest zapisany w sentyment_llm
            continue
        r.update(sentyment_score=o["sentyment_score"], zdania_krytyczne=o["zdania_krytyczne"] or r["zdania_krytyczne"], wnioski=o["wnioski"] or r.get("wnioski"))
        r["sentyment_zrodlo"] = "LLM i reguly (zgodne)"
        if o["autor"]: r["autor"] = o["autor"]
    return raw
