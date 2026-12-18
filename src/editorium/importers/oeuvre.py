"""Titre et auteur proposés au chargement d'un livre, d'après le fichier : ses propriétés, puis ses premières lignes. Une proposition seulement,
que l'utilisateur confirme ; dans le doute, rien (un champ vide se remplit plus vite qu'une erreur ne se remarque)."""
import html
import re
import zipfile
from pathlib import Path

_WORD = r"[A-ZÀ-ÖØ-Þ](?:[\w'’.-]*[a-zà-öø-ÿ.][\w'’-]*)"  # « Karl », « L. », « Jean-Marie » ; pas « PRÉFACE »
_NAME = re.compile(rf"{_WORD}(?: (?:de|du|von|van|le|la)| {_WORD}){{0,3}} {_WORD}")
_BY = re.compile(rf"(?:^|\s)(?:par|by)\s+({_NAME.pattern})$", re.I)
_YEAR = re.compile(r"\(?\d{4}(?:\s*[-–]\s*\d{4})?\)?")
_JUNK = re.compile(r"^(microsoft word|untitled|sans titre|sans nom|document\s?\d*$)|\.(docx?|odt|rtf|pdf|indd)$", re.I)
_STOP = re.compile(r"^(table des mati[èe]res|sommaire|pr[ée]face|avant-propos|introduction)\b", re.I)


def _properties(path: Path) -> tuple[str, str]:
    """(titre, auteur) des propriétés du fichier. L'auteur n'est gardé que d'un .epub : ailleurs, c'est le nom du compte de l'ordinateur."""
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            import pymupdf
            with pymupdf.open(path) as d:
                return (d.metadata or {}).get("title") or "", ""
        if ext in (".odt", ".docx", ".epub"):
            with zipfile.ZipFile(path) as z:
                name = {".odt": "meta.xml", ".docx": "docProps/core.xml"}.get(ext) or next(n for n in z.namelist() if n.endswith(".opf"))
                xml = z.read(name).decode("utf-8", "replace")
            get = lambda tag: html.unescape(m[1]).strip() if (m := re.search(rf"<{tag}\b[^>]*>([^<]*)</{tag}>", xml)) else ""
            return get("dc:title"), get("dc:creator") if ext == ".epub" else ""
    except Exception:  # propriétés absentes ou abîmées : les premières lignes suffiront
        pass
    return "", ""


def _pdf_title(path: Path) -> tuple[str, list[str]]:
    """(les lignes les plus grosses qui se suivent, toutes les lignes) de la première page."""
    import pymupdf
    with pymupdf.open(path) as d:
        lines = [(max(s["size"] for s in l["spans"]), "".join(s["text"] for s in l["spans"]).strip())
                 for b in d[0].get_text("dict")["blocks"] for l in b.get("lines", []) if l["spans"]] if len(d) else []
    lines = [(s, t) for s, t in lines if t]
    if not lines:
        return "", []
    top = max(s for s, _ in lines)
    i = j = next(k for k, (s, _) in enumerate(lines) if s == top)
    while j < len(lines) and lines[j][0] >= 0.85 * top:
        j += 1
    big = len(lines) > 1 and top > 1.15 * min(s for s, _ in lines)  # toute la page de la même taille : ce n'est pas une page de titre
    return " ".join(t for _, t in lines[i:j]) if big else "", [t for _, t in lines]


def _clean(line: str) -> str:
    return " ".join(re.sub(r"<!--.*?-->|\[\^\w+\]|[\x00-\x1f*_\\#]", "", line).split())


def guess(path, md: str, warn: list[str]) -> tuple[str, str]:
    """(titre, auteur) proposés ; "" pour ce qui n'est pas sûr. `warn` : les avertissements de l'import, qui citent la page de titre écartée."""
    path = Path(path)
    title, author = _properties(path)
    title = "" if _JUNK.search(title.strip()) else _clean(title)
    if m := re.search(r"\s*\(([^()]*)\)$", title):  # « L'impérialisme (Lénine) », « Anti-Dühring (1878) »
        title, author = title[:m.start()], author or (m[1] if re.fullmatch(_WORD + rf"(?: {_WORD})*", m[1]) else "")
    lead = next((w.split(" : ", 1)[1].split(" / ") for w in warn if w.startswith("page de titre") and " : " in w), None)
    big = ""
    if path.suffix.lower() == ".pdf":
        big, lead = _pdf_title(path)
    if not lead:  # rien d'écarté à l'import : le début du texte, jusqu'au premier vrai paragraphe
        lead = []
        for p in md[:4000].split("\n\n"):
            if len(p) > 100:
                break
            lead.append(p)
    lines = []
    for l in map(_clean, lead):
        if _STOP.match(l):
            break
        if l:
            lines.append(l)
    names = []
    for k, l in enumerate(lines):
        bare = re.sub(r"\s*\(\d{4}.*\)$", "", l)
        after_year = k and k + 1 < len(lines) and _YEAR.fullmatch(lines[k + 1])  # « Lénine », puis « 1916 »
        if re.match(r"(Les?|La|Une?|Du|Des?|Biographie|Histoire|Œuvres|Vie|Université|École)\b", l):
            continue
        if _NAME.fullmatch(bare) or after_year and re.fullmatch(_WORD, bare):
            names.append((k, bare))
        elif m := _BY.search(l):
            names.append((k, m[1]))
    if names and not author:  # des noms qui se suivent : plusieurs auteurs
        author = ", ".join(n for i, (k, n) in enumerate(names) if k - i == names[0][0])
    if not title and big:
        title = big
    if not title and names:
        first = names[0][0]
        if first:
            run = lines[:first]
        else:  # auteur d'abord : le titre le suit, jusqu'à la date
            rest = lines[sum(k - i == 0 for i, (k, _) in enumerate(names)):]
            run = rest[:next((k for k, l in enumerate(rest) if _YEAR.fullmatch(l)), 1)]
        if 1 <= len(run) <= 6 and all(len(l) < 60 for l in run) and not any(_YEAR.fullmatch(l) for l in run):
            title = " ".join(run)
    if re.search(r"[§=;|\\{}<>*]", title):  # page numérisée mal lue
        title = ""
    if title.isupper():
        title = title.capitalize()
    return title[:200], author[:120]
