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
