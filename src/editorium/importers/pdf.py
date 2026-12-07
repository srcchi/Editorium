"""PDF (texte, pas un scan) -> paragraphes, convention « \x01<niveau> texte » pour les titres, sans LLM.

Reconstruction à partir de la mise en page (PyMuPDF) : corps = taille la plus fréquente ; lignes plus grandes = titres (niveau par
rang de taille, le plus grand = 1) ; lignes plus petites = notes de bas de page, IGNORÉES (signalé) ; en-têtes/pieds répétés sur
beaucoup de pages et numéros de page retirés ; lignes recollées en paragraphes (alinéa, grand blanc, ou ligne courte finissant une
phrase), césures de fin de ligne recollées. Un PDF numérisé (sans texte) ou en colonnes n'est pas géré.
"""
import re
from collections import Counter

import pymupdf

END = ".?!»”…:"
PAGE_NO = re.compile(r"[\divxlc]{1,6}|- ?\d+ ?-", re.I)


def _lines(doc):
    """[(page, x0, x1, y0, y1, taille, texte)] dans l'ordre de lecture du PDF."""
    out = []
    for n, page in enumerate(doc):
        for b in page.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                spans = [s for s in l["spans"] if s["text"].strip()]
                if not spans:
                    continue
                size = Counter()
                for s in spans:
                    size[round(s["size"], 1)] += len(s["text"])
                text = re.sub(r"\s+", " ", "".join(s["text"] for s in l["spans"]).replace("​", "")).strip()
                x0, y0, x1, y1 = l["bbox"]
                out.append((n, x0, x1, y0, y1, size.most_common(1)[0][0], text))
    return out


def _join(pieces):
    """Recolle des lignes ; une césure de fin de ligne (« géné- » + « ral ») est effacée."""
    text = ""
    for piece in pieces:
        if text.endswith("-") and re.search(r"\w-$", text) and piece[:1].islower():
            text = text[:-1] + piece
        else:
            text = f"{text} {piece}" if text else piece
    return text.strip()


def parse(path):
    """(paragraphes, avertissements)"""
    doc = pymupdf.open(path)
    lines = _lines(doc)
    if not lines:
        raise SystemExit("PDF sans texte (scan ?) : l'OCR n'est pas géré.")
    pages = len(doc)
    chars = Counter()
    for *_, size, t in lines:
        chars[size] += len(t)
    body = chars.most_common(1)[0][0]
    norm = lambda t: re.sub(r"\d+", "#", t.lower())
    seen = {}
    for l in lines:
        seen.setdefault(norm(l[6]), set()).add(l[0])
    repeated = {k for k, v in seen.items() if len(v) >= max(3, 0.08 * pages) and len(k) < 80}  # en-têtes / pieds
    kept = [l for l in lines if norm(l[6]) not in repeated and not PAGE_NO.fullmatch(l[6])]
    warn = []
    if notes := sum(l[5] < body - 0.5 for l in kept):
        warn.append(f"{notes} lignes de notes de bas de page (corps plus petit) ignorées")
    kept = [l for l in kept if l[5] >= body - 0.5]
    sizes = sorted({l[5] for l in kept if l[5] >= body + 1.5}, reverse=True)
    text_lines = [l for l in kept if l[5] < body + 1.5]
    left = Counter(round(l[1]) for l in text_lines).most_common(1)[0][0]
    right = Counter(round(l[2]) for l in text_lines).most_common(1)[0][0]
    paras, cur, prev = [], [], None  # prev = (genre, page, y1, ligne courte, taille)

    def flush():
        nonlocal cur
        if cur:
            paras.append(_join(cur))
        cur = []

    for n, x0, x1, y0, y1, size, t in kept:
        height = y1 - y0
        if size >= body + 1.5:  # titre ; lignes consécutives de même taille fusionnées
            if prev and prev[0] == "h" and prev[4] == size and y0 - prev[2] < 1.6 * height:
                paras[-1] += " " + t
            else:
                flush()
                paras.append(f"\x01{min(sizes.index(size) + 1, 4)} {t}")  # shortcut: > 4 tailles de titre fusionnées au niveau 4
            prev = ("h", n, y1, False, size)
            continue
        new = (prev is None or prev[0] == "h" or x0 > left + 8 or (prev[1] == n and y0 - prev[2] > 0.9 * height)
               or (prev[3] and cur and cur[-1][-1:] in END))
        if new and prev and prev[0] == "p" and prev[1] != n and cur and cur[-1][-1:] not in END and t[:1].islower():
            new = False  # phrase coupée par un saut de page
        if new:
            flush()
        cur.append(t)
        prev = ("p", n, y1, x1 < right - 0.12 * (right - left), size)
    flush()
    return paras, warn
