"""Planche d'essai : plusieurs chartes, pages-types côte à côte."""
import re
import shutil
from pathlib import Path

import pymupdf
import pytest

from editorium.build import load_config
from editorium.planche import available_styles, pick_pages, planche

DEMO = Path(__file__).parents[1] / "examples" / "Brochure_demo"
pytestmark = pytest.mark.skipif(not shutil.which("lualatex"), reason="lualatex absent")


def _long_publication(tmp_path):
    """Livre synthétique assez long pour que chaque niveau de titre tombe sur une page différente."""
    pub = tmp_path / "long"
    (pub / "source").mkdir(parents=True), (pub / "config").mkdir()
    para = "Un paragraphe de texte courant, assez long pour remplir des lignes et des pages. " * 12
    chapters = [f"# Chapitre {c}\n\n" + "".join(f"## Section {c}.{s}\n\n" + "".join(f"{para}\n\n" for _ in range(10))
                + f"### Sous-section {c}.{s}\n\n{para}\n\n" for s in range(1, 4)) for c in range(1, 4)]
    (pub / "source" / "texte.md").write_text("\n".join(chapters), encoding="utf-8")
    (pub / "config" / "publication.yaml").write_text("title: Long\n", encoding="utf-8")
    return pub


@pytest.mark.slow  # compose des PDF avec LuaLaTeX (plus de 20 s)
def test_pick_pages_one_page_per_level(tmp_path):
    from editorium.build import build
    pub = _long_publication(tmp_path)
    pdf = build(pub)
    with pymupdf.open(pdf) as doc:
        picks = pick_pages(doc, (pub / "source" / "texte.md").read_text(encoding="utf-8"), load_config(pub))
        labels, pages = [label for label, _ in picks], [i for _, i in picks]
        assert labels == ["Chapitre", "Section", "Sous-section", "Corps de texte"]
        assert len(set(pages)) == 4 and "Chapitre 1" in doc[pages[0]].get_text() and "Section 1." in doc[pages[1]].get_text()  # section sur une AUTRE page que le chapitre
        assert "Sous-section" in doc[pages[2]].get_text()


@pytest.mark.slow  # compose des PDF avec LuaLaTeX (plus de 20 s)
def test_planche_two_styles(tmp_path):
    pub = tmp_path / "p"
    shutil.copytree(DEMO, pub, ignore=shutil.ignore_patterns("output"))
    pdf, results = planche(pub, ["defaut", "compact", "defaut@airy"], tmp_path / "sortie")  # « @airy » : la même charte, aérée
    assert [r["style"] for r in results] == ["defaut", "compact", "defaut@airy"] and all(r["ok"] for r in results)
    assert results[2]["pages"] >= results[0]["pages"]
    assert (tmp_path / "sortie" / "defaut.pdf").exists() and not (tmp_path / "sortie" / "_travail").exists()
    with pymupdf.open(pdf) as sheet:
        assert len(sheet) == 1  # une seule page, une ligne par charte
        text = sheet[0].get_text()
        assert "defaut" in text and "compact" in text and "Chapitre, p." in text


def test_unknown_style_and_default_all_styles(tmp_path):
    with pytest.raises(SystemExit, match="Style inconnu : nope"):
        planche(DEMO, ["nope"], tmp_path)
    assert {"defaut", "aeree", "compact"} <= set(available_styles())


@pytest.mark.slow  # compose des PDF avec LuaLaTeX (plus de 20 s)
def test_failing_style_is_reported_and_the_others_continue(tmp_path, capsys):
    from editorium.build import ROOT
    bad = ROOT / "styles" / "zz_police_inexistante.yaml"
    bad.write_text('headings: {levels: {section: {family: "PoliceQuiNExistePas123"}}}\n', encoding="utf-8")
    try:
        pdf, results = planche(DEMO, ["defaut", "zz_police_inexistante"], tmp_path)
    finally:
        bad.unlink()
    assert [(r["style"], r["ok"]) for r in results] == [("defaut", True), ("zz_police_inexistante", False)]
    assert pdf.exists() and "[zz_police_inexistante] échec" in capsys.readouterr().out


@pytest.mark.slow  # compose des PDF avec LuaLaTeX (plus de 20 s)
def test_pick_pages_ignores_the_table_of_contents(tmp_path):
    from editorium.build import build
    pub = _long_publication(tmp_path)
    (pub / "config" / "publication.yaml").write_text("title: Long\ntoc: {position: end, depth: section}\n", encoding="utf-8")
    with pymupdf.open(build(pub)) as doc:
        cfg = load_config(pub)
        toc = next(i for i, p in enumerate(doc) if p.get_text().strip().startswith("Table des matières"))
        picks = pick_pages(doc, (pub / "source" / "texte.md").read_text(encoding="utf-8"), cfg)
    assert [l for l, _ in picks] == ["Chapitre", "Section", "Sous-section", "Corps de texte"]
    assert all(i < toc for _, i in picks)      # aucune page-type dans la table (elle contient pourtant « Chapitre 1 », « Section 1.1 »…)


@pytest.mark.slow  # compose des PDF avec LuaLaTeX (plus de 20 s)
def test_epreuve_spreads_are_verso_recto_at_real_size(tmp_path):
    pub = _long_publication(tmp_path)
    out = tmp_path / "sortie"
    planche(pub, ["defaut", "compromis"], out, with_epreuve=True)
    with pymupdf.open(out / "epreuve.pdf") as proof:
        assert len(proof) == 8                                                   # 4 types de page x 2 chartes
        assert all(abs(p.rect.width * 25.4 / 72 - 296) < 0.2 and abs(p.rect.height * 25.4 / 72 - 210) < 0.2 for p in proof)
        captions = [t[1] for t in proof.get_toc()]
    assert captions[0].startswith("defaut - Chapitre") and captions[1].startswith("compromis - Chapitre")   # même type, chartes à la suite
    for c in captions:
        m = re.search(r"pp\. (\d+)-(\d+)$", c)
        if m:
            left, right = int(m.group(1)), int(m.group(2))
            assert right == left + 1 and left % 2 == 0                           # verso (pair) à gauche, recto (impair) à droite


@pytest.mark.slow  # compose des PDF avec LuaLaTeX (plus de 20 s)
def test_epreuve_can_be_limited_to_some_page_types(tmp_path):
    pub = _long_publication(tmp_path)
    out = tmp_path / "sortie"
    planche(pub, ["defaut", "compact"], out, with_epreuve=True, types=["corps de texte"])      # casse sans importance
    with pymupdf.open(out / "epreuve.pdf") as proof:
        assert [t[1].split(" - ")[:2] for t in proof.get_toc()] == [["defaut", "Corps de texte"], ["compact", "Corps de texte"]]
        assert all(abs(p.rect.width * 25.4 / 72 - 296) < 0.2 for p in proof)  # double page A5 à taille réelle
    with pytest.raises(SystemExit, match="Type de page inconnu : couverture"):
        planche(pub, ["defaut"], tmp_path / "x", with_epreuve=True, types=["Couverture"])


def test_booklet_page_order():
    """8 pages en un cahier : feuille 1 (8|1, 2|7), feuille 2 (6|3, 4|5) ; pliées et emboîtées, elles se suivent."""
    from editorium.planche import cahier_order
    assert cahier_order(8) == [(8, 1), (2, 7), (6, 3), (4, 5)]
    assert cahier_order(4) == [(4, 1), (2, 3)]


def test_booklet_with_two_charters(tmp_path):
    """Fascicule d'essai : 2 feuilles A4 paysage recto verso par charte ; la page 1 de l'extrait à droite de la 1re face, la page 8
    (blanche si l'extrait est plus court) à gauche ; un format plus petit que l'A5 a ses traits de coupe."""
    from editorium.planche import fascicule
    pub = _long_publication(tmp_path)
    md = (pub / "source" / "texte.md").read_text(encoding="utf-8")[:9000]
    pdf = fascicule(pub, md, ["defaut", "compact"])
    with pymupdf.open(pdf) as doc:
        assert len(doc) == 8 and round(doc[0].rect.width / 72 * 25.4) == 297 and round(doc[0].rect.height / 72 * 25.4) == 210
        assert "Chapitre 1" in doc[0].get_text() and "compact" in doc[4].get_text().lower()
        right = pymupdf.Rect(doc[0].rect.width / 2, 0, doc[0].rect.width, doc[0].rect.height)
        assert "Chapitre 1" in doc[0].get_text(clip=right)
    with pytest.raises(ValueError):
        fascicule(pub, md, ["inconnue"])
    (pub / "config" / "publication.yaml").write_text("title: Long\npage: {width_mm: 110, height_mm: 180}\n", encoding="utf-8")
    with pymupdf.open(fascicule(pub, md, ["defaut"])) as doc:
        assert len(doc) == 4 and len(doc[0].get_drawings()) >= 10  # traits de coupe et de pli, règle de 100 mm
