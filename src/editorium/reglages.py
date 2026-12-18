"""Réglages du livre choisis dans l'interface (charte, papier, tranche) : lecture et écriture de config/publication.yaml.

L'écriture change UNE ligne du fichier et laisse le reste (commentaires compris) tel quel ; seul un fichier écrit en notation
`{ … }` sur une ligne est réécrit en entier (les commentaires y sont perdus).
"""
import copy
import json
import re
from pathlib import Path

import yaml

from . import build as _build
from .build import BASE_STYLES, ROOT, _merge, _yaml, apply_density, front_pages, level_specs, load_config, scale_margins, style_file, style_names, write
from .checkconfig import MARGIN_NOTES_MIN
from .cover import inner_margin_mm

KEYS = {"style": ["style"], "papier": ["printing", "interior", "paper"], "epaisseur": ["printing", "interior", "caliper_mm"],
        "multiple": ["printing", "page_multiple"], "reliure": ["printing", "binding"], "recto": ["printing", "recto_only"],
        "haut": ["top_level"]}  # haut : les titres de niveau 1 sont des parties ou des chapitres
# Reliures proposées à la création du livre (choix de l'utilisateur, 2026-12-11) : valeur de `printing.binding`, libellé.
RELIURES = [["perfect", "Dos carré collé (livre)"], ["saddle", "Agrafée (brochure, jusqu'à 64 pages)"],
            ["spiral", "Spirale ou anneaux (mémoire, rapport)"], ["none", "Sans reliure (impression maison)"]]


def styles() -> dict:
    """{nom de charte : première ligne de commentaire de son fichier}, la charte par défaut d'abord, celles de l'utilisateur à la fin."""
    out = {}
    for name in style_names():
        first = style_file(name).read_text(encoding="utf-8").split("\n", 1)[0]
        out[name] = first.lstrip("# ").strip() if first.startswith("#") else ""
    return out


_FLOW = re.compile(r"(?:[ \t]*(?:#.*)?\n)*[ \t]*\{")  # fichier entier en notation `{ … }`


def set_yaml_value(text: str, path: list[str], value) -> str:
    """`text` avec la clé `path` (ex. ["printing", "interior", "caliper_mm"]) à `value`, les autres lignes inchangées."""
    if _FLOW.match(text):
        return _rewrite(text, path, value)
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    start, end, indent = 0, len(lines), 0
    for depth, key in enumerate(path):
        found = next((i for i in range(start, end) if re.match(rf"^{' ' * indent}{re.escape(key)}:(\s|$)", lines[i])), None)
        last = depth == len(path) - 1
        if found is not None and not last and lines[found].split(":", 1)[1].split("#")[0].strip():
            return _rewrite(text, path, value)  # notation « { … } » sur une ligne : on réécrit le fichier
        if last or found is None:
            for k in path[depth:-1]:  # clés intermédiaires absentes : créées à la suite
                lines.insert(end, f"{' ' * indent}{k}:")
                end, indent = end + 1, indent + 2
            if found is not None and last:
                lines[found] = f"{' ' * indent}{path[-1]}: {_scalar(value)}"
            else:
                lines.insert(end, f"{' ' * indent}{path[-1]}: {_scalar(value)}")
            break
        j = found + 1  # le bloc de cette clé : les lignes plus décalées, vides ou en commentaire
        while j < end and (not lines[j].strip() or lines[j].lstrip().startswith("#") or len(lines[j]) - len(lines[j].lstrip()) > indent):
            j += 1
        while j > found + 1 and (not lines[j - 1].strip() or lines[j - 1].lstrip().startswith("#")):
            j -= 1  # les lignes vides et commentaires de fin appartiennent à la suite
        start, end, indent = found + 1, j, indent + 2
    return "\n".join(lines) + "\n"


def _scalar(value) -> str:
    if isinstance(value, str) and "\n" in value:  # sur une seule ligne du fichier : « \n » écrit entre guillemets
        return json.dumps(value, ensure_ascii=False)
    return yaml.safe_dump(value, default_flow_style=True, allow_unicode=True, width=10**6).split("\n")[0]  # width : jamais de coupure de ligne


def _rewrite(text: str, path: list[str], value=None, remove: bool = False) -> str:
    """Le fichier entier réécrit (clés en notation `{ … }` sur une ligne) avec `path` changé ou retiré ; les commentaires sont perdus."""
    data = yaml.safe_load(text) or {}
    node = data
    for k in path[:-1]:
        if remove and not isinstance(node.get(k), dict):
            return text
        node = node.setdefault(k, {})
    if remove:
        node.pop(path[-1], None)
    else:
        node[path[-1]] = value
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=10**6)


def set_setting(pub, key: str, value) -> None:
    """Écrit un réglage (`style`, `papier`, `epaisseur`, `multiple`) après l'avoir vérifié ; refuse (et ne touche à rien) s'il est invalide."""
    pub = Path(pub)
    if key not in KEYS:
        raise ValueError(f"Réglage inconnu : {key}")
    if key == "style" and value not in styles():
        raise ValueError(f"Charte inconnue : {value}")
    if key == "papier" and value not in _yaml(ROOT / "profiles" / "papiers.yaml"):
        raise ValueError(f"Papier inconnu : {value}")
    if key == "epaisseur":
        try:
            value = None if str(value).strip() == "" else float(str(value).replace(",", "."))
        except ValueError:
            raise ValueError("Épaisseur en millimètres, par exemple 0,10.") from None
        if value is not None and not 0.03 <= value <= 0.5:
            raise ValueError("Une feuille mesure entre 0,03 et 0,5 mm d'épaisseur.")
    if key == "reliure" and value not in dict(RELIURES):
        raise ValueError(f"Reliure inconnue : {value}")
    if key == "haut" and value not in ("part", "chapter"):
        raise ValueError("Partie ou chapitre ?")
    if key == "recto":
        value = bool(value)
    if key == "multiple":
        value = int(value)
        if value not in (2, 4):
            raise ValueError("Le nombre de pages est un multiple de 2 (recto verso) ou de 4 (cahiers).")
    f = pub / "config" / "publication.yaml"
    old = f.read_text(encoding="utf-8") if f.is_file() else ""
    f.parent.mkdir(exist_ok=True)
    new = set_yaml_value(old, KEYS[key], value)
    if key == "style":
        new = _fit_margins(pub, new)
    write(f, new)
    try:
        load_config(pub)
    except (SystemExit, yaml.YAMLError) as e:  # valeur refusée par le contrôle de la configuration
        write(f, old)
        raise ValueError(str(e)) from None


# Réglages de la charte proposés dans l'interface : (clé de la configuration, libellé, type, limites ou choix).
# num = nombre entre deux bornes ; int = entier ; bool ; choix = liste ; marge = « auto » ou un nombre. Le reste de la configuration
# (listes, notes, qualité) reste à écrire à la main dans config/publication.yaml.
# Formats courants en France (choix de l'utilisateur, 2026-12-08) : « largeurxhauteur » en mm, libellé.
FORMATS = [["110x180", "11 x 18 cm (poche)"], ["130x200", "13 x 20 cm"], ["135x215", "13,5 x 21,5 cm"], ["140x205", "14 x 20,5 cm (roman)"],
           ["148x210", "14,8 x 21 cm (A5)"], ["150x230", "15 x 23 cm"], ["170x240", "17 x 24 cm (essai, manuel)"]]  # A4 retiré (choix de l'utilisateur, 2026-12-12 : autoédition = formats de livre)

_STYLES = [["arabic", "1, 2, 3"], ["Roman", "I, II, III"], ["roman", "i, ii, iii"], ["Alph", "A, B, C"], ["alph", "a, b, c"]]

# « L'essentiel » : des réglages qui écrivent plusieurs clés d'un coup (type « lot »). Les 4 mesures ont 4 valeurs chacune (choix de
# l'utilisateur, 2026-12-14, tirées des anciennes chartes) : {chemin : [(clé, libellé, {clé de configuration : valeur})]}.
# Marges : celles de l'A5 ; « larges » et « anciennes » suivent le format (33 / 23 / 47 : canon de Van de Graaf).
def _marge(inner, outer, top, bottom, follow=False):
    return {"margins_mm.inner": inner, "margins_mm.outer": outer, "margins_mm.top": top, "margins_mm.bottom": bottom, "margins_follow_format": follow}


LOTS = {
    "mesure.taille": [(str(x), f"{x} pt".replace(".", ","), {"font.size_pt": x}) for x in (10, 10.5, 11, 12)],
    "mesure.interligne": [(str(x), f"{n} ({x})".replace(".", ","), {"font.leading": x}) for x, n in ((1.2, "serré"), (1.35, "moyen"), (1.45, "normal"), (1.55, "aéré"))],
    "mesure.marges": [("etroites", "étroites (10 / 13 / 15 mm)", _marge("auto", 10, 13, 15)), ("normales", "normales (13 / 18 / 20 mm)", _marge("auto", 13, 18, 20)),
                      ("larges", "larges (24 / 20 / 24 mm)", _marge(17, 24, 20, 24, True)), ("anciennes", "livre ancien (33 / 23 / 47 mm)", _marge(16, 33, 23, 47, True))],
    "mesure.blanc": [(k, f"{k} ({a} / {b})".replace(".", ","), {"headings.chapter_drop": a, "headings.chapter_after": b})
                     for k, a, b in (("serré", 1.5, 1.2), ("moyen", 3.5, 2), ("normal", 4.5, 2.5), ("grand", 7, 3))],
    "mesure.place": [(k, n, {"headings.levels.chapter.align": k}) for k, n in (("left", "à gauche"), ("center", "au centre"), ("right", "à droite"))],
    "mesure.sans": [(v, "", {"headings.levels.chapter.family": f, "headings.levels.section.family": f, "headings.family": f}) for v, f in ((True, "sans"), (False, "serif"))],
    "mesure.courants": [(True, "", {"running_heads.left": "title", "running_heads.right": "chapter"}), (False, "", {"running_heads.left": "none", "running_heads.right": "none"})],
}
_AUSSI = {"mesure.interligne": ["density"], "mesure.place": ["headings.align"]}  # anciennes clés au même effet, retirées avec le lot
_SUIVENT = {"margins_mm.inner", "margins_follow_format", "headings.family", "headings.levels.section.family"}  # écrites, mais pas comparées pour reconnaître un choix
# Marges (A5) tant que la marge extérieure porte des notes ou le grand numéro du chapitre : extérieure, intérieure (celles de Manchettes et de
# Repère), et largeur en dessous de laquelle une marge tapée à la main est élargie aussi.
_NOTES, _NUMERO, _RIEN = (42, 16, MARGIN_NOTES_MIN), (24, 17, 18), (0, 0, 0)
_ELARGISSENT = ("footnotes.place", "numbering", "numbers.chapter.line")


CHAMPS = [
    ("L'essentiel", [("page.format", "Format du livre (largeur x hauteur)", "format", FORMATS),
                     ("mesure.taille", "Taille du texte", "lot", None), ("mesure.interligne", "Interligne", "lot", None),
                     ("mesure.marges", "Marges : extérieure / haut / bas", "lot", None),
                     ("mesure.blanc", "Blanc avant / après un titre de chapitre (× texte)", "lot", None),
                     ("mesure.place", "Place des titres de chapitre", "lot", None), ("mesure.sans", "Titres sans empattement", "lot", None),
                     ("numbering", "Titres numérotés par Editorium", "choix", [["none", "aucun"], ["chapters", "les chapitres"],
                                                                               ["sections", "chapitres et intertitres"], ["subsections", "jusqu'aux sous-intertitres"]]),
                     ("numbers.chapter.style", "Chapitres : chiffres", "choix", _STYLES),
                     ("numbers.chapter.line", "Chapitres : place du numéro", "choix", [["inline", "devant le titre"], ["own", "seul, au-dessus du titre"], ["margin", "seul, grand, dans la marge extérieure"]]),
                     ("chapter_start", "Un chapitre commence", "choix", ["right", "any"]),
                     ("opening", "Début d'un chapitre", "choix", [["none", "normal"], ["smallcaps", "premier mot en petites capitales"], ["lettrine", "lettrine (grande initiale sur 2 lignes)"]]),
                     ("scene_break", "Séparateur de scène (*** seul sur sa ligne dans le texte)", "choix", [["rule", "filet"], ["blank", "ligne blanche"], ["⁂", "⁂"], ["* * *", "* * *"]]),
                     ("footnotes.place", "Place des notes", "choix", [["bottom", "en bas de page"], ["margin", "dans la marge, élargie (les longues restent en bas)"]]),
                     ("mesure.courants", "Titres en haut des pages", "lot", None),
                     ("toc.position", "Place de la table des matières", "choix", ["none", "start", "end"])]),
    ("Texte", [("font.size_pt", "Taille du texte (pt)", "num", (8, 14)), ("font.leading", "Interligne (× taille du texte)", "num", (1.0, 2.0)),
               ("paragraph.indent_mm", "Alinéa (mm)", "num", (0, 15)), ("justify", "Texte justifié", "bool", None),
               ("font.main", "Police du texte", "choix", [["Libertinus Serif", "Libertinus Serif"], ["TeX Gyre Pagella", "Palatino (TeX Gyre Pagella)"],
                                                          ["Latin Modern Roman", "Latin Modern Roman"]]),
               ("font.sans", "Police sans empattement (titres, si choisie)", "choix", ["Libertinus Sans", "Latin Modern Sans"])]),
    ("Page", [("page.width_mm", "Largeur de la page (mm)", "num", (90, 250)), ("page.height_mm", "Hauteur de la page (mm)", "num", (130, 330)),
              ("margins_mm.outer", "Marge extérieure (mm)", "num", (8, 50)), ("margins_mm.top", "Marge du haut (mm)", "num", (10, 30)),
              ("margins_mm.bottom", "Marge du bas (mm)", "num", (10, 60)),
              ("margins_mm.inner", "Marge intérieure, côté reliure (mm ; « auto » : selon l'épaisseur du livre)", "marge", (10, 35)),
              ("margins_follow_format", "Adapter les marges au format (les valeurs ci-dessus sont pour l'A5)", "bool", None),
              ("ragged_bottom", "Pour éviter une ligne seule : laisser un blanc en bas de page (sinon, espacer les paragraphes)", "bool", None)]),
    ("Titres", [("headings.part_scale", "Taille des titres de partie (× texte)", "num", (1.2, 3.5)), ("headings.h1_scale", "Taille des titres de chapitre (× texte)", "num", (1.0, 2.5)),
                ("headings.h2_scale", "Taille des intertitres (× texte)", "num", (0.9, 1.6)), ("headings.chapter_drop", "Blanc au-dessus d'un titre de chapitre (× texte)", "num", (0, 10)),
                ("headings.chapter_after", "Blanc sous un titre de chapitre (× texte)", "num", (0, 6))]),
    ("Numéros", [("numbers.chapter.label", "Chapitres : texte du numéro ({n} = le numéro)", "texte", None),
                 ("numbers.section.style", "Intertitres : chiffres (repartent à 1 à chaque chapitre)", "choix", _STYLES),
                 ("numbers.section.label", "Intertitres : texte du numéro ({n} = le numéro)", "texte", None),
                 ("numbers.subsection.style", "Sous-intertitres : chiffres", "choix", _STYLES),
                 ("numbers.subsection.label", "Sous-intertitres : texte du numéro ({n} = le numéro)", "texte", None),
                 ("numbers.typed", "Numéros tapés dans les titres du texte", "choix",
                  [["keep", "gardés (on peut lire les deux)"], ["hide", "remplacés par ceux de la charte"]])]),
    ("Citations", [("quotes.indent_mm", "Retrait des citations longues (mm)", "num", (0, 25)), ("quotes.italic", "Citations longues en italique", "bool", None),
                   ("quotes.block_lines", "Citation entre guillemets mise en retrait à partir de (lignes ; 0 = jamais)", "int", (0, 10)),
                   ("quotes.inline_italic", "Citation courte en italique", "bool", None), ("quotes.space_pt", "Blanc avant et après une citation longue (pt)", "num", (0, 20))]),
    ("Notes", [("footnotes.margin_max_chars", "Notes dans la marge : signes au plus", "int", (40, 800)), ("footnotes.size_scale", "Taille des notes (× texte)", "num", (0.6, 1.0))]),
    ("Tableaux", [("tables.width", "Largeur des tableaux", "choix", ["natural", "full"]),
                  ("tables.numbers_right", "Chiffres alignés à droite", "bool", None),
                  ("tables.header", "En-tête des tableaux", "choix", ["harmonized", "original"]),
                  ("tables.size_scale", "Taille du texte des tableaux (× texte)", "num", (0.6, 1.0)),
                  ("tables.head_scale", "Réduire l'en-tête d'un tableau trop large (× ; 1 = jamais)", "num", (0.6, 1.0))]),
    ("Images", [("images.placement", "Place des figures", "choix", ["here", "float"]),
                ("images.caption", "Titre ou légende de la figure", "choix", [["above", "titre au-dessus (comme un tableau)"], ["below", "légende dessous"], ["none", "rien"]]),
                ("images.max_height", "Hauteur maximale d'une figure (× hauteur du texte)", "num", (0.2, 1.0)),
                ("quality.min_image_dpi", "Signaler une image moins nette que (points par pouce)", "num", (100, 600))]),
    ("Titres courants", [("running_heads.left", "En haut des pages de gauche", "choix",
                          [["none", "rien"], ["title", "titre du livre"], ["author", "auteur"], ["chapter", "titre du chapitre"]]),
                         ("running_heads.right", "En haut des pages de droite", "choix",
                          [["none", "rien"], ["chapter", "titre du chapitre"], ["section", "intertitre en cours (sinon le chapitre)"]]),
                         ("running_heads.style", "Style des titres courants", "choix", [["italic", "italique"], ["smallcaps", "petites capitales"], ["upright", "romain (droit)"]]),
                         ("running_heads.size_scale", "Taille des titres courants (× texte)", "num", (0.6, 1.0)),
                         ("running_heads.folio", "Numéro de page", "choix", [["bottom", "en bas, au centre"], ["head", "en haut, côté extérieur"]]),
                         ("running_heads.gap_mm", "Écart entre le titre courant et le texte (mm)", "num", (3, 15))]),
    ("Table des matières", [("toc.depth", "Titres repris dans la table", "choix", ["chapter", "section", "subsection"])]),
    ("Pages de début", [("front.half_title", "Faux-titre : le titre seul (+ verso blanc)", "bool", None), ("front.title_page", "Page de titre complète (+ verso)", "bool", None),
                        ("front.legal", "Mentions légales (verso de la page de titre)", "bool", None), ("front.subtitle", "Sous-titre", "texte", None),
                        ("front.translator", "Traducteur", "texte", None), ("front.publisher", "Éditeur", "texte", None),
                        ("front.copyright", "Copyright", "texte", None), ("front.isbn", "ISBN", "texte", None),
                        ("front.legal_deposit", "Dépôt légal", "texte", None), ("front.printer", "Imprimeur", "texte", None),
                        ("front.dedication", "Dédicace (page seule)", "texte", None), ("front.epigraph", "Épigraphe : citation en exergue (page seule)", "texte", None),
                        ("front.epigraph_author", "Source de l'épigraphe", "texte", None)]),
]
_SPEC = {p: (lab, t, arg) for _, fields in CHAMPS for p, lab, t, arg in fields}


def _get(data: dict, path: str):
    for k in path.split("."):
        data = data.get(k) if isinstance(data, dict) else None
    return data


def _base(own: dict) -> dict:
    """La configuration SANS les réglages du livre (`own`) : base + charte choisie (ce vers quoi « rétablir » revient)."""
    style = own.get("style", "defaut")
    cfg = _yaml(ROOT / "styles" / "defaut.yaml")
    if style != "defaut":
        cfg = _merge(cfg, _yaml(style_file(style)))
    apply_density(cfg, cfg.get("density"))
    return _levels(cfg)


def _levels(cfg: dict) -> dict:
    """`cfg` avec la place et la police EFFECTIVES des titres écrites dans `headings.levels` (sinon données par headings.align / family)."""
    specs = level_specs(cfg)
    for lv in ("chapter", "section"):
        cfg["headings"].setdefault("levels", {})[lv] = specs[lv]
    return cfg


def _lot_paths(chemin: str) -> list[str]:
    return list(LOTS[chemin][0][2]) + _AUSSI.get(chemin, [])


def _need(cfg: dict) -> tuple:
    """Ce que la marge extérieure doit porter : des notes, le numéro du chapitre, ou rien."""
    return _NOTES if cfg["footnotes"]["place"] == "margin" else _NUMERO if cfg["numbering"] != "none" and cfg["numbers"]["chapter"]["line"] == "margin" else _RIEN


def _margins(cle, need: tuple, cfg: dict) -> dict:
    """Marges du choix `cle` (None : celles de `cfg`), élargies selon ce qu'elles portent (`_need`)."""
    v = dict(next((vals for k, _, vals in LOTS["mesure.marges"] if k == cle), None) or {p: _get(cfg, p) for p in _lot_paths("mesure.marges")})
    outer, inner, low = need
    if v["margins_mm.outer"] < (outer if cle else low):
        v |= {"margins_mm.outer": outer, "margins_mm.inner": inner, "margins_follow_format": True}
    return v


def _lot(chemin: str, cfg: dict):
    """La clé du choix de `LOTS` qui correspond à la configuration ; None : aucun (valeurs à part)."""
    if chemin == "mesure.courants":
        return cfg["running_heads"]["left"] != "none" or cfg["running_heads"]["right"] != "none"
    for cle, _, vals in LOTS[chemin]:
        if chemin == "mesure.marges":
            vals = _margins(cle, _need(cfg), cfg)
        if all(_get(cfg, p) == v for p, v in vals.items() if p not in _SUIVENT):
            return cle
    return None


def _put_lot(text: str, chemin: str, vals: dict, base: dict) -> str:
    """`text` avec les valeurs d'un lot ; celles de la charte ne sont pas écrites (le lot est alors retiré)."""
    for p in _lot_paths(chemin):
        new = _remove_lines(text, p.split("."))
        text = _rewrite(text, p.split("."), remove=True) if new is None else new
    if any(_get(base, p) != v for p, v in vals.items() if p not in _SUIVENT):
        for p, v in vals.items():
            text = set_yaml_value(text, p.split("."), v)
    return text


def _fit_margins(pub, new: str) -> str:
    """`new` (charte, place des notes ou du numéro changée) avec les marges qui suivent : le choix de marges du livre est gardé, élargi quand
    la marge porte quelque chose, rendu à sa largeur sinon. Des marges tapées à la main ne changent que si elles sont trop étroites."""
    f = Path(pub) / "config" / "publication.yaml"
    old, own = _yaml(f) if f.is_file() else {}, yaml.safe_load(new) or {}
    if not style_file(old.get("style", "defaut")).is_file():
        return new  # charte disparue : rien à comparer
    own_margins = any(_get(own, f"margins_mm.{k}") is not None for k in ("outer", "top", "bottom"))
    if old.get("style", "defaut") != own.get("style", "defaut") and not own_margins:
        return new  # les marges viennent de la nouvelle charte
    before, cfg = _merge(_base(old), old), _merge(_base(own), own)
    if _need(before) == _need(cfg) and not own_margins:
        return new
    cle = _lot("mesure.marges", before)
    if cle is None and (_need(cfg) == _RIEN or cfg["margins_mm"]["outer"] >= _need(cfg)[2]):
        return new
    return _put_lot(new, "mesure.marges", _margins(cle, _need(cfg), cfg), _base(own))


def _lot_row(chemin: str, lab: str, cfg: dict, base: dict, own: dict) -> dict:
    """Un réglage de `LOTS` pour la page : ses choix, plus la valeur de la charte ou du livre si elle n'en fait pas partie."""
    cle, ref = _lot(chemin, cfg), _lot(chemin, base)
    changed = any(_get(own, p) is not None for p in _lot_paths(chemin))
    row = {"chemin": chemin, "libelle": lab, "modifie": changed and (cle is None or cle != ref)}
    if isinstance(LOTS[chemin][0][0], bool):
        return row | {"type": "bool", "arg": None, "valeur": bool(cle), "base": bool(ref)}
    arg = [[k, n] for k, n, _ in LOTS[chemin]]
    if chemin == "mesure.marges" and cle and (o := cfg["margins_mm"]["outer"]) != next(v for k, _, v in LOTS[chemin] if k == cle)["margins_mm.outer"]:
        row["libelle"] += f" (extérieure élargie à {_num(o)} mm pour {'les notes' if _need(cfg) == _NOTES else 'le numéro du chapitre'})"
    show = lambda c: " / ".join(str(_get(c, p)).replace(".", ",") for p in LOTS[chemin][0][2] if p not in _SUIVENT)
    if ref is None:
        arg.append(["charte", f"de la charte ({show(base)})"])
    if cle is None and not (ref is None and show(cfg) == show(base)):
        arg.append(["autre", f"autre ({show(cfg)})"])
        cle = "autre"
    return row | {"type": "choix", "arg": arg, "valeur": cle or "charte", "base": ref or "charte"}


def champs(pub) -> list:
    """Les réglages de la charte avec leur valeur actuelle, celle de la charte, et s'ils sont modifiés pour CE livre."""
    pub = Path(pub)
    own = _yaml(pub / "config" / "publication.yaml")
    cfg, base = _levels(load_config(pub, follow_format=False)), _base(own)  # marges telles qu'écrites
    groups, lots = [], {p for c in LOTS for p in _lot_paths(c)}
    for nom, fields in CHAMPS:
        rows = []
        for p, lab, t, arg in fields:
            if t == "format":  # largeur et hauteur ensemble ; un format hors liste y est ajouté (« Autre »)
                size = lambda c: f"{_num(c['page']['width_mm'])}x{_num(c['page']['height_mm'])}"
                val, ref = size(cfg), size(base)
                arg = arg + [[v, f"autre : {v.replace('x', ' x ')} mm"] for v in dict.fromkeys((val, ref)) if v not in [a[0] for a in arg]]
                rows.append({"chemin": p, "libelle": lab, "type": "choix", "arg": arg, "valeur": val, "base": ref, "modifie": bool(own.get("page"))})
                continue
            if t == "lot":
                rows.append(_lot_row(p, lab, cfg, base, own))
                continue
            rows.append({"chemin": p, "libelle": lab, "type": t, "arg": arg, "valeur": _get(cfg, p), "base": _get(base, p), "modifie": _get(own, p) is not None,
                         "double": p in lots})  # déjà compté avec son réglage de « L'essentiel »
        groups.append({"nom": nom, "champs": rows})
    if last := _last_pdf(pub):
        for row in groups[0]["champs"]:
            if row["chemin"] in ("page.format", "mesure.taille", "mesure.interligne", "mesure.marges", "mesure.blanc"):
                row["pages"] = _page_counts(row, last, cfg, base)
    return groups


def _fill(cfg: dict, pages: int, papers: dict) -> tuple[float, float]:
    """(texte que porte une page pleine, part de page perdue par chapitre) pour un livre de `pages` pages : lignes par page x largeur de
    ligne en corps ; un chapitre perd ses blancs de titre, une demi-page à la fin, et une demi-page de plus s'il commence à droite."""
    f, p, m, h = cfg["font"], cfg["page"], cfg["margins_mm"], cfg["headings"]
    inner = inner_margin_mm(pages, m["outer"], cfg["printing"], papers) if m["inner"] == "auto" else m["inner"]
    height, width = ((p["height_mm"] - m["top"] - m["bottom"]) * 72.27 / 25.4, (p["width_mm"] - inner - m["outer"]) * 72.27 / 25.4)
    opening = (h["chapter_drop"] + h["chapter_after"]) * f["size_pt"] / height
    return int(height / (f["size_pt"] * f["leading"])) * width / f["size_pt"], opening + 0.5 + 0.5 * (cfg["chapter_start"] == "right")


def estimate_pages(ref: dict, pages: int, chapters: int, cfg: dict, papers: dict) -> int:
    """Nombre de pages APPROCHÉ avec les réglages `cfg`, d'après un PDF réel du livre (`pages` pages, réglages `ref`). Sert à comparer des
    réglages, jamais à la couverture. Mesuré sur 3 livres du corpus x 11 réglages : 3 % d'écart en moyenne, 12 % au pire (tout au plus serré)."""
    front = lambda c: front_pages(c) or 2
    full, lost = _fill(ref, pages, papers)
    text = max(pages - front(ref) - chapters * lost, pages * 0.3)  # pages de texte plein du PDF réel
    const = pages - front(ref) - text - chapters * lost  # 0, sauf beaucoup de chapitres très courts
    out = pages
    for _ in range(2):  # la marge intérieure « auto » dépend du nombre de pages
        new, lost2 = _fill(cfg, out, papers)
        out = round(front(cfg) + const + text * full / new + chapters * lost2)
    k = cfg["printing"]["page_multiple"]
    return max(1, -(-out // k) * k)


def _last_pdf(pub) -> tuple | None:
    """(réglages, pages, nombre de chapitres) du dernier PDF du livre entier ; None s'il n'y en a pas."""
    out = Path(pub) / "output"
    try:
        tex = (out / "interieur.tex").read_text(encoding="utf-8")
        return _yaml(out / "build.yaml")["config"], _yaml(out / "couverture.yaml")["pages"], len(re.findall(r"^\\chapter", tex, re.M))
    except (OSError, KeyError, TypeError, yaml.YAMLError):
        return None


def _estimate(last: tuple, cfg: dict) -> int | None:
    """`estimate_pages` pour des marges telles qu'écrites ; None si le calcul n'a pas de sens (marges plus larges que la page, vieux PDF)."""
    cfg = copy.deepcopy(cfg)
    if cfg["margins_follow_format"]:
        scale_margins(cfg)
    try:
        n = estimate_pages(*last, cfg, _yaml(ROOT / "profiles" / "papiers.yaml"))
    except (KeyError, TypeError, ZeroDivisionError):
        return None
    m, p = cfg["margins_mm"], cfg["page"]
    return n if m["outer"] * 2 < p["width_mm"] and m["top"] + m["bottom"] < p["height_mm"] else None


def _page_counts(row: dict, last: tuple, cfg: dict, base: dict) -> dict:
    """{choix : pages approchées} pour un réglage qui change le nombre de pages (4 mesures, format)."""
    out, chemin = {}, row["chemin"]
    for cle in (a[0] for a in row["arg"]):
        new = copy.deepcopy(cfg)
        if chemin == "page.format":
            w, h = cle.split("x")
            vals = {"page.width_mm": float(w), "page.height_mm": float(h)}
        elif cle == "charte":
            vals = {p: _get(base, p) for p in LOTS[chemin][0][2]}
        elif chemin == "mesure.marges" and cle != "autre":
            vals = _margins(cle, _need(cfg), cfg)
        else:
            vals = next((v for k, _, v in LOTS[chemin] if k == cle), {})
        for p, v in vals.items():
            *parents, key = p.split(".")
            (_get(new, ".".join(parents)) if parents else new)[key] = v
        if n := _estimate(last, new):
            out[cle] = n
    return out


def _num(x):
    return int(x) if float(x) == int(x) else x


def _remove_lines(text: str, path: list[str]) -> str | None:
    """`text` sans la clé `path` (et sans ses parents devenus vides) ; None si le fichier est en notation `{ … }` sur une ligne."""
    if _FLOW.match(text):
        return None
    lines, idx, indent, start = text.split("\n"), [], 0, 0
    for key in path:
        found = next((i for i in range(start, len(lines)) if re.match(rf"^{' ' * indent}{re.escape(key)}:(\s|$)", lines[i])), None)
        if found is None:
            return text  # déjà absente
        idx.append(found)
        if key != path[-1] and lines[found].split(":", 1)[1].split("#")[0].strip():
            return None
        start, indent = found + 1, indent + 2
    for depth in range(len(idx) - 1, -1, -1):
        i = idx[depth]
        if depth < len(idx) - 1:  # un parent n'est retiré que s'il n'a plus d'enfant
            nxt = next((l for l in lines[i + 1:] if l.strip() and not l.lstrip().startswith("#")), None)
            if nxt is not None and len(nxt) - len(nxt.lstrip()) > len(lines[i]) - len(lines[i].lstrip()):
                break
        del lines[i]
    return "\n".join(lines)


def set_champ(pub, chemin: str, valeur) -> None:
    """Change un réglage de la charte pour ce livre (valeur vide : rétablir celle de la charte). Vérifié avant d'être gardé."""
    pub = Path(pub)
    if chemin not in _SPEC:
        raise ValueError(f"Réglage inconnu : {chemin}")
    lab, t, arg = _SPEC[chemin]
    if t == "format":  # « 148x210 » : largeur et hauteur ; vide : celles de la charte
        if valeur in (None, ""):
            for k in ("page.width_mm", "page.height_mm"):
                set_champ(pub, k, "")
            return
        if not re.fullmatch(r"\d+x\d+", str(valeur)):
            raise ValueError(f"« {lab} » : valeur refusée.")
        w, h = str(valeur).split("x")
        set_champ(pub, "page.width_mm", w)
        return set_champ(pub, "page.height_mm", h)
    f = pub / "config" / "publication.yaml"
    old = f.read_text(encoding="utf-8") if f.is_file() else ""
    path = chemin.split(".")
    if t == "lot":
        base, vals = _base(yaml.safe_load(old) or {}), {}
        back = valeur is None or valeur in ("", "charte")  # valeur de la charte
        if not back and not any(type(k) is type(valeur) and k == valeur for k, _, _ in LOTS[chemin]):
            raise ValueError(f"« {lab} » : valeur refusée.")
        if chemin == "mesure.marges":
            own = yaml.safe_load(old) or {}
            vals = _margins(_lot(chemin, base) if back else valeur, _need(_merge(_base(own), own)), base)
        elif not back and not (chemin == "mesure.courants" and _lot(chemin, base) == valeur):
            vals = next(v for k, _, v in LOTS[chemin] if k == valeur)
        new = _put_lot(old, chemin, vals, base)
    elif valeur is None or valeur == "":
        new = _remove_lines(old, path)
        if new is None:  # notation sur une ligne : fichier réécrit
            new = _rewrite(old, path, remove=True)
    else:
        try:
            if t == "bool":
                if not isinstance(valeur, bool):
                    raise ValueError
            elif t == "texte":
                valeur = str(valeur).strip()
            elif t == "choix":
                if valeur not in [a[0] if isinstance(a, list) else a for a in arg]:
                    raise ValueError
            elif t == "marge" and str(valeur).strip().lower() == "auto":
                valeur = "auto"
            elif t in ("num", "int", "marge"):
                valeur = float(str(valeur).replace(",", "."))
                if t == "int":
                    if valeur != int(valeur):
                        raise ValueError
                    valeur = int(valeur)
                elif valeur == int(valeur):
                    valeur = int(valeur)
                if not arg[0] <= valeur <= arg[1]:
                    raise ValueError
        except ValueError:
            raise ValueError(f"« {lab} » : valeur refusée" + (f" (entre {arg[0]} et {arg[1]})" if t in ("num", "int", "marge") else "")
                             + (f" (choix : {', '.join(a[1] if isinstance(a, list) else a for a in arg)})" if t == "choix" else "") + ".") from None
        new = set_yaml_value(old, path, valeur)
    if chemin in _ELARGISSENT:
        new = _fit_margins(pub, new)
    f.parent.mkdir(exist_ok=True)
    write(f, new)
    try:
        load_config(pub)
    except (SystemExit, yaml.YAMLError) as e:  # refusé par le contrôle de la configuration
        write(f, old)
        raise ValueError(str(e)) from None


def _slug(nom: str) -> str:
    """« Ma charte Lénine » -> « ma-charte-lenine » : nom du fichier de la charte."""
    import unicodedata
    plain = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:40]


def save_style(pub, nom: str, remplacer: bool = False) -> str:
    """« Enregistrer comme nouvelle charte » : la charte du livre ET ses réglages ajustés (panneau, hors pages de début, propres au livre)
    deviennent une charte de l'utilisateur, dans USER_STYLES ; le livre passe sur elle et ses lignes ajustées sont retirées.
    Refuse le nom d'une charte du programme ; une charte de l'utilisateur du même nom n'est remplacée qu'avec `remplacer` (ainsi, un livre
    sur sa propre charte personnelle la met à jour). Renvoie son nom (celui du fichier)."""
    pub, nom = Path(pub), " ".join(str(nom).split())
    slug = _slug(nom)
    if not slug:
        raise ValueError("Donnez un nom à la charte (des lettres ou des chiffres).")
    if (ROOT / "styles" / f"{slug}.yaml").is_file():
        raise ValueError(f"« {nom} » est le nom d'une charte fournie avec Editorium : choisissez-en un autre.")
    target = _build.USER_STYLES / f"{slug}.yaml"
    if target.is_file() and not remplacer:
        raise ValueError(f"Vous avez déjà une charte « {nom} ».")
    f = pub / "config" / "publication.yaml"
    old = f.read_text(encoding="utf-8") if f.is_file() else ""
    own, style = _yaml(f) if f.is_file() else {}, load_config(pub)["style"]
    data = {} if style == "defaut" else _yaml(style_file(style))
    # numéros tapés : une propriété du texte de CE livre, pas de la charte
    moved = [p for p in dict.fromkeys([*_SPEC, *(p for c in LOTS for p in _lot_paths(c))]) if not p.startswith("front.") and p != "numbers.typed" and _get(own, p) is not None]
    if _get(own, "font.leading") is not None:  # l'interligne écrit l'emporte : une densité gardée avec lui le multiplierait
        data.pop("density", None)
    for p in moved:
        if p == "density" and _get(own, "font.leading") is not None:
            continue
        node = data
        for k in p.split(".")[:-1]:
            node = node.setdefault(k, {})
        node[p.split(".")[-1]] = _get(own, p)
    base = styles().get(style, style).split(" :")[0]
    head = f"# {nom} : charte personnelle, d'après « {base} »" + (f", ajustée sur « {own['title']} »" if own.get("title") else "") + ".\n"
    previous = target.read_text(encoding="utf-8") if target.is_file() else None
    if previous is not None and style == slug and previous.startswith("# "):  # mise à jour de sa propre charte : son origine est gardée
        head = previous.split("\n", 1)[0] + "\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    write(target, head + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=10**6))
    new = old
    for p in moved:
        new = _remove_lines(new, p.split(".")) or _rewrite(new, p.split("."), remove=True)
    new = set_yaml_value(new, ["style"], slug)
    f.parent.mkdir(exist_ok=True)
    write(f, new)
    try:
        load_config(pub)
    except (SystemExit, yaml.YAMLError) as e:  # refusé par le contrôle de la configuration : rien n'est gardé
        write(f, old)
        write(target, previous) if previous is not None else target.unlink()
        raise ValueError(str(e)) from None
    return slug


def prepare(pub, q: dict) -> None:
    """Fenêtre de préparation (création du livre, puis Réglages) : format, reliure, recto seul, papier, charte, écrits ensemble ;
    une valeur refusée annule tout (le fichier de configuration est rendu tel quel)."""
    f = Path(pub) / "config" / "publication.yaml"
    old = f.read_text(encoding="utf-8")
    try:
        set_setting(pub, "style", str(q["charte"]))
        own = _merge(_yaml(ROOT / "styles" / "defaut.yaml"), {} if q["charte"] == "defaut" else _yaml(style_file(str(q["charte"]))))["page"]
        same = str(q["format"]) == f"{own['width_mm']:g}x{own['height_mm']:g}"
        set_champ(pub, "page.format", "" if same else str(q["format"]))  # format de la charte : rien d'écrit (pas d'« ajustement »)
        set_setting(pub, "recto", False)  # avant la reliure : recto seul refusé avec une reliure collée ou agrafée
        set_setting(pub, "reliure", str(q["reliure"]))
        set_setting(pub, "recto", bool(q.get("recto")) and q["reliure"] in ("spiral", "none"))
        set_setting(pub, "papier", str(q["papier"]))
    except Exception:
        write(f, old)
        raise


def read(pub) -> dict:
    """Ce que la page affiche : charte, papier, épaisseur (déclarée ou estimée), couverture déjà calculée."""
    pub = Path(pub)
    cfg = load_config(pub)
    papers = _yaml(ROOT / "profiles" / "papiers.yaml")
    inner = cfg["printing"]["interior"]
    cover = pub / "output" / "couverture.yaml"
    last = _last_pdf(pub)
    return {"pages": {"pdf": last[1], "environ": _estimate(last, load_config(pub, follow_format=False))} if last else None,
            "chartes": styles(), "base": list(BASE_STYLES), "perso": [n for n in style_names() if not (ROOT / "styles" / f"{n}.yaml").is_file()],
            "charte": cfg["style"], "papiers": papers, "papier": inner["paper"], "epaisseur": inner.get("caliper_mm"),
            "multiple": cfg["printing"]["page_multiple"], "reliures": RELIURES, "reliure": cfg["printing"]["binding"],
            "recto": cfg["printing"]["recto_only"], "formats": FORMATS, "format": f"{cfg['page']['width_mm']:g}x{cfg['page']['height_mm']:g}",
            "couverture": (yaml.safe_load(cover.read_text(encoding="utf-8")) or {}) if cover.is_file() else None,
            "couverture_perimee": cover.is_file() and (pub / "config" / "publication.yaml").is_file() and (pub / "config" / "publication.yaml").stat().st_mtime > cover.stat().st_mtime}
