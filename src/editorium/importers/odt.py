""".odt "à plat" -> Markdown, par règles simples, sans LLM.

Sert à produire le corpus de test. Les titres détectés sont des HEURISTIQUES, pas une vérité terrain.
Usage : importers/odt.py original.odt texte.md [--skip N] [--toc | --native]
(N = paragraphes de page de titre à ignorer ; --toc : titres tirés de la table des matières du texte ;
--native : titres = vrais titres du document (<text:h>), tout ce qui précède le premier titre est ignoré)
"""
import html
import re
import sys
import zipfile

END = ".?!»”…)"  # fin de phrase : un titre est précédé d'un paragraphe qui finit ainsi
NO_END = ".,;:…!"  # un titre ne finit pas ainsi (le « ? » est toléré)
FUNC = {"de", "du", "des", "la", "le", "les", "sur", "à", "et", "en", "que", "qu'", "un", "une", "par", "pour",
        "dans", "avec", "est", "au", "aux", "ou", "d'", "l'"}  # un titre ne finit pas par un mot-outil
OPENERS = {"c'est", "mais", "et", "on", "voilà", "voici", "donc", "car", "or", "ainsi", "alors", "il", "elle", "nous", "je", "enfin",
           "voyez", "voyons", "allons", "considérez", "écoutons", "si", "puis", "cependant", "pourtant"}  # débuts de phrase de corps : jamais un titre deviné
QUOTE = "«“\"—-"


def _clean(p):
    p = re.sub(r"<text:s[^>]*/>", " ", p).replace("<text:tab/>", " ").replace("<text:line-break/>", " ")
    p = html.unescape(re.sub(r"<[^>]+>", "", p)).replace("­", "")
    return re.sub(r"[ \t\n]+", " ", p).strip()  # garde l'espace insécable \xa0 (utile en français)


def _mark_italics(xml, styles):
    """Passages en italique entourés de \\x02 … \\x03 (convertis en `*…*` par md_escape)."""
    italic = {"Emphasis"} | {m[1] for m in re.finditer(r'<style:style style:name="([^"]+)"[^>]*(?<!/)>(.*?)</style:style>', styles + xml, re.S)
                             if 'fo:font-style="italic"' in m[2]}
    stack = []

    def tag(m):
        if m[0] == "</text:span>":
            return "\x03" if stack.pop() else ""
        stack.append(not any(stack) and m[1] in italic)
        return "\x02" if stack[-1] else ""

    return re.sub(r'<text:span\b[^>]*?style-name="([^"]+)"[^>]*(?<!/)>|</text:span>', tag, xml)


_is_quote = lambda n: bool(re.match(r"(citation|quotations?)(_20_|$)", n, re.I))


def _quote_styles(xml):
    """Noms des styles de paragraphe « Citation » / « Quotations » et des styles qui en dérivent."""
    names = {m[1]: (re.search(r'style:parent-style-name="([^"]*)"', m[0]) or [0, ""])[1]
             for m in re.finditer(r'<style:style style:name="([^"]+)"[^>]*>', xml)}
    is_q = lambda n: bool(re.match(r"(citation|quotations?)(_20_|$)", n, re.I))
    return {n for n, parent in names.items() if _is_quote(n) or _is_quote(parent)}


def _number_headings(xml, styles):
    """Écrit en toutes lettres le numéro des titres numérotés par une liste automatique (« 1. », « 2. »…)."""
    suffix = {m[1]: s[1] if (s := re.search(r'num-suffix="([^"]*)"', m[2])) else "" for m in re.finditer(
        r'<text:list-style style:name="([^"]+)"[^>]*>\s*(<text:list-level-style-number text:level="1"[^>]*num-format="1"[^>]*>)', styles + xml)}
    stack, count = [], {}

    def tag(m):
        if m[0] == "</text:list>":
            stack.pop()
        elif m[0].startswith("<text:list-item"):
            if len(stack) == 1:
                count[stack[0]] = count.get(stack[0], 0) + 1
                if m[1] and stack[0] in suffix:
                    return f"{m[0]}{count[stack[0]]}{suffix[stack[0]]} "
        else:
            name = re.search(r'style-name="([^"]+)"', m[0])
            name = name[1] if name else ""
            if not stack and 'continue-numbering="true"' not in m[0]:
                count[name] = 0
            stack.append(name)
        return m[0]

    return re.sub(r"<text:list-item\b[^>]*>\s*(<text:h\b[^>]*>)?|<text:list(?=[ >])[^>]*>|</text:list>", tag, xml)


MISSING = "<!-- image ou équation absente -->"  # repère laissé dans le texte, signalé par la relecture, jamais imprimé


def table_md(rows):
    """Tableau Markdown ; la première ligne sert d'en-tête. Cellules déjà en Markdown."""
    n = max(map(len, rows))
    line = lambda r: "| " + " | ".join(c.replace("|", "\\|") for c in r + [""] * (n - len(r))) + " |"
    return "\n".join([line(rows[0]), "|" + " --- |" * n, *map(line, rows[1:])])


def _encode_tables(xml):
    """Vrais tableaux (2 lignes et 2 colonnes au moins) -> un seul paragraphe « \\x04 » : lignes \\x05, cellules \\x06, alinéas \\x07.
    shortcut: une cellule fusionnée n'est remplie qu'une fois (les autres restent vides) ; à revoir si un livre l'exige."""
    def encode(m):
        rows = []
        for r in re.findall(r"<table:table-row\b.*?</table:table-row>", m[0], re.S):
            cells = []
            for attrs, c in re.findall(r"<table:(?:covered-)?table-cell\b([^>]*?)(?:/>|>(.*?)</table:(?:covered-)?table-cell>)", r, re.S):
                paras = [p for p in re.findall(r"<text:[ph]\b[^>]*?(?<!/)>(.*?)</text:[ph]>", c, re.S) if _clean(p)]
                repeat = re.search(r'columns-repeated="(\d+)"', attrs)
                cells += ["\x07".join(paras)] * (int(repeat[1]) if repeat else 1)
            rows.append(cells)
        if len(rows) < 2 or max(map(len, rows)) < 2:  # cadre de mise en page : son texte reste du texte
            return m[0]
        return "<text:p>\x04" + "\x05".join("\x06".join(r) for r in rows) + "</text:p>"

    return re.sub(r"<table:table[ >].*?</table:table>", encode, xml, flags=re.S)


def paragraphs(path, notes=None, native=False):
    """Paragraphes du texte. Si `notes` (liste) est fournie, les notes de bas de page natives sont remplacées
    par un appel `[^n]` et leur texte est ajouté à `notes` (dans l'ordre)."""
    z = zipfile.ZipFile(path)
    xml = z.read("content.xml").decode("utf8")
    styles = z.read("styles.xml").decode("utf8") if "styles.xml" in z.namelist() else ""
    quote = _quote_styles(xml + styles)
    if native:  # shortcut: italiques gardés seulement si le document a de vrais titres (les heuristiques lisent le texte nu)
        xml = _number_headings(_mark_italics(xml, styles), styles)

    def take_note(m):
        if notes is None:
            return ""
        notes.append(_clean(re.sub(r"<text:note-citation>.*?</text:note-citation>", "", m.group(0))))
        return f"[^{len(notes)}]"

    xml = re.sub(r"<text:note [^>]*>.*?</text:note>", take_note, xml, flags=re.S)
    if native:  # titres natifs : « \x01<niveau> » devant le texte ; table des matières intégrée ignorée
        xml = re.sub(r"<text:table-of-content .*?</text:table-of-content>", "", xml, flags=re.S)
        xml = re.sub(r"<draw:frame\b(?:(?!<draw:text-box).)*?</draw:frame>", html.escape(MISSING), xml, flags=re.S)
        xml = _encode_tables(xml)
        last = 0  # niveau du dernier vrai titre
        for tag, attrs, p in re.findall(r"<text:(p|h)\b([^>]*?)(?<!/)>(.*?)</text:\1>", xml, re.S):
            p = _clean(p)
            if not p.strip("\x02\x03 "):
                continue
            level = re.search(r'outline-level="(\d+)"', attrs) if tag == "h" else None
            if level:
                last = int(level.group(1))
            style = re.search(r'style-name="([^"]+)"', attrs)
            if tag == "p" and style and (style[1] in quote or _is_quote(style[1])):  # style « Citation » : paragraphe en citation (`>`)
                yield "\x08" + p
                continue
            sub = last and tag == "p" and re.search(r'style-name="Heading_20_\d"', attrs)  # style de titre sans niveau : un cran dessous
            if level or sub:
                yield f"\x01{last if level else last + 1} " + re.sub("[\x02\x03]", "", p)
            else:
                yield p
        return
    for p in re.findall(r"<text:p [^>]*>(.*?)</text:p>", xml, re.S):
        p = _clean(p)
        if p:
            yield p


def is_caps(p):
    letters = [c for c in p if c.isalpha()]
    return len(letters) >= 4 and len(p) < 110 and sum(c.isupper() for c in letters) / len(letters) >= 0.9


def md_escape(p):
    p = re.sub(r"([\\*_`])", r"\\\1", p).replace("\x03\x02", "")
    edge = r"((?:\[\^\d+\]|\\.|[^\w\\\x03])*)"  # ponctuation, espaces et appels de note restent hors de `*…*` (sinon Markdown ne le reconnaît pas)
    p = re.sub(f"\x02{edge}([^\x03]*?){edge}\x03", lambda m: m[1] + (f"*{m[2]}*" if m[2] else "") + m[3], p)
    return re.sub(r"^(\d+)([.)])", r"\1\\\2", re.sub(r"^([#>+-])", r"\\\1", p))


ORD = r"(?:premi[eè]re?|deuxi[eè]me|second[e]?|troisi[eè]me|quatri[eè]me|cinqui[eè]me|sixi[eè]me|septi[eè]me|huiti[eè]me|neuvi[eè]me|dixi[eè]me|\d+|[IVXL]+)"
PART = re.compile(rf"^(partie|livre)\s+{ORD}|^{ORD}\s*(?:[eè]re|[eè]me|e|ème)?\s+(partie|livre)", re.I)
CHAPTER = re.compile(rf"^chapitre\s+{ORD}|^(introduction|conclusion|pr[ée]face|avant-propos|avertissement)[ .]*$", re.I)


def _toc_block(paras):
    """(début, fin) du bloc de la table des matières : « Table des matières » / « Sommaire » puis les lignes qui finissent par un n° de page (ou en sont un)."""
    i = next((k for k, p in enumerate(paras) if re.fullmatch(r"(table des mati[èe]res|sommaire)\s*:?", p, re.I)), None)
    if i is None:
        return None
    j = i + 1
    while j < len(paras) and re.search(r"(^|\s)\d{1,4}$", paras[j]):
        j += 1
    return (i, j) if j - i > 3 else None  # moins de 3 lignes : pas une table


def strip_toc(paras):
    """Retire la table des matières (le moteur la régénère)."""
    b = _toc_block(paras)
    return paras[:b[0]] + paras[b[1]:] if b else paras


def toc_titles(paras):
    """Titres de la table des matières intégrée au texte (numéros de page retirés), dans l'ordre."""
    b = _toc_block(paras)
    return [re.sub(r"\s*\d{1,4}$", "", p).strip() for p in paras[b[0] + 1:b[1]] if re.sub(r"\s*\d{1,4}$", "", p).strip()] if b else []


def read_toc_file(path):
    """Titres d'un fichier texte de table des matières (un par ligne, n° de page facultatif)."""
    lines = open(path, encoding="utf8").read().splitlines()
    return [t for t in (re.sub(r"\s*\d{1,4}$", "", l).strip() for l in lines) if t]


def _toc_level(toc):
    """Fonction titre de la table des matières -> niveau relatif, et niveau des intertitres hors table (un sous la structure)."""
    has_part = any(PART.match(t) for t in toc)
    numbered = any(re.match(r"^(\d+|[IVXL]+)\. ", t) for t in toc)
    deepest = 1 if numbered and not any(CHAPTER.match(t) for t in toc) else 2 if has_part else 1

    def level(t):
        if PART.match(t):
            return 1
        if CHAPTER.match(t):
            return 2 if has_part else 1
        if re.match(r"^(\d+|[IVXL]+)\. ", t) or t.upper().startswith("APPENDICE"):
            return 1
        return deepest + 1
    return level, deepest + 1


def convert(paras, skip=0, toc=None):
    """Titres devinés. Avec `toc` (titres de la table des matières), ceux-ci sont retrouvés DANS L'ORDRE et font foi (motifs lexicaux
    désactivés : ils prendraient les mini-sommaires du corps) ; les autres titres devinés passent un niveau sous la structure."""
    paras = strip_toc(paras[skip:])
    out, stats = [], {}
    keys, ptr, found = [_key(t) for t in toc or []], 0, set()
    toc_level, sub = _toc_level(toc) if toc else (None, 2)
    has_part = any(PART.match(p) and len(p) <= 120 for p in paras)  # motifs lexicaux : niveaux relatifs (partie > chapitre)
    last_number = 0  # un nombre seul est un titre seulement dans la suite 1, 2, 3… (sinon : numéro de page)
    for i, p in enumerate(paras):
        prev = paras[i - 1] if i else "."
        nxt = paras[i + 1] if i + 1 < len(paras) else ""
        m = re.match(r"^([IVXL]+) ?: ?(.*)$", p)  # « IV : TITRE » : numéro d'éditeur, on garde le titre
        if m:
            if not m.group(2).strip():
                continue
            p = m.group(2).strip()
        level = None
        hit = next((k for k in range(ptr, min(ptr + 4, len(keys))) if _key(p) == keys[k]), None)  # tolère jusqu'à 3 lignes sautées
        if hit is not None:
            ptr = hit + 1
            found.add(hit)
            level = toc_level(toc[hit])
        elif not toc and len(p) <= 120 and PART.match(p):
            level = 1
        elif not toc and len(p) <= 120 and CHAPTER.match(p):
            level = 2 if has_part else 1
        elif m or is_caps(p):
            level = 1
        elif re.fullmatch(r"\d{1,2}", p):
            if int(p) == last_number + 1:
                last_number, level = int(p), 3
            else:
                out.append(md_escape(p))  # numéro de page probable : gardé comme texte
                continue
        elif re.match(r"^\d+\. ", p) and len(p) <= 100 and p[-1] not in NO_END and not (re.match(r"^\d+\. ", nxt) or re.match(r"^\d+\. ", prev) and len(prev) <= 100):  # des lignes « N. » qui se suivent : une liste, pas des titres
            level = 2
        elif (len(p) <= 90 and p[0].isupper() and (p[-1] not in NO_END or (p[-1] == "." and len(p.split()) <= 9 and "." not in p[:-1])) and not re.search(r"\w{3,}\. [A-ZÉÀ]", p) and "," not in p and not any(c.isdigit() for c in p.split()[0])
              and p.split()[-1].lower() not in FUNC and p.split()[0].lower() not in OPENERS and nxt and len(nxt) >= 100 and nxt[0] not in QUOTE
              and (prev[-1] in END or (len(prev) <= 100 and prev[-1] not in NO_END))):
            level = 2
        if toc and hit is None and level:  # titre deviné hors table : un niveau sous la structure
            level = sub
        if p == "*":
            out.append("* * *")
        elif level:
            stats[f"h{level}"] = stats.get(f"h{level}", 0) + 1
            out.append("#" * level + " " + (md_escape(p) if level < 3 else p))
        else:
            out.append(md_escape(p))
    if toc:
        stats["introuvables"] = [t for k, t in enumerate(toc) if k not in found]
    return "\n\n".join(out) + "\n", stats


def convert_with_toc(paras, toc):
    return convert(paras, 0, toc)


def convert_native(paras, skip=0):
    paras = paras[skip:]
    first = next(i for i, p in enumerate(paras) if p.startswith("\x01"))
    out, stats = [], {}
    for p in paras[first:]:
        if p.startswith("\x01"):
            level, text = p[1:].split(" ", 1)
            stats[f"h{level}"] = stats.get(f"h{level}", 0) + 1
            out.append("#" * int(level) + " " + md_escape(text))
        elif p.startswith("\x08"):
            stats["citations"] = stats.get("citations", 0) + 1
            out.append("> " + md_escape(p[1:]))
        elif p.startswith("\x04"):
            stats["tableaux"] = stats.get("tableaux", 0) + 1
            out.append(table_md([["<br>".join(map(md_escape, c.split("\x07"))) for c in r.split("\x06")] for r in p[1:].split("\x05")]))
        else:
            out.append(md_escape(p))
    return "\n\n".join(out) + "\n", stats


def _key(t):
    return re.sub(r"\s+", " ", t.replace(" ", " ").replace("­", "")).strip().casefold()


def convert_toc(paras, skip=0):
    """Mode --toc : les titres sont ceux de la table des matières (lignes finissant par un numéro de page),
    retrouvés dans le corps du texte ; la table elle-même est retirée. Plus fiable que les heuristiques."""
    paras = paras[skip:]
    start = next(i for i, p in enumerate(paras) if p.lower().startswith("table des mati"))
    toc, i = [], start + 1
    while i < len(paras) and re.search(r"\s\d{1,4}$", paras[i]):
        toc.append(re.sub(r"\s*\d{1,4}$", "", paras[i]).strip())
        i += 1
    levels, chapter_seen = {}, False
    for t in toc:  # « 3. TITRE », « APPENDICE… » et les titres avant le 1er chapitre : niveau 1 ; le reste : niveau 2
        numbered = bool(re.match(r"^(\d+|[IVXL]+)\. ", t)) or t.upper().startswith("APPENDICE")
        levels[_key(t)] = 1 if numbered or not chapter_seen else 2
        chapter_seen = chapter_seen or numbered
    out, found = [], set()
    for p in paras[:start] + paras[i:]:
        k = _key(p)
        if k in levels and k not in found:
            found.add(k)
            out.append("#" * levels[k] + " " + md_escape(p))
        else:
            out.append(md_escape(p))
    missing = [t for t in toc if _key(t) not in found]
    return "\n\n".join(out) + "\n", {"titres": len(found), "dans_la_table": len(toc), "introuvables": missing}


if __name__ == "__main__":
    skip = int(sys.argv[sys.argv.index("--skip") + 1]) if "--skip" in sys.argv else 0
    conv = convert_toc if "--toc" in sys.argv else convert_native if "--native" in sys.argv else convert
    notes = []
    md, stats = conv(list(paragraphs(sys.argv[1], notes, "--native" in sys.argv)), skip)
    if notes:  # définitions en fin de fichier (syntaxe Markdown `[^n]: texte`)
        md += "\n" + "\n".join(f"[^{i}]: {md_escape(t)}" for i, t in enumerate(notes, 1)) + "\n"
        stats["notes"] = len(notes)
    open(sys.argv[2], "w", encoding="utf8").write(md)
    print(stats)
