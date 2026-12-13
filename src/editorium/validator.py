"""Contrôle qualité du PDF intérieur compilé (règles mécaniques, sans jugement humain ni LLM).

`validate` renvoie une liste de problèmes {level, code, message} ; level = "error" (livrable à ne pas envoyer
tel quel) ou "warning" (à regarder). Les seuils viennent de la clé `quality:` de la config (styles/defaut.yaml).
"""
import re

_PT_MM = 25.4 / 72


def _norm(s: str) -> str:
    s = re.sub(r"<!--.*?-->", "", s)  # repère jamais imprimé (« image ou équation absente »)
    return re.sub(r"[\W_]+", "", s.replace("\\", "")).lower()  # insensible aux espaces, césures, ponctuation


def _headings(md: str, *levels: int) -> list[str]:
    """Titres Markdown des niveaux donnés (sans appel de note), dans l'ordre du texte."""
    return [re.sub(r"\[\^[^\]]+\]", "", m.group(2)) for m in re.finditer(r"^(#{1,6}) (.+)$", md, re.M) if len(m.group(1)) in levels]


def _opens(raw: str, title: str) -> bool:
    """Les premières lignes de la page forment le titre, au plus précédé d'un court libellé (« 3 », « Première
    partie »), et pas le début d'une phrase qui le contient."""
    acc = ""
    for line in raw.splitlines():
        acc += _norm(line)
        for a in (acc, acc.rstrip("0123456789")):  # appel de note éventuel après le titre
            if a == title or (a.endswith(title) and len(a) - len(title) <= 24):
                return True
        if len(acc) > len(title) + 24:
            return False
    return False


def _in_margin(box, page, cfg: dict) -> bool:
    """La boîte (x0, y0, x1, y1, …) est dans la marge extérieure : note ou numéro de chapitre en marge."""
    outer = cfg["margins_mm"].get("outer", 0) / _PT_MM
    if cfg.get("printing", {}).get("recto_only") or page.number % 2 == 0:  # page de droite
        return box[0] >= page.rect.width - outer
    return box[2] <= outer


def validate(doc, log: str, md: str, cfg: dict) -> list[dict]:
    """doc : document PyMuPDF ; log : interieur.log ; md : texte Markdown source ; cfg : config fusionnée."""
    issues: list[dict] = []

    def add(level: str, code: str, message: str) -> None:
        issues.append({"level": level, "code": code, "message": message})

    n = len(doc)
    raw = [p.get_text() for p in doc]
    if cfg.get("footnotes", {}).get("place") == "margin":  # notes de la marge après le texte : sinon elles précèdent le titre du chapitre
        raw = ["\n".join(b[4] for b in sorted(p.get_text("blocks"), key=lambda b: _in_margin(b, p, cfg))) for p in doc]
    pages = [_norm(t) for t in raw]
    page, printing, q = cfg["page"], cfg["printing"], cfg["quality"]

    if n % 2:
        add("error", "pages_impaires", f"nombre de pages impair ({n})")
    if n % printing["page_multiple"]:
        add("error", "multiple_imprimeur", f"{n} pages, l'imprimeur exige un multiple de {printing['page_multiple']}")

    r = doc[0].rect
    if abs(r.width * _PT_MM - page["width_mm"]) > 0.1 or abs(r.height * _PT_MM - page["height_mm"]) > 0.1:
        add("error", "format", f"format du PDF {r.width * _PT_MM:.1f} x {r.height * _PT_MM:.1f} mm "
                               f"au lieu de {page['width_mm']} x {page['height_mm']} mm")

    m = cfg["margins_mm"]
    low = [f"{k} {m[k]} mm" for k in ("outer", "top", "bottom") if m[k] < q["min_outer_mm"]]
    inner = m["inner"] if isinstance(m["inner"], (int, float)) else None  # « auto » : résolue par build, jamais ici
    if inner is not None and inner < q["min_inner_mm"] and printing["binding"] == "perfect":  # plancher du dos carré collé
        low.append(f"inner {inner} mm (minimum {q['min_inner_mm']})")
    if low:
        add("warning", "marge_faible", f"marge(s) sous le repère imprimeur : {', '.join(low)}")
    if inner is not None and inner > q["max_inner_mm"]:
        add("warning", "marge_interieure_large", f"marge intérieure {inner} mm au-delà de {q['max_inner_mm']} mm (usage courant)")

    if "Missing character" in log:  # « Missing character: There is no ⁂ (U+2042) in font … »
        chars = dict.fromkeys(f"{c} (U+{u})" for c, u in re.findall(r"Missing character: There is no (.+?) \(U\+([0-9A-Fa-f]+)\)", log))
        add("error", "glyphe_manquant", "caractère absent de la police" + (f" : {', '.join(list(chars)[:8])}" if chars else "")
            + " (imprimé en blanc ; voir interieur.log)")
    from .mdtex import ignored
    lost = ignored(md)
    if lost["html"]:
        add("warning", "html_ignore", f"{lost['html']} balise(s) HTML du texte non reprise(s) dans le livre, avec leur contenu")

    overfull = log.count("Overfull \\hbox")
    limit = q["overfull_per_100_pages"] * n / 100 + q["overfull_slack"]
    if overfull > limit:
        add("warning", "lignes_trop_larges", f"{overfull} lignes dépassent la justification (seuil {limit:.0f})")

    opening = (1, 2) if cfg["top_level"] == "part" else (1,)  # niveaux qui ouvrent une page (parties, chapitres)
    start = 0
    for title in _headings(md, *opening):
        t = _norm(title)
        opens = _opens if cfg["chapter_start"] == "right" else (lambda r, t: t in _norm(r))
        found = next((i for i in range(start, n) if opens(raw[i], t)), None)  # « right » : le titre ouvre la page
        if found is None:
            add("error", "titre_absent", f"titre absent ou hors ordre : {title}")
            continue
        if cfg["chapter_start"] == "right" and found % 2:
            add("error", "chapitre_page_paire", f"chapitre sur une page paire : {title} (page {found + 1})")
        start = found

    alltext = " ".join(pages)
    for title in _headings(md, opening[-1] + 1):
        if _norm(title) not in alltext:
            add("error", "sous_titre_absent", f"sous-titre absent : {title}")

    # Numéro de page : sur toute page portant du corps de texte ; exemptées la page de titre et les pages de partie.
    from .build import front_pages
    front = max(1, front_pages(cfg))  # page de titre (\maketitle) ou pages de début : sans numéro ; leur texte peut porter le même nom qu’une partie
    exempt, nxt_part = set(range(front)), front
    if cfg["top_level"] == "part":
        for title in _headings(md, 1):
            # une page de la table des matières (points de conduite « . . . ») peut s'ouvrir sur le même titre : ce n'est pas la partie
            found = next((i for i in range(nxt_part, n) if _opens(raw[i], _norm(title)) and not re.search(r"(\. ){5}", raw[i])), None)
            if found is not None:
                exempt.add(found)
                nxt_part = found
    for i in range(n):
        blocks = [b for b in doc[i].get_text("blocks") if b[4].strip()]
        top = [b[4].split() for b in blocks if b[3] < cfg["margins_mm"]["top"] / _PT_MM]  # en tête : numéro à un bout de la ligne
        if (i not in exempt and blocks and max(blocks, key=lambda b: b[3])[4].strip() != str(i + 1)
                and not any(w and str(i + 1) in (w[0], w[-1]) for w in top)):
            add("error", "folio_manquant", f"page {i + 1} : pas de numéro de page")

    from .numerotations import detect as numbering_runs
    for r in numbering_runs(md):  # suite tapée qui saute ou répète un numéro : erreur de saisie probable
        if r.errors:
            add("warning", "numerotation_incoherente", f"suite « {r.label()} » lignes {r.items[0].line}-{r.items[-1].line} : " + " ; ".join(r.errors))

    from .rubriques import pending
    for c in pending(md, cfg.get("rubrics")):  # titre répété : l'utilisateur doit choisir la mise en page
        lv = ", ".join(f"niveau {l}" + (f" x{n}" if len(c["levels"]) > 1 else "") for l, n in c["levels"].items())
        add("warning", "rubrique_a_confirmer", f"« {c['title']} » apparaît {c['count']} fois ({lv}"
            + (", niveaux différents" if c["irregular"] else "") + ") : choisir comment la présenter (python main.py rubriques <dossier>)")

    defs = {m.group(1): m.group(2) for m in re.finditer(r"^\[\^([^\]]+)\]:[ \t]*(.+)$", md, re.M)}
    calls = set(re.findall(r"\[\^([^\]]+)\]", re.sub(r"^\[\^[^\]]+\]:", "", md, flags=re.M)))  # `doc[^3]:` = appel
    for label in sorted(calls - defs.keys()):
        add("error", "note_sans_definition", f"appel de note [^{label}] sans définition")
    for label in sorted(defs.keys() - calls):
        add("warning", "note_non_appelee", f"note [^{label}] définie mais jamais appelée")
    for label in sorted(calls & defs.keys()):  # le début du texte de la note doit se retrouver dans le PDF
        if _norm(defs[label])[:40] not in alltext:
            add("error", "note_absente", f"texte de la note [^{label}] absent du PDF")

    h1 = [_norm(t) for t in _headings(md, *opening)]
    for i, p in enumerate(pages):
        if p:
            continue
        nxt = pages[i + 1] if i + 1 < n else None  # blanche admise : fin de livre, verso du titre ou d’une partie, avant un chapitre
        if not (nxt is None or i - 1 in exempt or any(t in nxt for t in h1)):
            add("warning", "page_blanche", f"page blanche inattendue : {i + 1}")

    return issues


def short_pages(doc, cfg: dict) -> list[dict]:
    """Pages dont le texte s'arrête au moins une ligne au-dessus du bas de la zone de texte (blanc en bas de page, `ragged_bottom`),
    sauf la dernière page d'un chapitre (page suivante blanche ou ouverte par un titre de chapitre ou de partie) et la dernière du livre.
    Renvoie [{page (numéro dans le PDF, de 1), fin (début de la dernière ligne de texte courant)}], pour la relecture."""
    size = cfg["font"]["size_pt"]
    skip = size * cfg["font"]["leading"]
    bottom = doc[0].rect.height - cfg["margins_mm"]["bottom"] / _PT_MM  # bas de la zone de texte ; le numéro de page est dessous
    top = cfg["margins_mm"].get("top", 0) / _PT_MM  # haut de la zone de texte ; le titre courant est au-dessus

    def lines(p):  # [(haut, bas, corps le plus grand, texte)] des lignes de la zone de texte
        out = []
        for b in p.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                text = "".join(s["text"] for s in ln["spans"]).strip()
                if _in_margin(ln["bbox"], p, cfg):
                    continue
                if text and top - 2 <= ln["bbox"][1] and ln["bbox"][3] <= bottom + 2:  # ni titre courant ni numéro de page
                    out.append((ln["bbox"][1], ln["bbox"][3], max(s["size"] for s in ln["spans"]), text))
        return sorted(out)

    pages = [lines(p) for p in doc]
    opener = size * min(cfg["headings"]["h1_scale"], cfg["headings"]["part_scale"]) * 0.95
    found = []
    for i, ls in enumerate(pages[:-1]):
        nxt = pages[i + 1]
        if not ls or not nxt or nxt[0][2] >= opener or bottom - max(l[1] for l in ls) < skip:  # en deçà : page pleine (les lignes ne sont pas sur une grille : citations, notes)
            continue
        body = [l for l in ls if abs(l[2] - size) < 0.3]  # texte courant (ni note, ni tableau, ni titre)
        if body:
            found.append({"page": i + 1, "fin": body[-1][3][:60]})
    return found
