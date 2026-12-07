"""Calculs d'impression : tranche et dimensions déployées de la couverture (dos carré collé).

Fonctions pures : le nombre de pages vient du PDF compilé (voir build.py), jamais d'une estimation du texte.
Base THÉORIQUE : tolérances, rainage et exigences de l'imprimeur restent à vérifier auprès de lui.
"""
import math


def spine_mm(pages: int, printing: dict, papers: dict) -> float:
    """Épaisseur de la tranche (mm) : feuilles x épaisseur déclarée, sinon estimée (voir cover_dimensions)."""
    inner = printing["interior"]
    paper = papers.get(inner["paper"])
    if paper is None:
        raise SystemExit(f"Papier inconnu : {inner['paper']!r}. Disponibles : {', '.join(sorted(papers))}")
    caliper = inner["caliper_mm"] if inner.get("caliper_mm") is not None else paper["estimated_caliper_mm"]
    return math.ceil(pages / 2) * caliper


def gutter_mm(pages: int, printing: dict, papers: dict) -> float:
    """Supplément de marge intérieure pour la reliure : base + coefficient x tranche."""
    g = printing["gutter"]
    return g["base_mm"] + g["per_spine_mm"] * spine_mm(pages, printing, papers)


def inner_margin_mm(pages: int, outer: float, printing: dict, papers: dict) -> float:
    """Marge intérieure automatique : extérieure + supplément de reliure, jamais sous le plancher du profil."""
    return round(max(outer + gutter_mm(pages, printing, papers), printing["gutter"]["min_inner_mm"]), 1)


def cover_dimensions(pages: int, trim_w: float, trim_h: float, printing: dict, papers: dict) -> dict:
    inner = printing["interior"]
    paper = papers.get(inner["paper"])
    if paper is None:
        raise SystemExit(f"Papier inconnu : {inner['paper']!r}. Disponibles : {', '.join(sorted(papers))}")
    warnings = []
    declared = inner.get("caliper_mm") is not None
    caliper = inner["caliper_mm"] if declared else paper["estimated_caliper_mm"]
    if not declared:
        warnings.append(f"Épaisseur du papier ESTIMÉE ({caliper} mm/feuille, générique), non garantie : "
                        "renseigner printing.interior.caliper_mm avec la valeur de l'imprimeur.")
    if pages % 2:
        warnings.append(f"Nombre de pages impair ({pages}) : une feuille est comptée en plus.")
    multiple = printing.get("page_multiple", 2)
    if pages % multiple:
        warnings.append(f"Le nombre de pages ({pages}) n'est pas un multiple de {multiple} (contrainte imprimeur).")
    sheets = math.ceil(pages / 2)
    spine = sheets * caliper
    bleed = printing["bleed_mm"]
    return {
        "pages": pages, "sheets": sheets,
        "caliper_mm": caliper, "caliper_source": "declared" if declared else "estimated",
        "spine_mm": round(spine, 3),
        "cover_width_mm": round(2 * trim_w + spine + 2 * bleed, 3),
        "cover_height_mm": round(trim_h + 2 * bleed, 3),
        "bleed_mm": bleed, "safety_margin_mm": printing["safety_margin_mm"],
        "warnings": warnings,
    }
