"""Chaîne : dossier de publication -> Typst -> PDF -> dimensions de couverture."""
import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

import yaml

from . import __version__
from .checkconfig import check_config
from .cover import cover_dimensions, inner_margin_mm
from .cover_svg import template_svg
from .mdtyp import LINE_CHARS, citations, md_to_typ, typo
from .rubriques import answers
from .validator import validate

ROOT = Path(__file__).resolve().parents[2]  # shortcut: suppose une install editable (styles/ et templates/ à la racine)
# Chartes créées par l'utilisateur (interface : « Enregistrer comme nouvelle charte ») : hors du programme, gardées d'une version à l'autre
USER_STYLES = Path.home() / "Documents" / "Editorium" / "Chartes"


def style_file(name: str) -> Path:
    """Fichier d'une charte : celles du programme (styles/), sinon celles de l'utilisateur (USER_STYLES)."""
    own = ROOT / "styles" / f"{name}.yaml"
    return own if own.is_file() else USER_STYLES / f"{name}.yaml"


# Les 6 organisations de page proposées (choix de l'utilisateur, 2026-12-14) ; lettrine, ⁂ et notes en marge sont des options de « L'essentiel ».
# Les autres fichiers de styles/ servent aux livres qui les utilisent déjà.
BASE_STYLES = ("defaut", "litteraire", "roman", "sobre", "repere", "moderne")


def style_names() -> list[str]:
    """Les chartes : celles de base, les autres du programme, puis celles de l'utilisateur (un nom du programme l'emporte)."""
    rank = {n: i for i, n in enumerate(BASE_STYLES)}
    names = sorted((p.stem for p in (ROOT / "styles").glob("*.yaml")), key=lambda n: (rank.get(n, len(rank)), n))
    mine = sorted(p.stem for p in USER_STYLES.glob("*.yaml")) if USER_STYLES.is_dir() else []
    return names + [n for n in mine if n not in names]


def _merge(base: dict, over: dict) -> dict:
    for k, v in over.items():
        base[k] = _merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return base


def write(path: Path, text: str) -> None:
    """Écrit un fichier du livre d'un coup : à côté, puis mis à sa place. Une coupure en route laisse l'ancien entier, jamais un texte tronqué."""
    tmp = path.with_name(f".{path.name}.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    for _ in range(10):
        try:
            return os.replace(tmp, path)
        except PermissionError:  # Windows : fichier ouvert un instant par un autre programme (antivirus, synchronisation)
            time.sleep(0.05)
    path.write_text(text, encoding="utf-8", newline="\n")  # gardé ouvert plus longtemps : écrit sur place, refusé s'il est verrouillé
    tmp.unlink()


def _yaml(path: Path) -> dict:
    return yaml.load(path.read_text(encoding="utf-8"), Loader=_LOADER) or {}


_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)  # lecteur en C (4 à 5 fois plus rapide) s'il est installé


def _load_printing(profile: str) -> dict:
    printing = _yaml(ROOT / "profiles" / "defaut.yaml")["printing"]
    if profile != "defaut":
        path = ROOT / "profiles" / f"{profile}.yaml"
        if not path.is_file():
            known = sorted(p.stem for p in (ROOT / "profiles").glob("*.yaml") if p.stem != "papiers")
            raise SystemExit(f"Profil inconnu : {profile!r}. Profils disponibles : {', '.join(known)}")
        printing = _merge(printing, _yaml(path).get("printing", {}))
    return printing


def apply_density(cfg: dict, density) -> None:
    """Densité : l'interligne de la charte, resserré ou aéré."""
    factor = (cfg.get("density_leading") or {}).get(density)
    if factor:
        cfg["font"]["leading"] = round(max(1.1, cfg["font"]["leading"] * factor), 2)


def load_config(pub: Path, style: str | None = None, profile: str | None = None, follow_format: bool = True) -> dict:
    """Styles : defaut -> <style> -> publication.yaml. Impression : profiles/defaut -> <profil> -> `printing:`.
    `margins_follow_format` : marges écrites pour l'A5, mises à l'échelle du format (sauf `follow_format=False` : valeurs écrites)."""
    own = _yaml(pub / "config" / "publication.yaml")
    style = style or own.get("style", "defaut")
    cfg = _yaml(ROOT / "styles" / "defaut.yaml")
    reference = _yaml(ROOT / "styles" / "defaut.yaml") | {"printing": _yaml(ROOT / "profiles" / "defaut.yaml")["printing"]}
    if style != "defaut":
        path = style_file(style)
        if not path.is_file():
            raise SystemExit(f"Style inconnu : {style!r}. Styles disponibles : {', '.join(style_names())}")
        cfg = _merge(cfg, _yaml(path))
    apply_density(cfg, own.get("density", cfg.get("density")))  # l'interligne écrit dans le livre (fusionné ensuite) l'emporte
    profile = profile or own.get("profile", "defaut")
    cfg["printing"] = _load_printing(profile)
    binding = (own.get("printing") or {}).get("binding", cfg["printing"]["binding"])
    cfg["printing"] = _merge(cfg["printing"], (cfg["printing"]["bindings"] or {}).get(binding) or {})  # ce que la reliure change
    cfg = _merge(cfg, own)
    cfg["style"], cfg["profile"] = style, profile
    check_config(cfg, reference)
    if cfg["printing"]["binding"] == "saddle":  # feuilles pliées en deux : 4 pages chacune, quel que soit le réglage du livre
        cfg["printing"]["page_multiple"] = math.lcm(cfg["printing"]["page_multiple"], 4)
    if cfg["printing"]["recto_only"]:  # recto seul : ni page blanche avant un chapitre, ni nombre de pages pair
        cfg["chapter_start"], cfg["even_pages"], cfg["printing"]["page_multiple"] = "any", False, 1
    if cfg["margins_follow_format"] and follow_format:
        scale_margins(cfg)
    return cfg


def scale_margins(cfg: dict) -> None:
    """Marges proportionnelles au format : extérieure (et intérieure fixée) x largeur / 148, haut et bas x hauteur / 210 ; jamais sous
    le repère imprimeur `quality.min_outer_mm` (10 mm). L'intérieure « auto » suit l'extérieure (+ supplément de reliure)."""
    m, p, low = cfg["margins_mm"], cfg["page"], cfg["quality"]["min_outer_mm"]
    for k, ref in (("outer", 148), ("inner", 148), ("top", 210), ("bottom", 210)):
        if isinstance(m[k], (int, float)):
            m[k] = max(round(m[k] * (p["width_mm"] if ref == 148 else p["height_mm"]) / ref, 1), low if k != "inner" else 0)


_NUMBERING = {"none": -1, "chapters": 0, "sections": 1, "subsections": 2}

def level_specs(cfg: dict) -> dict:
    """Réglages typographiques par niveau : défauts issus des clés `headings.*`, surchargés par `headings.levels.<niveau>`."""
    h = cfg["headings"]
    base = {"part": dict(family=h["family"], scale=h["part_scale"], align="center", bold=True, italic=False),
            "chapter": dict(family=h["family"], scale=h["h1_scale"], align=h["align"], bold=True, italic=False),
            "section": dict(family=h["family"], scale=h["h2_scale"], align="left", bold=True, italic=False),
            "subsection": dict(family=h["family"], scale=None, align="left", bold=True, italic=True),
            "rubric": dict(family="sans", scale=0.95, align="center", bold=True, italic=False)}  # titre de rubrique (« Lecture »…)
    for name, over in (h.get("levels") or {}).items():
        base[name] = {**base.get(name, dict(family=h["family"], scale=None, align="left", bold=True, italic=False)), **over}
    return base


def front_pages(cfg: dict) -> int:
    """Nombre de pages de début composées (chaque groupe occupe un recto et son verso) : 0 = ni faux-titre, ni page de titre, ni
    dédicace, ni épigraphe (page de titre simple). Dédicace ou épigraphe sans page de titre : cette page simple et son verso comptent."""
    f = cfg["front"]
    n = 2 * f["half_title"] + 2 * f["title_page"]
    extra = 2 * bool(f["dedication"].strip()) + 2 * bool(f["epigraph"].strip())
    return n + extra + (2 if extra and not n else 0)


_LANG = {"french": "fr", "english": "en", "german": "de", "italian": "it", "spanish": "es"}


def write_book(out: Path, cfg: dict, body: str, heads: dict) -> Path:
    """Écrit dans `out` ce que Typst compose : le gabarit, les réglages (`reglages.json`) et le texte (`interieur.typ`)."""
    shutil.copyfile(ROOT / "templates" / "modele.typ", out / "modele.typ")
    title, author = (typo(str(cfg.get(k) or "")) for k in ("title", "author"))
    short = cfg["running_heads"].get("short") or {}
    running = {k: typo(re.sub(r"\s*[.:;]\s*$", "", short.get(cfg.get(k, ""), str(cfg.get(k) or "")))) or None for k in ("title", "author")}
    vals = {k: cfg[k] for k in ("font", "page", "margins_mm", "justify", "printing", "running_heads", "chapter_start", "headings", "top_level",
                                "opening", "scene_break", "quotes", "lists", "tables", "images", "toc", "footnotes", "paragraph", "quality")}
    vals |= {"title": title, "author": author, "courant": running, "niveaux": level_specs(cfg), "lang": _LANG.get(cfg["language"], "fr"),
             "numbers": {k: v for k, v in cfg["numbers"].items() if isinstance(v, dict)},
             "titre_toc": typo(cfg["toc"]["title"] or "Table des matières"),
             "front": {k: typo(v.strip()) if isinstance(v, str) else v for k, v in cfg["front"].items()}}
    (out / "reglages.json").write_text(json.dumps(vals, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    run = "(" + "".join(f"[{t}], " if t else "none, " for t in heads.get("texts", [])) + ")"
    (out / "mesures.typ").write_text('#import "modele.typ": *\n#set text(font: c.font.main, size: corps, lang: c.lang)\n'
                                     f"#trop-longs({run})\n", encoding="utf-8")
    long = json.loads(_typst(out, ["eval", "--in", "mesures.typ", "query(<trop-longs>).first().value"]))
    heads["long"] = long
    for n, k in ((0, "title"), (-1, "author")):
        if n in long:
            vals["courant"][k] = None
    (out / "reglages.json").write_text(json.dumps(vals, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    run = "(" + "".join(f"[{t}], " if t and i not in long else "none, " for i, t in enumerate(heads.get("texts", []), 1)) + ")"
    typ = out / "interieur.typ"
    typ.write_text(f'#import "modele.typ": *\n#show: livre.with(courants: {run})\n#debut\n\n{body}\n#fin\n', encoding="utf-8")
    return typ


CANCELLED = "Composition annulée."
_RUNNING: dict = {}  # fil d'exécution -> Typst en cours, pour cancel()
_CANCELLED: set = set()  # fils dont la composition est annulée : leur Typst suivant ne démarre pas


def cancel(thread_id: int) -> None:
    """Annule la composition du fil `thread_id` (interface : bouton « Annuler », ou livre quitté) : son Typst est arrêté et aucun
    autre ne démarre dans ce fil (une comparaison de chartes en lance plusieurs). `uncancel` le libère quand son travail est fini."""
    _CANCELLED.add(thread_id)
    if (p := _RUNNING.get(thread_id)) is not None:
        p.kill()


def uncancel(thread_id: int) -> None:
    _CANCELLED.discard(thread_id)


def typst_exe() -> str | None:
    """Typst : celui du programme (`bin/`), sinon celui du PATH."""
    return shutil.which("typst", path=str(ROOT / "bin")) or shutil.which("typst")


def _typst(out: Path, args: list[str]) -> str:
    """Lance Typst dans `out`, avec les seules polices du programme et du système ; renvoie sa sortie."""
    exe = typst_exe()
    if not exe:
        raise SystemExit("Typst introuvable (voir docs/SETUP.md).")
    me = threading.get_ident()
    if me in _CANCELLED:
        raise SystemExit(CANCELLED)
    p = _RUNNING[me] = subprocess.Popen([exe, args[0], "--font-path", str(ROOT / "fonts"), *args[1:]], cwd=out, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    try:
        text, errors = p.communicate(timeout=600)  # sans limite, un blocage figerait aussi les travaux de l'interface
    except subprocess.TimeoutExpired:
        p.kill()
        raise SystemExit("Typst n'a pas fini en 10 minutes : arrêté.") from None
    finally:
        _RUNNING.pop(me, None)
    if me in _CANCELLED:
        raise SystemExit(CANCELLED)
    (out / "interieur.log").write_text(errors, encoding="utf-8")
    if unknown := re.search(r"unknown font family: (.+)", errors):  # Typst en prendrait une autre sans le dire
        raise SystemExit(f"Police introuvable sur cet ordinateur : {unknown[1].strip()}")
    if p.returncode:
        raise SystemExit(f"Échec de la composition (Typst), voir {out / 'interieur.log'}\n{errors[:800]}")
    return text


def _compile(out: Path) -> None:
    _typst(out, ["compile", "interieur.typ", "interieur.pdf"])


class _Bar:
    """Avancement d'une composition, pour une barre : passes finies sur le nombre de passes prévu (Typst ne dit rien pendant une passe).
    `report(fraction)` reçoit une valeur entre 0 et 0,99 (la fin est dite par le retour de build)."""

    def __init__(self, report, passes: int):
        self.report, self.passes, self.done = report, passes, 0
        report(0.05)

    def end_pass(self) -> None:
        self.done += 1
        self.report(min(0.99, self.done / max(self.passes, self.done + 1)))


def _guess_pages(text: str) -> int:
    """Pages attendues, SEULEMENT pour la marge intérieure de départ d'une première composition (le vrai nombre est lu dans le PDF)."""
    return max(1, len(text) // (LINE_CHARS * 30))  # shortcut: ~30 lignes de 70 signes par page A5 ; la marge se recale dès la 2e passe


def _pdf_pages(pdf: Path) -> int:
    import pymupdf
    with pymupdf.open(pdf) as doc:
        return len(doc)


def table_line(cfg: dict) -> float:
    """Signes d'une ligne de tableau : 75 pour la charte par défaut au corps 0,85 (120 mm de texte, 11 pt), proportionnel à la largeur du
    texte et inverse du corps des tableaux. Marge intérieure `auto` comptée à son plancher (15 mm) : la tranche n'est pas encore connue."""
    m = cfg["margins_mm"]
    width = cfg["page"]["width_mm"] - m["outer"] - (m["inner"] if isinstance(m["inner"], (int, float)) else 15)
    return 75 * width / 120 * (11 * 0.85) / (cfg["font"]["size_pt"] * cfg["tables"]["size_scale"])


_IMAGE = re.compile(r'!\[(?:[^\]\\]|\\.)*\]\(\s*<?([^)\s>]+)>?(?:\s+"([^"]*)")?\s*\)')  # ![légende](chemin "6,2 cm")
_CM = re.compile(r"(\d+(?:[.,]\d+)?)\s*cm")


def prepare_images(pub, out: Path, texts: list[str], dpi: float) -> dict:
    """Copie dans `out/images/` les images citées par le texte (chemins relatifs à source/), sous des noms sans espace ni accent ;
    GIF et autres formats que le gabarit ne lit pas -> PNG, SVG -> PDF (PyMuPDF). Renvoie {chemin du Markdown : {"file", "w_cm", "px"}} :
    largeur naturelle = pixels à `dpi`, ou taille du dessin (SVG, PDF). Une image absente ou illisible n'y est pas (mdtyp la signale)."""
    import pymupdf
    files, dest = {}, out / "images"
    shutil.rmtree(dest, ignore_errors=True)
    base = (Path(pub) / "source").resolve()
    for src in dict.fromkeys(m[1] for t in texts for m in _IMAGE.finditer(t)):
        path = (base / src).resolve()
        if not path.is_file() or base not in path.parents:
            continue
        dest.mkdir(parents=True, exist_ok=True)
        name, ext = f"{len(files) + 1}-" + re.sub(r"[^A-Za-z0-9-]", "-", path.stem), path.suffix.lower()
        try:
            if ext in (".svg", ".pdf"):  # dessin : sa taille est celle de sa page
                with pymupdf.open(path) as d:
                    w_cm, px = d[0].rect.width / 72 * 2.54, None
                    (dest / (name + ".pdf")).write_bytes(d.convert_to_pdf() if ext == ".svg" else path.read_bytes())
                file = name + ".pdf"
            else:
                pix = pymupdf.Pixmap(str(path))
                w_cm, px = pix.width / dpi * 2.54, pix.width
                if ext in (".png", ".jpg", ".jpeg"):
                    file = name + ext
                    shutil.copyfile(path, dest / file)
                else:
                    file = name + ".png"
                    (pix if pix.colorspace and pix.colorspace.n in (1, 3) else pymupdf.Pixmap(pymupdf.csRGB, pix)).save(dest / file)
        except Exception:  # fichier abîmé ou format inconnu : comme une image absente
            continue
        files[src] = {"file": "images/" + file, "w_cm": w_cm, "px": px}
    return files


def image_issues(texts: list[str], files: dict, text_cm: float, min_dpi: float) -> list[dict]:
    """Contrôle des images : introuvables (erreur) ; résolution à leur taille dans le livre sous `min_dpi` (avertissement)."""
    missing, low = [], []
    for t in texts:
        for m in _IMAGE.finditer(t):
            info = files.get(m[1])
            if not info:
                missing.append(m[1])
                continue
            size = _CM.search(m[2] or "")
            w = min(float(size[1].replace(",", ".")) if size else info["w_cm"], text_cm)
            if info["px"] and info["px"] / (w / 2.54) < min_dpi - 0.5:
                low.append(f"{m[1]} ({info['px'] / (w / 2.54):.0f})")
    out = []
    if missing:
        out.append({"level": "error", "code": "image_introuvable", "message": f"{len(missing)} image(s) introuvable(s) dans source/ : {', '.join(dict.fromkeys(missing))}"})
    if low:
        low = list(dict.fromkeys(low))
        out.append({"level": "warning", "code": "image_basse_resolution", "message": f"{len(low)} image(s) sous {min_dpi:.0f} points par pouce à leur taille "
                    f"dans le livre (floues à l'impression) : {', '.join(low[:6])}{' …' if len(low) > 6 else ''}"})
    return out


def long_heads(heads: dict, cfg: dict) -> list[str]:
    """Titres (texte Markdown) trop larges pour le titre courant, mesurés par Typst (`trop-longs` du gabarit)."""
    names = {0: cfg.get("title", ""), -1: cfg.get("author", "")}
    return list(dict.fromkeys(t for n in heads.get("long", []) if (t := names.get(n) or heads["found"][n - 1])))


UNNUMBERED = "<!-- sans numéro -->"  # repère posé avant un titre que la charte ne numérote pas (cf. typed_numbers)


def typed_numbers(md: str, cfg: dict, whole: str = "") -> str:
    """`numbers.typed: hide` : aux niveaux que la charte numérote, les numéros tapés des titres (suites cohérentes « I. », « II. »…) sont
    retirés, la charte met les siens ; à ces niveaux, un titre sans numéro tapé (préface, préambule) reste sans numéro. Le texte n'est
    pas modifié : seulement ce qui est composé. `whole` : le livre entier, si `md` n'en est qu'un extrait (un « II. » seul n'est pas une suite)."""
    if cfg["numbers"]["typed"] != "hide" or cfg["numbering"] == "none":
        return md
    if whole:
        before, after = whole.split("\n"), typed_numbers(whole, cfg).replace(UNNUMBERED + "\n", UNNUMBERED + "\0").split("\n")
        titles = {a: b.replace("\0", "\n") for a, b in zip(before, after) if a.startswith("#")}
        return "\n".join(titles.get(l, l) for l in md.split("\n"))
    from .numerotations import detect
    deepest = _NUMBERING[cfg["numbering"]] + 1 + (cfg["top_level"] == "part")  # niveaux de « # » numérotés (les parties aussi)
    lines, done = md.split("\n"), set()
    for r in detect(md):
        if r.kind == "titres" and r.level <= deepest:
            for it in r.items:
                lines[it.line - 1] = "#" * r.level + " " + it.marker.rest.lstrip("—–- ")  # « I. — Le socialisme » : le tiret part aussi
                done.add(it.line - 1)
    levels = {len(lines[i]) - len(lines[i].lstrip("#")) for i in done}
    return "\n".join(UNNUMBERED + "\n" + l if i not in done and (m := re.match(r"(#{1,6}) ", l)) and len(m[1]) in levels else l
                     for i, l in enumerate(lines))


def _body(cfg: dict, texts: list[str], files: dict | None = None, heads: dict | None = None, chapters: int = 0) -> str:
    """Corps Typst des textes ; `heads` reçoit les titres de chapitre et de section, dans l'ordre (titres courants). `chapters` : chapitres
    numérotés avant cet extrait."""
    q = cfg["quotes"]
    heads = {"found": []} if heads is None else heads
    heads["short"] = cfg["running_heads"].get("short") or {}
    tables = {**cfg["tables"], "line": table_line(cfg)}
    numbers = {"depth": _NUMBERING[cfg["numbering"]] + (cfg["numbering"] != "none"), "styles": cfg["numbers"], "count": {"chapter": chapters}}
    return "\n".join(md_to_typ(citations(typed_numbers(t, cfg), q["block_lines"] * LINE_CHARS, q["inline_italic"]), cfg["top_level"],
                               q["guillemets"] == "auto", answers(cfg["rubrics"]), tables, {"files": files or {}}, heads,
                               cfg["opening"], numbers,
                               cfg["footnotes"]["margin_max_chars"] if cfg["footnotes"]["place"] == "margin" else 0) for t in texts)


def _chapters_before(md: str, whole: str, cfg: dict) -> int:
    """Nombre de chapitres numérotés du livre avant l'extrait `md` : son premier chapitre porte alors son vrai numéro."""
    mark = "#" * (1 + (cfg["top_level"] == "part")) + " "
    first = next((l for l in md.split("\n") if l.startswith(mark)), None)
    old = whole.split("\n")
    if first not in old:
        return 0
    new = typed_numbers("\n".join(old[:old.index(first)]), cfg, whole).split("\n")
    return sum(l.startswith(mark) and (not i or new[i - 1] != UNNUMBERED) for i, l in enumerate(new))


def preview(pub, md: str, progress=None, style: str | None = None, out: Path | None = None) -> tuple[Path, int]:
    """PDF provisoire d'un extrait (un chapitre) dans output/apercu/ (ou `out`) : charte du livre (ou `style`, au format du livre, avec
    ses ajustements), mais marge intérieure estimée sans connaître la tranche, pas de pages blanches d'imprimeur, numéros de page et de
    note comptés depuis l'extrait. Renvoie (pdf, pages)."""
    pub = Path(pub).resolve()
    cfg = load_config(pub, style)
    if style:  # shortcut: format du livre imposé après coup (marges proportionnelles non recalculées), à revoir si une charte change de format
               # comme la planche : le format est celui du livre, la charte n'en change que l'allure
        cfg["page"] = {**cfg["page"], **{k: load_config(pub)["page"][k] for k in ("width_mm", "height_mm")}}
    m = cfg["margins_mm"]
    if m["inner"] == "auto":
        m["inner"] = inner_margin_mm(0, m["outer"], cfg["printing"], _yaml(ROOT / "profiles" / "papiers.yaml"))
    out = Path(out) if out else pub / "output" / "apercu"
    out.mkdir(parents=True, exist_ok=True)
    files = prepare_images(pub, out, [md], cfg["quality"]["min_image_dpi"])
    whole = "\n\n".join(p.read_text(encoding="utf-8") for p in sorted((pub / "source").glob("*.md")))
    heads = {"found": []}
    body = _body({**cfg, "numbers": {**cfg["numbers"], "typed": "keep"}}, [typed_numbers(md, cfg, whole)], files, heads, _chapters_before(md, whole, cfg))
    write_book(out, {**cfg, "toc": {**cfg["toc"], "position": "none"}}, body, heads)
    _compile(out)
    return out / "interieur.pdf", _pdf_pages(out / "interieur.pdf")


def build(pub, style: str | None = None, profile: str | None = None, progress=None) -> Path:
    """Compose le livre. `progress(fraction)` (facultatif) suit l'avancement, pour une barre."""
    import pymupdf  # nombre de pages et format lus dans le PDF réellement compilé

    pub = Path(pub).resolve()
    cfg = load_config(pub, style, profile)
    sources = [p.read_text(encoding="utf-8") for p in sorted((pub / "source").glob("*.md"))]
    out = pub / "output"
    out.mkdir(exist_ok=True)
    files = prepare_images(pub, out, sources, cfg["quality"]["min_image_dpi"])
    heads = {"found": []}
    body = _body(cfg, sources, files, heads)
    pdf = out / "interieur.pdf"
    papers = _yaml(ROOT / "profiles" / "papiers.yaml")
    m = cfg["margins_mm"]
    auto = m["inner"] == "auto"  # marge intérieure = extérieure + supplément de reliure selon l'épaisseur du livre
    if auto:  # départ : les pages de la composition précédente (souvent les bonnes : une seule passe), sinon un ordre de grandeur, corrigé ensuite
        m["inner"] = inner_margin_mm(_pdf_pages(pdf) if pdf.is_file() else _guess_pages("".join(sources)), m["outer"], cfg["printing"], papers)
    bar = _Bar(progress, 2 if auto else 1) if progress else None
    # la marge intérieure dépend du nombre de pages, qui dépend d'elle ; Typst règle lui-même la table des matières
    converged = True
    for n in range(1, 7):
        write_book(out, cfg, body, heads)
        _compile(out)
        total = _pdf_pages(pdf)
        if bar:
            bar.end_pass()
        missing = -total % (math.lcm(2, cfg["printing"]["page_multiple"]) if cfg["even_pages"] else cfg["printing"]["page_multiple"])
        if not auto:
            break
        wanted = inner_margin_mm(total + missing, m["outer"], cfg["printing"], papers)
        converged = abs(wanted - m["inner"]) < 0.05
        if converged or n == 6:  # après 6 passes, le livre hésite entre deux nombres de pages : la marge ne bouge plus
            break
        m["inner"] = wanted
    if missing:  # pages blanches de l'imprimeur, en fin de livre : elles ne déplacent rien
        with pymupdf.open(pdf) as doc:
            for _ in range(missing):
                doc.new_page(width=doc[0].rect.width, height=doc[0].rect.height)
            doc.save(out / "complet.pdf", garbage=1)
        os.replace(out / "complet.pdf", pdf)
    with pymupdf.open(pdf) as doc:
        pages, rect = len(doc), doc[0].rect
        issues = validate(doc, "\n".join(typed_numbers(x, cfg) for x in sources), cfg)  # les titres tels que composés
    issues += image_issues(sources, files, (cfg["page"]["width_mm"] - m["inner"] - m["outer"]) / 10, cfg["quality"]["min_image_dpi"])
    (out / "titres_courants.yaml").write_text(yaml.safe_dump(long_heads(heads, cfg), allow_unicode=True, sort_keys=False),
                                              encoding="utf-8")  # questions de la relecture (revision._long_heads)
    page = cfg["page"]
    cover = cover_dimensions(pages, page["width_mm"], page["height_mm"], cfg["printing"], papers)
    if auto:
        cover["inner_margin_mm"] = m["inner"]
        cover["inner_margin"] = ("calculée (extérieure + supplément de reliure selon la tranche)" if cover["binding"] == "perfect"
                                 else f"fixée par la reliure ({cover['binding']} : extérieure + {cfg['printing']['gutter']['base_mm']} mm, "
                                      f"{cfg['printing']['gutter']['min_inner_mm']} mm au moins)")
        if cover["caliper_source"] == "estimated":
            cover["warnings"].append("La marge intérieure calculée repose sur une épaisseur de papier ESTIMÉE, non garantie.")
        if not converged:
            cover["warnings"].append("La marge intérieure n'a pas fini de se stabiliser (le nombre de pages varie avec la marge).")
    if abs(rect.width * 25.4 / 72 - page["width_mm"]) > 0.5 or abs(rect.height * 25.4 / 72 - page["height_mm"]) > 0.5:
        cover["warnings"].append("Le format du PDF ne correspond pas au format fermé configuré.")
    if missing:
        cover["blank_pages_added_for_printer"] = missing
    svg = template_svg(cover)
    (out / "couverture.svg").write_text(svg, encoding="utf-8")
    with pymupdf.open(stream=svg.encode("utf-8"), filetype="svg") as g:  # export PDF du gabarit
        (out / "couverture.pdf").write_bytes(g.convert_to_pdf())
    (out / "couverture.yaml").write_text(yaml.safe_dump(cover, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (out / "controle.yaml").write_text(yaml.safe_dump(issues, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (out / "build.yaml").write_text(yaml.safe_dump({"editorium": __version__, "config": cfg}, allow_unicode=True),
                                    encoding="utf-8")
    return pdf
