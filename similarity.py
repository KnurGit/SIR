"""Miary podobieństwa tekstów. Używa rapidfuzz, a gdy biblioteki brak – równoważnych implementacji w czystym Pythonie."""
try:
    from rapidfuzz.distance import Levenshtein as _L, JaroWinkler as _JW
    BACKEND = "rapidfuzz"
    def lev_ratio(a, b):      # podobieństwo Levenshteina (zamiana = 2), jak rapidfuzz.fuzz.ratio, 0..100
        return 100 * _L.normalized_similarity(a, b, weights=(1, 1, 2))
    def jaro_winkler(a, b):
        return 100 * _JW.similarity(a, b)
except ImportError:
    BACKEND = "python"
    def _lcs(a, b):
        prev = [0] * (len(b) + 1)
        for ca in a:
            cur = [0]
            for j, cb in enumerate(b):
                cur.append(prev[j] + 1 if ca == cb else max(prev[j + 1], cur[j]))
            prev = cur
        return prev[-1]
    def lev_ratio(a, b):
        if not a and not b: return 100.0
        return 100 * 2 * _lcs(a, b) / (len(a) + len(b))   # = 1 - Levenshtein(sub=2)/(len a + len b)
    def jaro_winkler(a, b, p=0.1):
        if a == b: return 100.0
        la, lb = len(a), len(b)
        if not la or not lb: return 0.0
        rng = max(la, lb) // 2 - 1
        ma, mb = [False] * la, [False] * lb; m = 0
        for i, ca in enumerate(a):
            for j in range(max(0, i - rng), min(lb, i + rng + 1)):
                if not mb[j] and b[j] == ca:
                    ma[i] = mb[j] = True; m += 1; break
        if not m: return 0.0
        t = 0; k = 0
        for i in range(la):
            if ma[i]:
                while not mb[k]: k += 1
                if a[i] != b[k]: t += 1
                k += 1
        jaro = (m / la + m / lb + (m - t / 2) / m) / 3
        l = 0
        while l < min(4, la, lb) and a[l] == b[l]: l += 1
        return 100 * (jaro + l * p * (1 - jaro))

def similarity(a, b):
    """Wynik 0..100: dla tokenów ≥5 znaków max(Levenshtein, Jaro-Winkler), dla krótszych tylko Levenshtein."""
    a, b = a.lower(), b.lower()
    lr = lev_ratio(a, b)
    if min(len(a), len(b)) >= 5 and a[0] == b[0]:
        return max(lr, jaro_winkler(a, b))
    return lr
