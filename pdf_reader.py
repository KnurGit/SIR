"""Odczyt PDF z zachowaniem układu (pdfplumber + rekurencyjne cięcie XY).

Tekst dokumentów wielokolumnowych (pasek boczny, dwie kolumny, karty) nie jest mieszany między kolumnami:
strona jest dzielona na bloki (najpierw pionowe rynny między kolumnami, potem poziome przerwy), a bloki są
czytane w kolejności: lewa kolumna od góry do dołu, potem prawa. Odstępy większe niż GAP_TAB w obrębie linii
(np. kolejne „plakietki” z umiejętnościami) są oznaczane znakiem tabulacji.
"""
import logging, pdfplumber, re, shutil, subprocess, tempfile, html, os
logging.getLogger("pdfminer").setLevel(logging.ERROR)

V_GUTTER = 18.0   # min. szerokość pionowej rynny między kolumnami [pt]
H_GAP = 8.0       # min. przerwa pionowa między blokami [pt]
GAP_TAB = 9.0     # odstęp w linii oznaczany jako separator pól [pt]
Y_TOL = 3.0

def _intervals(words, a, b):
    iv = sorted((w[a], w[b]) for w in words)
    merged = []
    for lo, hi in iv:
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return merged

def _best_gap(words, a, b, min_gap):
    m = _intervals(words, a, b)
    best = None
    for i in range(len(m) - 1):
        g = m[i + 1][0] - m[i][1]
        if g >= min_gap and (best is None or g > best[0]):
            best = (g, (m[i][1] + m[i + 1][0]) / 2)
    return best

def _cut(words, stats):
    if len(words) < 2:
        return [words]
    g = _best_gap(words, "x0", "x1", V_GUTTER)
    if g:
        left = [w for w in words if (w["x0"] + w["x1"]) / 2 < g[1]]
        right = [w for w in words if (w["x0"] + w["x1"]) / 2 >= g[1]]
        if left and right:
            stats["pionowe_ciecia"] += 1
            return _cut(left, stats) + _cut(right, stats)
    g = _best_gap(words, "top", "bottom", H_GAP)
    if g:
        up = [w for w in words if (w["top"] + w["bottom"]) / 2 < g[1]]
        dn = [w for w in words if (w["top"] + w["bottom"]) / 2 >= g[1]]
        if up and dn:
            return _cut(up, stats) + _cut(dn, stats)
    return [words]

def _block_text(words):
    words = sorted(words, key=lambda w: (round(w["top"] / Y_TOL), w["x0"]))
    lines, cur, cur_y = [], [], None
    for w in sorted(words, key=lambda w: w["top"]):
        if cur_y is None or abs(w["top"] - cur_y) <= Y_TOL:
            cur.append(w); cur_y = w["top"] if cur_y is None else cur_y
        else:
            lines.append(cur); cur, cur_y = [w], w["top"]
    if cur: lines.append(cur)
    out = []
    for ln in lines:
        ln.sort(key=lambda w: w["x0"])
        s = ln[0]["text"]
        for p, w in zip(ln, ln[1:]):
            s += ("\t" if w["x0"] - p["x1"] > GAP_TAB else " ") + w["text"]
        out.append(s)
    return "\n".join(out)


PUA = re.compile("[\ue000-\uf8ff]")

def _poppler_words(path, page_no):
    """Zapasowe słowa z pozycjami z poppler (pdftotext -bbox) – poprawnie mapuje glify czcionek Type 3 na Unicode."""
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "o.html")
        subprocess.run(["pdftotext", "-bbox", "-f", str(page_no), "-l", str(page_no), path, out], check=True, capture_output=True)
        t = open(out, encoding="utf-8").read()
    ws = []
    for m in re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', t):
        x0, y0, x1, y1, txt = m.groups()
        ws.append({"x0": float(x0), "x1": float(x1), "top": float(y0), "bottom": float(y1), "text": html.unescape(txt)})
    return ws

def _repair_pua(text):
    """Awaryjnie (bez poppler): wolny znak PUA między spacjami = myślnik, przyklejony do litery = plus."""
    text = re.sub(r"(?<=\s)[\ue000-\uf8ff]+(?=\s)", "–", text)
    text = re.sub(r"(?<=[A-Za-z])([\ue000-\uf8ff])\1(?=\W)", "++", text)
    text = re.sub(r"(?<=\d)[\ue000-\uf8ff](?=\d)", "–", text)
    return PUA.sub("", text)

def read_pdf(path):
    """Zwraca (tekst, statystyki). Wszystkie strony, bloki w kolejności czytania."""
    stats = {"strony": 0, "pionowe_ciecia": 0}
    parts = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            stats["strony"] += 1
            words = page.extract_words(x_tolerance=1.5, y_tolerance=3, keep_blank_chars=False)
            if any(PUA.search(w["text"]) for w in words):      # uszkodzona warstwa tekstowa (znaki z obszaru prywatnego)
                stats["znaki_pua"] = stats.get("znaki_pua", 0) + sum(len(PUA.findall(w["text"])) for w in words)
                if shutil.which("pdftotext"):
                    try: words = _poppler_words(path, page.page_number); stats["odczyt_zapasowy"] = "poppler"
                    except Exception: pass
            for blk in _cut(words, stats):
                parts.append(_block_text(blk))
    text = "\n".join(parts)
    if PUA.search(text): text = _repair_pua(text); stats["odczyt_zapasowy"] = stats.get("odczyt_zapasowy", "naprawa_heurystyczna")
    stats["kolumny_wykryte"] = stats["pionowe_ciecia"] > 0
    return text, stats

if __name__ == "__main__":
    import sys
    t, s = read_pdf(sys.argv[1]); print(t); print(s)
