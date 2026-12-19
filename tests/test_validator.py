"""Le validateur doit détecter les défauts (les tests du corpus ne vérifient que l'absence de problème)."""
import pymupdf

from editorium.build import load_config
from editorium.validator import validate

PUB = "examples/Brochure_demo"


def _doc(texts, size=(419.5, 595.3), folio=True, nofolio=()):  # A5 en points ; folio en bas des pages non blanches (sauf la 1re)
    doc = pymupdf.open()
    for i, t in enumerate(texts):
        page = doc.new_page(width=size[0], height=size[1])
        if t:
            page.insert_text((50, 100), t)
            if folio and i and i not in nofolio:
                page.insert_text((200, 560), str(i + 1))
    return doc


def _codes(doc, md=""):
    return {i["code"] for i in validate(doc, md, load_config(__import__("pathlib").Path(PUB)))}


def test_clean_document():
    assert _codes(_doc(["Un", "Deux"])) == {"police_de_remplacement"}  # ces pages d'essai sont en Helvetica


def test_odd_pages_and_multiple():
    assert {"pages_impaires"} <= _codes(_doc(["a", "b", "c"]))


def test_wrong_format():
    assert "format" in _codes(_doc(["a", "b"], size=(500, 700)))


def test_lines_out_of_the_text_block():
    doc = _doc(["a", "b"])
    for y in range(200, 400, 10):
        doc[1].insert_text((380, y), "déborde")
    cfg = load_config(__import__("pathlib").Path(PUB))
    cfg["margins_mm"]["inner"] = 15
    assert "lignes_trop_larges" in {i["code"] for i in validate(doc, "", cfg)}


def test_missing_and_replaced_characters_are_named(tmp_path):
    """Caractère pris dans une autre police : avertissement ; absent de toutes : erreur."""
    from editorium.build import build, typst_exe
    if not typst_exe():
        __import__("pytest").skip("Typst absent")
    (tmp_path / "config").mkdir(), (tmp_path / "source").mkdir()
    (tmp_path / "config" / "publication.yaml").write_text("title: T\nauthor: A\n", encoding="utf-8")
    (tmp_path / "source" / "a.md").write_text("# Un\n\nTexte ∮𝔄 et \U0010fffd.\n", encoding="utf-8")
    build(tmp_path)
    issues = {i["code"]: i["message"] for i in __import__("yaml").safe_load((tmp_path / "output" / "controle.yaml").read_text(encoding="utf-8"))}
    assert "U+10FFFD" in issues["glyphe_manquant"] and "U+1D504" in issues["police_de_remplacement"]


def test_html_left_out_is_reported():
    md = "Texte ![carte](a.png) et <sup>2</sup>.\n\n<!-- tableau: 2 lignes d'en-tête -->\n\n| a<br>b |\n|---|\n| c |\n"
    assert "html_ignore" in _codes(_doc(["Texte", "b"]), md=md)
    assert "html_ignore" not in _codes(_doc(["a", "b"]), md="| a<br>b |\n|---|\n| c |\n\n<!-- repère -->\n")


def test_headings():
    md = "# Premier\n\n## Sous-titre\n\n# Absent\n"
    codes = _codes(_doc(["Premier", "b", "c", "d"]), md=md)
    assert {"titre_absent", "sous_titre_absent"} <= codes


def test_chapter_on_even_page():
    assert "chapitre_page_paire" in _codes(_doc(["x", "Premier"]), md="# Premier\n")


def test_unexpected_blank_page():
    assert "page_blanche" in _codes(_doc(["a", "b", "", "d"]))


def test_footnotes():
    md = "Un[^1] deux[^2] trois[^x].\n\n[^1]: Première note de bas de page.\n[^2]: Seconde note.\n[^z]: Orpheline.\n"
    codes = _codes(_doc(["Première note de bas de page.", "b"]), md=md)
    assert {"note_sans_definition", "note_non_appelee", "note_absente"} <= codes
    assert "note_absente" not in _codes(_doc(["Première note de bas de page.", "b"]), md="Un[^1].\n\n[^1]: Première note de bas de page.\n")


def test_chapter_title_must_open_the_page():
    """« Conclusion » dans une phrase plus haut ne compte pas pour le chapitre « Conclusion »."""
    md = "# Conclusion\n"
    assert "chapitre_page_paire" in _codes(_doc(["x", "Conclusion de notre philosophe", "y", "Conclusion\nLe texte"]), md=md)
    assert "chapitre_page_paire" not in _codes(_doc(["x", "y", "Conclusion\nLe texte", "z"]), md=md)


def test_call_followed_by_colon_is_not_a_definition():
    md = "On lit dans ce document[^39]:\n\n[^39]: Note.\n"
    assert not {"note_non_appelee", "note_sans_definition"} & _codes(_doc(["Note.", "b"]), md=md)


def test_missing_page_number():
    assert "folio_manquant" in _codes(_doc(["Titre", "Texte", "Suite"], folio=False))
    assert "folio_manquant" not in _codes(_doc(["Titre", "Texte", ""]))  # page de titre et page blanche exemptées


def test_part_pages_are_exempt_from_page_number():
    import pathlib
    cfg = load_config(pathlib.Path(PUB))
    doc = lambda: _doc(["x", "y", "Première partie", "", "Texte", "Suite"], nofolio={2})  # page de partie sans folio
    cfg["top_level"] = "part"
    assert "folio_manquant" not in {i["code"] for i in validate(doc(), "# Première partie\n", cfg)}
    cfg["top_level"] = "chapter"  # sans mode « partie », la même page sans numéro est une erreur
    assert "folio_manquant" in {i["code"] for i in validate(doc(), "# Première partie\n", cfg)}


def test_part_named_like_the_book_and_blank_verso_of_a_part():
    import pathlib
    cfg = load_config(pathlib.Path(PUB))
    cfg["top_level"] = "part"
    doc = _doc(["Anti", "", "Anti", "", "Texte sans chapitre", "Suite"], nofolio={2})  # page de titre, puis partie du même nom
    assert not {"folio_manquant", "page_blanche"} & {i["code"] for i in validate(doc, "# Anti\n\nTexte sans chapitre\n", cfg)}


def test_margin_warnings():
    cfg = load_config(__import__("pathlib").Path(PUB))
    doc = _doc(["Un", "Deux"])
    assert not {"marge_faible", "marge_interieure_large"} & {i["code"] for i in validate(doc, "", cfg)}
    cfg["margins_mm"].update(inner=12, outer=8)
    msg = [i["message"] for i in validate(doc, "", cfg) if i["code"] == "marge_faible"][0]
    assert "outer 8 mm" in msg and "inner 12 mm" in msg
    cfg["margins_mm"].update(inner=24, outer=14)
    assert "marge_interieure_large" in {i["code"] for i in validate(doc, "", cfg)}
