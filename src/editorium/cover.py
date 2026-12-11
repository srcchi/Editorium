"""Calculs d'impression : tranche et dimensions déployées de la couverture (dos seulement pour le dos carré collé).

Fonctions pures : le nombre de pages vient du PDF compilé (voir build.py), jamais d'une estimation du texte.
Base THÉORIQUE : tolérances, rainage et exigences de l'imprimeur restent à vérifier auprès de lui.
"""
import math


def sheets(pages: int, printing: dict) -> int:
    """Feuilles du livre : une par page en recto seul, sinon une pour deux pages."""
    return pages if printing.get("recto_only") else math.ceil(pages / 2)


def spine_mm(pages: int, printing: dict, papers: dict) -> float:
    """Épaisseur du livre (mm) : feuilles x épaisseur déclarée, sinon estimée (voir cover_dimensions)."""
    inner = printing["interior"]
    paper = papers.get(inner["paper"])
    if paper is None:
        raise SystemExit(f"Papier inconnu : {inner['paper']!r}. Disponibles : {', '.join(sorted(papers))}")
    caliper = inner["caliper_mm"] if inner.get("caliper_mm") is not None else paper["estimated_caliper_mm"]
    return sheets(pages, printing) * caliper


def gutter_mm(pages: int, printing: dict, papers: dict) -> float:
    """Supplément de marge intérieure pour la reliure : base + coefficient x tranche."""
    g = printing["gutter"]
    return g["base_mm"] + g["per_spine_mm"] * spine_mm(pages, printing, papers)


def inner_margin_mm(pages: int, outer: float, printing: dict, papers: dict) -> float:
    """Marge intérieure automatique : extérieure + supplément de reliure, jamais sous le plancher du profil."""
    return round(max(outer + gutter_mm(pages, printing, papers), printing["gutter"]["min_inner_mm"]), 1)


def suggest_binding(pages: int, printing: dict) -> tuple[str, str] | None:
    """Reliure conseillée d'après le nombre de pages du PDF compilé : (reliure, raison), ou None si celle choisie convient.
    Seuils : `printing.min_pages` / `max_pages` de la reliure choisie (profiles/defaut.yaml, `bindings`)."""
    b, low, high = printing.get("binding", "perfect"), printing.get("min_pages"), printing.get("max_pages")
    if b == "perfect" and low and pages < low:
        return "saddle", f"{pages} pages : sous {low}, le dos d'un livre collé est trop mince pour bien tenir ; une brochure agrafée convient mieux."
    if b == "saddle" and high and pages > high:
        return "perfect", f"{pages} pages : au-delà de {high}, une brochure agrafée ferme mal ; un dos carré collé convient mieux."
    return None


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
    if pages % 2 and not printing.get("recto_only"):
        warnings.append(f"Nombre de pages impair ({pages}) : une feuille est comptée en plus.")
    binding = printing.get("binding", "perfect")
    suggestion = suggest_binding(pages, printing)
    if suggestion:
        warnings.append(suggestion[1])
    if binding == "spiral":
        warnings.append("Reliure à spirale : la 1re et la 4e de couverture s'impriment séparément (pas de dos).")
    elif binding == "none":
        warnings.append("Sans reliure : pas de couverture à imprimer (le gabarit n'est qu'indicatif).")
    multiple = printing.get("page_multiple", 2)
    if pages % multiple:
        warnings.append(f"Le nombre de pages ({pages}) n'est pas un multiple de {multiple} (contrainte imprimeur).")
    n = sheets(pages, printing)
    spine = n * caliper if binding == "perfect" else 0  # agrafé, spirale, feuilles : pas de dos
    bleed = printing["bleed_mm"]
    return {
        "pages": pages, "sheets": n, "binding": binding, "suggestion": suggestion[0] if suggestion else None,
        "suggestion_reason": suggestion[1] if suggestion else None, "thickness_mm": round(n * caliper, 3),
        "caliper_mm": caliper, "caliper_source": "declared" if declared else "estimated",
        "spine_mm": round(spine, 3),
        "cover_width_mm": round(2 * trim_w + spine + 2 * bleed, 3),
        "cover_height_mm": round(trim_h + 2 * bleed, 3),
        "bleed_mm": bleed, "safety_margin_mm": printing["safety_margin_mm"],
        "warnings": warnings,
    }
