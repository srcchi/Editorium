"""Niveau « partie » : top_level: part -> # partie, ## chapitre, ### section."""
import shutil

import pytest
import yaml

from editorium.build import build
from editorium.mdtex import md_to_tex

MD = "# Première\n\n## Un chapitre\n\nTexte[^1].\n\n### Une section\n\nSuite.\n\n# Seconde\n\n## Autre chapitre\n\nFin.\n\n[^1]: Note.\n"


def test_levels_shift():
    assert "\\part{Première}" in md_to_tex(MD, "part") and "\\chapter{Un chapitre}" in md_to_tex(MD, "part")
    assert "\\section{Une section}" in md_to_tex(MD, "part") and "\\subsection" not in md_to_tex(MD, "part")
    assert "\\chapter{Première}" in md_to_tex(MD) and "\\part" not in md_to_tex(MD)


@pytest.mark.parametrize("numbering", ["none", "chapters"])
def test_build_with_parts(tmp_path, numbering):
    if not shutil.which("lualatex"):
        pytest.skip("lualatex absent")
    import pymupdf
    (tmp_path / "source").mkdir(), (tmp_path / "config").mkdir()
    (tmp_path / "source" / "texte.md").write_text(MD, encoding="utf-8")
    (tmp_path / "config" / "publication.yaml").write_text(
        f"title: T\nauthor: A\ntop_level: part\nnumbering: {numbering}\n", encoding="utf-8")
    pdf = build(tmp_path)
    issues = yaml.safe_load((tmp_path / "output" / "controle.yaml").read_text(encoding="utf-8"))
    assert not issues, issues
    text = "\n".join(p.get_text() for p in pymupdf.open(pdf))
    assert ("partie" in text) == (numbering == "chapters")  # « Première partie » (babel français)  # une partie n'est numérotée que si on le demande


@pytest.mark.parametrize("margins", ["", "margins_mm: {top: 28, bottom: 14}\n"])
def test_part_page_is_centered_alone_and_followed_by_blank(tmp_path, margins):
    """Page de partie : titre au milieu exact de la page (encre mesurée), sans folio, verso blanc, chapitre à droite."""
    if not shutil.which("lualatex"):
        pytest.skip("lualatex absent")
    import pymupdf
    (tmp_path / "source").mkdir(), (tmp_path / "config").mkdir()
    (tmp_path / "source" / "texte.md").write_text(MD, encoding="utf-8")
    (tmp_path / "config" / "publication.yaml").write_text(
        f"title: T\nauthor: A\ntop_level: part\nnumbering: none\n{margins}", encoding="utf-8")
    doc = pymupdf.open(build(tmp_path))
    pages = [p.get_text().strip() for p in doc]
    part = pages.index("Première")
    assert part % 2 == 0 and pages[part + 1] == "" and pages[part + 2].startswith("Un chapitre")  # droite, verso blanc
    pix = doc[part].get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
    w = pix.width
    ink = [y for y in range(pix.height) if min(pix.samples[y * w:(y + 1) * w]) < 128]
    assert abs((ink[0] + ink[-1]) / 2 - pix.height / 2) / 200 * 25.4 < 1.0  # à moins de 1 mm du milieu


def test_numbers_follow_the_charter(tmp_path):
    """Numéros de la charte : « Chapitre II » seul au-dessus du titre, intertitres qui repartent à 1 à chaque chapitre ; label sans {n} refusé."""
    if not shutil.which("lualatex"):
        pytest.skip("lualatex absent")
    import pymupdf
    (tmp_path / "source").mkdir(), (tmp_path / "config").mkdir()
    (tmp_path / "source" / "texte.md").write_text("# Un\n\n## Alpha\n\nA.\n\n## Beta\n\nB.\n\n# Deux\n\n## Gamma\n\nC.\n", encoding="utf-8")
    conf = tmp_path / "config" / "publication.yaml"
    conf.write_text('title: T\nauthor: A\nnumbering: sections\nnumbers:\n  chapter: {style: Roman, label: "Chapitre {n}", line: own}\n'
                    '  section: {style: Alph, label: "{n}."}\n', encoding="utf-8")
    lines = [x.strip() for p in pymupdf.open(build(tmp_path)) for x in p.get_text().splitlines() if x.strip()]
    assert "Chapitre II" in lines and lines[lines.index("Chapitre II") + 1] == "Deux"  # seul sur sa ligne, au-dessus du titre
    pairs = list(zip(lines, lines[1:]))
    assert ("B.", "Beta") in pairs and ("A.", "Gamma") in pairs  # lettres ; reprise à A au chapitre suivant
    conf.write_text('title: T\nauthor: A\nnumbering: chapters\nnumbers:\n  chapter: {label: "Chapitre"}\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="contient"):
        build(tmp_path)
