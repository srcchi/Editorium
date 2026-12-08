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


def _codes(doc, log="", md=""):
    return {i["code"] for i in validate(doc, log, md, load_config(__import__("pathlib").Path(PUB)))}


def test_clean_document():
    assert _codes(_doc(["Un", "Deux"])) == set()


def test_odd_pages_and_multiple():
    assert {"pages_impaires"} <= _codes(_doc(["a", "b", "c"]))


def test_wrong_format():
    assert "format" in _codes(_doc(["a", "b"], size=(500, 700)))


def test_log_defects():
    log = "Missing character: x\n" + "Overfull \\hbox\n" * 20
    assert {"glyphe_manquant", "lignes_trop_larges"} <= _codes(_doc(["a", "b"]), log)


def test_missing_characters_are_named():
    log = "Missing character: There is no ⁂ (U+2042) in font LibertinusSerif!\n" * 2
    msg = next(i["message"] for i in validate(_doc(["a", "b"]), log, "", load_config(__import__("pathlib").Path(PUB))) if i["code"] == "glyphe_manquant")
    assert msg.count("⁂ (U+2042)") == 1


def test_images_and_html_left_out_are_reported():
    md = "Texte ![carte](a.png) et <sup>2</sup>.\n\n<!-- tableau: 2 lignes d'en-tête -->\n\n| a<br>b |\n|---|\n| c |\n"
    assert {"images_ignorees", "html_ignore"} <= _codes(_doc(["Texte", "b"]), md=md)
    assert not {"images_ignorees", "html_ignore"} & _codes(_doc(["a", "b"]), md="| a<br>b |\n|---|\n| c |\n\n<!-- repère -->\n")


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
    assert "folio_manquant" not in {i["code"] for i in validate(doc(), "", "# Première partie\n", cfg)}
    cfg["top_level"] = "chapter"  # sans mode « partie », la même page sans numéro est une erreur
    assert "folio_manquant" in {i["code"] for i in validate(doc(), "", "# Première partie\n", cfg)}


def test_part_named_like_the_book_and_blank_verso_of_a_part():
    import pathlib
    cfg = load_config(pathlib.Path(PUB))
    cfg["top_level"] = "part"
    doc = _doc(["Anti", "", "Anti", "", "Texte sans chapitre", "Suite"], nofolio={2})  # page de titre, puis partie du même nom
    assert not {"folio_manquant", "page_blanche"} & {i["code"] for i in validate(doc, "", "# Anti\n\nTexte sans chapitre\n", cfg)}


def test_margin_warnings():
    cfg = load_config(__import__("pathlib").Path(PUB))
    doc = _doc(["Un", "Deux"])
    assert not {"marge_faible", "marge_interieure_large"} & {i["code"] for i in validate(doc, "", "", cfg)}
    cfg["margins_mm"].update(inner=12, outer=8)
    msg = [i["message"] for i in validate(doc, "", "", cfg) if i["code"] == "marge_faible"][0]
    assert "outer 8 mm" in msg and "inner 12 mm" in msg
    cfg["margins_mm"].update(inner=24, outer=14)
    assert "marge_interieure_large" in {i["code"] for i in validate(doc, "", "", cfg)}


def test_short_pages_reach_the_review(tmp_path):
    """Page qui finit plus d'une ligne au-dessus du bas de la zone de texte : signalée, sauf avant un chapitre ; question de relecture
    placée dans le texte d'après sa dernière ligne, qui ne bloque pas la génération."""
    import yaml

    from editorium import revision
    from editorium.validator import short_pages
    cfg = {"font": {"size_pt": 11, "leading": 1.45}, "margins_mm": {"bottom": 20}, "headings": {"h1_scale": 1.5, "part_scale": 2.2}}
    bottom = 595.3 - 20 / (25.4 / 72)
    doc = pymupdf.open()
    # pleine ; courte ; courte mais avant un chapitre ; ouverture de chapitre (titre en gros) ; dernière page, courte
    for last, first_size in ((bottom - 2, 11), (bottom - 40, 11), (bottom - 40, 11), (bottom - 2, 17), (bottom - 40, 11)):
        page = doc.new_page(width=419.5, height=595.3)
        page.insert_text((50, 80), "Début de page", fontsize=first_size)
        page.insert_text((50, last), "Dernière ligne de la page courte" if last < bottom - 20 else "Ligne pleine", fontsize=11)
    assert short_pages(doc, cfg) == [{"page": 2, "fin": "Dernière ligne de la page courte"}]
    pub = tmp_path / "livre"
    (pub / "source").mkdir(parents=True), (pub / "config").mkdir(), (pub / "output").mkdir()
    (pub / "config" / "publication.yaml").write_text("title: T\nauthor: A\nprinting: {interior: {caliper_mm: 0.1}}\n", encoding="utf-8")
    (pub / "source" / "texte.md").write_text("# T\n\nUn paragraphe.\n\nSuite. Dernière ligne de la page courte, et la fin.\n", encoding="utf-8")
    (pub / "output" / "pages_courtes.yaml").write_text(yaml.safe_dump(short_pages(doc, cfg), allow_unicode=True), encoding="utf-8")
    item = next(i for i in revision.collect(pub) if i.code == "page_courte")
    assert item.where == "texte.md:5" and item.stage == "pages" and item not in revision.open_items(pub)
