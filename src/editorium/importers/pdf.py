"""PDF (texte, pas un scan) -> paragraphes, convention « \x01<niveau> texte » pour les titres, « \x08texte » pour les citations, sans LLM.

Reconstruction à partir de la mise en page (PyMuPDF) : corps = taille la plus fréquente ; lignes plus grandes = titres (niveau par
rang de taille, le plus grand = 1) ; lignes plus petites = notes de bas de page SOUS le filet de notes (trait court partant de la marge
gauche, en bas de page ; sans filet : sous la dernière ligne du corps), citations AU-DESSUS ; appels de note = chiffres en exposant
dont la note du même numéro est sur la même page, remplacés par `[^k]` (k dans l'ordre du livre) ; une note sans numéro en haut de la
zone des notes continue celle de la page précédente ; en-têtes/pieds répétés sur beaucoup de pages et numéros de page retirés ; lignes
recollées en paragraphes (alinéa, grand blanc, ou ligne courte finissant une phrase), césures de fin de ligne recollées. Un PDF
numérisé (sans texte) ou en colonnes n'est pas géré.
"""
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher

import pymupdf

from .odt import MISSING, MISSING_RE, missing

END = ".?!»”…:"
PAGE_NO = re.compile(r"[\divxlc]{1,6}|- ?\d+ ?-", re.I)
NUMBER = re.compile(r"([IVXLC]+|\d{1,3})\s*[.)–-]?")  # numéro seul sur sa ligne de titre (« I », « 3. »)
CALL = re.compile("( ?)\x10([^\x12]+)\x12([^\x11]*)\x11")  # exposant (espace d'avant, texte, style) : appel de note si chiffres et note retrouvée
SUP = str.maketrans("0123456789+-−=()abcdefghijklmnoprstuvwxyz", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ")  # tous dessinés par Libertinus
FORMULA = re.compile("\x13\\d+\x14(?:\\s*\x13\\d+\x14)*")  # morceaux de formule voisins (\x13 numéro \x14) : un seul repère
FORMULA_ONLY = re.compile("(?:\\s|\x13\\d+\x14)+")


def _plain(m):
    """Exposant qui n'est pas un appel de note : en caractères exposants s'il est en petit corps."""
    return m[1] + (_sup(m[2]) if m[3].startswith("s") else m[2])


def _formula(rows, drawings, width, mode):
    """{(ligne, morceau)} d'une page qui appartiennent à une formule : morceaux courts au-dessus ET au-dessous d'une barre de
    fraction (un soulignement n'a pas de morceau court dessous), recouverts par un signe dessiné (racine), grand signe mathématique
    (∑ en grand corps) ; puis les petits morceaux mathématiques voisins sur la même ligne (jamais un appel de note)."""
    flat = [(i, j, pymupdf.Rect(s["bbox"])) for i, (_, sp) in enumerate(rows) for j, s in enumerate(sp) if s["text"].strip()]
    wordless = lambda s: not re.search(r"[^\W\d_]{3}", s["text"])  # pas de mot
    mathy = lambda s: wordless(s) and not (s["text"].strip().isdigit() and s["flags"] & 1)  # … ni un appel de note
    hit = set()
    for d in drawings:
        r = d["rect"]
        if r.width < 3 or r.width > 0.25 * width or r.height > 40:
            continue
        if r.height < 2:
            inside = lambda i, j, b: b.x0 >= r.x0 - 6 and b.x1 <= r.x1 + 6 and wordless(rows[i][1][j])  # un mot souligné n'est pas une fraction
            above = [(i, j) for i, j, b in flat if inside(i, j, b) and r.y0 - 12 <= b.y1 <= r.y0 + 2]
            below = [(i, j) for i, j, b in flat if inside(i, j, b) and r.y1 - 2 <= b.y0 <= r.y1 + 12]
            sign = lambda c: c.isalnum() or unicodedata.category(c) == "Sm"
            if above and below and any(sign(c) for i, j in above + below for c in rows[i][1][j]["text"]):  # pas des crochets soulignés
                hit.update(above + below)
        elif r.height >= 3 and any(it[0] in "lc" for it in d["items"]):
            hit.update((i, j) for i, j, b in flat if r.y0 <= (b.y0 + b.y1) / 2 <= r.y1  # pas la ligne voisine qu'il effleure,
                       and min(b.x1, r.x1) - max(b.x0, r.x0) >= 0.5 * b.width)  # ni la phrase qu'il touche
    for i, j, b in flat:
        s = rows[i][1][j]
        if s["size"] > 1.3 * mode and ("Symbol" in s["font"] or any(unicodedata.category(c) == "Sm" for c in s["text"])):
            hit.add((i, j))
    for i, j in sorted(hit):  # extension sur la ligne, des deux côtés
        spans = rows[i][1]
        for step in (-1, 1):
            k = j + step
            while 0 <= k < len(spans) and (not spans[k]["text"].strip() or mathy(spans[k])) and (i, k) not in hit:
                if abs((spans[k]["bbox"][0] if step > 0 else spans[k]["bbox"][2]) - (spans[k - step]["bbox"][2] if step > 0 else spans[k - step]["bbox"][0])) > 4 and spans[k]["text"].strip():
                    break
                if spans[k]["text"].strip():
                    hit.add((i, k))
                k += step
    grow = True  # puis les petits morceaux mathématiques collés à la formule, même rangés sur une autre ligne (x et ⁰ de ∑x⁰)
    while grow:
        grow = False
        for i, j, b in flat:
            s = rows[i][1][j]
            if (i, j) in hit or len(s["text"].strip()) > 3 or not mathy(s):
                continue
            near = lambda h: (min(b.y1, h.y1) - max(b.y0, h.y0) > 0.3 * min(b.height, h.height)
                              and max(h.x0 - b.x1, b.x0 - h.x1) <= 8)
            if any(near(h) for k, l, h in flat if (k, l) in hit):
                hit.add((i, j))
                grow = True
    return hit


def _sup(text):
    """Exposant en caractères Unicode (dessinés par la police du livre) ; tel quel si un caractère n'en a pas."""
    return text.translate(SUP) if all(ord(c) in SUP for c in text) else text


def _lines(doc):
    """([(page, x0, x1, y0, y1, taille, texte)] dans l'ordre de lecture du PDF, {page: [(x0, x1, y) des traits horizontaux]}, hauteurs).
    Un exposant (chiffres, ou court et en petit corps) est noté \\x10 texte \\x12 style \\x11 (style = petit corps « s » ou non,
    taille, couleur ; pas la police : italique ou gras selon le passage) ; un morceau de formule devient \\x13 numéro \\x14,
    le numéro renvoyant à sa place dans `boxes` [(page, rectangle)] (pour en découper l'image d'origine)."""
    out, strokes, heights, boxes = [], {}, {}, []
    for n, page in enumerate(doc):
        heights[n] = page.rect.height
        drawings = page.get_drawings()
        strokes[n] = [(d["rect"].x0, d["rect"].x1, d["rect"].y0) for d in drawings if d["rect"].height < 2 and d["rect"].width > 20]
        rows = [(l["bbox"], l["spans"]) for b in page.get_text("dict")["blocks"] for l in b.get("lines", []) if any(s["text"].strip() for s in l["spans"])]
        sizes = Counter()
        for _, sp in rows:
            for s in sp:
                sizes[round(s["size"], 1)] += len(s["text"].strip())
        math = _formula(rows, drawings, page.rect.width, sizes.most_common(1)[0][0]) if rows else set()
        for i, (bbox, spans) in enumerate(rows):
            size = Counter()
            for j, s in enumerate(spans):
                if s["text"].strip() and (i, j) not in math:
                    size[round(s["size"], 1)] += len(s["text"])
            formula = any((i, j) in math for j in range(len(spans)))
            main = size.most_common(1)[0][0] if size.total() >= 4 or (size and not formula) else sizes.most_common(1)[0][0]  # (presque) toute en formule : taille de la page
            several = sum(bool(s["text"].strip()) for s in spans) > 1
            parts = []
            for j, s in enumerate(spans):
                t = s["text"].strip()
                small = s["size"] < 0.85 * main
                raised = s["flags"] & 1 or (small and s["bbox"][3] < bbox[3] - 1)
                if (i, j) in math:
                    boxes.append((n, pymupdf.Rect(s["bbox"])))
                    parts.append(f" \x13{len(boxes) - 1}\x14 ")
                elif t and raised and several and (t.isdigit() or (small and len(t) <= 4 and " " not in t)):
                    parts.append(f"\x10{t}\x12{'s' if small else 'n'}{round(s['size'], 1)}/{s['color']}\x11")
                else:
                    parts.append(s["text"])
            text = re.sub(r"\s+", " ", "".join(parts).replace("\u200b", "")).strip()
            x0, y0, x1, y1 = bbox
            out.append((n, x0, x1, y0, y1, main, text))
    return out, strokes, heights, boxes


def _join(pieces):
    """Recolle des lignes ; une césure de fin de ligne (« géné- » + « ral ») est effacée."""
    text = ""
    for piece in pieces:
        if text.endswith("-") and re.search(r"\w-$", text) and piece[:1].islower():
            text = text[:-1] + piece
        else:
            text = f"{text} {piece}" if text else piece
    return text.strip()


def _notes_zone(lines, strokes, heights, body, left, right):
    """{page: (ordonnée du haut de la zone des notes, filet trouvé)} : filet de notes, sinon bas de la dernière ligne du corps."""
    width, top = right - left, {}
    for n in heights:
        page = [l for l in lines if l[0] == n]

        def notes_below(y):  # sous un vrai filet, presque tout le texte est en petit corps (formules exceptées)
            below = Counter(l[5] < body - 0.5 for l in page if l[3] >= y for _ in l[6])
            return below[True] >= 0.9 * below.total() > 0

        rules = [y for x0, x1, y in strokes[n] if abs(x0 - left) <= 6 and 0.15 * width <= x1 - x0 <= 0.6 * width and y > 0.4 * heights[n] and notes_below(y)]
        body_bottom = [l[4] for l in page if abs(l[5] - body) <= 0.5]
        top[n] = (min(rules), True) if rules else (max(body_bottom) if body_bottom else 0, False)
    return top


def _read_notes(zone):
    """Lignes de la zone des notes -> ({(page, numéro): [rangs]}, [texte]) ; une ligne sans numéro au début de la zone d'une page
    continue la dernière note (note coupée par le saut de page) ; la numérotation peut repartir à 1 dans la page."""
    keys, texts, pieces = {}, [], []
    last_page, number = None, None

    def flush():
        if pieces and texts:
            texts[-1] = _join([texts[-1], *pieces]) if texts[-1] else _join(pieces)
        pieces.clear()

    for n, x0, x1, y0, y1, size, t in zone:
        if n != last_page:
            last_page, number, margin = n, None, min(l[1] for l in zone if l[0] == n)
        t = CALL.sub(_plain, re.sub("^\x10(\\d+)\x12[^\x11]*\x11", r"\1", t))  # chiffres en tête de ligne : numéro de note ; ailleurs, exposant (x²)
        if PAGE_NO.fullmatch(t) and x0 > margin + 3:  # numéro de page en bas de page (hors de la marge des numéros de note)
            continue
        m = re.match(r"(\d{1,3})(?:\s+(.*))?$", t)
        if m and x0 <= margin + 3 and (number is None or int(m[1]) in (number + 1, 1)):
            flush()
            number = int(m[1])
            keys.setdefault((n, number), []).append(len(texts))
            texts.append("")
            t = m[2] or ""
        if t:
            pieces.append(t)
    flush()
    return keys, texts


def _key(t):
    """Forme de comparaison d'un titre : sans appels de note, repères, accents, casse ni ponctuation."""
    t = unicodedata.normalize("NFD", re.sub(r"\[\^\d+\]|\x10[^\x11]*\x11|\x13\d+\x14|<!--.*?-->", "", t))
    return re.sub(r"[\W_]+", "", "".join(c for c in t if not unicodedata.combining(c))).casefold()


def _toc(kept, body, left, right, pages):
    """Table des matières du PDF : ([(niveau, titre)], début, fin) en rangs de lignes, ou None. La table va de la ligne
    « Table des matières » (ou « Sommaire ») à la fin de sa dernière page de table : une page de table a peu de lignes pleine
    largeur (une page de texte courant en a beaucoup). Les morceaux d'une même ligne de base sont recollés (table justifiée) ;
    niveau = rang du retrait de l'entrée ; une entrée trop longue continue sur la ligne suivante si celle-ci commence par une
    minuscule ; points de conduite et numéros de page retirés."""
    start = next((i for i, l in enumerate(kept) if _key(l[6]) in ("tabledesmatieres", "sommaire")), None)
    if start is None:
        return None
    full = lambda l: l[2] >= right - 0.03 * (right - left) and not re.search(r"\.{5}", l[6])

    def toc_page(n):
        page = [l for l in kept if l[0] == n]
        return bool(page) and sum(map(full, page)) < 0.4 * len(page)

    last = kept[start][0]
    while last + 1 < pages and toc_page(last + 1):
        last += 1
    end = next((j for j in range(start, len(kept)) if kept[j][0] > last), len(kept))
    rows = []  # lignes de base : [page, y0, x0, x1, texte]
    for n, x0, x1, y0, y1, size, t in kept[start + 1:end]:
        if rows and rows[-1][0] == n and abs(rows[-1][1] - y0) < 2:
            rows[-1][2:] = [min(rows[-1][2], x0), max(rows[-1][3], x1), rows[-1][4] + " " + t]
        else:
            rows.append([n, y0, x0, x1, t])
    numbered = sum(bool(re.search(r"\d$", r[4].strip())) for r in rows) >= 0.5 * len(rows)  # table avec numéros de page
    entry = lambda t: (re.sub(r"[\s.…·_]*\d{1,4}$", "", t) if numbered else t).strip(" .…·_")  # « moyen âge, 1453 » : pas un numéro de page
    raw, prev_x1 = [], None  # [x0, texte]
    for n, y0, x0, x1, t in rows:
        t = entry(re.sub(r"\s+", " ", t))
        if _key(t):
            if raw and t[:1].islower() and prev_x1 is not None and prev_x1 - left >= 0.8 * (right - left):
                raw[-1][1] = _join([raw[-1][1], t])
            else:
                raw.append([x0, t])
        prev_x1 = x1
    if not raw:
        return None
    indents = []  # retraits regroupés à 5 points près
    for x in sorted(x for x, _ in raw):
        if not indents or x - indents[-1] > 5:
            indents.append(x)
    level = lambda x: min(1 + max(k for k, v in enumerate(indents) if v <= x + 5), 4)
    return [(level(x), re.sub(r"^[-–—]\s*", "", t)) for x, t in raw], start, end


def _toc_levels(paras, hsize, entries):
    """Titres de la table retrouvés dans l'ordre (titre en gros caractères, ou ligne courte promue) : niveau de la table ;
    titres d'après la taille seulement : un niveau sous le dernier titre confirmé (la taille ne distingue pas toujours un
    chapitre d'une section).
    -> (paragraphes, entrées introuvables, nombre de titres hors table)."""
    paras, hsize = list(paras), dict(hsize)
    text_of = lambda i: paras[i].split(" ", 1)[1] if paras[i].startswith("\x01") else paras[i].lstrip("\x08")
    keys = [_key(text_of(i)) for i in range(len(paras))]
    found, lost, ptr = {}, [], 0
    for lvl, title in entries:
        k = _key(title)
        hit = None
        for i in range(ptr, len(paras)):
            pk, head = keys[i], i in hsize
            if not pk or (not head and len(paras[i]) > 150):
                continue
            short = min(pk, k, key=len)
            if (pk == k or (head and len(short) >= 6 and (k.startswith(pk) or pk.startswith(k)))
                    or (len(k) >= 8 and abs(len(pk) - len(k)) <= 0.3 * len(k) and SequenceMatcher(None, pk, k).ratio() >= 0.85)):
                hit = i
                break
        if hit is None:
            lost.append(title)
            continue
        while hit in hsize and keys[hit] != k and k.startswith(keys[hit]) and hit + 1 in hsize and k.startswith(keys[hit] + keys[hit + 1]):
            paras[hit] += " " + text_of(hit + 1)  # entrée répartie sur deux titres : réunis
            keys[hit] += keys[hit + 1]
            del paras[hit + 1], keys[hit + 1]
            hsize = {(j - 1 if j > hit + 1 else j): v for j, v in hsize.items() if j != hit + 1}
            found = {(j - 1 if j > hit + 1 else j): v for j, v in found.items()}
        found[hit], ptr = lvl, hit + 1
    out, last, prev, guessed = [], 0, 0, 0  # last : dernier titre confirmé ; prev : dernier titre
    for i, p in enumerate(paras):
        text = text_of(i)
        if i in found:
            last = prev = min(found[i], prev + 1)  # jamais plus d'un niveau sous le titre d'avant (la table peut sauter un retrait)
            out.append(f"\x01{last} {text.strip()}")
        elif i in hsize:
            guessed += 1
            prev = min(last + 1, 4)
            out.append(f"\x01{prev} {text.strip()}")
        else:
            out.append(p)
    return out, lost, guessed


def _table_pages(doc, first: int) -> list[int]:
    """Numéros (à partir de 1) des pages, depuis l'index `first`, qui ont l'air d'avoir un tableau : des filets horizontaux de même étendue
    à au moins 3 hauteurs (des mots soulignés sont sur une même ligne). Le PDF ne garde pas la structure d'un tableau (ses cases
    deviennent des lignes de texte) : l'import le signale seulement.
    shortcut: un tableau sans filets n'est pas vu (find_tables de PyMuPDF le verrait, mais 1 s par page) ; à revoir si un livre en a."""
    found = []
    for page in doc.pages(first):
        rows = {}  # (début, fin) du filet -> hauteurs où on le trouve
        for d in page.get_drawings():
            for it in d["items"]:
                r = pymupdf.Rect(it[1], it[2]) if it[0] == "l" else it[1] if it[0] == "re" else None
                if r is not None and r.height < 2 and r.width > 40:
                    rows.setdefault((round(r.x0), round(r.x1)), set()).add(round(r.y0))
        if any(len(ys) >= 3 for ys in rows.values()):
            found.append(page.number + 1)
    return found


def parse(path, images=None):
    """(paragraphes, notes de bas de page, avertissements) ; les paragraphes portent les appels `[^k]`, k = rang dans la liste des notes, à partir de 1."""
    doc = pymupdf.open(path)
    lines, strokes, heights, boxes = _lines(doc)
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
        if l[5] < body + 0.9:  # en taille de titre : jamais un en-tête courant (« CHAPITRE 1 », « CHAPITRE 2 »… se ressemblent)
            seen.setdefault(norm(l[6]), []).append((l[0], round(l[3] / 4)))

    many = lambda v: len({n for n, _ in v}) >= max(3, 0.08 * pages)
    fixed = lambda v: Counter(y for _, y in v).most_common(1)[0][1] >= 0.8 * len(v)  # toujours à la même hauteur
    # en-têtes / pieds : lignes répétées sur beaucoup de pages (avec au moins une lettre : un nombre seul est un numéro de page ou de
    # note, « * ** » un séparateur) ; dans la zone des notes, seulement à hauteur fixe (une note répétée, « Souligné par Engels », se déplace)
    repeated = {k for k, v in seen.items() if many(v) and len(k) < 80 and re.search(r"[^\W\d_]", k)}
    footer = {k for k in repeated if fixed(seen[k])}
    text_lines = [l for l in lines if body - 0.5 <= l[5] < body + 0.9 and norm(l[6]) not in repeated]
    left = Counter(round(l[1]) for l in text_lines).most_common(1)[0][0]
    right = Counter(round(l[2]) for l in text_lines).most_common(1)[0][0]
    top = _notes_zone([l for l in lines if norm(l[6]) not in footer], strokes, heights, body, left, right)
    small = lambda l: l[5] < body - 0.5
    in_zone = lambda l: l[3] >= top[l[0]][0] and (small(l) or top[l[0]][1])  # sous le filet : tout ; sans filet : petit corps seulement
    footer |= {norm(l[6]) for l in lines if norm(l[6]) in repeated and not in_zone(l)}  # répétée aussi dans le corps : navigation (« Retour à la table »)
    keys, notes = _read_notes([l for l in lines if in_zone(l) and norm(l[6]) not in footer])
    edge = lambda l: l[3] < 0.12 * heights[l[0]] or l[4] > 0.88 * heights[l[0]]  # haut ou bas de page
    folio = lambda l: edge(l) and PAGE_NO.fullmatch(CALL.sub(r"\1\2", l[6]))  # « IV » au milieu de la page : numéro de section, gardé
    kept = [l for l in lines if not in_zone(l) and norm(l[6]) not in repeated and not folio(l)]

    order, styles = {}, Counter()  # rang de la note -> numéro d'appel dans le livre ; styles des appels retrouvés

    def call(m, page, style):
        after_digit = not m[1] and m.start() > 0 and m.string[m.start() - 1].isdigit()  # 10⁰ (collé au chiffre) : exposant, pas un appel
        if not m[2].isdigit():
            return _plain(m)
        free = [i for i in keys.get((page, int(m[2])), []) if i not in order]
        if free and not after_digit and style in (None, m[3]):
            order[free[0]] = len(order) + 1
            styles[m[3]] += 1
            return f"[^{order[free[0]]}]"  # appel collé au mot qui précède
        return _plain(m)

    # 1re passe : style dominant des appels (un livre compose tous ses appels de la même façon) ; 2e : les exposants
    # d'un autre style (mv², 10⁰) ne prennent plus la place d'un appel
    for l in kept:
        CALL.sub(lambda m: call(m, l[0], None), l[6])
    style, count = styles.most_common(1)[0] if styles else (None, 0)
    style = style if count > 0.5 * styles.total() else None
    order.clear()
    kept = [(*l[:6], CALL.sub(lambda m: call(m, l[0], style), l[6])) for l in kept]
    warn = []
    if lost := [t for i, t in enumerate(notes) if i not in order and t]:
        warn.append(f"{len(lost)} notes de bas de page sans appel retrouvé dans le texte, ignorées : " + " / ".join(t[:50] for t in lost[:3]))
    notes = [t for _, t in sorted((k, notes[i]) for i, k in order.items())]
    toc = _toc(kept, body, left, right, pages)
    if toc:
        entries, start, end = toc
        if kept[start][0] < pages / 2:  # table en tête : elle et ce qui la précède (page de titre, crédits) ne sont pas du texte
            warn.append(f"page de titre et table des matières non importées ({end} lignes) : " + " / ".join(l[6][:50] for l in kept[:6]))
            kept = kept[end:]
        else:  # table en fin de livre
            kept = kept[:start] + kept[end:]
    else:  # sans table : niveau par rang de taille, sans les tailles de la page de titre (pages sans texte courant)
        text_pages = {l[0] for l in kept if abs(l[5] - body) <= 0.5}
        first_text = min(text_pages) if text_pages else 0
        sizes = sorted({l[5] for l in kept if l[5] >= body + 0.9 and l[0] >= first_text}, reverse=True)
    if tables := _table_pages(doc, kept[0][0] if kept else 0):
        warn.append(f"tableaux non repris (leurs cases sont devenues du texte), pages du PDF : {', '.join(map(str, tables))}")
    hsize = {}  # rang du paragraphe-titre -> taille
    quotes = [l for l in kept if small(l)]
    qright = Counter(round(l[2]) for l in quotes).most_common(1)[0][0] if quotes else right
    paras, cur, prev = [], [], None  # prev = (genre, page, y1, ligne courte, taille, x0)

    def flush():
        nonlocal cur
        if cur:
            text = _join(cur)
            paras.append("*" if re.fullmatch(r"\*[\s*]*", text) else ("\x08" if prev and prev[0] == "q" else "") + text)  # « * ** » : séparateur
        cur = []

    for n, x0, x1, y0, y1, size, t in kept:
        height = y1 - y0
        if size >= body + 0.9:  # titre ; lignes consécutives de même taille fusionnées
            if prev and prev[0] == "h" and prev[4] == size and y0 - prev[2] < 1.6 * height and not NUMBER.fullmatch(t):  # « I » : titre suivant
                paras[-1] += " " + t
            else:
                flush()
                hsize[len(paras)] = size
                paras.append(f"\x01{min(sizes.index(size) + 1, 4) if not toc and size in sizes else 1} {t}")  # shortcut: > 4 tailles de titre fusionnées au niveau 4
            prev = ("h", n, y1, False, size, x0)
            continue
        tiny = len(t.strip()) <= 3 and x0 > left + 30 and not re.fullmatch(r"\*+", t.strip())  # reste de formule isolé (pas « * », séparateur)
        if (FORMULA_ONLY.fullmatch(t) or tiny) and prev and prev[0] != "h" and cur and prev[1] == n:  # ligne toute en formule : dans la phrase en cours
            cur.append(t)
            prev = (*prev[:6], True)
            continue
        kind = "q" if small((n, x0, x1, y0, y1, size, t)) else "p"
        indent = x0 > prev[5] + 8 if kind == "q" and prev and prev[0] == "q" else x0 > left + 8  # citation : retrait plus grand que la ligne d'avant
        new = (prev is None or prev[0] != kind or indent or (prev[1] == n and y0 - prev[2] > 0.9 * height)
               or (prev[3] and cur and cur[-1][-1:] in END))
        if new and prev and prev[0] == kind and prev[1] != n and cur and cur[-1][-1:] not in END and t[:1].islower():
            new = False  # phrase coupée par un saut de page
        if new and cur and NUMBER.fullmatch(cur[-1]) and prev[1] == n and abs(y1 - prev[2]) < 3:
            new = False  # « 1. » rangé à part, sur la même ligne que son texte
        if new and prev and (len(prev) > 6 or t.startswith("\x13")) and prev[0] == kind and prev[1] == n:
            new = False  # suite de la phrase après une formule sur sa propre ligne (son retrait n'est pas un alinéa)
        if new:
            flush()
        cur.append(t)
        edge = qright if kind == "q" else right
        prev = (kind, n, y1, x1 < edge - 0.12 * (right - left), size, x0)
    flush()
    if toc:
        paras, lost, guessed = _toc_levels(paras, hsize, entries)
        warn.append(f"titres : {len(entries) - len(lost)} sur {len(entries)} entrées de la table des matières du PDF retrouvées (niveau d'après "
                    f"leur retrait dans la table), {guessed} autres d'après la taille des caractères : à relire avec `revision`")
        if lost:
            warn.append(f"{len(lost)} entrées de la table des matières introuvables dans le texte : " + " / ".join(t[:50] for t in lost[:5]))
    elif hsize:
        warn.append("PDF sans table des matières : titres déduits de la taille des caractères, à relire avec `revision`")
    def mark(m):  # morceaux de formule -> repère, avec l'image de leur zone de la page (montrée par l'interface)
        if images is None:
            return MISSING
        ids = [int(i) for i in re.findall("\x13(\\d+)\x14", m[0])]
        page, zone = boxes[ids[0]][0], None
        for i in ids:
            if boxes[i][0] == page:
                zone = boxes[i][1] if zone is None else zone | boxes[i][1]
        name = f"originaux/formule-{sum(k.startswith('originaux/formule-') for k in images) + 1}.png"
        pad = max(14, zone.height / 2)  # une ligne au-dessus et au-dessous, un peu de texte sur les côtés : pour situer la formule
        images[name] = doc[page].get_pixmap(clip=(zone + (-40, -pad, 40, pad)) & doc[page].rect, dpi=200).tobytes("png")
        return missing(name)

    raw = []  # une formule seule sur son paragraphe, après une formule : la même (fraction sur plusieurs lignes)
    for p in paras:
        if raw and FORMULA_ONLY.fullmatch(p.lstrip("\x08")) and re.search("\x14\\s*$", raw[-1]):
            raw[-1] += " " + p.lstrip("\x08")
        elif not (p == "*" and raw and raw[-1] == "*"):  # « * » puis « ** » : un seul séparateur
            raw.append(p)
    out, formulas = [], 0
    for p in raw:
        p, k = FORMULA.subn(mark, p)
        formulas += k
        quote = "\x08" if p.startswith("\x08") else ""
        lead = MISSING_RE.match(p, len(quote))
        if lead and p[lead.end():].strip():  # ligne commençant par « <!-- » = bloc HTML : Markdown jetterait la suite
            out += [quote + lead[0], quote + p[lead.end():].strip()]
        else:
            out.append(p)
    for i, t in enumerate(notes):
        t, k = FORMULA.subn(mark, t)
        notes[i], formulas = re.sub("^<!--", "\u00a0<!--", t), formulas + k  # idem dans une note
    if formulas:
        warn.append(f"{formulas} formules (signes dessinés, fractions, grands symboles) remplacées par le repère « image ou équation absente » : à réécrire à la relecture"
                    + (" (image d'origine à côté)" if images is not None else ""))
    return out, notes, warn
