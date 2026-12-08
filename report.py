"""Raport jakości: metryki przed/po, rozkład korekt i flag, (opcjonalnie) ocena względem klucza usterek."""
import csv, json, os, collections, re
from resolver import Resolver

def pct(a, b): return round(100 * a / b, 1) if b else None

def make_report(out, meta, baza, korekty, flagi, agg, wykryte_przed, key_csv, texts_dir=None):
    R = {"meta": meta, "metryki": {}, "korekty": {}, "flagi": {}}
    for nm, (bo, bn, ao, an) in agg.items():
        R["metryki"][nm] = {"przed_proc": pct(bo, bn), "po_proc": pct(ao, an), "przed": f"{bo}/{bn}", "po": f"{ao}/{an}"}
    R["metryki"]["Wykryte sprzeczności CV–opinia (reguły na danych surowych vs po korekcie)"] = {"przed": wykryte_przed, "po": sum(1 for f in flagi if f["typ"] == "SPRZECZNOSC_CV_OPINIA")}
    R["korekty"]["razem"] = len(korekty); R["korekty"]["wg_metody"] = dict(collections.Counter(k["metoda"] for k in korekty))
    R["flagi"]["razem"] = len(flagi); R["flagi"]["wg_typu"] = dict(collections.Counter(f["typ"] for f in flagi))
    R["flagi"]["sprzecznosci_wg_wagi"] = dict(collections.Counter(f["waga"] for f in flagi if f["typ"] == "SPRZECZNOSC_CV_OPINIA"))
    R["flagi"]["kandydaci_z_sprzecznoscia"] = len({f["kandydat"] for f in flagi if f["typ"] == "SPRZECZNOSC_CV_OPINIA"})
    R["schemat"] = {"profile_zgodne_ze_schematem": sum(k["zgodny_ze_schematem"] for k in baza), "liczba_profili": len(baza)}
    sent = collections.Counter((o["plik"], o["sentyment"]) for k in baza for o in k["opinie"])
    R["sentyment_opinii"] = {f"{p}:{s}": n for (p, s), n in sorted(sent.items())}
    if key_csv and os.path.exists(key_csv):
        Ra = Resolver("pelny"); rows = list(csv.reader(open(key_csv, encoding="utf-8-sig"), delimiter=";"))[1:]
        kor = collections.defaultdict(list)
        for k in korekty: kor[k["kandydat"]].append(k)
        def canon(x): return (Ra.resolve(x, "pozycja")[0] or Ra.resolve(x, "tekst")[0] or x).lower()
        ev = {}
        for typ in ("T1", "T4"):
            tot = ok = 0
            for kand, plik, t, dirty, clean in [r[:2] + r[2:3] + r[4:6] for r in rows if r[2] == typ]:
                cid = plik[:6]; tot += 1
                if any(dirty.lower() in k["przed"].lower() and canon(k["po"]) == canon(clean) for k in kor[cid] if isinstance(k.get("przed"), str)): ok += 1
            ev[typ] = {"wstrzyknieto": tot, "poprawiono": ok, "proc": pct(ok, tot)}
        flagged = {f["kandydat"] for f in flagi if f["typ"] == "SPRZECZNOSC_CV_OPINIA" and f["waga"] in ("wysoka", "srednia")}
        t5 = {r[0] for r in rows if r[2] == "T5"}
        ev["T5"] = {"wstrzyknieto": len(t5), "wykryto": len(t5 & flagged), "proc": pct(len(t5 & flagged), len(t5))}
        t2f = {(f["kandydat"]) for f in flagi if f["typ"] == "BRAK_POLSKICH_ZNAKOW"}
        t2 = {r[1][:6] for r in rows if r[2] == "T2" and r[3] and "ogonk" not in r[3]}
        ev["T2_brak_znakow"] = {"kandydaci_z_usterka_w_kluczu": len({r[0] for r in rows if r[2] == "T2" and not re.search("[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]", r[4])}), "kandydaci_z_flaga": len(t2f)}
        R["ocena_wzgledem_klucza"] = ev
    json.dump(R, open(os.path.join(out, "raport_jakosci.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return R
