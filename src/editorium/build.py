"""Chaîne : dossier de publication -> LaTeX -> PDF -> dimensions de couverture."""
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
from .mdtex import LINE_CHARS, citations, escape, md_to_tex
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
_CHAPTER_START = {"right": "right", "any": "any"}


_ALIGN = {"left": "\\raggedright", "center": "\\centering", "right": "\\raggedleft", "justify": ""}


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


def _headings_tex(cfg: dict, specs: dict) -> tuple[str, dict]:
    """LaTeX des titres (titlesec) généré depuis les réglages par niveau ; renvoie aussi les styles de partie."""
    s, fonts = cfg["font"]["size_pt"], {}

    def style(sp, align=True, sized=True):
        fam = sp["family"]
        if fam in ("serif", "sans"):
            fam_cmd = {"serif": "\\rmfamily", "sans": "\\sffamily"}[fam]
        else:  # nom de police installée : une commande par police
            fam_cmd = "\\hfont" + "".join(chr(65 + int(d)) for d in str(fonts.setdefault(fam, len(fonts))))
        size = f"\\fontsize{{{round(s * sp['scale'], 2)}pt}}{{{round(s * sp['scale'] * 1.2, 2)}pt}}\\selectfont" if sp["scale"] and sized else ""
        return ("\\normalfont\\hyphenpenalty=10000 " + ("\\bfseries" if sp["bold"] else "") + ("\\itshape" if sp["italic"] else "")
                + fam_cmd + (_ALIGN[sp["align"]] if align else "") + size)

    h = cfg["headings"]
    spacing = {"chapter": f"{round(s * h['chapter_drop'], 1)}pt}}{{{round(s * h['chapter_after'], 1)}pt",
               "section": "2.2ex plus .4ex}{1.2ex", "subsection": "1.8ex plus .4ex}{1ex",
               "subsubsection": "1.4ex plus .3ex}{.8ex"}
    lines = []
    for name in ("chapter", "section", "subsection", "subsubsection"):
        if name not in specs or name == "rubric":  # sous-sous-section : réglage de la classe `book` sauf si la charte la définit
            continue
        num = cfg["numbers"].get(name)
        if num:  # numéro : forme choisie par la charte ; seul au-dessus du titre (line: own) ou devant lui
            lines.append(f"\\renewcommand\\the{name}{{\\{num['style']}{{{name}}}}}")
            label = f"\\the{name}".join(escape(x) for x in num["label"].split("{n}"))
        place = (num or {}).get("line")
        if place == "margin":  # le numéro seul : « Chapitre I » en grand ne tiendrait pas dans la marge
            label = f"\\the{name}"
        own, sep = place in ("own", "margin"), "1ex"
        shape = "[display]" if own else "[block]" if name == "chapter" else ""
        label = (label if num else f"\\the{name}") + ("" if own else "\\quad")
        if place == "margin":  # seul dans la marge extérieure, sur la ligne de base du titre (la ligne du numéro est reprise par le titre)
            label, sep = f"\\numeroenmarge{{\\fontsize{{{round(s * 2.8, 2)}pt}}{{{round(s * 2.8, 2)}pt}}\\selectfont {label}}}", "-\\baselineskip"
        lines.append(f"\\titleformat{{\\{name}}}{shape}{{{style(specs[name])}}}{{{label}}}{{{sep if own else '0pt'}}}{{}}")
        lines.append(f"\\titlespacing*{{\\{name}}}{{0pt}}{{{spacing[name]}}}")
    defs = [f"\\newfontfamily\\hfont{''.join(chr(65 + int(d)) for d in str(i))}{{{name}}}" for name, i in fonts.items()]
    return "\n".join(defs + lines), {"RUBRIC_STYLE": style(specs["rubric"]), "PART_STYLE": style(specs["part"], align=False, sized=False), "PART_ALIGN": _ALIGN[specs["part"]["align"]]}


def _margin_notes_tex(cfg: dict) -> str:
    """Notes dans la marge extérieure (`footnotes.place: margin`) ; marginfix les empile sans chevauchement ni débordement en bas de page."""
    if cfg["footnotes"]["place"] != "margin":
        return ""
    return ("\\usepackage{marginfix}\n\\setlength\\marginparsep{4mm}\\setlength\\marginparpush{4pt}"
            f"\\setlength\\marginparwidth{{{round(cfg['margins_mm']['outer'] - 4 - cfg['quality']['min_outer_mm'], 1)}mm}}\n"
            "\\newcommand\\notemarge[1]{\\footnotemark\\marginpar{\\footnotesize\\raggedright\\hyphenpenalty=50\\setlength\\parindent{0pt}\\textsuperscript{\\thefootnote}\\,#1}}")


_BLANK_PAGE = "\\thispagestyle{empty}\\null\\clearpage"


def front_pages(cfg: dict) -> int:
    """Nombre de pages de début composées (chaque groupe occupe un recto et son verso) : 0 = ni faux-titre, ni page de titre, ni
    dédicace, ni épigraphe (`\\maketitle` seul). Dédicace ou épigraphe sans page de titre : \\maketitle et son verso comptent."""
    f = cfg["front"]
    n = 2 * f["half_title"] + 2 * f["title_page"]
    extra = 2 * bool(f["dedication"].strip()) + 2 * bool(f["epigraph"].strip())
    return n + extra + (2 if extra and not n else 0)


def _pagestyle_tex(cfg: dict) -> str:
    """Styles de page : `plain` (ouverture de chapitre : numéro en bas, centré, même quand il est en haut ailleurs) et `courant` (autres pages :
    titres courants `running_heads`, numéro en bas ou en haut côté extérieur). Les titres viennent des marques `\\courantchapter{n}{…}`
    et `\\courantsection{n}{…}` que mdtex écrit après chaque titre (n = rang du titre, `heads["found"]`) ; un titre plus large que la
    ligne n'est pas imprimé et son rang est écrit au journal (`Editorium titre courant trop long: n`, « livre » = titre du livre)."""
    rh, s = cfg["running_heads"], cfg["font"]["size_pt"]
    size = f"\\fontsize{{{round(s * rh['size_scale'], 2)}pt}}{{{round(s * rh['size_scale'] * 1.2, 2)}pt}}\\selectfont"
    shape = {"italic": "\\itshape", "smallcaps": "\\scshape", "upright": ""}[rh["style"]]
    short = rh.get("short") or {}
    src = {"none": "", "chapter": "\\leftmark", "section": "\\rightmark"}
    for k in ("title", "author"):
        text = cfg.get(k, "")
        src[k] = f"\\courantde{{livre}}{{{escape(short.get(text, text))}}}"
    head = lambda k: f"\\courant{{{src[rh[k]]}}}" if rh[k] != "none" else ""
    folio = rh["folio"] == "head"
    lines = [
        # point final retiré, usage des titres courants (« Conséquences. » -> « Conséquences » ; « ? » et « ! » gardés)
        r"\ExplSyntaxOn\NewDocumentCommand\sanspoint{m}{\tl_set:Nn\l_tmpa_tl{#1}\regex_replace_once:nnN{[\.\:\;]\s*\Z}{}\l_tmpa_tl"
        r"\tl_use:N\l_tmpa_tl}\ExplSyntaxOff",
        r"\renewcommand\chaptermark[1]{}\renewcommand\sectionmark[1]{}",  # marques écrites par mdtex (\courantchapter, \courantsection)
        r"\newcommand\courantchapter[2]{\markboth{\courantde{#1}{#2}}{\courantde{#1}{#2}}}\newcommand\courantsection[2]{\markright{\courantde{#1}{#2}}}",
        # titre courant : dans la largeur de la ligne (moins la place du numéro de page s'il est en haut), sinon rien et son rang au journal
        r"\NewDocumentCommand\courantde{mm}{\sbox0{\sanspoint{#2}}\ifdim\wd0>\dimen0 \typeout{Editorium titre courant trop long: #1}\else\usebox0\fi}",
        "\\newcommand\\courant[1]{{\\normalfont" + size + shape
        + ("\\dimen0=\\dimexpr\\headwidth-4em\\relax" if folio else "\\dimen0=\\headwidth") + "\\nouppercase{#1}}}",
        "\\fancypagestyle{plain}{\\fancyhf{}\\fancyfoot[C]{\\thepage}\\renewcommand{\\headrulewidth}{0pt}}",  # ouverture : numéro en bas
        "\\fancypagestyle{courant}{\\fancyhf{}\\renewcommand{\\headrulewidth}{0pt}"
        + f"\\fancyhead[CE]{{{head('left')}}}\\fancyhead[CO]{{{head('right')}}}"
        + ("\\fancyhead[LE,RO]{{\\normalfont" + size + "\\thepage}}" if folio else "\\fancyfoot[C]{\\thepage}") + "}",
        "\\pagestyle{courant}",
    ]
    return "\n".join(lines)


def _front_tex(cfg: dict) -> str:
    """Faux-titre, verso blanc, page de titre, verso (mentions légales) ; sans numéro de page. `\\maketitle` si rien n'est demandé."""
    f, s = cfg["front"], cfg["font"]["size_pt"]
    if not front_pages(cfg):
        return "\\maketitle"
    if not (f["half_title"] or f["title_page"]):  # dédicace ou épigraphe seulement : la page de titre simple, puis elles
        return "\\maketitle\\cleardoublepage\n" + _dedication_tex(cfg)
    size = lambda k, t, extra="": f"{{{extra}\\fontsize{{{round(s * k, 2)}pt}}{{{round(s * k * 1.2, 2)}pt}}\\selectfont {t}\\par}}"
    title, author = escape(cfg.get("title", "")), escape(cfg.get("author", ""))
    out = []
    if f["half_title"]:
        out.append("\\thispagestyle{empty}\\null\\vfill\\begin{center}" + size(1.8, title) + "\\end{center}\\vfill\\clearpage" + _BLANK_PAGE)
    if f["title_page"]:
        block = [size(2.2, title, "\\bfseries ")]
        if f["subtitle"]:
            block.append("\\vskip 1em" + size(1.3, escape(f["subtitle"]), "\\itshape "))
        block.append("\\vskip 3em" + size(1.3, author))
        if f["translator"]:
            block.append("\\vskip 1em" + size(1.0, "traduit par " + escape(f["translator"])))
        pub = size(1.0, escape(f["publisher"])) if f["publisher"] else ""
        out.append("\\thispagestyle{empty}\\null\\vskip 0.2\\textheight\\begin{center}" + "".join(block) + "\\end{center}\\vfill\\begin{center}" + pub + "\\end{center}\\clearpage")
        lines = ([escape(f["copyright"])] if f["copyright"] else []) + ([f"ISBN : {escape(f['isbn'])}"] if f["isbn"] else []) \
            + ([f"Dépôt légal : {escape(f['legal_deposit'])}"] if f["legal_deposit"] else []) + ([f"Imprimé par {escape(f['printer'])}"] if f["printer"] else [])
        out.append("\\thispagestyle{empty}\\null\\vfill{\\footnotesize\\raggedright " + "\\par\\smallskip ".join(lines) + "\\par}\\clearpage"
                   if f["legal"] and lines else _BLANK_PAGE)
    return "\n".join(out + [_dedication_tex(cfg)])


def _dedication_tex(cfg: dict) -> str:
    """Dédicace puis épigraphe, chacune sur un recto (en haut, au tiers, alignée à droite, en italique) avec son verso blanc."""
    f, out = cfg["front"], []
    if f["dedication"].strip():
        out.append("\\thispagestyle{empty}\\null\\vskip 0.25\\textheight{\\raggedleft\\itshape " + escape(f["dedication"].strip()) + "\\par}\\clearpage" + _BLANK_PAGE)
    if f["epigraph"].strip():
        who = f"\\par\\vskip 0.8em\\raggedleft\\upshape --- {escape(f['epigraph_author'].strip())}" if f["epigraph_author"].strip() else ""
        out.append("\\thispagestyle{empty}\\null\\vskip 0.25\\textheight\\hfill\\begin{minipage}{0.65\\textwidth}\\raggedright\\itshape "
                   + escape(f["epigraph"].strip()) + who + "\\par\\end{minipage}\\par\\clearpage" + _BLANK_PAGE)
    return "\n".join(out)


_OPENING = {"none": r"\newcommand\ouverture[2]{#1#2}", "smallcaps": r"\newcommand\ouverture[2]{\textsc{#1#2}}",
            "lettrine": r"\usepackage{lettrine}\newcommand\ouverture[2]{\lettrine[lines=2]{#1}{#2}}"}  # 1er mot d'un chapitre (mdtex)


def _scene_tex(sep: str) -> str:
    """Séparateur de scène (`***` du Markdown) : filet, ligne blanche, ou texte centré (« ⁂ », « * * * »)."""
    inner = {"rule": r"\hrule", "blank": ""}.get(sep, r"{\centering " + escape(sep) + r"\par}")
    return r"\newcommand\separateur{\par\bigskip" + inner + r"\bigskip}"


def render_tex(cfg: dict, body: str, extra_blank: int = 0) -> str:
    f, p, m = cfg["font"], cfg["page"], cfg["margins_mm"]
    s, h = f["size_pt"], cfg["headings"]
    part = cfg["top_level"] == "part"  # les parties (niveau -1) sont numérotées dès secnumdepth >= -1
    specs = level_specs(cfg)
    heads, part_vals = _headings_tex(cfg, specs)
    ind = cfg["paragraph"]["indent_mm"]
    toc = cfg["toc"]
    entries = ["part", "chapter", "section", "subsection"][:{"chapter": 2, "section": 3, "subsection": 4}[toc["depth"]]]
    empty = body and not re.search(r"\\(?:" + "|".join(entries) + r")[\[{]", body)  # aucun titre à y mettre : pas de page « Table des matières » vide
    toc_tex = ("" if toc["position"] == "none" or empty else
               (f"\\renewcommand\\contentsname{{{escape(toc['title'])}}}" if toc["title"] else "") + "\\tableofcontents\n")
    ch = "1em" if part else "0em"  # chapitres en retrait sous les parties
    vals = {**part_vals, "TOC": toc_tex if toc["position"] == "end" else "", "TOC_START": toc_tex if toc["position"] == "start" else "", "TOC_DEPTH": {"chapter": 0, "section": 1, "subsection": 2}[toc["depth"]],
            "TOC_CH_INDENT": ch, "TOC_SEC_INDENT": "2.5em" if part else "1.5em", "TOC_SUB_INDENT": "4.5em" if part else "3.5em", "HEADINGS": heads, "PARINDENT": "" if ind is None else f"\\setlength{{\\parindent}}{{{ind}mm}}",
            "SECNUMDEPTH": _NUMBERING[cfg["numbering"]] - (cfg["numbering"] == "none" and part), "CHAPTER_START": _CHAPTER_START[cfg["chapter_start"]],
            "SIDES": "oneside" if cfg["printing"]["recto_only"] else "twoside",
            "END_PAGES": ("\\cleardoublepage" if cfg["even_pages"] else "\\clearpage") + _BLANK_PAGE * extra_blank,
            "SANSFONT": f["sans"], "PAGE_BOTTOM": r"\raggedbottom" if cfg["ragged_bottom"] else r"\flushbottom",
            "H1": round(s * specs["chapter"]["scale"], 2), "H1L": round(s * specs["chapter"]["scale"] * 1.2, 2),
            "PART": round(s * specs["part"]["scale"], 2), "PARTL": round(s * specs["part"]["scale"] * 1.2, 2),
            "PART_SHIFT": m["bottom"] - m["top"], "CHAPTER_DROP": round(s * h["chapter_drop"], 1), "CHAPTER_AFTER": round(s * h["chapter_after"], 1),"FONT": f["main"], "LANGUAGE": cfg["language"], "WIDTH": p["width_mm"], "HEIGHT": p["height_mm"],
            "INNER": m["inner"], "OUTER": m["outer"], "TOP": m["top"], "BOTTOM": m["bottom"],
            "SIZE": f["size_pt"],
            "QUOTE_INDENT": cfg["quotes"]["indent_mm"], "QUOTE_SPACE": cfg["quotes"]["space_pt"],
            "QUOTE_STYLE": "\\itshape" if cfg["quotes"]["italic"] else "",
            "LIST_INDENT": cfg["lists"]["indent_mm"], "LIST_SEP": cfg["lists"]["label_sep_mm"],
            "LIST_ITEMSEP": cfg["lists"]["item_gap_pt"], "LIST_SPACE": cfg["lists"]["space_pt"],
            "LIST_BULLET": escape(cfg["lists"]["bullet"]),
            "TABSIZE": round(s * cfg["tables"]["size_scale"], 2), "TABLEAD": round(s * cfg["tables"]["size_scale"] * 1.2, 2),
            "TABHEADSIZE": round(s * cfg["tables"]["size_scale"] * cfg["tables"]["head_scale"], 2),
            "TABHEADLEAD": round(s * cfg["tables"]["size_scale"] * cfg["tables"]["head_scale"] * 1.2, 2),
            "FOOTSIZE": round(s * cfg["footnotes"]["size_scale"], 2),
            "FOOTLEAD": round(s * cfg["footnotes"]["size_scale"] * f["leading"], 3), "LEADING": round(f["size_pt"] * f["leading"], 3),
            "JUSTIFY": "" if cfg["justify"] else "\\raggedright",
            "PAGESTYLE": _pagestyle_tex(cfg), "HEADSEP": cfg["running_heads"]["gap_mm"],
            "HEADHEIGHT": round(max(s * cfg["running_heads"]["size_scale"] * 1.2, 12), 2),
            "MARGIN_NOTES": _margin_notes_tex(cfg), "OPENING": _OPENING[cfg["opening"]], "SCENE": _scene_tex(cfg["scene_break"]),
            "FRONT": _front_tex(cfg), "TITLE": escape(cfg.get("title", "")), "AUTHOR": escape(cfg.get("author", "")), "BODY": body}
    tex = (ROOT / "templates" / "interieur.tex").read_text(encoding="utf-8")
    for k, v in vals.items():
        tex = tex.replace(f"<<{k}>>", str(v))
    return tex


_SHIPOUT = re.compile(r"\[-?\d+(?=[\]{<\s]|$)")  # « [12] » : LuaLaTeX vient de sortir une page (pas « [2026/… » d'une date de paquet)


CANCELLED = "Composition annulée."
_RUNNING: dict = {}  # fil d'exécution -> LuaLaTeX en cours, pour cancel()
_CANCELLED: set = set()  # fils dont la composition est annulée : leur LuaLaTeX suivant ne démarre pas


def cancel(thread_id: int) -> None:
    """Annule la composition du fil `thread_id` (interface : bouton « Annuler », ou livre quitté) : son LuaLaTeX est arrêté et aucun
    autre ne démarre dans ce fil (une comparaison de chartes en lance plusieurs). `uncancel` le libère quand son travail est fini."""
    _CANCELLED.add(thread_id)
    if (p := _RUNNING.get(thread_id)) is not None:
        p.kill()


def uncancel(thread_id: int) -> None:
    _CANCELLED.discard(thread_id)


def _compile(out: Path, tex: Path, on_page=None) -> None:
    """Lance LuaLaTeX ; `on_page(n)` est appelé à chaque page sortie (n pages depuis le début de cette passe)."""
    lualatex = shutil.which("lualatex")
    if not lualatex:
        raise SystemExit("lualatex introuvable dans le PATH (voir docs/SETUP.md).")
    me = threading.get_ident()
    if me in _CANCELLED:
        raise SystemExit(CANCELLED)
    p = _RUNNING[me] = subprocess.Popen([lualatex, "-interaction=nonstopmode", "-halt-on-error", tex.name], cwd=out, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    log = []

    def read():  # lu à part : wait() garde ainsi sa limite de temps
        n = 0
        for line in p.stdout:
            log.append(line)
            if on_page and (k := len(_SHIPOUT.findall(line))):
                n += k
                on_page(n)
    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        code = p.wait(timeout=1800)  # sans limite, un blocage figerait aussi les travaux de l'interface
    except subprocess.TimeoutExpired:
        p.kill()
        raise SystemExit(f"LuaLaTeX n'a pas fini en 30 minutes : arrêté, voir {out / 'interieur.log'}") from None
    finally:
        _RUNNING.pop(me, None)
    reader.join()
    if me in _CANCELLED:
        raise SystemExit(CANCELLED)
    if code:
        raise SystemExit(f"Échec LuaLaTeX, voir {out / 'interieur.log'}\n{''.join(log)[-800:]}")


class _Bar:
    """Avancement d'une composition, pour une barre : pages sorties / pages attendues, sur le nombre de passes prévu.
    `report(fraction)` reçoit une valeur entre 0 et 0,99 (la fin est dite par le retour de build)."""

    def __init__(self, report, pages: int, passes: int):
        self.report, self.pages, self.passes, self.done = report, max(pages, 1), passes, 0

    def page(self, n: int) -> None:
        if self.report:  # une passe de plus que prévu : le total grandit (l'interface ne fait jamais reculer la barre)
            self.report(min(0.99, (self.done + min(n, self.pages) / self.pages) / max(self.passes, self.done + 1)))

    def end_pass(self, pages: int) -> None:
        self.done, self.pages = self.done + 1, max(pages, 1)


def _guess_pages(text: str) -> int:
    """Pages attendues, SEULEMENT pour la barre d'avancement d'une première composition (le vrai nombre est lu dans le PDF)."""
    return max(1, len(text) // (LINE_CHARS * 30))  # shortcut: ~30 lignes de 70 signes par page A5 ; la barre se recale dès la 2e passe


def _pdf_pages(pdf: Path) -> int:
    import pymupdf
    with pymupdf.open(pdf) as doc:
        return len(doc)


def _compile_book(out: Path, tex: Path, cfg: dict, bar: _Bar | None = None) -> None:
    """Compile ; avec une table des matières, recommence tant que la passe change la table (`.toc`) : la 2e lui fait lire les numéros de
    page de la 1re, une 3e les corrige quand la table, devenue plus longue, a décalé les chapitres. Table inchangée : numéros justes, on s'arrête."""
    toc = out / "interieur.toc"
    for _ in range(4 if cfg["toc"]["position"] != "none" else 1):
        before = toc.read_bytes() if toc.is_file() else None
        _compile(out, tex, bar and bar.page)
        if bar:
            bar.end_pass(_pdf_pages(out / "interieur.pdf"))
        if toc.is_file() and toc.read_bytes() == before:
            break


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
    GIF et autres formats que LuaLaTeX ne lit pas -> PNG, SVG -> PDF (PyMuPDF). Renvoie {chemin du Markdown : {"file", "w_cm", "px"}} :
    largeur naturelle = pixels à `dpi`, ou taille du dessin (SVG, PDF). Une image absente ou illisible n'y est pas (mdtex la signale)."""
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


_LONG_HEAD = re.compile(r"Editorium titre courant trop long: (\w+)")


def long_heads(log: str, found: list[str], cfg: dict) -> list[str]:
    """Titres (texte Markdown) trop larges pour le titre courant, d'après le journal de LuaLaTeX ; « livre » = titre ou auteur du livre."""
    out = []
    for n in dict.fromkeys(_LONG_HEAD.findall(log)):
        if n == "livre":
            rh = cfg["running_heads"]
            out += [cfg.get(k, "") for k in ("title", "author") if k in (rh["left"], rh["right"])]
        elif n.isdigit() and 0 < int(n) <= len(found):
            out.append(found[int(n) - 1])
    return list(dict.fromkeys(t for t in out if t))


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


def _body(cfg: dict, texts: list[str], files: dict | None = None, heads: dict | None = None) -> str:
    """Corps LaTeX des textes ; `heads` reçoit dans `found` les titres de chapitre et de section, dans l'ordre (titres courants)."""
    q = cfg["quotes"]
    heads = {"short": cfg["running_heads"].get("short") or {}, "found": []} if heads is None else heads
    tables = {**cfg["tables"], "line": table_line(cfg)}
    figures = {**cfg["images"], "files": files or {}}
    return "\n".join(md_to_tex(citations(typed_numbers(t, cfg), q["block_lines"] * LINE_CHARS, q["inline_italic"]), cfg["top_level"],
                               q["guillemets"] == "auto", answers(cfg["rubrics"]), tables, figures, heads, cfg["opening"] != "none",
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
    import pymupdf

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
    tex = out / "interieur.tex"
    files = prepare_images(pub, out, [md], cfg["quality"]["min_image_dpi"])
    whole = "\n\n".join(p.read_text(encoding="utf-8") for p in sorted((pub / "source").glob("*.md")))
    body = _body({**cfg, "numbers": {**cfg["numbers"], "typed": "keep"}}, [typed_numbers(md, cfg, whole)], files)
    tex.write_text(render_tex({**cfg, "toc": {**cfg["toc"], "position": "none"}}, f"\\setcounter{{chapter}}{{{_chapters_before(md, whole, cfg)}}}\n" + body), encoding="utf-8")
    _compile(out, tex, _Bar(progress, _guess_pages(md), 1).page)
    with pymupdf.open(out / "interieur.pdf") as doc:
        return out / "interieur.pdf", len(doc)


def build(pub, style: str | None = None, profile: str | None = None, progress=None) -> Path:
    """Compose le livre. `progress(fraction)` (facultatif) suit l'avancement, pour une barre."""
    import pymupdf  # nombre de pages et format lus dans le PDF réellement compilé

    pub = Path(pub).resolve()
    cfg = load_config(pub, style, profile)
    sources = [p.read_text(encoding="utf-8") for p in sorted((pub / "source").glob("*.md"))]
    out = pub / "output"
    out.mkdir(exist_ok=True)
    files = prepare_images(pub, out, sources, cfg["quality"]["min_image_dpi"])
    heads = {"short": cfg["running_heads"].get("short") or {}, "found": []}
    body = _body(cfg, sources, files, heads)
    tex, pdf = out / "interieur.tex", out / "interieur.pdf"
    papers = _yaml(ROOT / "profiles" / "papiers.yaml")
    m = cfg["margins_mm"]
    auto = m["inner"] == "auto"  # marge intérieure = extérieure + supplément de reliure selon l'épaisseur du livre
    if auto:  # départ : le nombre de pages de la composition précédente (souvent le bon : une seule composition au lieu de deux)
        m["inner"] = inner_margin_mm(_pdf_pages(pdf) if pdf.is_file() else 0, m["outer"], cfg["printing"], papers)
    # repère : le PDF précédent s'il existe ; passes prévues : table des matières (x2) et marge recalculée une fois (x2)
    bar = _Bar(progress, _pdf_pages(pdf) if pdf.is_file() else _guess_pages("".join(sources)),
               (2 if cfg["toc"]["position"] != "none" else 1) * (2 if auto else 1)) if progress else None
    converged = True
    for _ in range(4):  # le nombre de pages dépend des marges : on recompose jusqu'à stabilité
        tex.write_text(render_tex(cfg, body), encoding="utf-8")
        _compile_book(out, tex, cfg, bar)
        with pymupdf.open(pdf) as doc:
            pages = len(doc)
        missing = -pages % cfg["printing"]["page_multiple"]
        if missing:  # contrainte de l'imprimeur : pages blanches en fin (les pages précédentes ne bougent pas)
            tex.write_text(render_tex(cfg, body, missing), encoding="utf-8")
            _compile_book(out, tex, cfg, bar)
            with pymupdf.open(pdf) as doc:
                pages = len(doc)
        if not auto:
            break
        wanted = inner_margin_mm(pages, m["outer"], cfg["printing"], papers)
        converged = abs(wanted - m["inner"]) < 0.05
        if converged:
            break
        m["inner"] = wanted
    with pymupdf.open(pdf) as doc:
        pages, rect = len(doc), doc[0].rect
        issues = validate(doc, (out / "interieur.log").read_text(encoding="utf-8", errors="replace"),
                          "\n".join(typed_numbers(x, cfg) for x in sources), cfg)  # les titres tels que composés
    issues += image_issues(sources, files, (cfg["page"]["width_mm"] - m["inner"] - m["outer"]) / 10, cfg["quality"]["min_image_dpi"])
    log = (out / "interieur.log").read_text(encoding="utf-8", errors="replace")
    (out / "titres_courants.yaml").write_text(yaml.safe_dump(long_heads(log, heads["found"], cfg), allow_unicode=True, sort_keys=False),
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
