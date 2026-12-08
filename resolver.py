"""Rozpoznawanie terminów ze słownika wzorcowego: dopasowanie dokładne, synonimy, ręczny słownik literówek i miary odległości."""
import json, re, os
from similarity import similarity

HERE = os.path.dirname(os.path.abspath(__file__))
SL = json.load(open(os.path.join(HERE, "slownik_wzorcowy.json"), encoding="utf-8"))
TOK = re.compile(r"[A-Za-zĄąĆćĘęŁłŃńÓóŚśŹźŻż0-9][A-Za-zĄąĆćĘęŁłŃńÓóŚśŹźŻż0-9+#&\-]*")
THRESH = 80.0       # próg podobieństwa [%] dla pojedynczych tokenów
THRESH_PHRASE = 88.0  # dla fraz wielowyrazowych

def _strip_version(s):
    m = re.match(r"^(.*?[A-Za-z+])\s?(\d{1,2})$", s)   # C++17, Python 3 -> bazowa nazwa (ROS 2/MoveIt 2 obsłużone osobno)
    return m.group(1) if m else s

class Resolver:
    """tryb 'dokladny' = tylko zapis zgodny ze słownikiem (bez wielkości liter); tryb 'pelny' = + synonimy, literówki ręczne i miary odległości."""
    def __init__(self, tryb="pelny", prog=THRESH):
        self.tryb, self.prog = tryb, prog
        self.canon = {k.lower(): k for k in SL["terminy"]}
        self.syn = {k.lower(): v for k, v in SL["synonimy"].items()}
        self.man = {k.lower(): v for k, v in SL["literowki_reczne"].items()}
        allk = list(self.canon) + list(self.syn)
        self.keys1 = [k for k in allk if " " not in k]
        self.keysN = {}
        for k in allk:
            if " " in k: self.keysN.setdefault(k.count(" ") + 1, []).append(k)

    def _target(self, k):
        return self.canon.get(k) or self.canon.get(self.syn[k].lower(), self.syn.get(k))

    def resolve(self, surface, kontekst="pozycja"):
        """kontekst: 'pozycja' (pojedynczy wpis z listy umiejętności), 'token' (słowo wewnątrz wieloznacznej pozycji – ostrzej), 'tekst' (tekst swobodny)."""
        s = surface.strip().strip(".,;:()")
        if not s: return None, None, 0
        for cand in (s, _strip_version(s)):
            l = cand.lower()
            if l in self.canon:
                return self.canon[l], ("dokladne" if cand == self.canon[l] else "wielkosc_liter"), 100.0
            if self.tryb == "dokladny": continue
            if l in self.syn: return self.canon.get(self.syn[l].lower(), self.syn[l]), "synonim", 100.0
            if l in self.man: return self.canon.get(self.man[l].lower(), self.man[l]), "slownik_reczny", 100.0
        if self.tryb == "dokladny": return None, None, 0
        l = _strip_version(s).lower()
        if " " in l:   # fraza: porównanie tylko z kluczami o tej samej liczbie wyrazów, wysoki próg
            from similarity import lev_ratio
            best = max(((lev_ratio(l, k), k) for k in self.keysN.get(l.count(" ") + 1, [])), default=(0, None))
            return (self._target(best[1]), "fuzzy", round(best[0], 1)) if best[0] >= THRESH_PHRASE else (None, None, 0)
        if kontekst == "tekst" or len(l) <= 3: return None, None, 0
        def score(a, b):
            if kontekst == "token":      # ostrzej: obie miary muszą przekroczyć próg
                from similarity import lev_ratio, jaro_winkler
                return min(lev_ratio(a, b), jaro_winkler(a, b))
            return similarity(a, b)
        best = max(((score(l, k), k) for k in self.keys1 if abs(len(k) - len(l)) <= 3 and k[0] == l[0]), default=(0, None))
        if best[0] >= self.prog: return self._target(best[1]), "fuzzy", round(best[0], 1)
        return None, None, 0

    def znajdz_w_pozycji(self, item):
        """Termin(y) w jednej pozycji listy umiejętności -> lista (surface, kanoniczna, metoda, wynik)."""
        c, m, sc = self.resolve(item, "pozycja")
        if c: return [(item.strip(), c, m, sc)]
        out = []
        for t in TOK.findall(item):
            c, m, sc = self.resolve(t, "token")
            if c: out.append((t, c, m, sc))
        return out

    def find_terms(self, text):
        """Tekst swobodny: dokładne dopasowania, synonimy, literówki ręczne i frazy (bez rozmytego dopasowania pojedynczych słów)."""
        toks = [(m.group(), m.start(), m.end()) for m in TOK.finditer(text)]
        out, i = [], 0
        while i < len(toks):
            hit = None
            for n in range(min(5, len(toks) - i), 0, -1):
                surf = " ".join(t[0] for t in toks[i:i + n])
                if n == 1:
                    w = toks[i][0]
                    if len(w) < 2 and w != "C": break
                    if len(w) < 4 and w != w.upper() and w.lower() not in self.canon and w.lower() not in self.syn: break
                c, m, sc = self.resolve(surf, "tekst")
                if c:
                    if m == "fuzzy" and c.lower() in surf.lower(): m, sc = "odmiana", 100.0
                    hit = (surf, c, m, sc, toks[i][1], n); break
            if hit: out.append(hit[:5]); i += hit[5]
            else: i += 1
        return out

def poprawa_tekstu(text, resolver):
    """(tekst_poprawiony, korekty): podmienia rozpoznane błędne zapisy; formy poprawne i odmiany zostawia."""
    kor, parts, last = [], [], 0
    for surf, can, m, sc, pos in resolver.find_terms(text):
        if m in ("dokladne", "odmiana") or surf == can: continue
        parts.append(text[last:pos]); parts.append(can); last = pos + len(surf)
        kor.append({"przed": surf, "po": can, "metoda": m, "wynik": sc})
    parts.append(text[last:])
    return "".join(parts), kor
