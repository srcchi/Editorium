import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from editorium.build import build
from editorium.cover import cover_dimensions
from editorium.cover_svg import SLUG, template_svg

PAPERS = {"standard_80": {"grammage": 80, "estimated_caliper_mm": 0.10}}
PRINTING = {"interior": {"paper": "standard_80", "caliper_mm": None}, "bleed_mm": 3,
            "safety_margin_mm": 5, "page_multiple": 2}
NS = "{http://www.w3.org/2000/svg}"


def _svg(pages=100, caliper=None):
    p = {**PRINTING, "interior": {"paper": "standard_80", "caliper_mm": caliper}}
    c = cover_dimensions(pages, 148, 210, p, PAPERS)
    root = ET.fromstring(template_svg(c))
    return c, root, {e.get("id"): e for e in root.iter() if e.get("id")}


def test_geometry_matches_cover_dimensions():
    c, root, el = _svg()
    assert float(el["fond-perdu-zone"].get("width")) == c["cover_width_mm"] == 307
    assert float(el["tranche-zone"].get("width")) == c["spine_mm"] == 5
    assert float(el["coupe"].get("width")) == 148 * 2 + 5 and float(el["coupe"].get("height")) == 210
    assert root.get("viewBox") == f"0 0 {307 + 2 * SLUG} {216 + 2 * SLUG}"
    # le format fermé est décalé du fond perdu : 3 mm
    assert float(el["coupe"].get("x")) - float(el["fond-perdu-zone"].get("x")) == 3


def test_layers_present():
    _, root, _ = _svg()
    ids = {g.get("id") for g in root.iter(NS + "g")}
    assert {"fond-perdu", "format-ferme", "tranche", "securite", "plis", "traits-de-coupe", "annotations"} <= ids


def test_estimated_spine_is_flagged_in_svg():
    assert "TRANCHE ESTIMÉE" in template_svg(_svg()[0])
    assert "TRANCHE ESTIMÉE" not in template_svg(_svg(caliper=0.12)[0])


def test_very_thin_spine_has_no_label():
    assert "Tranche" not in template_svg(_svg(pages=10)[0])  # 5 feuilles x 0,1 = 0,5 mm


@pytest.mark.skipif(not shutil.which("lualatex"), reason="lualatex absent")
def test_build_writes_svg_and_pdf(tmp_path):
    import pymupdf
    shutil.copytree(Path(__file__).parents[1] / "examples" / "Brochure_demo", tmp_path / "pub")
    out = build(tmp_path / "pub").parent
    ET.parse(out / "couverture.svg")  # bien formé
    r = pymupdf.open(out / "couverture.pdf")[0].rect
    assert r.width > r.height and abs(r.height * 25.4 / 72 - (216 + 2 * SLUG)) < 0.5
