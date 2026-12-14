""".docx -> Markdown, sans LLM.

Titres = styles « Heading n » (# x n) ; italique/gras conservés ; notes de bas de page -> `[^n]` ; listes (puces,
1. 1) a) A. i) I.) -> listes Markdown (directive `<!-- liste: a) -->` pour les types sans équivalent Markdown) ;
paragraphes en retrait et en italique -> citations `>`. tableaux -> tableaux Markdown. Ignorés : cadres d'une cellule (couverture), table des matières intégrée (bloc <w:sdt>) avec
son titre, page de garde Word (signalée). Les paragraphes SANS style de titre mais centrés en forme directe, courts et en
gras (« Préface », « Biographie… ») sont promus titres et SIGNALÉS (heuristique, à relire) : niveau 2, ou un niveau sous
le dernier titre s'il est de niveau >= 3.
"""
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile

from .odt import MERGED, MISSING, MISSING_RE, is_table, keep_image, missing, table_md

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PICS = ("{http://schemas.openxmlformats.org/drawingml/2006/main}blip", "{urn:schemas-microsoft-com:vml}imagedata")
EXTENT = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent"  # taille d'un dessin (cx : largeur en EMU)


def _on(el) -> bool:
    """Propriété booléenne Word (<w:i/>, <w:i w:val="0"/>)."""
    return el is not None and el.get(W + "val", "1") not in ("0", "false", "off")


def _numbering(z) -> dict:
    """{numId: {ilvl: (numFmt, lvlText)}} lu dans numbering.xml."""
    if "word/numbering.xml" not in z.namelist():
        return {}
    root = ET.fromstring(z.read("word/numbering.xml"))
    def fmt(l):
        f, t = l.find(W + "numFmt"), l.find(W + "lvlText")
        return (f.get(W + "val") if f is not None else "", t.get(W + "val") if t is not None else "")

    abstract = {a.get(W + "abstractNumId"): {l.get(W + "ilvl"): fmt(l) for l in a.iter(W + "lvl")}
                for a in root.iter(W + "abstractNum")}
    return {n.get(W + "numId"): abstract.get(n.find(W + "abstractNumId").get(W + "val"), {}) for n in root.iter(W + "num")}


def _esc(text: str) -> str:
    return re.sub(r"([\\*_`]|<(?=[A-Za-z/!?]|$))", r"\\\1", text)  # « < » : sinon lu comme une balise HTML, et perdu


SUP = dict(zip("0123456789+-−=()ni", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ⁿⁱ"))
SUB = dict(zip("0123456789+-−=()", "₀₁₂₃₄₅₆₇₈₉₊₋₋₌₍₎"))


def omml(e) -> str:
    """Équation Word (m:oMath) en texte : {a+b//c} (fraction à barre), x², x^(a+b), √(x), ∑ᵢ… Une proposition, vérifiée à la relecture :
    accents, matrices et alignements ne sont pas rendus (leur texte seul)."""
    tag = e.tag[len(M):] if e.tag.startswith(M) else ""
    part = lambda name: omml(e.find(M + name)) if e.find(M + name) is not None else ""
    wrap = lambda s: s if len(s) <= 1 or re.fullmatch(r"\w+", s) else f"({s})"
    script = lambda s, table, mark: "".join(table[c] for c in s) if s and all(c in table for c in s) else (mark + wrap(s) if s else "")
    prop = lambda pr, name, default: (lambda x: default if x is None else x.get(M + "val", default))(e.find(f"{M}{pr}/{M}{name}"))  # ses propriétés, pas celles d'un enfant
    if tag == "t":
        return e.text or ""
    if tag == "f":
        if prop("fPr", "type", "bar") in ("lin", "skw"):  # écrite en ligne dans Word
            return f"{wrap(part('num'))}/{wrap(part('den'))}"
        return f"{{{part('num')}//{part('den')}}}"
    if tag in ("sSup", "sSub", "sSubSup"):
        return part("e") + script(part("sub"), SUB, "_") + script(part("sup"), SUP, "^")
    if tag == "rad":
        deg = part("deg")
        return ("√" if not deg else "∛" if deg == "3" else script(deg, SUP, "^") + "√") + wrap(part("e"))
    if tag == "nary":
        return prop("naryPr", "chr", "∫") + script(part("sub"), SUB, "_") + script(part("sup"), SUP, "^") + part("e")
    if tag == "d":
        return prop("dPr", "begChr", "(") + prop("dPr", "sepChr", "|").join(omml(x) for x in e.findall(M + "e")) + prop("dPr", "endChr", ")")
    if tag.endswith("Pr"):  # propriétés (taille, style…) : pas de texte
        return ""
    return "".join(omml(c) for c in e)


def _segments(p, notes, footnotes, pic=None):
    """[(texte, italique, gras)] d'un paragraphe ; les appels de note deviennent `[^n]` (texte brut, non échappé).
    `pic(identifiant)` donne le repère d'une image perdue (avec son original) ; sans `pic`, repère sans image. Une équation Word
    laisse un repère À SA PLACE, avec son texte linéaire proposé (la relecture le montre dans le champ de la question)."""
    segs = []
    math = {r for o in p.iter(M + "oMath") for r in o.iter(W + "r")}
    for r in p.iter():
        if r.tag == M + "oMath":
            segs.append((" " + missing(text=omml(r)), False, False))
            continue
        if r.tag != W + "r" or r in math:
            continue
        rpr = r.find(W + "rPr")
        it = _on(rpr.find(W + "i")) if rpr is not None else False
        bd = _on(rpr.find(W + "b")) if rpr is not None else False
        out = []
        for c in r:
            if c.tag == W + "t":
                out.append(_esc(c.text or ""))
            elif c.tag in (W + "tab", W + "br"):
                out.append(" ")
            elif c.tag == W + "noBreakHyphen":
                out.append("‑")
            elif c.tag in (W + "footnoteReference", W + "endnoteReference"):  # note de fin : comme une note de bas de page
                fid = ("fin" if c.tag == W + "endnoteReference" else "") + c.get(W + "id")
                if fid in footnotes:
                    notes.append(footnotes[fid])
                    out.append(f"[^{len(notes)}]")
        if out:
            segs.append(("".join(out), it, bd))
        if any(next(r.iter(W + t), None) is not None for t in ("drawing", "pict", "object")) and next(r.iter(W + "txbxContent"), None) is None:
            rid = next((e.get(R + "embed") or e.get(R + "id") for e in r.iter() if e.tag in PICS), None)
            ext = next(r.iter(EXTENT), None)
            cm = int(ext.get("cx")) / 360000 if ext is not None and (ext.get("cx") or "").isdigit() else None  # 360 000 EMU par cm
            segs.append((pic(rid, cm) if pic else MISSING, False, False))
    return segs


def _inline(segs, emphasis=True) -> str:
    merged = []
    for t, i, b in segs:
        if merged and merged[-1][1:] == (i, b):
            merged[-1][0] += t
        else:
            merged.append([t, i, b])
    out = []
    for t, i, b in merged:
        core = t.strip()
        if not emphasis or not core or not (i or b) or re.fullmatch(r"(\[\^\d+\])+", core):
            out.append(t)
            continue
        mark = "***" if i and b else "*" if i else "**"
        out.append(t[:len(t) - len(t.lstrip())] + mark + core + mark + t[len(t.rstrip()):])
    return re.sub(r"[ \t\n]+", " ", "".join(out).replace("\xa0", "\x00")).replace("\x00", "\xa0").strip()


_KINDS = {"decimal": "1", "lowerLetter": "a", "upperLetter": "A", "lowerRoman": "i", "upperRoman": "I"}


def _list_kind(fmt, text):
    """(type d'étiquette, délimiteur) d'une liste Word : ('-', '') puces ; ('1', ')') pour « 1) » ; ('a', '.') pour « a. »…"""
    if fmt == "bullet":
        return "-", ""
    return _KINDS.get(fmt), (")" if ")" in text else ".")


def _lead_escape(s: str) -> str:
    return re.sub(r"^(\d+)([.)])", r"\1\\\2", re.sub(r"^([#>+-])", r"\\\1", s))


TOC_HEAD = re.compile(r"^[#* ]*(table des mati[èe]res|sommaire|table of contents|contents)[ .:*]*$", re.I)


def _gallery(sdt) -> str:
    g = next(sdt.iter(W + "docPartGallery"), None)
    return g.get(W + "val", "") if g is not None else ""


def _flat(body):
    """Les blocs du document. Un contrôle de contenu Word (<w:sdt> : bibliographie, zone de formulaire…) est remplacé par son contenu, sauf
    une table des matières ou une page de garde, rendues telles quelles : `convert` les écarte."""
    before = ""
    for k in body:
        if k.tag == W + "sdt":
            fields = " ".join(i.text or "" for i in k.iter(W + "instrText"))
            if _gallery(k) in ("Table of Contents", "Cover Pages") or re.search(r"\bTOC\b", fields) or TOC_HEAD.search(before):
                yield k
            else:
                yield from _flat(k.find(W + "sdtContent") if k.find(W + "sdtContent") is not None else [])
        else:
            yield k
        before = "".join(t.text or "" for t in k.iter(W + "t")) if k.tag == W + "p" else ""


def convert(path, images=None):
    """`images` (dictionnaire, facultatif) reçoit les originaux des images perdues ({"originaux/<nom>": octets})."""
    z = zipfile.ZipFile(path)
    rels = {e.get("Id"): e.get("Target") for e in ET.fromstring(z.read("word/_rels/document.xml.rels"))} \
        if "word/_rels/document.xml.rels" in z.namelist() else {}

    def pic(rid, cm=None):  # image du document (word/media/…) ; une image liée (fichier externe) reste un repère sans image
        name = posixpath.normpath(posixpath.join("word", rels[rid])) if rels.get(rid) else ""
        return keep_image(images, name, z.read(name), cm) if name in z.namelist() else MISSING

    nums = _numbering(z)
    footnotes = {}
    for part, mark in (("word/footnotes.xml", ""), ("word/endnotes.xml", "fin")):
        for f in ET.fromstring(z.read(part)) if part in z.namelist() else []:
            if f.get(W + "type") is None:  # ni séparateur ni continuation
                footnotes[mark + f.get(W + "id")] = _inline(_segments(f, [], {}))
    body = ET.fromstring(z.read("word/document.xml")).find(W + "body")
    notes, blocks, stats, guesses = [], [], {}, []
    last = 0  # niveau du dernier titre
    counts, cur_list = {}, None  # numérotation des listes (continue comme dans Word) et liste en cours
    for k in _flat(body):
        if k.tag == W + "sdt":  # table des matières ou page de garde (cf. _flat) : retirée, ainsi que le titre de la table
            if "Cover" in _gallery(k):
                stats["page_de_garde"] = 1
            elif blocks and TOC_HEAD.search(blocks[-1][1]):
                blocks.pop()
            continue
        if k.tag == W + "tbl":
            rows = [r.findall(W + "tc") for r in k.findall(W + "tr")]
            if is_table(rows):  # un cadre d'une seule cellule (couverture) reste ignoré
                stats["tableaux"] = stats.get("tableaux", 0) + 1
                span = lambda c: int(c.find(f"{W}tcPr/{W}gridSpan").get(W + "val")) if c.find(f"{W}tcPr/{W}gridSpan") is not None else 1
                blocks.append(("p", table_md([[x for c in r for x in ["<br>".join(filter(None, (_lead_escape(_inline(_segments(p, notes, footnotes, pic)))
                                                                                                  for p in c.findall(W + "p"))))] + [MERGED] * (span(c) - 1)]
                                              for r in rows], [float(g.get(W + "w") or 0) for g in k.findall(f"{W}tblGrid/{W}gridCol")])))
                cur_list = None
            continue
        if k.tag != W + "p":
            continue
        ppr = k.find(W + "pPr")
        style = ppr.find(W + "pStyle").get(W + "val") if ppr is not None and ppr.find(W + "pStyle") is not None else ""
        segs = _segments(k, notes, footnotes, pic)
        plain = _inline(segs, emphasis=False)
        m = re.fullmatch(r"Heading(\d)", style)
        if m:
            plain = MISSING_RE.sub("", plain).strip()
            if not plain:  # titre vide = espaceur : ignoré
                stats["titres_vides_ignores"] = stats.get("titres_vides_ignores", 0) + 1
                continue
            level = min(int(m.group(1)), 6)
            stats[f"h{level}"] = stats.get(f"h{level}", 0) + 1
            last = level
            blocks.append(("h", "#" * level + " " + _lead_escape(plain)))
            continue
        if not plain:
            continue
        jc = ppr.find(W + "jc") if ppr is not None else None
        if (not style and jc is not None and jc.get(W + "val") == "center" and len(plain) <= 80
                and all(b for t, _, b in segs if t.strip())):
            level = last + 1 if last >= 3 else 2
            guesses.append(f"{plain} (niveau {level})")
            blocks.append(("g", "#" * level + " " + _lead_escape(plain)))  # `last` inchangé : les voisins restent frères
            continue
        numpr = ppr.find(f"{W}numPr") if ppr is not None else None
        kind = None
        if numpr is not None and numpr.find(W + "numId") is not None:
            nid = numpr.find(W + "numId").get(W + "val")
            lv = numpr.find(W + "ilvl").get(W + "val") if numpr.find(W + "ilvl") is not None else "0"
            kind = _list_kind(*nums.get(nid, {}).get(lv, ("", "")))
        if kind and kind[0]:
            ltype, delim = kind
            counts[(nid, lv)] = counts.get((nid, lv), 0) + 1
            if lv == "0" and (nid, ltype) != cur_list:  # début d'une liste : directive si l'étiquette n'est pas 1. / 1) / puce
                cur_list = (nid, ltype)
                if ltype not in ("-", "1"):
                    blocks.append(("dir", f"<!-- liste: {ltype}{delim} -->", nid))
            marker = "- " if ltype == "-" else f"{counts[(nid, lv)]}{delim if ltype == '1' else '.'} "
            blocks.append(("li", "    " * int(lv) + marker + _inline(segs), nid))
            continue
        cur_list = None
        left = ind.get(W + "left") if (ind := ppr.find(W + "ind") if ppr is not None else None) is not None else None
        real = [x for x in segs if x[0].strip()]
        if left and int(left) >= 500 and real and sum(len(t) for t, i, _ in real if i) >= 0.7 * sum(len(t) for t, _, _ in real):
            # citation : paragraphe en retrait, presque tout en italique -> bloc `>` ; l'italique devient celui de la citation
            # (inversé ici : un mot hors italique est une emphase, rendue droite dans une citation italique)
            blocks.append(("q", "> " + _inline([(t, not i, b) for t, i, b in segs])))
            continue
        blocks.append(("p", _lead_escape(_inline(segs))))
    out = []
    for i, (t, s, *lid) in enumerate(blocks):
        before, same = (blocks[i - 1][0], blocks[i - 1][2:] == tuple(lid)) if i else ("", False)
        sep = "\n" if t == "li" and before in ("li", "dir") and same else "\n>\n" if t == "q" and before == "q" else "\n\n"
        out.append(sep + s if out else s)
    md = "".join(out) + "\n"
    if notes:
        md += "\n" + "\n".join(f"[^{i}]: {t}" for i, t in enumerate(notes, 1)) + "\n"
        stats["notes"] = len(notes)
    return md, stats, guesses
