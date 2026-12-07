""".rtf (export Word) -> Markdown, sans LLM ni pandoc.

Titres = styles « Titre n » / « Heading n » du document ; notes de bas de page natives -> `[^n]` + définitions.
Tout ce qui précède le premier titre est ignoré (page de titre). Usage : python tools/rtf2md.py in.rtf texte.md
"""
import re
import sys

from .odt import convert_native

SKIP = {"fonttbl", "colortbl", "stylesheet", "info", "listtable", "listoverridetable", "pgdsctbl", "rsidtbl",
        "header", "footer", "headerl", "headerr", "headerf", "footerl", "footerr", "footerf", "pn", "listtext",
        "pict", "object", "fldinst", "generator", "revtbl", "latentstyles", "themedata", "colorschememapping",
        "datastore", "xmlnstbl", "mmathPr"}
CHARS = {"tab": " ", "line": " ", "emdash": "—", "endash": "–", "lquote": "‘", "rquote": "’", "ldblquote": "“",
         "rdblquote": "”", "bullet": "•", "emspace": " ", "enspace": " "}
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


def parse(rtf: str):
    levels = heading_levels(rtf)
    paras, notes = [], []
    cur, style = [], None  # paragraphe courant (liste de morceaux) et son style
    stack = []  # un élément par groupe ouvert : (skip, note|None, uc)
    skip, note, uc, skip_next = False, None, 1, 0
    first_destination = False
    for m in TOKEN.finditer(rtf):
        word, num, hexa, sym, brace, text = m.groups()
        if brace == "{":
            stack.append((skip, note, uc))
            first_destination = True
            continue
        if brace == "}":
            if note is not None and stack and stack[-1][1] is None:  # fin d'un groupe de note
                notes.append(re.sub(r"\s+", " ", "".join(note)).strip())
                cur.append(f"[^{len(notes)}]")
            skip, note, uc = stack.pop() if stack else (False, None, 1)
            first_destination = False
            continue
        if text is not None:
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
            if not skip:
                (note if note is not None else cur).append(bytes([int(hexa, 16)]).decode("cp1252", "replace"))
            first_destination = False
            continue
        # mot de contrôle
        if first_destination and word in SKIP:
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
            style = None
        elif word == "s" and num is not None and note is None:
            style = int(num)
        elif word in ("par", "sect") and note is None:
            text_ = re.sub(r"\s+", " ", "".join(cur).replace("\xa0", "\x00")).replace("\x00", "\xa0").strip()
            if text_:
                lvl = levels.get(style)
                paras.append(f"\x01{lvl} {text_}" if lvl else text_)
            cur = []
        elif word == "par" and note is not None:
            note.append(" ")
        first_destination = False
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
