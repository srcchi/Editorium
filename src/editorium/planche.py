"""Planche d'essai : compile une publication avec plusieurs chartes et montre côte à côte des pages-types.

Une ligne par charte, une colonne par type de page (ouverture de chaque niveau de titre, corps de texte).
Sert à comparer des maquettes (polices, tailles, alignements, alinéa) sans rien décider à la place de l'utilisateur.
"""
import re
import shutil
from pathlib import Path

import pymupdf
import yaml

from .build import BASE_STYLES, ROOT, build, load_config, style_names
from .reglages import set_yaml_value
from .validator import _headings, _norm

_NAMES = {"part": ("Partie", "Chapitre", "Section", "Sous-section"),
          "chapter": ("Chapitre", "Section", "Sous-section", "Niveau 4")}
_CELL_W, _GAP, _HEAD = 260, 12, 34  # largeur d'une page miniature (pt), espace, hauteur du bandeau de légende


def available_styles() -> list[str]:
    return style_names()


def _has_heading(raw: str, title: str) -> bool:
    """Une suite de 1 à 3 lignes consécutives de la page forme exactement le titre (pas un mot du corps de texte)."""
    lines = [_norm(line) for line in raw.splitlines()]
    return any("".join(lines[i:i + k]) == title for i in range(len(lines)) for k in (1, 2, 3))


def pick_pages(doc, md: str, cfg: dict) -> list[tuple[str, int]]:
    """[(légende, index de page)] : première page de chaque niveau de titre (1 à 4), puis une page de corps de texte."""
    raw = [p.get_text() for p in doc]
    n, picks, start = len(raw), [], 0
    if cfg["toc"]["position"] == "end":  # la table des matières répète les titres : on ne cherche pas dedans
        title = (cfg["toc"]["title"] or "Table des matières").strip()
        n = next((i for i in range(len(raw) - 1, -1, -1) if raw[i].strip().startswith(title)), n)
    for level, label in enumerate(_NAMES[cfg["top_level"]], 1):
        found = next(((i, t) for t in (_norm(x) for x in _headings(md, level)) for i in range(start, n)
                      if i not in {k for _, k in picks} and _has_heading(raw[i], t)), None)  # pages toutes différentes
        if found:
            picks.append((label, found[0]))
            start = found[0]
    titles = [_norm(t) for t in _headings(md, 1, 2, 3, 4, 5, 6)]
    for offset in sorted(range(n), key=lambda i: abs(i - int(n * 0.4))):  # (n s'arrête avant la table des matières)  # page de corps proche de 40 % du livre
        text = _norm(raw[offset])
        if len(raw[offset].split()) >= 100 and not any(t and t in text for t in titles):
            picks.append(("Corps de texte", offset))
            break
    return picks


def _sheet(results: list[dict], out: Path) -> None:
    ok = [r for r in results if r["ok"]]
    cols = max(len(r["picks"]) for r in ok)
    ratio = ok[0]["height"] / ok[0]["width"]
    cell_h = _CELL_W * ratio
    rows = len(results)
    sheet = pymupdf.open()
    page = sheet.new_page(width=_GAP + cols * (_CELL_W + _GAP), height=_GAP + rows * (_HEAD + cell_h + _GAP))
    for r, res in enumerate(results):
        y = _GAP + r * (_HEAD + cell_h + _GAP)
        page.insert_text((_GAP, y + 14), f"{res['style']}", fontsize=13, fontname="hebo")
        sub = f"{res['pages']} pages, contrôle : {res['issues']}" if res["ok"] else "ÉCHEC de compilation (voir le message du terminal)"
        page.insert_text((_GAP, y + 27), sub, fontsize=8, fontname="helv", color=(0.35, 0.35, 0.35))
        if not res["ok"]:
            continue
        with pymupdf.open(res["pdf"]) as src:
            for c, (label, index) in enumerate(res["picks"]):
                x = _GAP + c * (_CELL_W + _GAP)
                rect = pymupdf.Rect(x, y + _HEAD, x + _CELL_W, y + _HEAD + cell_h)
                page.show_pdf_page(rect, src, index)
                page.draw_rect(rect, color=(0.6, 0.6, 0.6), width=0.5)
                page.insert_text((x + _CELL_W - 4 - 4.2 * len(f"{label}, p. {index + 1}"), y + _HEAD - 3),
                                 f"{label}, p. {index + 1}", fontsize=8, fontname="helv", color=(0.35, 0.35, 0.35))
    sheet.save(out)


def _spread(index: int) -> tuple[int | None, int]:
    """(page de gauche, page de droite) de la double page qui porte la page `index` (0-based) : verso à gauche, recto à droite."""
    return (index - 1 if index else None, index) if index % 2 == 0 else (index, index + 1)


def epreuve(results: list[dict], out: Path, only: list[str] | None = None) -> Path:
    """`epreuve.pdf` : pour chaque type de page, la double page (verso | recto) de chaque charte, À TAILLE RÉELLE, prête à imprimer
    (A4 paysage pour un livre A5, sans mise à l'échelle) puis à plier au milieu pour simuler le livre. Le corps de texte est
    pris sur le MÊME passage dans toutes les chartes, pour comparer interligne et marges à texte égal."""
    ok = [r for r in results if r["ok"]]
    docs = {r["style"]: pymupdf.open(r["pdf"]) for r in ok}
    types = []
    for r in ok:
        for label, _ in r["picks"]:
            if label not in types:
                types.append(label)
    if only:  # restreindre aux types demandés (sans tenir compte de la casse)
        wanted = {t.strip().lower() for t in only}
        unknown = wanted - {t.lower() for t in types}
        if unknown:
            raise SystemExit(f"Type de page inconnu : {', '.join(sorted(unknown))}. Types disponibles : {', '.join(types)}")
        types = [t for t in types if t.lower() in wanted]
    anchor = None
    ref = next((r for r in ok if any(l == "Corps de texte" for l, _ in r["picks"])), None)
    if ref:  # extrait du corps de texte de la première charte : retrouvé dans les autres
        index = next(i for l, i in ref["picks"] if l == "Corps de texte")
        lines = [x for x in docs[ref["style"]][index].get_text().split("\n") if x.strip()]
        anchor = _norm(" ".join(lines[2:4]))[:40]
    sheet, toc = pymupdf.open(), []
    for label in types:
        for r in ok:
            doc = docs[r["style"]]
            index = next((i for l, i in r["picks"] if l == label), None)
            if index is None:
                continue
            if label == "Corps de texte" and anchor:
                index = next((i for i, p in enumerate(doc) if anchor in _norm(p.get_text())), index)
            left, right = _spread(index)
            w, h = doc[0].rect.width, doc[0].rect.height
            page = sheet.new_page(width=2 * w, height=h)
            if left is not None:
                page.show_pdf_page(pymupdf.Rect(0, 0, w, h), doc, left)
            page.show_pdf_page(pymupdf.Rect(w, 0, 2 * w, h), doc, right)
            for y in ((0, 14), (h - 14, h)):  # repères du milieu (dos) en haut et en bas
                page.draw_line((w, y[0]), (w, y[1]), color=(0.6, 0.6, 0.6), width=0.4)
            pages = f"pp. {left + 1}-{right + 1}" if left is not None else f"p. {right + 1}"
            caption = f"{r['style']} - {label} - {pages}"
            page.insert_text((w - 3.2 * len(caption) / 2 * 1.0, 11), caption, fontsize=6.5, fontname="helv", color=(0.5, 0.5, 0.5))
            toc.append([1, caption, len(sheet)])
    sheet.set_toc(toc)
    path = out / "epreuve.pdf"
    sheet.save(path)
    for d in docs.values():
        d.close()
    return path


def planche(pub, styles: list[str] | None = None, out_dir=None, with_epreuve: bool = False, types: list[str] | None = None,
            progress=None) -> tuple[Path, list[dict]]:
    """Compile `pub` avec chaque charte et écrit `planche.pdf` (+ un PDF par charte) dans `out_dir`
    (par défaut `<pub>/output/planche`). Une charte qui ne compile pas est signalée, les autres continuent. `progress` : voir build."""
    pub = Path(pub).resolve()
    styles = styles or list(BASE_STYLES)
    inconnus = [s for s in styles if s.partition("@")[0] not in available_styles()]  # « charte@densité » : la charte à une autre densité
    if inconnus:
        raise SystemExit(f"Style inconnu : {', '.join(inconnus)}. Styles disponibles : {', '.join(available_styles())}")
    out = Path(out_dir) if out_dir else pub / "output" / "planche"
    work = out / "_travail"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    md = "\n".join(p.read_text(encoding="utf-8") for p in sorted((pub / "source").glob("*.md")))
    results = []
    page = load_config(pub)["page"]  # le format est celui du livre : chaque charte n'en change que l'allure
    for i, style in enumerate(styles):
        copy = work / style
        shutil.copytree(pub, copy, ignore=shutil.ignore_patterns("output", "reference", "_sauvegardes", "*.odt", "*.docx", "*.rtf", "*.pdf"))
        conf = copy / "config" / "publication.yaml"
        text = conf.read_text(encoding="utf-8")
        for key in ("width_mm", "height_mm"):
            text = set_yaml_value(text, ["page", key], page[key])
        name, _, density = style.partition("@")
        if density:
            text = set_yaml_value(text, ["density"], density)
        conf.write_text(text, encoding="utf-8")
        res = {"style": style, "ok": False, "pages": 0, "issues": "-", "picks": [], "pdf": None, "width": 1, "height": 1}
        try:
            pdf = build(copy, name, progress=progress and (lambda f, i=i: progress((i + f) / len(styles))))
            shutil.copy(pdf, out / f"{style}.pdf")
            issues = yaml.safe_load((copy / "output" / "controle.yaml").read_text(encoding="utf-8")) or []
            with pymupdf.open(out / f"{style}.pdf") as doc:
                res.update(ok=True, pages=len(doc), pdf=out / f"{style}.pdf", width=doc[0].rect.width, height=doc[0].rect.height,
                           issues="aucun problème" if not issues else f"{len(issues)} problème(s)",
                           picks=pick_pages(doc, md, load_config(copy, name)))
        except SystemExit as e:  # police inconnue, erreur de composition… : on continue avec les autres chartes
            print(f"[{style}] échec : {str(e).splitlines()[0]}")
        results.append(res)
    shutil.rmtree(work, ignore_errors=True)
    if any(r["ok"] for r in results):
        _sheet(results, out / "planche.pdf")
        if with_epreuve:
            epreuve(results, out, types)
    return out / "planche.pdf", results


_MM = 72 / 25.4


def cahier_order(n: int) -> list[tuple[int, int]]:
    """Pages (de 1) de chaque face, dans l'ordre d'impression, pour `n` pages (multiple de 4) en un seul cahier :
    feuille 1 recto (n, 1), verso (2, n-1), feuille 2 recto (n-2, 3)… ; pliées au milieu et emboîtées, elles se suivent."""
    return [x for s in range(n // 4) for x in ((n - 2 * s, 1 + 2 * s), (2 + 2 * s, n - 1 - 2 * s))]


def _cahier(sheet, doc, n: int, label: str, first: int = 0) -> None:
    """Ajoute à `sheet` les faces du fascicule de `doc` (ses `n` premières pages, blanches au-delà), sur A4 paysage (A3 si la double
    page n'y tient pas), doubles pages centrées sur la feuille ; traits de coupe et de pli quand la page est plus petite que la feuille.
    `first` : index de la page de `doc` qui devient la page 1 du fascicule (après la page de titre de l'aperçu)."""
    w, h = doc[0].rect.width, doc[0].rect.height
    W, H = (297 * _MM, 210 * _MM) if 2 * w <= 297.5 * _MM and h <= 210.5 * _MM else (420 * _MM, 297 * _MM)
    x0, y0, grey = W / 2 - w, (H - h) / 2, (0.55, 0.55, 0.55)
    order = cahier_order(n)
    for k, pair in enumerate(order):
        page = sheet.new_page(width=W, height=H)
        for i, num in enumerate(pair):
            if first + num <= len(doc):
                page.show_pdf_page(pymupdf.Rect(x0 + i * w, y0, x0 + (i + 1) * w, y0 + h), doc, first + num - 1)
        gap = 2 * _MM
        if x0 >= 4 * _MM and y0 >= 4 * _MM:  # traits de coupe aux quatre coins, de pli au milieu (hors de la page)
            for x, y, sx, sy in ((x0, y0, -1, -1), (x0 + 2 * w, y0, 1, -1), (x0, y0 + h, -1, 1), (x0 + 2 * w, y0 + h, 1, 1)):
                page.draw_line((x + sx * gap, y), (x + sx * (gap + 5 * _MM), y), color=grey, width=0.3)
                page.draw_line((x, y + sy * gap), (x, y + sy * (gap + 5 * _MM)), color=grey, width=0.3)
            for y, sy in ((y0, -1), (y0 + h, 1)):
                page.draw_line((W / 2, y + sy * gap), (W / 2, y + sy * (gap + 5 * _MM)), color=grey, width=0.3, dashes="[2] 0")
        if y0 >= 9 * _MM:  # règle de contrôle : 100 mm imprimés = imprimante réglée à 100 %
            yr = H - 5 * _MM
            page.draw_line((10 * _MM, yr), (110 * _MM, yr), color=grey, width=0.5)
            for x in (10, 110):
                page.draw_line((x * _MM, yr - 1.5 * _MM), (x * _MM, yr + 1.5 * _MM), color=grey, width=0.5)
            page.insert_text((112 * _MM, yr + 1 * _MM), "100 mm : vérifier à la règle", fontsize=6, fontname="helv", color=grey)
        face = "recto" if k % 2 == 0 else "verso"
        caption = f"{label} - feuille {k // 2 + 1}/{len(order) // 2}, {face} - pages {pair[0]} et {pair[1]}"
        page.insert_text((W / 2 - 1.6 * len(caption), 7 * _MM if y0 < 9 * _MM else y0 - 3 * _MM), caption,
                         fontsize=5.5, fontname="helv", color=grey)


def fascicule(pub, md: str, styles: list[str], progress=None, pages: int = 8) -> Path:
    """`output/fascicule/fascicule.pdf` : pour chaque charte, l'extrait `md` composé (aperçu) et ses `pages` premières pages mises en
    cahier, pour imprimer recto verso (retournement sur le bord court), plier et emboîter : un petit livret par charte, à taille réelle."""
    from .build import preview
    pub = Path(pub).resolve()
    inconnus = [s for s in styles if s not in available_styles()]
    if not styles or inconnus:
        raise ValueError(f"Charte inconnue : {', '.join(inconnus)}." if inconnus else "Choisissez au moins une charte.")
    out = pub / "output" / "fascicule"
    shutil.rmtree(out, ignore_errors=True)
    sheet = pymupdf.open()
    line = next((x for x in md.splitlines() if x.strip() and not x.lstrip().startswith("<!--")), "")
    opening = _norm(re.sub(r"^[#>\s*_-]+|[*_\[\]]", "", line))[:30]
    names = {n: (style_file_title(n) or n) for n in styles}
    for i, style in enumerate(styles):
        pdf, _ = preview(pub, md, progress and (lambda f, i=i: progress((i + f) / len(styles))), style=style, out=out / style)
        with pymupdf.open(pdf) as doc:  # le fascicule commence à l'extrait : page de titre de l'aperçu (et son verso) sautée
            start = next((k for k, p in enumerate(doc) if opening and opening in _norm(p.get_text())), 0)
            _cahier(sheet, doc, pages, f"Charte « {names[style]} »", start)
    path = out / "fascicule.pdf"
    sheet.save(path)
    return path


def style_file_title(name: str) -> str:
    """Nom d'une charte tel que l'interface le montre (début de la 1re ligne de commentaire de son fichier)."""
    from .reglages import styles
    return styles().get(name, "").split(" :")[0]
