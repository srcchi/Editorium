import shutil
from pathlib import Path

import pytest
import yaml

from editorium.build import build
from editorium.cover import cover_dimensions

PAPERS = {"standard_80": {"grammage": 80, "estimated_caliper_mm": 0.10}}
PRINTING = {"interior": {"paper": "standard_80", "caliper_mm": None}, "bleed_mm": 3,
            "safety_margin_mm": 5, "page_multiple": 2}


def test_pitch_example():
    """Exemple du pitch : A5, 100 pages, 0,10 mm/feuille, 3 mm de fond perdu -> tranche 5 mm, 307 x 216."""
    c = cover_dimensions(100, 148, 210, PRINTING, PAPERS)
    assert (c["sheets"], c["spine_mm"], c["cover_width_mm"], c["cover_height_mm"]) == (50, 5, 307, 216)


def test_estimated_caliper_is_flagged():
    c = cover_dimensions(100, 148, 210, PRINTING, PAPERS)
    assert c["caliper_source"] == "estimated" and any("ESTIMÉE" in w for w in c["warnings"])


def test_declared_caliper_no_warning():
    p = {**PRINTING, "interior": {"paper": "standard_80", "caliper_mm": 0.12}}
    c = cover_dimensions(100, 148, 210, p, PAPERS)
    assert c["spine_mm"] == 6 and c["caliper_source"] == "declared" and not c["warnings"]


def test_odd_pages_and_multiple_warn():
    c = cover_dimensions(101, 148, 210, {**PRINTING, "page_multiple": 4}, PAPERS)
    assert c["sheets"] == 51 and len(c["warnings"]) == 3  # estimée + impair + pas multiple de 4


def test_unknown_paper():
    with pytest.raises(SystemExit, match="Papier inconnu"):
        cover_dimensions(10, 148, 210, {**PRINTING, "interior": {"paper": "x", "caliper_mm": None}}, PAPERS)


@pytest.mark.skipif(not shutil.which("lualatex"), reason="lualatex absent")
def test_profile_pads_pages_and_cover_matches_pdf(tmp_path):
    import pymupdf
    shutil.copytree(Path(__file__).parents[1] / "examples" / "Brochure_demo", tmp_path / "pub")
    pdf = build(tmp_path / "pub", profile="cahiers")
    n = len(pymupdf.open(pdf))
    c = yaml.safe_load((pdf.parent / "couverture.yaml").read_text(encoding="utf-8"))
    assert n % 4 == 0 and c["pages"] == n and not any("multiple" in w for w in c["warnings"])


def test_unknown_profile(tmp_path):
    shutil.copytree(Path(__file__).parents[1] / "examples" / "Brochure_demo", tmp_path / "pub")
    with pytest.raises(SystemExit, match="Profil inconnu"):
        build(tmp_path / "pub", profile="nexistepas")


def test_gutter_grows_with_the_spine():
    from editorium.cover import gutter_mm, spine_mm
    printing = {"interior": {"paper": "standard_80", "caliper_mm": None}, "gutter": {"base_mm": 3, "per_spine_mm": 0.25}}
    papers = {"standard_80": {"estimated_caliper_mm": 0.1}}
    assert spine_mm(200, printing, papers) == pytest.approx(10.0)
    assert gutter_mm(200, printing, papers) == pytest.approx(5.5) and gutter_mm(400, printing, papers) == pytest.approx(8.0)
    assert gutter_mm(0, printing, papers) == 3


def test_inner_margin_floor_and_growth():
    from editorium.cover import inner_margin_mm
    printing = {"interior": {"paper": "standard_80", "caliper_mm": None},
                "gutter": {"base_mm": 3, "per_spine_mm": 0.25, "min_inner_mm": 15}}
    papers = {"standard_80": {"estimated_caliper_mm": 0.1}}
    assert inner_margin_mm(100, 10, printing, papers) == 15          # 10 + 4,25 < 15 : plancher
    assert inner_margin_mm(200, 14, printing, papers) == 19.5       # 14 + 5,5
    assert inner_margin_mm(400, 14, printing, papers) == 22.0       # croît avec l'épaisseur


def test_bindings_without_spine_and_recto_only():
    p = {**PRINTING, "interior": {"paper": "standard_80", "caliper_mm": 0.1}}
    saddle = cover_dimensions(80, 148, 210, {**p, "binding": "saddle", "max_pages": 64}, PAPERS)
    assert saddle["spine_mm"] == 0 and saddle["cover_width_mm"] == 302 and any("agrafée" in w for w in saddle["warnings"])
    recto = cover_dimensions(30, 210, 297, {**p, "binding": "spiral", "recto_only": True}, PAPERS)
    assert (recto["sheets"], recto["thickness_mm"], recto["spine_mm"]) == (30, 3, 0) and any("spirale" in w for w in recto["warnings"])


def test_binding_suggested_from_page_count():
    from editorium.cover import suggest_binding
    perfect, saddle = {"binding": "perfect", "min_pages": 40}, {"binding": "saddle", "max_pages": 64}
    assert suggest_binding(24, perfect)[0] == "saddle" and suggest_binding(40, perfect) is None
    assert suggest_binding(64, saddle) is None and suggest_binding(68, saddle)[0] == "perfect"
    assert suggest_binding(24, {"binding": "spiral"}) is None  # spirale, sans reliure : choix délibéré, rien de conseillé
    c = cover_dimensions(24, 148, 210, {**PRINTING, **perfect}, PAPERS)
    assert c["suggestion"] == "saddle" and c["suggestion_reason"] in c["warnings"]
