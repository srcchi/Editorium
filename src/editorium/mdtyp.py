"""Markdown -> Typst (sous-ensemble : titres, paragraphes, emphase, listes, citations, code, filets, notes `[^1]`)."""
import json
import math
import re

from markdown_it import MarkdownIt
from mdit_py_plugins.footnote import footnote_plugin

from .importers.odt import MERGED, TABLE_HEAD, TABLE_TITLE, table_head
from .rubriques import key

_LEVELS = ("chapter", "section", "subsection", "subsubsection")
_PARTS = ("part",) + _LEVELS  # top_level: part -> # = partie, ## = chapitre…

# Espaces françaises (Typst ne les pose pas) : fine insécable devant ; ! ?, insécable devant : et à l'intérieur des « ».
_HIGH = re.compile(r"(?<=[\w)\]»”’%…])[ \u00a0\u202f]*([;!?]+)(?=[\s)\]»”’…,.]|$)|[ \u00a0\u202f]+([;!?]+)")
_COLON = re.compile(r"(?<=[\w)\]»”’%…])[ \u00a0\u202f]*:(?=[\s«“]|$)|[ \u00a0\u202f]+:(?=\s|$)")


def typo(text: str, after: bool = False) -> str:
    """Espaces et apostrophes de l'usage français. `after` : le texte suit un mot de la même ligne (« *mot*; »)."""
    if after:
        text = "x" + text
    text = text.replace("'", "’").replace("---", "—").replace("--", "–")
    text = _HIGH.sub(lambda m: "\u202f" + (m[1] or m[2]), text)
    text = _COLON.sub("\u00a0:", text)
    text = re.sub(r"«[ \u00a0\u202f]*(?=\S|$)", "«\u00a0", text)
    text = re.sub(r"[ \u00a0\u202f]*»", "\u00a0»", text)
    return text[1:] if after else text


def escape(text: str) -> str:
    """Texte brut -> balisage Typst qui l'imprime tel quel."""
    text = re.sub(r"([\\#$*_@<>`~\[\]/=+\-\"'])", r"\\\1", text)
    return re.sub(r"(?<=\d)\.(?=\s|$)|\.(?=\.)", r"\\.", text)  # « 1. » en début de ligne serait une liste, « ... » un seul signe


def text_typ(text: str) -> str:
    return escape(typo(text))


def _str(text: str) -> str:
    """Chaîne Typst."""
    return json.dumps(re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text), ensure_ascii=False)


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
    d'origine), sinon sa taille naturelle (build) ; le gabarit borne une figure à la largeur du texte et à `images.max_height`."""
    src = tok.attrs.get("src", "")
    info = figs["files"].get(src)
    if not info:
        return f"#imageabsente({_str(src)});"
    size = _SIZE.search(str(tok.attrs.get("title") or ""))
    w = float(size[1].replace(",", ".")) if size else info["w_cm"]
    if not block:  # signe ou petit dessin dans la ligne : jamais plus haut que deux lignes
        return f"#signe({_str(info['file'])}, {w:.2f}cm);"
    return f"#illustration({_str(info['file'])}, {w:.2f}cm)[{_inline(tok.children or [], {}).strip()}]\n"


def _lone_image(kids):
    """L'image d'un paragraphe qui ne contient qu'elle (à quelques espaces près), sinon None."""
    imgs = [k for k in kids if k.type == "image"]
    rest = [k for k in kids if k.type not in ("image", "softbreak") and not (k.type == "text" and not k.content.strip())]
    return imgs[0] if len(imgs) == 1 and not rest else None


# Fraction à barre, écrite {numérateur//dénominateur} (dans le Typst déjà échappé : `\/\/`) ; sans accolade dedans
# (la plus intérieure d'abord, les fractions emboîtées se font ensuite autour).
_FRACTION = re.compile(r"\{((?:(?![{}]|\\/\\/).)+)\\/\\/((?:(?![{}]|\\/\\/).)+)\}", re.S)


def _fractions(typ: str) -> str:
    def one(m):  # une italique ou un gras à cheval sur la barre ({*a//b*}) : laissé tel quel, visible à la relecture
        bare = re.sub(r"\\.", "", m[1])
        return m[0].replace("{", "\x01").replace("}", "\x02") if bare.count("[") != bare.count("]") else f"#barre[{m[1].strip()}][{m[2].strip()}];"
    while (new := _FRACTION.sub(one, typ)) != typ:
        typ = new
    return typ.replace("\x01", "{").replace("\x02", "}")


def _inline(tokens, notes: dict, figs: dict | None = None, margin: int = 0) -> str:
    """Chaque appel de fonction finit par « ; » : sans lui, une parenthèse ou un point qui suit serait lu comme du code."""
    out = []
    for t in tokens:
        if t.type == "text":
            before = out[-1][-1:] if out else ""
            out.append(escape(typo(t.content, bool(before) and not before.isspace())))
        elif t.type == "softbreak":
            out.append("\n")
        elif t.type == "hardbreak":
            out.append(" \\\n")
        elif t.type == "em_open":
            out.append("#emph[")
        elif t.type == "strong_open":
            out.append("#strong[")
        elif t.type in ("em_close", "strong_close"):
            out.append("];")
        elif t.type == "footnote_ref":  # appel de note -> texte de la définition
            out.append(("#notemarge[" if len(notes[t.meta["id"]]) <= margin else "#note[") + notes[t.meta["id"]] + "];")
        elif t.type == "code_inline":
            out.append(f"#raw({_str(t.content)});")  # pas de fraction dans du code
        elif t.type == "html_inline" and t.content.startswith("<br"):  # plusieurs alinéas dans une cellule de tableau
            out.append(" \\\n")
        elif t.type == "image" and figs is not None:
            out.append(_image(t, figs, block=False))
        # shortcut: liens ignorés (texte du lien conservé) ; images ignorées hors du texte courant (titres, tableaux)
    return _fractions("".join(out))


_SIMPLE = {"paragraph_close": "\n\n", "list_item_close": "]\n", "blockquote_open": "#citation[\n",
           "blockquote_close": "]\n\n", "hr": "#separateur\n\n"}  # séparateur de scène : défini par la charte (scene_break)


def number(n: int, style: str) -> str:
    """Numéro écrit : arabic (1) | Roman (I) | roman (i) | Alph (A) | alph (a)."""
    if style == "arabic":
        return str(n)
    if style.lower() == "alph":
        s = ""
        while n > 0:
            n, r = divmod(n - 1, 26)
            s = chr(97 + r) + s
    else:
        s = ""
        for v, r in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
            s += r * (n // v)
            n %= v
    return s.upper() if style[0].isupper() else s


# Étiquettes des listes numérotées : `1.` `1)` `a)` `A.` `i)` `I.`…
_LABELS = {"1": "arabic", "a": "alph", "A": "Alph", "i": "roman", "I": "Roman"}
_ORDINALS = ("Première", "Deuxième", "Troisième", "Quatrième", "Cinquième", "Sixième", "Septième", "Huitième", "Neuvième", "Dixième",
             "Onzième", "Douzième", "Treizième", "Quatorzième", "Quinzième", "Seizième", "Dix-septième", "Dix-huitième", "Dix-neuvième", "Vingtième")


def _heading_number(level: str, numbers: dict) -> str:
    """Numéro du prochain titre de ce niveau (vide si la charte ne le numérote pas) ; `numbers["count"]` avance, les niveaux plus profonds
    repartent à 1, sauf les chapitres, qui se suivent d'une partie à l'autre."""
    count, k = numbers["count"], _PARTS.index(level)
    if k > numbers["depth"]:
        return ""
    count[level] = count.get(level, 0) + 1
    for l in _PARTS[max(k, 1) + 1:] if k else ():
        count[l] = 0
    if level == "part":
        n = count[level]
        return (_ORDINALS[n - 1] if n <= len(_ORDINALS) else f"{n}e") + " partie"
    return number(count[level], (numbers["styles"].get(level) or {}).get("style", "arabic"))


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
EM_OPEN, EM_CLOSE, NOINDENT = "", "", ""  # repères internes, remplacés en Typst (#emph[ ] #sansalinea) ou en HTML
LINE_CHARS = 70  # shortcut: signes par ligne estimés (11 pt, A5) pour « plus de N lignes » ; à mesurer si une charte s'en écarte beaucoup
_STRAIGHT_OPEN = re.compile(r"(^|[\s(\[—–'’])\"")
_AFTER = re.compile(r"(?:[.,;:!?…]|\s*\[\^[^\]]+\])*")  # ponctuation et appels de note qui suivent la citation la suivent en bloc


def french_quotes(line: str) -> str:
    """“ ” et " deviennent « » (l'espace intérieure est réglée par `typo`) ; dans une citation déjà ouverte, “ ” restent des guillemets intérieurs.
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


def _columns(cells: list, head: int = 1, natural: bool = False, numbers_right: bool = False, title: int = 0,
                line: float = LINE, head_scale: float = 1.0, ratios: list | None = None) -> tuple[list, list, bool]:
    """Colonnes d'un tableau (parts de la largeur du texte), proportionnées à leur contenu. `cells` : lignes de textes. `natural` : un tableau dont le contenu tient
    sur une ligne de texte garde sa largeur utile (centré) ; sinon, ou sans `natural`, il prend toute la largeur. `numbers_right` : colonnes
    de chiffres à droite. `head_scale` : corps de l'en-tête (× corps du tableau) quand les mots les plus longs ne tiennent pas
    dans la ligne (tableau trop large : sinon des mots coupés dans l'en-tête). Renvoie (part de chaque colonne,
    colonnes alignées à droite, en-tête réduit). `ratios` : parts des colonnes dans le document d'origine (largeur totale inchangée)."""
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
    return widths, right, crowded


def head_case(text: str) -> str:
    """Majuscule initiale d'une case d'en-tête. Un premier mot de 3 lettres au plus (« km », « en », « hab ») est laissé tel quel."""
    # shortcut: la règle des 3 lettres protège les unités mais laisse « par », « les » en minuscule ; à revoir avec une liste si ça gêne
    m = re.search(r"[^\W\d_]+", text)
    return text[:m.start()] + text[m.start()].upper() + text[m.start() + 1:] if m and len(m[0]) > 3 else text


def md_to_typ(source: str, top_level: str = "chapter", guillemets: bool = False, rubrics: dict | None = None, tables: dict | None = None,
              figures: dict | None = None, heads: dict | None = None, opening: str = "none", numbers: dict | None = None, margin_notes: int = 0) -> str:
    """Corps Typst : appels aux fonctions du gabarit (templates/modele.typ).
    `guillemets` : entoure les citations (blocs `>`) de « » quand elles n'en ont pas déjà.
    `rubrics` : {titre normalisé : mode} ; un titre en mode `page` ou `inline` devient une rubrique (voir rubriques.py).
    `tables` : réglages `tables:` de la charte (largeur, chiffres à droite, en-tête harmonisé ; ceux de styles/defaut.yaml si absent),
    et `line` : signes d'une ligne de tableau (build.table_line ; LINE si absent).
    `figures` : {"files": {chemin du Markdown : {"file": fichier copié, "w_cm": largeur naturelle}}} (build) ; sans lui, les images sont ignorées.
    `heads` : titres courants, {"short": {titre: forme courte ou ""}, "found": [titres déjà vus], "texts": [texte Typst de chacun]} (partagé
    entre les fichiers) : chaque chapitre ou section reçoit un rang (de 1) ; le gabarit imprime son texte en haut des pages.
    `opening` : le premier mot du premier paragraphe d'un chapitre devient `#ouverture[initiale][suite du mot]` (smallcaps), ou tout le
    paragraphe `#lettrine[initiale][suite du mot][suite]` ; un paragraphe qui ne commence pas par une lettre (guillemet, italique…) reste tel quel.
    `margin_notes` : une note d'au plus ce nombre de signes, appelée dans un paragraphe, va dans la marge ; les autres (longues, ou appelées
    dans un titre ou un tableau) restent en bas de page. 0 : toutes en bas.
    `numbers` : {"depth": dernier niveau numéroté (rang dans _PARTS, -1 aucun), "styles": `numbers:` de la charte, "count": {}} (partagé)."""
    rubrics = rubrics or {}
    numbers = numbers or {"depth": -1, "styles": {}, "count": {}}
    tables = {"width": "natural", "numbers_right": True, "header": "harmonized"} | (tables or {})
    caption = harmonize = False  # caption : le paragraphe suivant est le titre d'un tableau (TABLE_TITLE)
    row = head = cap_start = col = 0
    pending = ""  # titre du tableau qui suit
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
    notes = {k: "\n\n".join(v) for k, v in notes.items()}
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
                out.append(f"#titretableau[{text}]\n\n")
        elif t.type in ("bullet_list_open", "ordered_list_open"):
            depth += 1
            if t.type == "bullet_list_open":
                stack.append(None)
            else:
                kind, sep = style or ("1", t.markup if t.markup in ".)" else ".")
                stack.append([int(dict(t.attrs).get("start", 1)) if t.attrs else 1, _LABELS[kind], sep])
            style = None
            out.append("#liste[\n")
        elif t.type == "list_item_open":
            if stack[-1]:
                n, kind, sep = stack[-1]
                stack[-1][0] += 1
                out.append(f"#element({_str(number(n, kind) + sep)})[")
            else:
                out.append("#element(puce)[")
        elif t.type in ("bullet_list_close", "ordered_list_close"):
            depth -= 1
            stack.pop()
            out.append("]\n\n" if depth == 0 else "]\n")
        elif t.type == "heading_open":
            n = int(t.tag[1:]) - 1
            mode = rubrics.get(key(body[idx + 1].content))
            if flush and n + 1 <= flush:  # la rubrique « page » occupe sa page ; ses propres sous-titres (niveau plus profond) en font partie
                out.append("#saut(false)\n")
                flush = 0
            if mode == "page":
                flush = n + 1
            heading = "" if mode in ("page", "inline") else levels[n] if n < len(levels) else ""
            if mode in ("page", "inline"):
                out.append(f"#rubrique{mode}[")
            else:
                kids = body[idx + 1].children
                plain = [k for k in kids if k.type != "footnote_ref"]
                level = levels[n] if n < len(levels) else "paragraph"
                args = [f'"{level}"']
                bare = idx and body[idx - 1].type == "html_block" and body[idx - 1].content.strip() == "<!-- sans numéro -->"  # cf. build.typed_numbers
                if level != "paragraph" and not bare and (num := _heading_number(level, numbers)):
                    args.append(f"num: {_str(num)}")
                if len(plain) != len(kids):  # titre sans note pour la table des matières et les signets
                    args.append(f"sans: [{_inline(plain, {}).strip()}]")
                if heads is not None and level in ("chapter", "section"):
                    title = body[idx + 1].content.strip()
                    heads["found"].append(title)
                    alt = heads.get("short", {}).get(title)
                    text = _inline(plain, {}).strip() if alt is None else text_typ(alt)
                    # point final retiré, usage des titres courants (« Conséquences. » -> « Conséquences » ; « ? » et « ! » gardés)
                    heads.setdefault("texts", []).append(re.sub(r"[\s\u00a0\u202f]*(?<!\\)(?:\\\.|[.:;])$", "", text) if text[-2:] != "];" else text)
                    args.append(f"rang: {len(heads['found'])}")
                out.append(f"#titre({', '.join(args)})[")
        elif t.type == "heading_close":
            out.append("]\n\n")
            opens = opening != "none" and heading == "chapter"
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
            if opens and para:
                opens = False
                text = (re.sub(r"^([^\W\d_])([\w’]*)(.*)$", r"#lettrine[\1][\2][\3]", text, count=1, flags=re.S) if opening == "lettrine"
                        else re.sub(r"^([^\W\d_])([\w’]*)", r"#ouverture[\1][\2];", text, count=1))
            if body[idx - 1].type in ("th_open", "td_open"):  # « 1 247 » ne se coupe pas dans une colonne étroite
                text = _THOUSANDS.sub("\u00a0", text)
            if id(t) in quote_ends:  # première / dernière ligne d'une citation : « » si absents
                first, last = quote_ends[id(t)]
                raw = t.content.strip()
                if first and not raw.startswith("«"):
                    text = "«\u00a0" + text
                if last and not re.sub(r"\[\^[^\]]+\]", "", raw).rstrip(".,;:!?… ").endswith("»"):  # « … ». est déjà fermée
                    text += "\u00a0»"
            if text.startswith(NOINDENT):  # suite d'un paragraphe après une citation en retrait
                text = f"#sansalinea[{text[len(NOINDENT):]}]"
            if (para and depth and body[idx + 2].type != "list_item_close"
                    and (types := [k.type for k in kids if k.type != "text" or k.content.strip()])
                    and types[0] == "strong_open" and types[-1] == "strong_close" and types.count("strong_open") == 1):
                text = f"#solidaire[{text}]"  # titre en gras d'un élément de liste : jamais seul en bas de page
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
            widths, right, crowded = _columns(rows, head, tables["width"] == "natural", tables["numbers_right"],
                                              len(re.sub(r"#\w+|\\|[\[\];]", "", pending)),  # titre sans son balisage
                                              tables.get("line", LINE), tables.get("head_scale", 1.0), ratios)
            side = ", ".join("right" if r else "left" for r in right)
            # en-tête (et titre du tableau) répété en haut de chaque page
            out.append(f"#tableau(({', '.join(f'{w * 100:.2f}%' for w in widths)},), ({side},), reduit: {str(crowded).lower()}, "
                       + f"repete: {str(repeat).lower()}, " + (f"titre: [{pending}], " if pending else "") + "(\n")
            pending = ""
            if not head:
                out.append("), (\n")
        elif t.type == "tr_open":
            row, col = row + 1, 0
        elif t.type in ("th_open", "td_open"):
            if body[idx + 1].content.strip() == MERGED:  # déjà couverte par la cellule de gauche
                skip.update((idx + 1, idx + 2))
                continue
            k = 1
            while idx + 3 * k + 1 < len(body) and body[idx + 3 * k].type == t.type and body[idx + 3 * k + 1].content.strip() == MERGED:
                k += 1
            out.append((f"table.cell(colspan: {k}, align: center)" if k > 1 else "") + "[")
            col += k
        elif t.type in ("th_close", "td_close"):
            out.append("], ")
        elif t.type == "tr_close":
            out.append("\n" + ("), (\n" if row == head else ""))
        elif t.type == "table_close":
            out.append("))\n\n")
        elif t.type == "fence":
            out.append(f"#raw(block: true, {_str(t.content.rstrip())})\n\n")
        elif t.type in _SIMPLE:
            out.append(_SIMPLE[t.type])
    return "".join(out).replace(EM_OPEN, "#emph[").replace(EM_CLOSE, "];").replace(NOINDENT, "")
