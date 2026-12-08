""".rtf (export Word) -> Markdown, sans LLM ni pandoc.

Titres = styles « Titre n » / « Heading n » du document ; notes de bas de page natives -> `[^n]` + définitions ; tableaux (\\cell, \\row) -> tableaux.
Tout ce qui précède le premier titre est ignoré (page de titre). Une image (\\pict) devient un repère « image ou équation absente »,
avec son original si elle est en PNG ou JPEG (Word joint aussi une copie .wmf, ignorée). Usage : python tools/rtf2md.py in.rtf texte.md
"""
import re
import sys

from .odt import convert_native, is_table, keep_image

SKIP = {"fonttbl", "colortbl", "stylesheet", "info", "listtable", "listoverridetable", "pgdsctbl", "rsidtbl",
        "header", "footer", "headerl", "headerr", "headerf", "footerl", "footerr", "footerf", "pn", "listtext",
        "nonshppict", "fldinst", "generator", "revtbl", "latentstyles", "themedata", "colorschememapping",
        "datastore", "xmlnstbl", "mmathPr"}
CHARS = {"tab": " ", "line": " ", "emdash": "—", "endash": "–", "lquote": "‘", "rquote": "’", "ldblquote": "“",
         "rdblquote": "”", "bullet": "•", "emspace": " ", "enspace": " "}
BLIPS = {"pngblip": "png", "jpegblip": "jpg"}  # autres formats (wmetafile, emfblip…) : non affichables par un navigateur
TOKEN = re.compile(r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|([^\\{}]+)")


def heading_levels(rtf: str) -> dict[int, int]:
    """{numéro de style \\sN : niveau} lu dans la feuille de styles (« Titre 1 », « heading 2 »…)."""
    start = rtf.find("\\stylesheet")
    sheet = rtf[start:rtf.find("\\listtable", start) if "\\listtable" in rtf else start + 60000]
    levels = {}
    for chunk in re.split(r"\}\{\s*(?=\\s\d)", sheet):  # une définition de style par morceau
        m = re.match(r"\\s(\d+)", chunk)
        n = re.search(r"[ \d](?:Titre|heading) (\d);", chunk)  # le nom du style termine la définition
        if m and n:
            levels[int(m.group(1))] = int(n.group(1))
    return levels


def parse(rtf: str, images=None):
    """(paragraphes, notes) ; `images` (dictionnaire, facultatif) reçoit les originaux des images ({"originaux/<nom>": octets})."""
    levels = heading_levels(rtf)
    paras, notes = [], []
    cur, style = [], None  # paragraphe courant (liste de morceaux) et son style
    stack = []  # un élément par groupe ouvert : (skip, note|None, uc, pict|None)
    skip, note, uc, skip_next = False, None, 1, 0
    pict = None  # image en cours de lecture : {"depth": profondeur de son groupe, "hex": [...], "ext": format}
    count = 0
    first_destination = False
    # tableaux : alinéas de la case en cours, cases de la ligne en cours, lignes du tableau en cours ; \intbl = alinéa dans une case
    # shortcut: tableau dans une case (\nestcell) et cases fusionnées (\clmgf) non reconnus : texte gardé dans la case ; à revoir si un livre en a
    cell, row, table, intbl = [], [], [], False
    clean = lambda parts: re.sub(r"\s+", " ", "".join(parts).replace("\xa0", "\x00")).replace("\x00", "\xa0").strip()

    def close_table():  # tableau fini : un paragraphe « \x04 » (cf. odt.table_para) ; un cadre d'une case reste du texte
        nonlocal table
        if row:
            table.append(row[:])
            row.clear()
        if is_table(table):
            paras.append("\x04" + "\x05".join("\x06".join(r) for r in table))
        else:
            paras.extend(q for r in table for c in r for q in c.split("\x07") if q)
        table = []
    for m in TOKEN.finditer(rtf):
        word, num, hexa, sym, brace, text = m.groups()
        if brace == "{":
            stack.append((skip, note, uc, pict))
            first_destination = True
            continue
        if brace == "}":
            if note is not None and stack and stack[-1][1] is None:  # fin d'un groupe de note
                notes.append(re.sub(r"\s+", " ", "".join(note)).strip())
                cur.append(f"[^{len(notes)}]")
            if pict is not None and stack and stack[-1][3] is None:  # fin d'une image : repère à sa place
                count += 1
                try:
                    data = bytes.fromhex(re.sub(r"\s+", "", "".join(pict["hex"])))
                except ValueError:
                    data = b""
                name = f"rtf-image-{count}.{pict['ext'] if data else 'x'}"
                (note if note is not None else cur).append(" " + keep_image(images, name, data) + " ")
            skip, note, uc, pict = stack.pop() if stack else (False, None, 1, None)
            first_destination = False
            continue
        if text is not None:
            if pict is not None:  # données hexadécimales de l'image (pas celles de ses sous-groupes)
                if len(stack) == pict["depth"] and not skip:
                    pict["hex"].append(text)
                continue
            if skip:
                continue
            if skip_next:  # caractère de remplacement après \uN
                text, skip_next = text[skip_next:], max(0, skip_next - len(text))
            (note if note is not None else cur).append(text.replace("\r", "").replace("\n", ""))
            first_destination = False
            continue
        if sym is not None:
            if sym == "*" and first_destination:
                skip = True
            elif sym == "~" and not skip:
                (note if note is not None else cur).append(" ")
            elif sym == "_" and not skip:
                (note if note is not None else cur).append("‑")
            elif sym in "{}\\" and not skip:
                (note if note is not None else cur).append(sym)
            continue
        if hexa is not None:
            if skip_next:  # « \u233\'e9 » : \'e9 est le remplaçant de \u233 pour les vieux lecteurs, déjà écrit
                skip_next -= 1
            elif not skip:
                (note if note is not None else cur).append(bytes([int(hexa, 16)]).decode("cp1252", "replace"))
            first_destination = False
            continue
        # mot de contrôle
        if pict is not None:
            pict["ext"] = BLIPS.get(word, pict["ext"])
            first_destination = False
            continue
        if first_destination and word == "pict" and not skip:
            pict = {"depth": len(stack), "hex": [], "ext": "wmf"}
        elif first_destination and word == "shppict":  # {\*\shppict{\pict…}} : l'image elle-même, à lire malgré « \* »
            skip = stack[-1][0] if stack else False
        elif first_destination and word in SKIP:
            skip = True
        elif word == "footnote" and not skip:
            note = []
        elif skip:
            pass
        elif word == "uc":
            uc = int(num or 1)
        elif word == "u":
            n = int(num)
            (note if note is not None else cur).append(chr(n + 65536 if n < 0 else n))
            skip_next = uc
        elif word in CHARS:
            (note if note is not None else cur).append(CHARS[word])
        elif word == "pard":
            style, intbl = None, False
        elif word == "intbl":
            intbl = True
        elif word == "s" and num is not None and note is None:
            style = int(num)
        elif word == "cell" and note is None:
            cell += [clean(cur)] if clean(cur) else []
            row.append("\x07".join(cell))
            cell, cur = [], []
        elif word == "row" and note is None:
            table.append(row[:])
            row.clear()
        elif word in ("par", "sect") and note is None:
            text_ = clean(cur)
            if intbl and word == "par":  # alinéa dans une case
                cell += [text_] if text_ else []
            else:
                if table or row:
                    close_table()
                if text_:
                    lvl = levels.get(style)
                    paras.append(f"\x01{lvl} {text_}" if lvl else text_)
            cur = []
        elif word == "par" and note is not None:
            note.append(" ")
        first_destination = False
    if table or row:
        close_table()
    return paras, notes


if __name__ == "__main__":
    rtf = open(sys.argv[1], encoding="latin-1").read()
    paras, notes = parse(rtf)
    md, stats = convert_native(paras)
    if notes:
        from .odt import md_escape
        md += "\n" + "\n".join(f"[^{i}]: {md_escape(t)}" for i, t in enumerate(notes, 1)) + "\n"
        stats["notes"] = len(notes)
    open(sys.argv[2], "w", encoding="utf8").write(md)
    print(stats)
