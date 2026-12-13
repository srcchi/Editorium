"""Validation de la configuration fusionnée (charte + profil + publication.yaml) avant toute compilation.

Une clé inconnue (faute de frappe) ou une valeur hors domaine est une erreur claire, jamais ignorée en silence.
Les clés connues et leur structure sont celles de styles/defaut.yaml et profiles/defaut.yaml (la référence).
"""
EXTRA_KEYS = {"title", "author", "style", "profile"}  # clés propres à la publication, absentes des défauts
CHOICES = {
    ("numbering",): ("none", "chapters", "sections", "subsections"),
    **{("numbers", lv, "style"): ("arabic", "Roman", "roman", "Alph", "alph") for lv in ("chapter", "section", "subsection")},
    ("numbers", "chapter", "line"): ("inline", "own", "margin"),
    ("footnotes", "place"): ("bottom", "margin"),
    ("numbers", "typed"): ("keep", "hide"),
    ("density",): ("tight", "normal", "airy"),
    ("top_level",): ("chapter", "part"),
    ("quotes", "guillemets"): ("auto", "never"),
    ("toc", "position"): ("none", "start", "end"),
    ("toc", "depth"): ("chapter", "section", "subsection"),
    ("chapter_start",): ("right", "any"),
    ("opening",): ("none", "smallcaps", "lettrine"),
    ("headings", "align"): ("left", "center"),
    ("printing", "binding"): ("perfect", "saddle", "spiral", "none"),
    ("tables", "width"): ("natural", "full"),
    ("tables", "header"): ("harmonized", "original"),
    ("images", "placement"): ("here", "float"),
    ("images", "caption"): ("above", "below", "none"),
    ("running_heads", "left"): ("none", "title", "author", "chapter"),
    ("running_heads", "right"): ("none", "chapter", "section"),
    ("running_heads", "style"): ("italic", "smallcaps", "upright"),
    ("running_heads", "folio"): ("bottom", "head"),
}
BOOLS = [("margins_follow_format",), ("justify",), ("even_pages",), ("ragged_bottom",), ("front", "half_title"), ("front", "title_page"), ("front", "legal"), ("quotes", "italic"), ("quotes", "inline_italic"), ("tables", "numbers_right"), ("printing", "recto_only")]
MARGIN_NOTES_MIN = 30  # mm : en dessous, une colonne de notes dans la marge n'a plus que 2 ou 3 mots par ligne
POSITIVE = [("footnotes", "margin_max_chars"), ("page", "width_mm"), ("page", "height_mm"), ("font", "size_pt"), ("headings", "h1_scale"), ("headings", "part_scale"), ("lists", "indent_mm"),
            ("headings", "h2_scale"), ("footnotes", "size_scale"), ("tables", "size_scale"), ("tables", "head_scale"), ("images", "max_height"), ("quality", "min_image_dpi"), ("running_heads", "size_scale"),
            ("printing", "page_multiple")]
NON_NEGATIVE = [("printing", "gutter", "min_inner_mm"), ("quality", "min_outer_mm"), ("quality", "min_inner_mm"),
                ("quality", "max_inner_mm"), ("printing", "gutter", "base_mm"), ("printing", "gutter", "per_spine_mm"), ("quotes", "indent_mm"), ("quotes", "space_pt"), ("quotes", "block_lines"), ("lists", "label_sep_mm"), ("lists", "item_gap_pt"),
                ("lists", "space_pt")] + [("margins_mm", k) for k in ("outer", "top", "bottom")] + [
    ("running_heads", "gap_mm"), ("headings", "chapter_drop"), ("headings", "chapter_after"), ("printing", "bleed_mm"),
    ("printing", "safety_margin_mm"), ("quality", "overfull_per_100_pages"), ("quality", "overfull_slack")]


def _get(d, path):
    for k in path:
        d = d[k]
    return d


LEVELS = ("part", "chapter", "section", "subsection", "subsubsection", "rubric")
LEVEL_KEYS = ("family", "scale", "align", "bold", "italic")
ALIGNS = ("left", "center", "right", "justify")


def _unknown(cfg: dict, ref: dict, prefix: str = "") -> list[str]:
    errs = []
    for k, v in cfg.items():
        if prefix + k in ("headings.levels", "rubrics", "running_heads.short"):  # structures libres validées à part (_levels, _rubrics)
            if not isinstance(v, dict):
                errs.append(f"{prefix + k} doit être un bloc")
            continue
        if k not in ref:
            if prefix or k not in EXTRA_KEYS:
                errs.append(f"clé inconnue : {prefix}{k}")
        elif isinstance(ref[k], dict):
            errs += _unknown(v, ref[k], f"{prefix}{k}.") if isinstance(v, dict) else [f"{prefix}{k} doit être un bloc"]
    return errs


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _levels(levels: dict) -> list[str]:
    errs = []
    for name, spec in (levels or {}).items():
        if name not in LEVELS:
            errs.append(f"niveau inconnu : headings.levels.{name} (permis : {', '.join(LEVELS)})")
        elif not isinstance(spec, dict):
            errs.append(f"headings.levels.{name} doit être un bloc")
        else:
            for k, v in spec.items():
                where = f"headings.levels.{name}.{k}"
                if k not in LEVEL_KEYS:
                    errs.append(f"clé inconnue : {where} (permises : {', '.join(LEVEL_KEYS)})")
                elif k == "family" and not (isinstance(v, str) and v):
                    errs.append(f"{where} doit être serif, sans ou un nom de police")
                elif k == "scale" and not (_number(v) and v > 0):
                    errs.append(f"{where} doit être un nombre > 0")
                elif k == "align" and v not in ALIGNS:
                    errs.append(f"{where} = {v!r} : valeurs permises {', '.join(ALIGNS)}")
                elif k in ("bold", "italic") and not isinstance(v, bool):
                    errs.append(f"{where} doit être true ou false")
    return errs


def _rubrics(rubrics) -> list[str]:
    from .rubriques import MODES
    if not isinstance(rubrics, dict):
        return []  # déjà signalé par _unknown
    return [f"rubrics.{title} = {mode!r} : valeurs permises {', '.join(MODES)}" for title, mode in rubrics.items() if mode not in MODES]


def check_config(cfg: dict, reference: dict) -> None:
    errs = _unknown(cfg, reference)
    if not errs:  # les structures sont sûres : on peut lire les valeurs
        for path, allowed in CHOICES.items():
            if (v := _get(cfg, path)) not in allowed:
                errs.append(f"{'.'.join(path)} = {v!r} : valeurs permises {', '.join(allowed)}")
        errs += [f"{'.'.join(p)} doit être true ou false" for p in BOOLS if not isinstance(_get(cfg, p), bool)]
        errs += [f"{'.'.join(p)} doit être un nombre > 0" for p in POSITIVE
                 if not (_number(_get(cfg, p)) and _get(cfg, p) > 0)]
        errs += [f"{'.'.join(p)} doit être un nombre >= 0" for p in NON_NEGATIVE
                 if not (_number(_get(cfg, p)) and _get(cfg, p) >= 0)]
        inner = cfg["margins_mm"]["inner"]
        if inner != "auto" and not (_number(inner) and inner >= 0):
            errs.append("margins_mm.inner doit être un nombre >= 0 ou auto (marge de reliure calculée selon l'épaisseur)")
        errs += [f"front.{k} doit être un texte" for k in ("subtitle", "translator", "publisher", "copyright", "isbn", "legal_deposit", "printer")
                 if not isinstance(cfg["front"][k], str)]
        if cfg["footnotes"]["place"] == "margin" and cfg["margins_mm"]["outer"] < MARGIN_NOTES_MIN:
            errs.append(f"footnotes.place : des notes dans la marge demandent une marge extérieure d'au moins {MARGIN_NOTES_MIN} mm (élargissez-la d'abord, ou remettez les notes en bas de page)")
        pr = cfg["printing"]
        if pr["recto_only"] is True and pr["binding"] in ("perfect", "saddle"):
            errs.append("printing.recto_only : une reliure collée ou agrafée s'imprime recto verso (recto seul : binding spiral ou none)")
        errs += [f"printing.{k} doit être un nombre > 0 ou null" for k in ("max_pages", "min_pages")
                 if pr[k] is not None and not (_number(pr[k]) and pr[k] > 0)]
        if cfg["front"]["legal"] and not cfg["front"]["title_page"]:
            errs.append("front.legal : les mentions légales vont au verso de la page de titre (activer front.title_page)")
        errs += [f"numbers.{lv}.label doit être un texte qui contient {{n}} (la place du numéro), ex. « Chapitre {{n}} »"
                 for lv in ("chapter", "section", "subsection") if not (isinstance(cfg["numbers"][lv]["label"], str) and "{n}" in cfg["numbers"][lv]["label"])]
        errs += _levels(cfg["headings"].get("levels")) + _rubrics(cfg.get("rubrics"))
        errs += [f"running_heads.short : la forme courte de « {k} » doit être un texte (\"\" = rien)"
                 for k, v in (cfg["running_heads"].get("short") or {}).items() if not isinstance(v, str)]
        if cfg["toc"]["title"] is not None and not (isinstance(cfg["toc"]["title"], str) and cfg["toc"]["title"].strip()):
            errs.append("toc.title doit être un texte non vide ou null")
        fam, ind = cfg["headings"]["family"], cfg["paragraph"]["indent_mm"]
        if not (isinstance(fam, str) and fam):
            errs.append("headings.family doit être serif, sans ou un nom de police")
        if ind is not None and not (_number(ind) and ind >= 0):
            errs.append("paragraph.indent_mm doit être un nombre >= 0 ou null")
        if not errs:
            m, p = dict(cfg["margins_mm"]), cfg["page"]
            if m["inner"] == "auto":  # au moins le supplément de base ; la valeur finale dépend de l'épaisseur
                m["inner"] = m["outer"] + cfg["printing"]["gutter"]["base_mm"]
            if m["inner"] + m["outer"] >= p["width_mm"] or m["top"] + m["bottom"] >= p["height_mm"]:
                errs.append("marges trop grandes pour le format de page")
            if cfg["lists"]["label_sep_mm"] >= cfg["lists"]["indent_mm"]:
                errs.append("lists.label_sep_mm doit être inférieur à lists.indent_mm")
            if not (isinstance(cfg["lists"]["bullet"], str) and cfg["lists"]["bullet"]):
                errs.append("lists.bullet doit être un texte non vide")
            if 2 * cfg["quotes"]["indent_mm"] >= p["width_mm"] - m["inner"] - m["outer"]:
                errs.append("quotes.indent_mm trop grand pour la largeur du texte")
            if cfg["font"]["leading"] < 1:
                errs.append("font.leading doit être >= 1 (interligne / corps)")
    if errs:
        raise SystemExit("Configuration invalide :\n  - " + "\n  - ".join(errs))
