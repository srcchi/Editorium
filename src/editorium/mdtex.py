"""Markdown -> LaTeX (sous-ensemble : titres, paragraphes, emphase, listes, citations, code, filets, notes `[^1]`)."""
import math
import re

from markdown_it import MarkdownIt
from mdit_py_plugins.footnote import footnote_plugin

from .importers.odt import MERGED, TABLE_HEAD, TABLE_TITLE, table_head
from .rubriques import key

_ESC = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&",
        "#": r"\#", "^": r"\^{}", "_": r"\_", "%": r"\%", "~": r"\textasciitilde{}"}
_LEVELS = ("chapter", "section", "subsection", "subsubsection")
_PARTS = ("part",) + _LEVELS  # top_level: part -> # = partie, ## = chapitre…


def escape(text: str) -> str:
    return "".join(_ESC.get(c, c) for c in text)


def ignored(md: str) -> dict:
    """Ce que la composition laisse de côté sans le dire : balises HTML autres que `<br>` et les repères `<!-- … -->` (leur texte avec elles),
    et images (comptées ; le texte courant les compose, pas les titres ni les tableaux), pour le contrôle du PDF."""
    out = {"images": 0, "html": 0}
    for t in MarkdownIt("commonmark").enable("table").use(footnote_plugin).parse(md):
        if t.type == "html_block" and not t.content.lstrip().startswith("<!--"):
            out["html"] += 1
        for c in t.children or []:
            if c.type == "image":
                out["images"] += 1
            elif c.type == "html_inline" and not c.content.startswith(("<br", "<!--", "</")):
                out["html"] += 1
    return out


_SIZE = re.compile(r"(\d+(?:[.,]\d+)?)\s*cm")  # taille d'une image donnée par son titre : ![…](x.png "6,2 cm")
_IMG_TITLE = re.compile(r'\]\(\s*<?[^)\s>]+>?\s+"[^"]*"\s*\)')  # fin d'une image avec titre : ](x.png "6,2 cm")


def _image(tok, figs: dict, block: bool) -> str:
    """Une image : figure centrée (`block`, seule dans son paragraphe) ou dans la ligne. Largeur = celle du titre (taille dans le document
    d'origine), sinon sa taille naturelle (build) ; une figure ne dépasse ni la largeur du texte ni `max_height` × hauteur du texte."""
    src = tok.attrs.get("src", "")
    info = figs["files"].get(src)
    if not info:
        return r"\fbox{\footnotesize image introuvable : " + escape(src) + "}"
    size = _SIZE.search(str(tok.attrs.get("title") or ""))
    w = float(size[1].replace(",", ".")) if size else info["w_cm"]
    if not block:  # signe ou petit dessin dans la ligne : jamais plus haut que deux lignes
        return rf"\raisebox{{-.15em}}{{\includegraphics[width={w:.2f}cm,height=2em,keepaspectratio]{{{info['file']}}}}}"
    graphic = rf"\includegraphics[width=\figw{{{w:.2f}cm}},height={figs['max_height']}\textheight,keepaspectratio]{{{info['file']}}}"
    where = figs.get("caption", "above")
    cap = _inline(tok.children or [], {}).strip() if where != "none" else ""
    if cap and where == "above":  # titre de la figure : comme celui d'un tableau (centré, gras, corps des tableaux), au-dessus
        graphic = rf"{{\tablestyle\bfseries {cap}\par}}\smallskip " + graphic
    elif cap:
        graphic += rf"\par\smallskip{{\figcaptionstyle {cap}\par}}"
    if figs.get("placement") == "float":  # LaTeX la place en haut d'une page (celle-ci ou une suivante) ; le texte continue
        return r"\begin{figure}[tbp]\centering " + graphic + r"\end{figure}"
    # à sa place exacte : image et texte inséparables ; sans la place, ils passent à la page suivante (blanc en bas de page)
    return r"\par\medskip\noindent\begin{minipage}{\linewidth}\centering " + graphic + r"\end{minipage}\par\medskip"


def _lone_image(kids):
    """L'image d'un paragraphe qui ne contient qu'elle (à quelques espaces près), sinon None."""
    imgs = [k for k in kids if k.type == "image"]
    rest = [k for k in kids if k.type not in ("image", "softbreak") and not (k.type == "text" and not k.content.strip())]
    return imgs[0] if len(imgs) == 1 and not rest else None


# Fraction à barre, écrite {numérateur//dénominateur} : dans le LaTeX déjà échappé, ses accolades sont \{ et \} ; sans accolade dedans
# (la plus intérieure d'abord, les fractions emboîtées se font ensuite autour).
_FRACTION = re.compile(r"\\\{((?:(?!\\[{}]|//).)+)//((?:(?!\\[{}]|//).)+)\\\}", re.S)


def _fractions(tex: str) -> str:
    def one(m):  # une italique ou un gras à cheval sur la barre ({*a//b*}) : laissé tel quel, visible à la relecture
        return m[0] if m[1].count("{") != m[1].count("}") else rf"\barre{{{m[1].strip()}}}{{{m[2].strip()}}}"
    while (new := _FRACTION.sub(one, tex)) != tex:
        tex = new
    return tex


def _inline(tokens, notes: dict, figs: dict | None = None, margin: int = 0) -> str:
    out = []
    for t in tokens:
        if t.type == "text":
            out.append(escape(t.content))
        elif t.type == "softbreak":
            out.append("\n")
        elif t.type == "hardbreak":
            out.append("\\\\\n")
        elif t.type == "em_open":
            out.append(r"\emph{")
        elif t.type == "strong_open":
            out.append(r"\textbf{")
        elif t.type in ("em_close", "strong_close"):
            out.append("}")
        elif t.type == "footnote_ref":  # appel de note -> \\footnote{texte de la définition}
            out.append(("\\notemarge{" if len(notes[t.meta["id"]]) <= margin else "\\footnote{") + notes[t.meta["id"]] + "}")
        elif t.type == "code_inline":
            out.append(r"\texttt{" + escape(t.content).replace(r"\{", r"\textbraceleft{}") + "}")  # pas de fraction dans du code
        elif t.type == "html_inline" and t.content.startswith("<br"):  # plusieurs alinéas dans une cellule de tableau
            out.append("\\newline ")
        elif t.type == "image" and figs is not None:
            out.append(_image(t, figs, block=False))
        # shortcut: liens ignorés (texte du lien conservé) ; images ignorées hors du texte courant (titres, tableaux)
    return _fractions("".join(out))


_SIMPLE = {"paragraph_close": "\n\n", "list_item_open": "\\item ",
           "list_item_close": "\n", "blockquote_open": "\\begin{quote}\n",
           "blockquote_close": "\\end{quote}\n\n", "hr": "\\separateur\n\n"}  # séparateur de scène : défini par la charte (scene_break)


# Étiquettes des listes numérotées : `1.` `1)` `a)` `A.` `i)` `I.`… (le compteur dépend de la profondeur : listeA, listeB, listeC)
_LABELS = {"1": r"\arabic{%s}", "a": r"\alph{%s}", "A": r"\Alph{%s}", "i": r"\roman{%s}", "I": r"\Roman{%s}"}
_DIRECTIVE = re.compile(r"<!--\s*liste\s*:\s*([1aAiI])\s*([.)])\s*-->")  # précède une liste : change son type d'étiquette


def _quote_inlines(body) -> dict:
    """{id(token inline) : (premier, dernier)} pour le premier et le dernier paragraphe de chaque citation (`>`)."""
    marks, i = {}, 0
    while i < len(body):
        if body[i].type == "blockquote_open":
            level = body[i].level
            j = next(k for k in range(i + 1, len(body)) if body[k].type == "blockquote_close" and body[k].level == level)
            inl = [t for t in body[i:j] if t.type == "inline"]
            if inl:
                marks[id(inl[0])] = (True, len(inl) == 1)
                if len(inl) > 1:
                    marks[id(inl[-1])] = (False, True)
            i = j
        i += 1
    return marks


# Citations entre guillemets (règle de l'utilisateur, 2026-12-05) : longue -> paragraphe en retrait (`>`), courte -> italique.
EM_OPEN, EM_CLOSE, NOINDENT = "", "", ""  # repères internes, remplacés en LaTeX (\emph{ } \noindent) ou en HTML
LINE_CHARS = 70  # shortcut: signes par ligne estimés (11 pt, A5) pour « plus de N lignes » ; à mesurer si une charte s'en écarte beaucoup
_STRAIGHT_OPEN = re.compile(r"(^|[\s(\[—–'’])\"")
_AFTER = re.compile(r"(?:[.,;:!?…]|\s*\[\^[^\]]+\])*")  # ponctuation et appels de note qui suivent la citation la suivent en bloc


def french_quotes(line: str) -> str:
    """“ ” et " deviennent « » (LuaLaTeX règle l'espace intérieure) ; dans une citation déjà ouverte, “ ” restent des guillemets intérieurs.
    Le titre d'une image (`![…](x.png "6,2 cm")`, sa taille) garde ses guillemets droits : sans eux, ce ne serait plus une image."""
    titles = []
    line = _IMG_TITLE.sub(lambda m: titles.append(m[0]) or f"\x05{len(titles) - 1}\x05", line)
    if titles:
        return re.sub("\x05(\\d+)\x05", lambda m: titles[int(m[1])], french_quotes(line))
    line = _STRAIGHT_OPEN.sub(r"\1“", line).replace('"', "”")
    out, stack = [], []  # pour chaque guillemet ouvert : True s'il est devenu «
    for ch in line:
        if ch == "«":
            stack.append(True)
        elif ch == "“":
            stack.append(not stack)
            ch = "«" if stack[-1] else ch
        elif ch == "”":
            ch = "»" if not stack or stack.pop() else ch
        elif ch == "»" and stack:
            stack.pop()
        out.append(ch)
    return "".join(out)


def _spans(line: str) -> list[tuple[int, int]]:
    """Citations de premier niveau (« … ») ; une citation ouverte en début de ligne et jamais fermée (sur plusieurs alinéas) va jusqu'au bout."""
    spans, depth, start = [], 0, 0
    for i, ch in enumerate(line):
        if ch == "«":
            start = i if depth == 0 else start
            depth += 1
        elif ch == "»" and depth:
            depth -= 1
            if depth == 0:
                spans.append((start, i + 1))
    if depth and not line[:start].strip():
        spans.append((start, len(line)))
    return spans


def _quotes_in(line: str, block_chars: int, italic: bool) -> str:
    paras, buf, pos = [], "", 0
    for a, b in _spans(line):
        if block_chars and b - a >= block_chars:
            end = _AFTER.match(line, b).end()
            buf += line[pos:a]
            if buf.strip(" " + NOINDENT):
                paras.append(buf.rstrip())
            paras.append("> " + line[a:end])
            buf, pos = NOINDENT, end  # la suite du paragraphe, sans alinéa
        elif italic:
            i = a + 1 + len(line[a + 1:b]) - len(line[a + 1:b].lstrip())
            j = b - (line[b - 1] == "»")
            j -= len(line[i:j]) - len(line[i:j].rstrip())
            buf += line[pos:i] + EM_OPEN + line[i:j] + EM_CLOSE
            pos = j
    buf += line[pos:]
    if buf.strip(" " + NOINDENT):
        paras.append(NOINDENT + buf.lstrip(" " + NOINDENT) if buf.startswith(NOINDENT) else buf)
    return "\n\n".join(paras)


_NOT_PROSE = re.compile(r"^(#{1,6} |\s*([-*+]|\d+[.)]) |\||<!--|```|~~~|\[\^|>|    )")
_CONTINUES = re.compile(r"^[a-zà-ÿœ,;.:)…]")  # début de paragraphe qui poursuit la phrase de la citation


def inline_short_quotes(md: str, block_chars: int) -> str:
    """Une citation `>` de moins de `block_chars` signes (3 lignes) n'a pas à faire un paragraphe à part : elle rejoint le paragraphe qui la précède
    (entre « », sauf si elle en a déjà), et le paragraphe suivant s'y ajoute s'il poursuit la phrase (il commence par une minuscule)."""
    if not block_chars:
        return md
    blocks, cur, fence = [], [], False
    for line in md.split("\n"):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        if line.strip() or fence:
            cur.append(line)
        elif cur:
            blocks.append("\n".join(cur))
            cur = []
    if cur:
        blocks.append("\n".join(cur))
    out, i = [], 0
    while i < len(blocks):
        b = blocks[i]
        quote = " ".join(l[1:].strip() for l in b.split("\n")) if all(l.startswith(">") for l in b.split("\n")) else None
        if quote and len(quote) + 2 < block_chars and out and not _NOT_PROSE.match(out[-1]) and "\n" not in out[-1]:
            out[-1] += " " + (quote if quote[0] in "«“\"" else f"« {quote} »")
            if i + 1 < len(blocks) and _CONTINUES.match(blocks[i + 1]) and not _NOT_PROSE.match(blocks[i + 1]) and "\n" not in blocks[i + 1]:
                out[-1] += " " + blocks[i + 1]
                i += 1
        else:
            out.append(b)
        i += 1
    return "\n\n".join(out) + ("\n" if md.endswith("\n") else "")


def citations(md: str, block_chars: int, italic: bool) -> str:
    """Guillemets français partout ; dans un paragraphe, une citation de `block_chars` signes ou plus devient un paragraphe `>`,
    une plus courte passe en italique si `italic`. 0 : jamais en bloc. Notes, listes, titres, tableaux et blocs `>` ne sont pas coupés."""
    out, fence = [], False
    for line in inline_short_quotes(md, block_chars).split("\n"):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        if fence or line.lstrip().startswith("<!--"):
            out.append(line)
            continue
        line = french_quotes(line)
        if not line.strip() or line.startswith(("#", ">", "|", "    ")):
            out.append(line)
            continue
        para = not (line.startswith("[^") or re.match(r"\s*([-*+]|\d+[.)]) ", line))
        out.append(_quotes_in(line, block_chars if para else 0, italic))
    return "\n".join(out)


_THOUSANDS = re.compile(r"(?<=\d) (?=\d{3}\b)")


def _col(a: int, k: int, widths: list, align: str = r"\raggedright", cell: bool = False) -> str:
    """Spécification des colonnes a à a+k-1 réunies (k = 1 : une colonne) ; `widths` : parts de la largeur du texte.
    `cell` : pour un \\multicolumn (qui remplace aussi le @{} du bord du tableau)."""
    n, edge = len(widths), cell or k > 1
    sep = 2 * (k - 1) - k * 2 * (n - 1) / n  # espaces intérieurs repris par la fusion, moins la part de chaque colonne
    return ("@{}" if edge and a == 0 else "") + r">{%s\arraybackslash}p{\dimexpr%.4f\linewidth%+.4f\tabcolsep\relax}" % (
        align, sum(widths[a:a + k]), sep) + ("@{}" if edge and a + k == n else "")


LINE = 75  # signes d'une ligne de tableau sur toute la largeur du texte, pour la charte par défaut au corps 0,85 (voir build.table_line)
_BR = re.compile(r"\s*<br\s*/?>\s*")


def join_breaks(cell: str) -> str:
    """Retours à la ligne d'une case (`<br>`, souvent mis à la main dans l'original pour une colonne étroite) remplacés par une espace
    quand la phrase continue : la suite commence par une minuscule ou une parenthèse, ou ce qui précède finit par une virgule. Gardés entre
    deux noms (« Siemens & Halske<br>Schuckert »), deux chiffres, ou devant un nombre (« participent à<br>34 autres » : la coupure
    d'origine garde le nombre avec son nom)."""
    def keep(m):
        before, after = re.sub(r"[*_\s]+$", "", cell[:m.start()]), re.sub(r"^[*_\s]+", "", cell[m.end():])
        return " " if after[:1].islower() or after[:1] == "(" or before.endswith(",") else m.group(0)
    return _BR.sub(keep, cell)


def _is_number(cell: str) -> bool:
    """« 1 247 », « 32,5 », « 23% », « 1907-1908 », « + 47% » : sans lettre, avec un chiffre."""
    return not re.search(r"[^\W\d_]", cell) and bool(re.search(r"\d", cell))


def _no_value(cell: str) -> bool:
    """Case « sans valeur » d'une colonne de chiffres : tiret (« \\- » échappé à l'import), « ? », « … » ; ne compte ni pour ni contre."""
    return cell.replace("\\", "").strip() in ("-", "–", "—", "?", "…", "...")


def _table_open(cells: list, head: int = 1, natural: bool = False, numbers_right: bool = False, title: int = 0,
                line: float = LINE, head_scale: float = 1.0, ratios: list | None = None) -> tuple[str, list, bool]:
    """Début d'un tableau, colonnes proportionnées à leur contenu. `cells` : lignes de textes. `natural` : un tableau dont le contenu tient
    sur une ligne de texte garde sa largeur utile (centré) ; sinon, ou sans `natural`, il prend toute la largeur. `numbers_right` : colonnes
    de chiffres alignées à droite. `head_scale` : corps de l'en-tête (× corps du tableau) quand les mots les plus longs ne tiennent pas
    dans la ligne (tableau trop large : sinon des mots coupés dans l'en-tête). Renvoie aussi la part de chaque colonne (pour les cellules
    fusionnées et l'en-tête) et si l'en-tête est réduit. `ratios` : parts des colonnes dans le document d'origine (largeur totale inchangée)."""
    n = len(cells[0])
    cells = [[_THOUSANDS.sub("_", re.sub(r"\*|\[\^[^\]]+\]", "", c)) for c in r] for r in cells]
    alone = lambda r, i: i + 1 == n or r[i + 1] != MERGED  # une cellule fusionnée avec la suivante ne donne pas sa largeur à sa colonne
    # chaque colonne reçoit la place de son mot le plus long (« 1907-1908 » est un mot) ; le reste de la ligne va aux colonnes au texte long.
    # Une cellule suivie d'un vide (souvent fusionnée dans l'original) ne compte pas pour la suite.
    split = lambda c: re.split(r" |<br>|(?<=[^\W\d_])-(?=[^\W\d_])", c)
    crowded = False
    size = lambda k, s: math.ceil(len(s) * (1.15 * (head_scale if crowded else 1) if k < head else 1))  # l'en-tête, en gras, est plus large
    word = [max([size(k, w) for k, r in enumerate(cells) if alone(r, i) for w in split(r[i])] or [1]) + 2 for i in range(n)]
    crowded = head_scale < 1 and sum(word) > line  # les mots ne tiennent pas : en-tête en plus petit, largeurs recalculées pour lui
    word = [max([size(k, w) for k, r in enumerate(cells) if alone(r, i) for w in split(r[i])] or [1]) + 2 for i in range(n)]
    whole = [max([size(k, p) for k, r in enumerate(cells) if alone(r, i) for p in r[i].split("<br>")] or [1]) + 2 for i in range(n)]
    need = max(sum(whole) + n, title + 4)  # `title` : longueur du titre du tableau, qui tient sur une ligne au-dessus
    if natural and need <= line:  # tout tient sans couper : chaque colonne à sa largeur (+1 signe de marge, gras), tableau centré
        widths = [(w + 1) / (sum(whole) + n) * need / line for w in whole]
    else:
        more = [max(0, *(min(len(r[i]), 40) - word[i] for r in cells if i + 1 == n or r[i + 1] not in ("", MERGED)), 0) for i in range(n)]
        room = max(line - sum(word), 0) / (sum(more) or 1)
        weights = [w + m * room for w, m in zip(word, more)]
        widths = [w / sum(weights) for w in weights]
    total, floor = sum(widths), [w / line for w in word]
    # choix de l'utilisateur : la répartition de l'original l'emporte sur celle du contenu, sans descendre sous le mot le plus long
    # d'une colonne ; si ces mots prennent déjà toute la largeur, le calcul d'après le contenu reste (sinon largeur négative)
    if ratios and len(ratios) == n and sum(floor) < total:
        widths = [max(total * r / sum(ratios), f) for r, f in zip(ratios, floor)]
        free = sum(w for w, f in zip(widths, floor) if w > f)
        cut = (sum(widths) - total) / free if free else 0
        widths = [w if w <= f else w - w * cut for w, f in zip(widths, floor)]
    body = [[c for r in cells[head:] if (c := r[i].strip()) and c != MERGED and not _no_value(c)] for i in range(n)]
    right = [numbers_right and bool(b) and sum(map(_is_number, b)) >= 0.6 * len(b) for b in body]
    return ("{\\tablestyle\\begin{longtable}{@{}" + "".join(_col(i, 1, widths, r"\raggedleft" if right[i] else r"\raggedright") for i in range(n))
            + "@{}}\n\\hline\n"), widths, crowded


def head_case(text: str) -> str:
    """Majuscule initiale d'une case d'en-tête. Un premier mot de 3 lettres au plus (« km », « en », « hab ») est laissé tel quel."""
    # shortcut: la règle des 3 lettres protège les unités mais laisse « par », « les » en minuscule ; à revoir avec une liste si ça gêne
    m = re.search(r"[^\W\d_]+", text)
    return text[:m.start()] + text[m.start()].upper() + text[m.start() + 1:] if m and len(m[0]) > 3 else text


def md_to_tex(source: str, top_level: str = "chapter", guillemets: bool = False, rubrics: dict | None = None, tables: dict | None = None,
              figures: dict | None = None, heads: dict | None = None, opening: bool = False, margin_notes: int = 0) -> str:
    """`guillemets` : entoure les citations (blocs `>`) de « » quand elles n'en ont pas déjà.
    `rubrics` : {titre normalisé : mode} ; un titre en mode `page` ou `inline` devient une rubrique (voir rubriques.py).
    `tables` : réglages `tables:` de la charte (largeur, chiffres à droite, en-tête harmonisé ; ceux de styles/defaut.yaml si absent),
    et `line` : signes d'une ligne de tableau (build.table_line ; LINE si absent).
    `figures` : réglages `images:` de la charte et `files` ({chemin du Markdown : {"file": fichier pour LuaLaTeX, "w_cm": largeur naturelle}},
    préparés par build) ; sans lui, les images sont ignorées.
    `heads` : titres courants, {"short": {titre: forme courte ou ""}, "found": [titres déjà vus]} (partagé entre les fichiers) : chaque
    titre de chapitre ou de section reçoit un numéro (rang dans `found`, de 1) et une marque `\\courantchapter{n}{titre}` (ou `courantsection`)
    juste après lui ; le gabarit l'imprime en haut des pages et signale au journal le numéro d'un titre trop long.
    `opening` : le premier mot du premier paragraphe d'un chapitre devient `\\ouverture{initiale}{suite du mot}` (petites capitales ou
    lettrine, selon la charte) ; un paragraphe qui ne commence pas par une lettre (guillemet, italique…) reste tel quel.
    `margin_notes` : une note d'au plus ce nombre de signes, appelée dans un paragraphe, va dans la marge (`\\notemarge`) ; les autres
    (longues, ou appelées dans un titre ou un tableau, où LaTeX ne sait pas écrire dans la marge) restent en bas de page. 0 : toutes en bas."""
    rubrics = rubrics or {}
    tables = {"width": "natural", "numbers_right": True, "header": "harmonized"} | (tables or {})
    caption = harmonize = False  # caption : le paragraphe suivant est le titre d'un tableau (TABLE_TITLE)
    row = head = cap_start = 0
    pending = ""  # titre du tableau qui suit
    mark = None  # marque de titre courant à écrire après le titre en cours
    bare = False  # titre en cours composé sans numéro (\sansnumero … \finsansnumero)
    heading, opens = "", False  # niveau du titre en cours ; opens : le prochain paragraphe ouvre un chapitre
    levels = _PARTS if top_level == "part" else _LEVELS
    source = re.sub(r"^\|.*<br.*$", lambda m: join_breaks(m.group(0)), source, flags=re.M)  # lignes de tableau
    tokens = MarkdownIt("commonmark").enable("table").use(footnote_plugin).parse(source)
    notes, body, cur = {}, [], None  # les définitions de notes (en fin de texte) sont rendues avant les appels
    for t in tokens:
        if t.type == "footnote_open":
            cur, notes[t.meta["id"]] = t.meta["id"], []
        elif t.type == "footnote_close":
            cur = None
        elif cur is not None:
            if t.type == "inline":
                notes[cur].append(_inline(t.children, {}))
        elif t.type not in ("footnote_block_open", "footnote_block_close"):
            body.append(t)
    notes = {k: " \\endgraf ".join(v) for k, v in notes.items()}
    quote_ends = _quote_inlines(body) if guillemets else {}
    out, depth, style, stack = [], 0, None, []
    skip = set()  # jetons des cellules fusionnées, déjà rendus par la cellule de gauche
    flush = 0  # niveau (1 à 6) d'une rubrique « page » ouverte : saut de page avant le prochain titre de niveau <= flush
    for idx, t in enumerate(body):
        if idx in skip:
            continue
        if opens and t.type in ("blockquote_open", "bullet_list_open", "ordered_list_open", "table_open", "heading_open"):
            opens = False  # le chapitre ne commence pas par un paragraphe : pas d'ouverture
        if t.type == "html_block":
            m = _DIRECTIVE.fullmatch(t.content.strip())
            if m:
                style = (m.group(1), m.group(2))
            caption = t.content.strip() == TABLE_TITLE
        elif t.type == "paragraph_open" and caption:  # titre d'un tableau : centré, en gras
            cap_start = len(out)
        elif t.type == "paragraph_close" and caption:
            caption, text = False, "".join(out[cap_start:])
            nxt = next((u.type for u in body[idx + 1:] if u.type != "html_block"), None)
            # suivi d'un tableau : 1re ligne du tableau (au-dessus du filet), jamais séparée de lui ; sinon paragraphe centré
            del out[cap_start:]
            if nxt == "table_open":
                pending = text
            else:
                out.append("{\\noindent\\centering\\tablestyle\\bfseries " + text + "\\par}\n\n")
        elif t.type in ("bullet_list_open", "ordered_list_open"):
            depth += 1
            name = "ABC"[min(depth, 3) - 1]
            if t.type == "bullet_list_open":
                label, start = r"\listbullet", 0
            else:
                kind, sep = style or ("1", t.markup if t.markup in ".)" else ".")
                label = _LABELS[kind] % ("liste" + name) + sep
                start = int(dict(t.attrs).get("start", 1)) - 1 if t.attrs else 0
            style = None
            stack.append(1)
            out.append(f"\\begin{{liste}}{{{name}}}{{{start}}}{{{label}}}\n")
        elif t.type in ("bullet_list_close", "ordered_list_close"):
            depth -= 1
            out.append("\\end{liste}\n\n" if depth == 0 else "\\end{liste}\n")
        elif t.type == "heading_open":
            n = int(t.tag[1:]) - 1
            mode = rubrics.get(key(body[idx + 1].content))
            after = idx + 3  # après heading_open, inline, heading_close ; une directive de tableau peut précéder le tableau
            while after < len(body) and body[after].type == "html_block":
                after += 1
            if after < len(body) and body[after].type == "table_open":  # titre + en-tête + 2 lignes du tableau ensemble
                h = body[after - 1].type == "html_block" and TABLE_HEAD.fullmatch(body[after - 1].content.strip())
                out.append(f"\\avanttableau{{{5 + table_head(h or None)[0]}}}\n")
            if flush and n + 1 <= flush:  # la rubrique « page » occupe sa page ; ses propres sous-titres (niveau plus profond) en font partie
                out.append("\\clearpage\n")
                flush = 0
            if mode == "page":
                flush = n + 1
            heading = "" if mode in ("page", "inline") else levels[n] if n < len(levels) else ""
            if mode in ("page", "inline"):
                out.append("\\rubrique" + mode + "{")
            else:
                kids = body[idx + 1].children
                plain = [k for k in kids if k.type != "footnote_ref"]
                short = "" if len(plain) == len(kids) else "[{" + _inline(plain, {}).strip() + "}]"  # titre sans note pour la table des matières
                bare = idx and body[idx - 1].type == "html_block" and body[idx - 1].content.strip() == "<!-- sans numéro -->"  # cf. build.typed_numbers
                out.append(("\\sansnumero" if bare else "") + "\\" + (levels[n] if n < len(levels) else "paragraph") + short + "{")
                level = levels[n] if n < len(levels) else ""
                if heads is not None and level in ("chapter", "section"):
                    title = body[idx + 1].content.strip()
                    heads["found"].append(title)
                    alt = heads.get("short", {}).get(title)
                    text = _inline(plain, {}).strip() if alt is None else escape(alt)
                    mark = f"\\courant{level}{{{len(heads['found'])}}}{{{text}}}\n"
        elif t.type == "heading_close":
            out.append("}" + ("\\finsansnumero" if bare else "") + "\n" + (mark or "") + "\n")
            bare = False
            mark = None
            opens = opening and heading == "chapter"
        elif t.type == "inline":
            kids = t.children
            if figures is not None and body[idx - 1].type == "paragraph_open" and (img := _lone_image(kids)):
                out.append(_image(img, figures, block=True))
                continue
            if harmonize and body[idx - 1].type in ("th_open", "td_open") and row <= head:  # en-tête : gras droit, majuscule initiale
                kids = [k for k in kids if k.type not in ("em_open", "em_close")]
                first = next((k for k in kids if k.type == "text" and k.content.strip()), None)
                if first:
                    first.content = head_case(first.content)
            para = body[idx - 1].type == "paragraph_open"
            text = _inline(kids, notes, figures if para else None, margin_notes if para and not caption else 0)
            if opens and body[idx - 1].type == "paragraph_open":
                opens = False
                text = re.sub(r"^([^\W\d_])([\w’'-]*)", r"\\ouverture{\1}{\2}", text, count=1)
            if body[idx - 1].type in ("th_open", "td_open"):  # « 1 247 » ne se coupe pas dans une colonne étroite
                text = _THOUSANDS.sub(" ", text)
            if id(t) in quote_ends:  # première / dernière ligne d'une citation : « » si absents
                first, last = quote_ends[id(t)]
                raw = t.content.strip()
                if first and not raw.startswith("«"):
                    text = "«\u00a0" + text
                if last and not raw.rstrip(".,;:!?…").endswith("»"):  # « … ». est déjà fermée
                    text += "\u00a0»"
            out.append(text)
        elif t.type == "table_open":
            h = idx and body[idx - 1].type == "html_block" and TABLE_HEAD.fullmatch(body[idx - 1].content.strip())
            (head, original, ratios), rows, repeat, row = table_head(h or None), [], True, 0
            harmonize = tables["header"] == "harmonized" and not original
            for u in body[idx:next(k for k in range(idx, len(body)) if body[k].type == "table_close")]:
                if u.type == "tr_open":
                    rows.append([])
                elif u.type == "inline":
                    rows[-1].append(u.content.strip())
                    repeat &= len(rows) > head or not any(k.type == "footnote_ref" for k in u.children)  # sinon la note serait répétée
            opening, widths, crowded = _table_open(rows, head, tables["width"] == "natural", tables["numbers_right"],
                                                    len(re.sub(r"\\[a-z]+|[{}]", "", pending)),  # titre sans ses commandes LaTeX
                                                    tables.get("line", LINE), tables.get("head_scale", 1.0), ratios)
            if pending:  # répété avec l'en-tête en haut de chaque page du tableau
                n, spec = len(widths), _col(0, len(widths), widths, r"\centering", cell=True)
                opening = (opening[:-len("\\hline\n")] + f"\\multicolumn{{{n}}}{{{spec}}}{{\\bfseries {pending}}}"
                           + "\\tabularnewline\n\\hline\n")
                pending = ""
            out.append(opening)
        elif t.type == "tr_open":
            row, col = row + 1, 0
        elif t.type in ("th_open", "td_open"):
            if body[idx + 1].content.strip() == MERGED:  # déjà couverte par la cellule de gauche
                skip.update((idx + 1, idx + 2))
                continue
            k = 1
            while idx + 3 * k + 1 < len(body) and body[idx + 3 * k].type == t.type and body[idx + 3 * k + 1].content.strip() == MERGED:
                k += 1
            bold, center = row <= head, r"\centering"  # en-tête et cellules fusionnées : centrés
            multi = k > 1 or bold
            out.append(("" if col == 0 else " & ") + (f"\\multicolumn{{{k}}}{{{_col(col, k, widths, center, cell=True)}}}{{" if multi else "")
                       + (("{\\tableheadstyle\\bfseries " if crowded else "\\textbf{") if bold else ""))
            # en-tête réduit : \par dans son groupe, sinon son interligne (plus petit) ne s'applique pas
            cell_end, col = ("\\par}" if bold and crowded else "}" * bold) + "}" * multi, col + k
        elif t.type in ("th_close", "td_close"):
            out.append(cell_end)
        elif t.type == "tr_close":  # l'en-tête est répété en haut de chaque page
            out.append("\\tabularnewline\n" + ("\\hline" + ("\\endhead" if repeat else "") + "\n" if row == head else ""))
        elif t.type == "table_close":
            out.append("\\hline\n\\end{longtable}}\n\n")
        elif (t.type == "paragraph_close" and depth and body[idx + 1].type != "list_item_close"
              and (kids := [k.type for k in body[idx - 1].children if k.type != "text" or k.content.strip()])
              and kids[0] == "strong_open" and kids[-1] == "strong_close"
              and kids.count("strong_open") == 1):
            out.append("\n\n\\nopagebreak\n")  # titre en gras d'un élément de liste : jamais seul en bas de page
        elif t.type == "fence":
            out.append("\\begin{verbatim}\n" + t.content + "\\end{verbatim}\n\n")
        elif t.type in _SIMPLE:
            out.append(_SIMPLE[t.type])
    return "".join(out).replace(EM_OPEN, r"\emph{").replace(EM_CLOSE, "}").replace(NOINDENT, r"\noindent ")
