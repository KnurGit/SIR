"""Potok: PDF -> tekst -> ekstrakcja (LLM lub reguły) -> czyszczenie i korekta -> walidacja niespójności -> baza JSON + raport jakości.
Użycie:  python pipeline.py --input Kandydaci --out wyniki [--backend rules|ollama --model qwen2.5:7b --host http://localhost:11434]"""
import argparse, csv, json, os, re, sys, time, datetime, collections
import requests
from jsonschema import Draft202012Validator, FormatChecker
from pdf_reader import read_pdf
from rule_extract import extract_candidate
from resolver import Resolver, poprawa_tekstu
from schema_tools import load_schema, empty_profile, leaf_paths
from cleaning import resolve_technologie, build_profile, norm_date, norm_name
import validation, metrics

DOCS = ("CV", "LM", "O1", "O2", "O3")

def run(inp, out, backend="rules", model=None, host=None, key_csv=None, reuse_llm=False):
    if backend == "nim":
        import llm_extract
        model = model or llm_extract.NIM_MODEL; host = host or llm_extract.NIM_HOST
        if not llm_extract.nim_api_key() and not (reuse_llm and os.path.exists(os.path.join(out, "llm_odpowiedzi.json"))):
            print("Brak klucza NVIDIA NIM: ustaw zmienną środowiskową NVIDIA_API_KEY albo wpisz NVIDIA_API_KEY=nvapi-... do pliku .env obok pipeline.py", flush=True); sys.exit(2)
    model = model or "qwen2.5:7b"; host = host or "http://localhost:11434"
    os.makedirs(os.path.join(out, "raw_text"), exist_ok=True)
    schema = load_schema(); schema0 = load_schema(nullable=False); empty = empty_profile(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    Rb, Ra = Resolver("dokladny"), Resolver("pelny")
    # wykrywanie kandydatów: <6 cyfr>_<CV|LM|O1..On>[ (1)].pdf; wariant " (1)" to osobna osoba (inna kopia zestawu)
    zestawy = collections.defaultdict(dict); pominiete = []
    for f in sorted(os.listdir(inp)):
        m = re.fullmatch(r"(\d{6})_(CV|LM|O\d)( \(1\))?\.pdf", f)
        if m: zestawy[m.group(1) + ("b" if m.group(3) else "")][m.group(2)] = f
        elif f.lower().endswith(".pdf"): pominiete.append((f, "nazwa pliku poza schematem NNNNNN_CV|LM|On.pdf"))
    for cid in list(zestawy):
        if not ({"CV", "LM"} <= set(zestawy[cid]) and any(k.startswith("O") for k in zestawy[cid])):
            pominiete += [(f, "niekompletny zestaw kandydata (brak CV, LM lub opinii)") for f in zestawy.pop(cid).values()]
    ids = sorted(zestawy); numer = {c: i + 1 for i, c in enumerate(ids)}
    bledy = []; llm_fallback = []; t_start = time.time()
    cache_path = os.path.join(out, "llm_odpowiedzi.json")
    cache = json.load(open(cache_path, encoding="utf-8")) if (reuse_llm and os.path.exists(cache_path)) else {}
    baza, profile_list, surowe, wszystkie_korekty, wszystkie_flagi = [], [], {}, [], []
    agg = collections.defaultdict(lambda: [0, 0, 0, 0])   # nazwa -> [przed_ok, przed_n, po_ok, po_n]
    wykryte_przed = 0
    futs = {}
    if backend in ("ollama", "nim"):   # wstępne, równoległe zapytania do modelu (NIM_WORKERS kandydatów naraz; limity 429 obsługuje nim_chat)
        from concurrent.futures import ThreadPoolExecutor
        from llm_extract import extract_with_llm
        def _pobierz(cid):
            tx = {d: read_pdf(os.path.join(inp, fn))[0] for d, fn in zestawy[cid].items()}
            for proba_pol in range(40):
                try: return extract_with_llm(tx, backend=backend, model=model, host=host)
                except requests.exceptions.ConnectionError:
                    print(f"   [{backend}] brak połączenia z {host}, ponowna próba za 30 s ({proba_pol + 1}/40)", flush=True); time.sleep(int(os.environ.get("OLLAMA_WAIT","30")))
            print(f"   [{backend}] serwer modelu nadal niedostępny – przerywam (uruchom skrypt ponownie z --reuse-llm)", flush=True); os._exit(3)
        pool = ThreadPoolExecutor(max_workers=int(os.environ.get("NIM_WORKERS", "6" if backend == "nim" else "1")))
        futs = {cid: pool.submit(_pobierz, cid) for cid in ids if cid not in cache}
    for cid in ids:
      try:
        texts, stats = {}, {}
        for d, fn in sorted(zestawy[cid].items()):
            texts[d], stats[d] = read_pdf(os.path.join(inp, fn))
            open(os.path.join(out, "raw_text", f"{cid}_{d}.txt"), "w", encoding="utf-8").write(texts[d].replace("\t", " "))
        raw = extract_candidate(texts)
        _t = time.time() - t_start; _n = numer[cid] - 1
        print(f"Kandydat {cid} ({numer[cid]}/{len(ids)})" + (f"  [upłynęło {_t/60:.0f} min, pozostało ok. {(_t/_n)*(len(ids)-_n)/60:.0f} min]" if _n else ""), flush=True)
        if backend in ("ollama", "nim"):
            from llm_extract import extract_with_llm, merge_llm
            try:
                if cid not in cache:
                    cache[cid] = futs[cid].result()
                    json.dump(cache, open(cache_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)   # surowe odpowiedzi modelu (do ponownego przeliczenia bez modelu: --reuse-llm)
                raw = merge_llm(raw, cache[cid])
            except Exception as e:   # model nie podał poprawnej odpowiedzi – dla tego kandydata zostają wyniki ekstrakcji regułowej
                llm_fallback.append((cid, repr(e))); print(f"   [{backend}] UWAGA: dla tego kandydata użyto ekstrakcji regułowej:", e, flush=True)
        # ---------- PRZED czyszczeniem: dokładne dopasowanie nazw, wartości surowe
        tech_b = resolve_technologie(raw["cv"]["technologie"], Rb)
        prof_b = build_profile(raw, tech_b, cid, empty, normalize=False)
        # ---------- PO czyszczeniu
        korekty = []
        tech_a = resolve_technologie(raw["cv"]["technologie"], Ra, korekty)
        prof_a = build_profile(raw, tech_a, cid, empty, normalize=True)
        for pr in (prof_b, prof_a): pr["dane_podstawowe"]["identyfikacja"]["id_kandydata"] = "K-%04d" % numer[cid]
        for c, cd in prof_a.items():
            for l1, ld in cd.items():
                for f, v in ld.items():
                    r = prof_b[c][l1][f]
                    if r is None and v is not None: korekty.append({"pole": f"{c}.{l1}.{f}", "przed": None, "po": v, "metoda": "uzupelnienie_po_korekcie_nazw", "wynik": 100.0})
                    elif r is not None and r != v: korekty.append({"pole": f"{c}.{l1}.{f}", "przed": r, "po": v, "metoda": "normalizacja", "wynik": 100.0})
        # korekty w tekście swobodnym (CV poza listą umiejętności, LM, opinie)
        teksty_poprawione = {}
        free = {"CV": " ".join(l for sec, ls in raw["cv"]["sekcje"].items() if sec not in ("umiejetnosci",) for l in ls), "LM": raw["lm"]["tekst"]}
        free.update({k: o["tekst"] for k, o in raw["opinie"].items()})
        for d, t in free.items():
            poprawiony, k = poprawa_tekstu(t, Ra); teksty_poprawione[d] = poprawiony
            for x in k: korekty.append({"pole": f"tekst.{d}", **x})
        # ---------- opinie
        opinie = {}
        for k, o in raw["opinie"].items():
            kr = sorted({t for s in o["zdania_krytyczne"] for t in validation.topics(s, Ra)})
            op = {"plik": k, "autor": (o["autor"] or "").split(" Michał")[0] if o["autor"] else None, "data": norm_date(o["data"])[0] if o["data"] else None,
                  "sentyment": o["sentyment"], "sentyment_llm": o.get("sentyment_llm"), "sentyment_zrodlo": o.get("sentyment_zrodlo", "reguly"), "sentyment_score": o["sentyment_score"], "zdania_krytyczne": o["zdania_krytyczne"], "kompetencje_krytykowane": kr,
                  "wnioski": o["wnioski"] or (f"Opinia negatywna dotyczy: {', '.join(kr)}." if o["sentyment"] == "negative" and kr else None)}
            opinie[k] = op
        # ---------- niespójności
        flagi = validation.contradictions(raw, tech_a, Ra, opinie) + validation.consistency_flags(raw, prof_b, prof_a)
        wykryte_przed += len([f for f in validation.contradictions(raw, tech_b, Rb, {k: {**o, "kompetencje_krytykowane": []} for k, o in opinie.items()}) if f["typ"] == "SPRZECZNOSC_CV_OPINIA"])
        # ---------- metryki
        for nm, fb, fa in [("Kompletność", metrics.kompletnosc(prof_b), metrics.kompletnosc(prof_a)),
                           ("Poprawność formatu pól profilu", metrics.poprawnosc(prof_b, schema), metrics.poprawnosc(prof_a, schema)),
                           ("Poprawność zapisu nazw technologii", metrics.poprawnosc_technologii(tech_a), metrics.poprawnosc_technologii(tech_a, po=True)),
                           ("Spójność danych identyfikacyjnych między dokumentami", metrics.spojnosc_tozsamosci(raw, prof_b, False), metrics.spojnosc_tozsamosci(raw, prof_a, True))]:
            a = agg[nm]; a[0] += fb[0]; a[1] += fb[1]; a[2] += fa[0]; a[3] += fa[1]
        errs = [e.message for e in validator.iter_errors(prof_a)]
        for k in korekty: wszystkie_korekty.append({"kandydat": cid, **k})
        for f in flagi: wszystkie_flagi.append({"kandydat": cid, **f})
        baza.append({"id": cid, "id_kandydata": prof_a["dane_podstawowe"]["identyfikacja"]["id_kandydata"], "profil": prof_a,
                     "technologie": [{"nazwa_surowa": t["nazwa_surowa"], "nazwa": t["nazwa"], "poziom": t["poziom_tekst"], "poziom_liczbowy": t["poziom_liczbowy"],
                                      "korekta": t["metoda"] if t["metoda"] not in (None, "dokladne") else None} for t in tech_a],
                     "teksty": {**teksty_poprawione, "UMIEJETNOSCI": "; ".join(raw["cv"]["sekcje"].get("umiejetnosci", []))}, "opinie": list(opinie.values()), "flagi": flagi, "liczba_korekt": len(korekty),
                     "zgodny_ze_schematem": not errs, "bledy_schematu": errs,
                     "zrodla": {d: {"plik": f"{cid}_{d}.pdf", **{k: v for k, v in stats[d].items()}} for d in sorted(texts)}})
        profile_list.append(prof_a); surowe[cid] = {"profil_przed_czyszczeniem": prof_b, "technologie_przed": [{k: t[k] for k in ("nazwa_surowa", "poziom_tekst")} for t in tech_b]}
      except Exception as e:
        bledy.append((cid, repr(e))); print("BŁĄD", cid, repr(e))
    meta = {"data_generowania": datetime.datetime.now().isoformat(timespec="seconds"), "backend_ekstrakcji": backend if backend == "rules" else f"{backend}:{model}",
            "liczba_kandydatow": len(baza), "pominiete_pliki": [{"plik": f, "powod": r} for f, r in pominiete], "niezgodnosci_sentymentu_llm_vs_reguly": sum(1 for k in baza for o in k["opinie"] if o.get("sentyment_llm") and o["sentyment_llm"] != o["sentyment"]), "liczba_opinii": sum(len(k["opinie"]) for k in baza), "kandydaci_bez_odpowiedzi_llm": [{"kandydat": c, "powod": e} for c, e in llm_fallback], "bledy_przetwarzania": [{"kandydat": c, "blad": e} for c, e in bledy], "schemat": "profil_schema_nullable.json (profil_schema.json z zajęć 1 + null dla braków)",
            "miary_odleglosci": "Levenshtein (ratio, zamiana=2) i Jaro-Winkler, próg 80%"}
    json.dump({"meta": meta, "kandydaci": baza}, open(os.path.join(out, "baza_kandydatow.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(profile_list, open(os.path.join(out, "baza_profili.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(surowe, open(os.path.join(out, "ekstrakcja_przed_czyszczeniem.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(schema, open(os.path.join(out, "profil_schema_nullable.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    for nm, rows in (("korekty.csv", wszystkie_korekty), ("flagi.csv", [{**f, "deklaracja": json.dumps(f.get("deklaracja"), ensure_ascii=False), "opinia": json.dumps(f.get("opinia"), ensure_ascii=False)} for f in wszystkie_flagi])):
        keys = sorted({k for r in rows for k in r}, key=lambda k: (k != "kandydat", k))
        w = csv.DictWriter(open(os.path.join(out, nm), "w", newline="", encoding="utf-8-sig"), fieldnames=keys, delimiter=";"); w.writeheader(); w.writerows(rows)
    from report import make_report
    return make_report(out, meta, baza, wszystkie_korekty, wszystkie_flagi, agg, wykryte_przed, key_csv, texts_dir=os.path.join(out, "raw_text"))

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="Kandydaci"); ap.add_argument("--out", default="wyniki")
    ap.add_argument("--backend", choices=["rules", "ollama", "nim"], default="rules"); ap.add_argument("--model", default=None, help="domyślnie qwen2.5:7b (ollama) lub meta/llama-3.3-70b-instruct (nim)")
    ap.add_argument("--reuse-llm", action="store_true", help="użyj zapisanych odpowiedzi modelu z <out>/llm_odpowiedzi.json zamiast ponownego pytania modelu"); ap.add_argument("--host", default=None, help="domyślnie http://localhost:11434 (ollama) lub https://integrate.api.nvidia.com/v1 (nim)"); ap.add_argument("--key", default=None, help="opcjonalnie klucz_usterek.csv do oceny skuteczności korekt")
    a = ap.parse_args(); run(a.input, a.out, a.backend, a.model, a.host, a.key, a.reuse_llm)
