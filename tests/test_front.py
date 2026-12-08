"""Pages de début (faux-titre, page de titre, mentions légales) : configuration, composition, pages sans numéro."""
import shutil

import pymupdf
import pytest
import yaml

from editorium.build import build, front_pages, load_config

pytestmark = pytest.mark.skipif(not shutil.which("lualatex"), reason="lualatex absent")
FRONT = ("front:\n  half_title: true\n  title_page: true\n  legal: true\n  subtitle: Un sous-titre\n  translator: Jeanne Dupont\n"
         "  isbn: 978-2-00-000000-0\n  copyright: '© 2026 Tous droits réservés.'\n")


def _pub(tmp_path, front=FRONT):
    pub = tmp_path / "p"
    (pub / "source").mkdir(parents=True), (pub / "config").mkdir()
    (pub / "config" / "publication.yaml").write_text("title: Mon titre\nauthor: Moi\n" + front, encoding="utf-8")
    (pub / "source" / "t.md").write_text("# Chapitre\n\n" + "Un paragraphe de texte courant, assez long. " * 30 + "\n", encoding="utf-8")
    return pub


def test_front_pages_are_composed_without_page_numbers(tmp_path):
    pub = _pub(tmp_path)
    assert front_pages(load_config(pub)) == 4
    with pymupdf.open(build(pub)) as doc:
        text = [p.get_text() for p in doc]
    assert text[0].strip() == "Mon titre" and text[1].strip() == ""
    assert "Un sous-titre" in text[2] and "traduit par Jeanne Dupont" in text[2] and "ISBN : 978-2-00-000000-0" in text[3]
    assert text[4].startswith("Table des matières") and text[6].startswith("Chapitre")  # table au recto qui suit, puis le chapitre
    assert yaml.safe_load((pub / "output" / "controle.yaml").read_text(encoding="utf-8")) == []  # pas de « folio_manquant » sur les pages de début


def test_nothing_requested_keeps_the_plain_title_and_legal_needs_a_title_page(tmp_path):
    pub = _pub(tmp_path, "")
    assert front_pages(load_config(pub)) == 0
    with pytest.raises(SystemExit, match="front.legal"):
        load_config(_pub(tmp_path / "x", "front: {legal: true}\n"))


def test_dedication_and_epigraph_each_take_a_right_page(tmp_path):
    """Dédicace puis épigraphe, chacune sur un recto avec son verso blanc ; sans page de titre demandée, après la page de titre simple."""
    for front, first in ((FRONT, 4), ("", 2)):
        pub = _pub(tmp_path / str(first), front + ("front:\n" if not front else "") + "  dedication: À Jeanne\n  epigraph: Tout coule.\n  epigraph_author: Héraclite\n")
        assert front_pages(load_config(pub)) == first + 4
        with pymupdf.open(build(pub)) as doc:
            text = [p.get_text().strip() for p in doc]
        assert text[first] == "À Jeanne" and text[first + 1] == "" and text[first + 2].startswith("Tout coule.") and "— Héraclite" in text[first + 2]
        assert text[first + 3] == "" and text[first + 4].startswith("Table des matières")
        assert yaml.safe_load((pub / "output" / "controle.yaml").read_text(encoding="utf-8")) == []


def test_margins_follow_the_format_only_when_asked(tmp_path):
    from editorium.reglages import champs
    pub = _pub(tmp_path, "page: {width_mm: 110, height_mm: 180}\nmargins_mm: {inner: 16}\n")
    m = load_config(pub)["margins_mm"]
    assert (m["outer"], m["top"], m["bottom"], m["inner"]) == (13, 18, 20, 16)  # par défaut : millimètres fixes
    (pub / "config" / "publication.yaml").write_text("title: T\npage: {width_mm: 170, height_mm: 240}\nmargins_mm: {inner: 16}\nmargins_follow_format: true\n", encoding="utf-8")
    m = load_config(pub)["margins_mm"]
    assert (m["outer"], m["top"], m["bottom"], m["inner"]) == (14.9, 20.6, 22.9, 18.4)  # x 170/148, x 240/210
    (pub / "config" / "publication.yaml").write_text("title: T\npage: {width_mm: 110, height_mm: 180}\nmargins_follow_format: true\n", encoding="utf-8")
    m = load_config(pub)["margins_mm"]
    assert (m["outer"], m["top"], m["bottom"], m["inner"]) == (10, 15.4, 17.1, "auto")  # 13 x 110/148 = 9,7 : jamais sous 10 mm
    reg = {f["chemin"]: f["valeur"] for g in champs(pub) for f in g["champs"]}
    assert reg["margins_mm.outer"] == 13 and reg["margins_follow_format"] is True  # Réglages : les valeurs écrites (pour l'A5)
