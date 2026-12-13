"""Réglages typographiques par niveau (`headings.levels`) et alinéa (`paragraph.indent_mm`)."""
import shutil
from pathlib import Path

import pytest
import yaml

from editorium.build import build, load_config, render_tex

DEMO = Path(__file__).parents[1] / "examples" / "Brochure_demo"


def _pub(tmp_path, yaml_text):
    shutil.copytree(DEMO, tmp_path / "p", ignore=shutil.ignore_patterns("output"))
    (tmp_path / "p" / "config" / "publication.yaml").write_text(yaml_text, encoding="utf-8")
    return tmp_path / "p"


def test_default_levels(tmp_path):
    """Défauts du système (charte retenue sur planche) : sections sans empattement 1,05x, alinéa 5 mm."""
    tex = render_tex(load_config(_pub(tmp_path, "title: T\n")), "")
    assert "\\titleformat{\\section}{\\normalfont\\hyphenpenalty=10000 \\bfseries\\sffamily\\raggedright\\fontsize{11.55pt}{13.86pt}\\selectfont}" in tex
    assert "\\titleformat{\\subsection}{\\normalfont\\hyphenpenalty=10000 \\bfseries\\itshape\\rmfamily\\raggedright}" in tex
    assert "\\setlength{\\parindent}{5mm}" in tex and "\\subsubsection" not in tex and "newfontfamily" not in tex


def test_level_overrides_and_indent(tmp_path):
    cfg = load_config(_pub(tmp_path, """title: T
paragraph: {indent_mm: 5}
headings:
  levels:
    section: {family: sans, align: center, scale: 1.4, italic: true}
    subsubsection: {family: "Libertinus Sans", bold: false}
"""))
    tex = render_tex(cfg, "")
    assert "\\titleformat{\\section}{\\normalfont\\hyphenpenalty=10000 \\bfseries\\itshape\\sffamily\\centering\\fontsize{15.4pt}{18.48pt}\\selectfont}" in tex
    assert "\\newfontfamily\\hfontA{Libertinus Sans}" in tex
    assert "\\titleformat{\\subsubsection}{\\normalfont\\hyphenpenalty=10000 \\hfontA\\raggedright}" in tex
    assert "\\setlength{\\parindent}{5mm}" in tex


@pytest.mark.parametrize("yaml_text, message", [
    ("headings: {levels: {chapitre: {scale: 2}}}", "niveau inconnu : headings.levels.chapitre"),
    ("headings: {levels: {section: {taille: 2}}}", "clé inconnue : headings.levels.section.taille"),
    ("headings: {levels: {section: {align: middle}}}", "headings.levels.section.align = 'middle'"),
    ("headings: {levels: {section: {scale: 0}}}", "headings.levels.section.scale doit être un nombre > 0"),
    ("headings: {levels: {section: {bold: 1}}}", "headings.levels.section.bold doit être true ou false"),
    ("headings: {levels: 3}", "headings.levels doit être un bloc"),
    ("paragraph: {indent_mm: -2}", "paragraph.indent_mm doit être un nombre >= 0 ou null"),
    ("headings: {family: 7}", "headings.family doit être serif, sans ou un nom de police"),
])
def test_invalid_levels(tmp_path, yaml_text, message):
    with pytest.raises(SystemExit, match=message):
        load_config(_pub(tmp_path, yaml_text))


def test_build_uses_the_settings(tmp_path):
    if not shutil.which("lualatex"):
        pytest.skip("lualatex absent")
    import pymupdf
    pub = _pub(tmp_path, "title: T\nheadings: {levels: {section: {family: \"Libertinus Sans\"}}}\nparagraph: {indent_mm: 8}\n")
    doc = pymupdf.open(build(pub))
    assert not yaml.safe_load((pub / "output" / "controle.yaml").read_text(encoding="utf-8"))
    sans = [s for p in doc for b in p.get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]
            if "Une section" in s["text"]]
    assert sans and "Sans" in sans[0]["font"]


def test_inner_margin_auto_is_recomputed_from_the_page_count(tmp_path):
    """marge intérieure auto = extérieure + base + coefficient x tranche ; cohérente avec le nombre de pages final."""
    if not shutil.which("lualatex"):
        pytest.skip("lualatex absent")
    from editorium.cover import gutter_mm
    pub = _pub(tmp_path, "title: T\nmargins_mm: {inner: auto, outer: 14}\nprinting: {interior: {caliper_mm: null}}\n")
    build(pub)
    out = pub / "output"
    cfg = yaml.safe_load((out / "build.yaml").read_text(encoding="utf-8"))["config"]
    cover = yaml.safe_load((out / "couverture.yaml").read_text(encoding="utf-8"))
    papers = yaml.safe_load((Path(__file__).parents[1] / "profiles" / "papiers.yaml").read_text(encoding="utf-8"))
    assert cfg["margins_mm"]["inner"] == pytest.approx(14 + gutter_mm(cover["pages"], cfg["printing"], papers), abs=0.06)
    assert cover["inner_margin_mm"] == cfg["margins_mm"]["inner"] and any("ESTIMÉE" in w for w in cover["warnings"])
    assert "inner=%smm" % cfg["margins_mm"]["inner"] in (out / "interieur.tex").read_text(encoding="utf-8")


def test_margin_styles_place_the_number_and_the_notes_in_the_outer_margin(tmp_path):
    """Repère : numéro du chapitre dans la marge extérieure, sur la ligne du titre ; Manchettes : la note à côté de son appel, sans défaut au contrôle."""
    import pymupdf
    from editorium.validator import _in_margin
    md = "# Un titre\n\nTexte[^1].\n\n# Autre titre\n\nEncore[^2].\n\n[^1]: Une note.\n\n[^2]: Une autre.\n"
    for style, wanted in (("repere", "2"), ("manchettes", "autre.")):
        pub = _pub(tmp_path / style, f"title: T\nauthor: A\nstyle: {style}\ntoc: {{position: none}}\n")
        (pub / "source").mkdir(exist_ok=True)
        (pub / "source" / "t.md").write_text(md, encoding="utf-8")
        with pymupdf.open(build(pub)) as doc:
            page = next(p for p in doc if "Autre titre" in p.get_text())
            boxes = page.get_text("words")  # (x0, y0, x1, y1, mot, …)
            cfg = load_config(pub)
            assert any(b[4] == wanted and _in_margin(b, page, cfg) for b in boxes), boxes
        assert "titre_absent" not in (pub / "output" / "controle.yaml").read_text(encoding="utf-8")
    with pytest.raises(SystemExit, match="marge extérieure"):
        load_config(_pub(tmp_path / "x", "title: T\nfootnotes: {place: margin}\n"))


def test_an_excerpt_keeps_the_number_it_has_in_the_book(tmp_path):
    """Aperçu d'un chapitre seul : « II. Deux » perd son numéro tapé comme dans le livre entier, et porte le 2 (la préface n'en a pas)."""
    from editorium.build import _chapters_before, typed_numbers
    cfg = load_config(_pub(tmp_path, "title: T\nnumbering: chapters\nnumbers: {typed: hide}\n"))
    whole = "# Préface\n\nTexte.\n\n# I. Un\n\nTexte.\n\n# II. Deux\n\nTexte.\n"
    assert typed_numbers("# II. Deux\n\nTexte.\n", cfg, whole) == "# Deux\n\nTexte.\n" and _chapters_before("# II. Deux\n\nTexte.\n", whole, cfg) == 1
    assert typed_numbers("# Préface\n", cfg, whole).endswith("\n# Préface\n") and _chapters_before("# I. Un\n", whole, cfg) == 0
