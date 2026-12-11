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
    p = re.sub("[­￹-￻]", "", html.unescape(re.sub(r"<[^>]+>", "", p)))  # césure invisible ; ancres d'annotation (restes d'index LibreOffice)
    return re.sub(r"[ \t\n]+", " ", p).strip()  # garde l'espace insécable \xa0 (utile en français)


def _italic_names(xml, styles):
    return {"Emphasis"} | {m[1] for m in re.finditer(r'<style:style style:name="([^"]+)"[^>]*(?<!/)>(.*?)</style:style>', styles + xml, re.S)
                           if 'fo:font-style="italic"' in m[2]}


def _mark_italics(xml, styles, italic=None):
    """Passages en italique entourés de \\x02 … \\x03 (convertis en `*…*` par md_escape)."""
    italic = italic or _italic_names(xml, styles)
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


CAPTION = "\x11"  # devant une légende LibreOffice (« Tablèu 4: … », champ de numérotation) hors d'un cadre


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


LIST_OPEN, LIST_SEP, LIST_NEW = "\x15", "\x16", "\x17"  # liste : « \x15 étiquette \x16 texte » ; \x17 en tête de l'étiquette = premier élément d'une liste
QUOTE_MARGIN_CM = 0.88  # citation = paragraphe en retrait d'au moins 0,88 cm (500 twips : même seuil que l'import .docx), presque tout en italique


def _paragraph_styles(xml, styles):
    """{style de paragraphe: (parent, retrait gauche en cm, retrait de 1re ligne en cm)}, hors héritage."""
    out = {}
    for m in re.finditer(r'<style:style style:name="([^"]+)"[^>]*?style:family="paragraph"([^>]*?)(?:/>|>(.*?)</style:style>)', xml + styles, re.S):
        parent = re.search(r'style:parent-style-name="([^"]*)"', m[2])
        prop = lambda a: length_cm((re.search(rf'fo:{a}="([^"]*)"', m[3] or "") or [0, None])[1])
        out[m[1]] = (parent[1] if parent else None, prop("margin-left"), prop("text-indent"))
    return out


def _is_heading(name, para):
    """Style de paragraphe dérivé d'un style de titre (« Heading… », ex. « Annexe 2 » de parent « Heading »)."""
    while name:
        if name.startswith("Heading"):
            return True
        name = para.get(name, (None,))[0]
    return False


def _list_labels(xml, styles):
    """{style de liste: {niveau: (type d'étiquette, délimiteur)}} : type « - » (puce), « 1 », « a », « A », « i » ou « I »."""
    out = {}
    for m in re.finditer(r'<text:list-style style:name="([^"]+)"[^>]*>(.*?)</text:list-style>', xml + styles, re.S):
        out[m[1]] = {}
        for lv in re.finditer(r'<text:list-level-style-(bullet|number)\b([^>]*)>', m[2]):
            level = re.search(r'text:level="(\d+)"', lv[2])
            fmt = re.search(r'style:num-format="([^"]*)"', lv[2])
            suffix = re.search(r'style:num-suffix="([^"]*)"', lv[2])
            kind = "-" if lv[1] == "bullet" else fmt[1] if fmt and fmt[1] in ("1", "a", "A", "i", "I") else "1" if not fmt or not fmt[1] else "-"
            if level:
                out[m[1]][int(level[1])] = (kind, ")" if suffix and ")" in suffix[1] else ".")
    return out


def _mark_blocks(xml, styles):
    """Marque dans le texte les éléments de liste (étiquette lue dans le style de liste du document : numéros, lettres, puces) et les
    citations (paragraphe en retrait, presque tout en italique, hors liste et hors tableau). Texte nu : rien n'est deviné ailleurs."""
    para, labels, italic = _paragraph_styles(xml, styles), _list_labels(xml, styles), _italic_names(xml, styles)

    def left(name):
        while name in para:
            parent, margin, _ = para[name]
            if margin is not None:
                return margin
            name = parent
        return 0.0

    def hanging(name):  # retrait négatif de 1re ligne (puces, numéros écrits à la main) : pas une citation
        while name in para:
            parent, _, first = para[name]
            if first is not None:
                return first < 0
            name = parent
        return False

    heading = lambda name: _is_heading(name, para)

    stack, last, pending, skip = [], {}, [False], [0]  # listes ouvertes [style, nombre d'éléments] ; dernier compte par liste ; tableaux/table des matières ouverts

    def tag(m):
        s = m[0]
        if s.startswith("<text:list-item"):
            pending[0] = True
            if stack:
                stack[-1][1] += 1
                last[(len(stack), stack[-1][0])] = stack[-1][1]
        elif s == "</text:list>":
            stack.pop()
        elif s.startswith("<text:list"):
            name = (re.search(r'text:style-name="([^"]+)"', s) or [0, stack[-1][0] if stack else ""])[1]  # une sous-liste sans style prend celui de sa liste
            cont = 'continue-numbering="true"' in s or 'continue-list' in s
            stack.append([name, last.get((len(stack) + 1, name), 0) if cont else 0])
        elif s.startswith("<text:h"):
            pending[0] = False
        elif s.startswith("<table:table") or s.startswith("<text:table-of-content"):
            skip[0] += 1
        elif s.startswith("</table:table") or s.startswith("</text:table-of-content"):
            skip[0] -= 1
        else:
            open_tag, body = m[1], m[2]
            text = re.sub(r"<[^>]+>", "", body).strip()
            first, pending[0] = pending[0], False
            name = (re.search(r'text:style-name="([^"]+)"', open_tag) or [0, ""])[1]
            if not text or skip[0]:
                return s
            if stack and first and not heading(name):  # premier paragraphe d'un élément de liste (un titre numéroté par la liste du plan n'en est pas un)
                kind, delim = labels.get(stack[-1][0], {}).get(len(stack), ("-", "."))
                new = LIST_NEW if stack[-1][1] == 1 and len(stack) == 1 else ""
                return f"{open_tag}{new}{LIST_OPEN}{len(stack)};{kind};{delim};{stack[-1][1]}{LIST_SEP}{body}</text:p>"
            if not stack and left(name) >= QUOTE_MARGIN_CM and not hanging(name) and not heading(name):
                marked = re.sub(r"<[^>]+>", "", _mark_italics(body, styles, italic))
                if marked.count("\x02") and sum(len(x) for x in re.findall("\x02(.*?)\x03", marked, re.S)) >= 0.7 * len(re.sub("[\x02\x03]", "", marked).strip()):
                    return f"{open_tag}\x08{body}</text:p>"
        return s

    return re.sub(r"<text:list-item\b[^>]*>|</text:list>|<text:list(?=[ >])[^>]*>|<text:h\b[^>]*>|</?table:table(?=[ >])[^>]*>|"
                  r"<text:table-of-content[ >][^>]*>|</text:table-of-content>|(<text:p\b[^>]*(?<!/)>)(.*?)</text:p>", tag, xml, flags=re.S)


MISSING = "<!-- image ou équation absente -->"  # repère laissé dans le texte, signalé par la relecture, jamais imprimé
# forme avec l'image d'origine, rangée dans source/ du livre et montrée par l'interface : <!-- image ou équation absente : originaux/3.png -->
# et/ou avec un texte proposé (équation Word lue en texte linéaire, à vérifier) : <!-- image ou équation absente ; texte : (a+b)/2 -->
MISSING_RE = re.compile(r"<!-- image ou équation absente(?: : (originaux/[\w.-]+))?(?: ; texte : (.*?))? -->")


def missing(image=None, text=None):
    """Repère d'une image ou équation perdue, avec le chemin de son image d'origine (relatif à source/) et/ou un texte proposé."""
    text = re.sub(r"-{2,}|\s+", lambda m: " " if m[0].isspace() else "−" * len(m[0]), text or "").strip()  # « -- » fermerait le commentaire
    return MISSING.replace(" -->", (f" : {image}" if image else "") + (f" ; texte : {text}" if text else "") + " -->")


def keep_image(images, name, data, width_cm: float | None = None):
    """Une image du document : son original est ajouté à `images` (si fourni) et elle devient une image Markdown
    `![](originaux/<nom> "6,2 cm")` (largeur dans le document d'origine, si connue). Un format qu'un navigateur ne sait pas afficher
    (.wmf/.emf de Word) ou une image illisible reste un repère « image ou équation absente », signalé par la relecture."""
    stem, _, ext = name.rsplit("/", 1)[-1].rpartition(".")
    ext = ext.lower().replace("jpeg", "jpg")
    if images is None or not stem or ext not in ("png", "jpg", "gif", "svg") or not data:
        return MISSING
    key = "originaux/" + re.sub(r"[^\w-]|_", "-", stem) + "." + ext  # « _ » serait échappé en Markdown (\_), cassant le chemin
    images[key] = data
    size = f' "{width_cm:.1f} cm"'.replace(".", ",") if width_cm else ""
    return f"![]({key}{size})"


def length_cm(value: str | None) -> float | None:
    """« 6.152cm », « 2.4in », « 61mm », « 170pt » -> centimètres (None si illisible)."""
    m = re.fullmatch(r"\s*([\d.]+)\s*(cm|mm|in|pt)\s*", value or "")
    return float(m[1]) * {"cm": 1, "mm": 0.1, "in": 2.54, "pt": 2.54 / 72}[m[2]] if m else None


MERGED = "<"  # cellule fusionnée avec celle de gauche (une cellule qui ne contiendrait que « < » serait lue ainsi)
# précède un tableau : nombre de lignes d'en-tête (1 si absent), « en-tête d'origine » (en-tête non harmonisé, cf. tables.header),
# « largeurs 30/70 » (parts des colonnes dans le document d'origine, en %)
TABLE_HEAD = re.compile(r"<!--\s*tableau\s*:\s*(?:(\d+) lignes? d'en-tête)?\s*,?\s*(en-tête d'origine)?\s*,?\s*(?:largeurs ([\d/]+))?\s*-->")
TABLE_TITLE = "<!-- titre du tableau -->"  # précède le paragraphe qui sert de titre au tableau suivant


def table_directive(head: int = 1, original: bool = False, widths: list | None = None) -> list[str]:
    """L'indication à écrire avant un tableau (aucune quand tout est par défaut)."""
    parts = (([f"{head} lignes d'en-tête"] if head != 1 else []) + (["en-tête d'origine"] if original else [])
             + ([f"largeurs {'/'.join(map(str, widths))}"] if widths else []))
    return [f"<!-- tableau: {', '.join(parts)} -->"] if parts else []


def table_head(m) -> tuple[int, bool, list | None]:
    """(lignes d'en-tête, en-tête d'origine, largeurs d'origine en % ou None) d'après une indication `TABLE_HEAD` trouvée, ou None."""
    return (int(m[1]) if m and m[1] else 1), bool(m and m[2]), ([int(w) for w in m[3].split("/") if w] or None) if m and m[3] else None


def percents(widths: list, n: int) -> list | None:
    """Largeurs de colonnes d'origine (unités quelconques) -> parts en % des `n` premières colonnes (None si inutilisables)."""
    widths = widths[:n]
    if len(widths) != n or n < 2 or not all(w > 0 for w in widths):
        return None
    return [max(1, round(100 * w / sum(widths))) for w in widths]


def is_table(rows) -> bool:
    """Vrai tableau : 2 lignes et 2 colonnes au moins (sinon cadre de mise en page, dont le texte reste du texte)."""
    return len(rows) > 1 and max(map(len, rows)) > 1


def table_md(rows, widths: list | None = None):
    """Tableau Markdown ; cellules déjà en Markdown, `MERGED` pour une cellule fusionnée à gauche. En-tête : la première ligne, et
    chaque ligne qui suit une ligne à cellules fusionnées (« Capitaux » au-dessus de « Province | Paris ») si elle
    n'a aucun nombre seul dans une cellule non fusionnée (sinon ce sont des données ; « 1876 » sur deux colonnes reste un en-tête) ;
    indiqué avant le tableau quand il y en a plusieurs."""
    n = max(map(len, rows))
    rows = [[c.strip() for c in r] + [""] * (n - len(r)) for r in rows]
    data = lambda r: any(re.search(r"\d", c) and not re.search(r"[^\W\d_]", c) and r[i + 1:i + 2] != [MERGED] for i, c in enumerate(r))
    head = 1
    while head < len(rows) - 1 and MERGED in rows[head - 1] and not data(rows[head]):
        head += 1
    line = lambda r: "| " + " | ".join(c.replace("|", "\\|") for c in r) + " |"
    return "\n".join(table_directive(head, widths=widths and percents(widths, n)) + [line(rows[0]), "|" + " --- |" * n, *map(line, rows[1:])])


def table_para(p: str, stats: dict) -> str:
    """Paragraphe « \\x04 » d'un importeur (lignes \\x05, cellules \\x06, alinéas \\x07, \\x0e = fusionnée à gauche) -> tableau Markdown."""
    stats["tableaux"] = stats.get("tableaux", 0) + 1
    widths, p = (list(map(float, p[2:p.index("\x18", 2)].split())), p[p.index("\x18", 2):]) if p[1:2] == "\x18" else (None, p)
    return table_md([[MERGED if c == "\x0e" else "<br>".join(map(md_escape, c.split("\x07"))) for c in r.split("\x06")] for r in p[1:].split("\x05")], widths)


def _encode_tables(xml, sheet=False):
    """Vrais tableaux -> un seul paragraphe « \\x04 » : lignes \\x05, cellules \\x06, alinéas \\x07. `sheet` : feuille Calc
    (sans bornes : cases vides en fin de ligne et lignes vides retirées). Largeurs des colonnes d'origine : \x18 l1 l2 … \x18 en tête.
    shortcut: une cellule fusionnée en hauteur reste vide dessous (pas de \\multirow) ; à revoir si un livre l'exige."""
    col = {}  # style de colonne -> largeur (relative de préférence)
    for attrs, body in re.findall(r'<style:style\b([^>]*style:family="table-column"[^>]*)>(.*?)</style:style>', xml, re.S):
        w = re.search(r'style:rel-column-width="(\d+)\*"', body)
        w = float(w[1]) if w else length_cm((re.search(r'style:column-width="([^"]+)"', body) or [None, None])[1])
        if w and (name := re.search(r'style:name="([^"]+)"', attrs)):
            col[name[1]] = w

    def encode(m):
        widths = []
        for attrs in re.findall(r"<table:table-column\b([^>]*)/?>", m[0]):
            name, repeat = re.search(r'table:style-name="([^"]+)"', attrs), re.search(r'columns-repeated="(\d+)"', attrs)
            widths += [col.get(name[1] if name else "", 0)] * min(int(repeat[1]) if repeat else 1, 64)
        rows = []
        for r in re.findall(r"<table:table-row\b.*?</table:table-row>", m[0], re.S):
            cells, left = [], 0  # left : cellules encore couvertes par une fusion en largeur
            for tag, attrs, c in re.findall(r"<table:((?:covered-)?table-cell)\b([^>]*?)(?:/>|>(.*?)</table:(?:covered-)?table-cell>)", r, re.S):
                paras = [p for p in re.findall(r"<text:[ph]\b[^>]*?(?<!/)>(.*?)</text:[ph]>", c, re.S) if _clean(p)]
                repeat = re.search(r'columns-repeated="(\d+)"', attrs)
                for _ in range(int(repeat[1]) if repeat else 1):
                    if tag == "table-cell":
                        span = re.search(r'columns-spanned="(\d+)"', attrs)
                        cells.append("\x07".join(paras))
                        left = int(span[1]) - 1 if span else 0
                    else:  # couverte : à gauche par une fusion en largeur, sinon par une fusion en hauteur (vide)
                        cells.append("\x0e" if left else "")
                        left = max(left - 1, 0)
            while sheet and cells and not _clean(cells[-1]):
                cells.pop()
            if cells or not sheet:
                rows.append(cells)
        if not is_table(rows):
            return m[0]
        mark = f"\x18{' '.join(f'{w:g}' for w in widths)}\x18" if widths and all(widths) else ""
        return "<text:p>\x04" + mark + "\x05".join("\x06".join(r) for r in rows) + "</text:p>"

    return re.sub(r"<table:table[ >].*?</table:table>", encode, xml, flags=re.S)


def paragraphs(path, notes=None, native=False, images=None, hidden=None):
    """Paragraphes du texte. Si `notes` (liste) est fournie, les notes de bas de page natives sont remplacées
    par un appel `[^n]` et leur texte est ajouté à `notes` (dans l'ordre). Si `images` (dictionnaire) est fourni, l'image
    d'un cadre perdu y est ajoutée ({"originaux/<nom>": octets}) et nommée dans son repère. `hidden` (liste) reçoit les tableaux
    écartés parce qu'une autre version les recouvre."""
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

    def frame(m):  # image d'un cadre (pas une zone de texte) : image Markdown, ou repère si elle manque
        href = re.search(r'xlink:href="(Pictures/[^"]+\.(?:png|jpe?g|gif|svg))"', m[0])
        if images is None or not href or href[1] not in z.namelist():
            return html.escape(MISSING)
        width = re.search(r'\bsvg:width="([^"]+)"', m[0][:m[0].index(">")])  # taille du cadre dans le document
        return html.escape(keep_image(images, href[1], z.read(href[1]), length_cm(width[1]) if width else None))
    boxes = []  # zones de texte (image et sa légende…) et feuilles Calc : rendues avant le paragraphe ou le titre qui les ancre
    spans = {}  # feuille Calc -> (gauche, droite) de son cadre, en cm

    def sheet(m):  # feuille Calc incorporée : son contenu en tableau (son aperçu est au format interne de LibreOffice, illisible ici)
        name = m[1] + "/content.xml"
        tables = re.findall("<text:p>(\x04.*?)</text:p>", _encode_tables(z.read(name).decode("utf8"), sheet=True), re.S) if name in z.namelist() else []
        if not tables:
            return m[0]
        boxes.append([_clean(t) for t in tables])
        x, w = (length_cm(v[1]) if (v := re.search(rf'\bsvg:{a}="([^"]+)"', m[0][:m[0].index(">")])) else None for a in ("x", "width"))
        spans[len(boxes) - 1] = (x or 0, (x or 0) + (w or 0))
        return f"\x10{len(boxes) - 1}\x10"
    xml = re.sub(r'<draw:frame\b[^>]*>\s*<draw:object xlink:href="\./([^"]+)".*?</draw:frame>', sheet, xml, flags=re.S)
    xml = re.sub(r"<draw:frame\b(?:(?!<draw:text-box).)*?</draw:frame>", frame, xml, flags=re.S)  # avec ou sans titres natifs

    def box(m):  # « ![](image)Figura 3: … » -> image titrée ; autre légende (« Tablèu 35: … ») marquée CAPTION
        paras = []
        for q in re.findall(r"<text:[ph]\b[^>]*?(?<!/)>(.*?)</text:[ph]>", m[1], re.S):
            p = re.sub(r"^!\[\]\(([^)]*)\)\s*([^\[\]\x10]+)$", r"![\2](\1)", _clean(q))
            paras.append(CAPTION + p if "<text:sequence " in q and not p.startswith("!") else p)
        boxes.append(paras)
        return f"\x10{len(boxes) - 1}\x10"
    xml = re.sub(r"<draw:frame\b[^>]*>\s*<draw:text-box\b[^>]*>(.*?)</draw:text-box>\s*</draw:frame>", box, xml, flags=re.S)

    shape = lambda t: (t.split("\x05")[0].split("\x18")[-1], t.count("\x05")) if t and t.startswith("\x04") else None  # sans les largeurs

    def unbox(p):  # ([(paragraphe, cadre de sa feuille Calc ou None)] des zones de texte de p, dépliées ; p sans elles)
        inner = []
        for n in map(int, re.findall("\x10(\\d+)\x10", p)):
            start = len(inner)  # deux versions superposées d'un tableau : seule celle du dessus se voit. Superposées = dans la même
            for q in boxes[n]:  # zone de texte, même 1re ligne, même nombre de lignes, cadres qui se chevauchent en largeur
                sub, q = unbox(q)
                for r, span in sub + ([(q, spans.get(n))] if q.strip(CAPTION) else []):
                    before, at = (inner[-1] if len(inner) > start else (None, None))
                    if span and at and shape(r) and shape(before) == shape(r) and span[0] < at[1] and at[0] < span[1]:
                        if hidden is not None:
                            hidden.append(before)
                        inner[-1] = (r, span)
                    else:
                        inner.append((r, span))
        return inner, re.sub("\x10\\d+\x10", "", p).strip()
    xml = _mark_blocks(xml, styles)  # listes et citations en retrait (après les cadres : leurs paragraphes n'y sont plus imbriqués)
    if native:  # titres natifs : « \x01<niveau> » devant le texte ; table des matières intégrée ignorée
        xml = re.sub(r"<text:(table-of-content|illustration-index|table-index|alphabetical-index|object-index|user-index) .*?</text:\1>", "", xml, flags=re.S)
        xml = _encode_tables(xml)
        last, para = 0, _paragraph_styles(xml, styles)  # niveau du dernier vrai titre ; styles de paragraphe
        for tag, attrs, raw in re.findall(r"<text:(p|h)\b([^>]*?)(?<!/)>(.*?)</text:\1>", xml, re.S):
            inner, p = unbox(_clean(raw))
            yield from (r for r, _ in inner)
            if not p.strip("\x02\x03 "):
                continue
            if tag == "p" and "<text:sequence " in raw and not p.startswith("\x04"):
                yield CAPTION + p
                continue
            level = re.search(r'outline-level="(\d+)"', attrs) if tag == "h" else None
            if level:
                last = int(level.group(1))
            style = re.search(r'style-name="([^"]+)"', attrs)
            if tag == "p" and p[:1] in (LIST_NEW, LIST_OPEN, "\x08"):  # liste ou citation en retrait, repérées par _mark_blocks
                yield p
                continue
            if tag == "p" and style and (style[1] in quote or _is_quote(style[1])):  # style « Citation » : paragraphe en citation (`>`)
                yield "\x08" + p
                continue
            sub = last and tag == "p" and style and _is_heading(style[1], para)  # style de titre sans niveau : un cran dessous
            if level or sub:
                yield f"\x01{last if level else last + 1} " + re.sub("[\x02\x03]", "", p).strip()
            else:
                yield p
        return
    for p in re.findall(r"<text:p [^>]*>(.*?)</text:p>", xml, re.S):
        inner, p = unbox(_clean(p))
        yield from (r for r, _ in inner)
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


def list_item(out, p, stats):
    """Ajoute à `out` un élément de liste repéré par `_mark_blocks` : les éléments d'une même liste se suivent à la ligne (liste serrée)."""
    new = p.startswith(LIST_NEW)
    label, text = p.lstrip(LIST_NEW).lstrip(LIST_OPEN).split(LIST_SEP, 1)
    depth, kind, delim, count = label.split(";")
    marker = "- " if kind == "-" else f"{count}{delim if kind == '1' else '.'} "
    item = "    " * (int(depth) - 1) + marker + md_escape(text)
    if new and kind not in ("-", "1"):  # étiquette sans équivalent Markdown (a, A, i, I) : indiquée avant le premier élément
        item = f"<!-- liste: {kind}{delim} -->\n" + item
    if not new and out and out[-1][:1] == LIST_OPEN:
        out[-1] += "\n" + item
    else:
        out.append(LIST_OPEN + item)
        stats["listes"] = stats.get("listes", 0) + 1
    return out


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
        if p.startswith("\x08"):  # citation repérée par l'importeur (PDF : petit corps au-dessus des notes)
            stats["citations"] = stats.get("citations", 0) + 1
            out.append("> " + md_escape(p[1:]))
            continue
        if p.startswith("\x04"):  # tableau encodé par l'importeur
            out.append(table_para(p, stats))
            continue
        if p[:1] in (LIST_NEW, LIST_OPEN):
            list_item(out, p, stats)
            continue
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
    return "\n\n".join(out).replace(LIST_OPEN, "") + "\n", stats


def convert_with_toc(paras, toc):
    return convert(paras, 0, toc)


def convert_native(paras, skip=0):
    paras = paras[skip:]
    first = next(i for i, p in enumerate(paras) if p.startswith("\x01"))
    out, stats = [], {}
    paras = paras[first:]
    for i, p in enumerate(paras):
        if p.startswith("\x01"):
            level, text = p[1:].split(" ", 1)
            stats[f"h{level}"] = stats.get(f"h{level}", 0) + 1
            out.append("#" * int(level) + " " + md_escape(text))
        elif p.startswith(CAPTION):  # légende collée à un tableau (dessous ou dessus) : son titre, au-dessus de lui
            title = [TABLE_TITLE + "\n" + md_escape(p[1:])]  # collé, comme l'écrit l'interface (la relecture le reconnaît)
            if out and paras[i - 1].startswith("\x04"):
                out[-1:-1] = title
            elif i + 1 < len(paras) and paras[i + 1].startswith("\x04"):
                out += title
            else:
                out.append(md_escape(p[1:]))
        elif p.startswith("\x08"):
            stats["citations"] = stats.get("citations", 0) + 1
            out.append("> " + md_escape(p[1:]))
        elif p == "*":  # séparateur (importeur PDF)
            out.append("* * *")
        elif p.startswith("\x04"):
            out.append(table_para(p, stats))
        elif p[:1] in (LIST_NEW, LIST_OPEN):
            list_item(out, p, stats)
        else:
            out.append(md_escape(p))
    return "\n\n".join(out).replace(LIST_OPEN, "") + "\n", stats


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
