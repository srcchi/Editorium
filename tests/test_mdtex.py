import shutil
from pathlib import Path

import pytest

from editorium.build import build
from editorium.mdtex import LINE_CHARS, citations, escape, md_to_tex


def test_escape():
    assert escape("50 % & a_b") == r"50 \% \& a\_b"


def test_structure():
    t = md_to_tex("# T\n\nun *mot* **fort**\n\n- a\n- b\n")
    assert r"\chapter{T}" in t and r"\emph{mot}" in t and r"\textbf{fort}" in t
    assert t.count(r"\item") == 2


@pytest.mark.skipif(not shutil.which("lualatex"), reason="lualatex absent")
def test_build_demo(tmp_path):
    pub = tmp_path / "pub"
    shutil.copytree(Path(__file__).parents[1] / "examples" / "Brochure_demo", pub)
    pdf = build(pub)
    assert pdf.exists() and pdf.stat().st_size > 0


@pytest.mark.skipif(not shutil.which("lualatex"), reason="lualatex absent")
def test_pagination(tmp_path):
    import pymupdf
    pub = tmp_path / "pub"
    shutil.copytree(Path(__file__).parents[1] / "examples" / "Brochure_demo", pub)
    doc = pymupdf.open(build(pub))
    assert len(doc) % 2 == 0  # even_pages
    # chapter_start: right -> chaque chapitre sur une page impaire (index pair)
    starts = [i for i, p in enumerate(doc) if "Premier chapitre" in p.get_text() or "Second chapitre" in p.get_text()]
    assert starts and all(i % 2 == 0 for i in starts)
    # les pages blanches insérées sont vides (pas de folio)
    blanks = [p for p in doc if not p.get_text().strip()]
    assert blanks  # le démo en contient au moins une (verso du titre ou avant le 2e chapitre)


def test_unknown_style(tmp_path):
    shutil.copytree(Path(__file__).parents[1] / "examples" / "Brochure_demo", tmp_path / "pub")
    with pytest.raises(SystemExit, match="Style inconnu"):
        build(tmp_path / "pub", "nexistepas")


def test_footnotes():
    tex = md_to_tex("Un mot[^a] et[^2].\n\n[^a]: Note *un* & 5 %.\n[^2]: Deux.\n")
    assert "Un mot\\footnote{Note \\emph{un} \\& 5 \\%.} et\\footnote{Deux.}." in tex
    assert "[^" not in tex and "footnote_" not in tex


def test_footnote_in_a_title_stays_out_of_the_table_of_contents():
    assert "\\chapter[{Titre}]{Titre \\footnote{Note.}}" in md_to_tex("# Titre [^1]\n\n[^1]: Note.\n")
    assert "\\chapter{Titre}" in md_to_tex("# Titre\n")


def test_table():
    t = md_to_tex("| Un | Deux[^1] |\n| --- | --- |\n| a<br>b | 5 % |\n\n[^1]: N.\n")
    assert t.count("p{\\dimexpr") == 2 and "\\textbf{Un} & \\textbf{Deux\\footnote{N.}}\\tabularnewline" in t
    assert "a\\newline b & 5 \\%\\tabularnewline" in t and "\\endhead" not in t  # en-tête avec note : pas répété à chaque page
    assert "\\endhead" in md_to_tex("| Un | Deux |\n| --- | --- |\n| a | b |\n")


def test_lists_types_nesting_and_start():
    tex = md_to_tex("<!-- liste: a) -->\n3. Un\n4. Deux\n   - sous\n\n1) Num\n\n- puce\n")
    assert "\\begin{liste}{A}{2}{\\alph{listeA})}" in tex            # lettrée, commence à c
    assert "\\begin{liste}{B}{0}{\\listbullet}" in tex                # imbriquée : compteur B
    assert "\\begin{liste}{A}{0}{\\arabic{listeA})}" in tex           # « 1) » : le délimiteur est conservé
    assert tex.count("\\begin{liste}") == tex.count("\\end{liste}") == 4
    assert "<!--" not in tex and "itemize" not in tex and "enumerate" not in tex


def test_quote_guillemets_added_once_and_never_doubled():
    q = lambda md, g=True: md_to_tex(md, guillemets=g)
    assert "« Une citation. »" in q("> Une citation.\n")
    two = q("> Un.\n>\n> Deux.\n")                                     # multi-paragraphe : ouvrante au début, fermante à la fin
    assert two.count("«") == 1 and two.count("»") == 1 and two.index("«") < two.index("Un.") < two.index("Deux.") < two.index("»")
    assert q("> « Déjà ».\n").count("»") == 1                           # déjà fermée (même suivie d'un point)
    assert "«" not in q("> Une citation.\n", g=False)                   # guillemets: never


def test_quote_keeps_emphasis_as_emph():
    assert "\\emph{mot}" in md_to_tex("> Un *mot* ici.\n")


def test_quotes_french_long_in_block_short_in_italics():
    long = "mot " * 60
    md = f'Il dit "court" et “ autre ”.\n\nEngels écrit « {long}»[^1]. Et la suite.\n\n- liste « {long}»\n\n[^1]: Note.\n'
    tex = md_to_tex(citations(md, 3 * LINE_CHARS, True))
    assert "Il dit «\\emph{court}» et « \\emph{autre} »." in tex
    assert "Engels écrit\n\n\\begin{quote}\n« mot" in tex and "»\\footnote{Note.}.\n\n\\end{quote}" in tex
    assert "\\noindent Et la suite." in tex
    assert "\\item liste « \\emph{" in tex   # une liste n'est jamais coupée
    assert citations("« Un “intérieur” »", 0, False) == "« Un “intérieur” »"   # guillemets intérieurs gardés


def test_short_quote_joins_the_paragraph_before_and_a_continuation_after():
    from editorium.mdtex import inline_short_quotes
    md = "Engels écrit :\n\n> Une courte citation.\n\net la suite.\n\nNouveau.\n\n> Autre.\n\n## Titre\n\n> Après un titre.\n\n> " + "Longue citation. " * 20 + "\n"
    out = inline_short_quotes(md, 210)
    assert out.startswith("Engels écrit : « Une courte citation. » et la suite.\n\nNouveau. « Autre. »\n\n## Titre\n\n> Après un titre.\n\n> Longue")
    assert inline_short_quotes(md, 0) == md  # block_lines: 0 : jamais en bloc, rien n'est réuni
