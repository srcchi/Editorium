import re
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
    t = md_to_tex("| Un | Deux[^1] |\n| --- | --- |\n| a<br>B | 5 % |\n\n[^1]: N.\n")
    assert t.count("}p{\\dimexpr") == 4 and "{\\textbf{Un}} & \\multicolumn{1}{>{\\centering" in t   # en-tête centré
    assert "{\\textbf{Deux\\footnote{N.}}}\\tabularnewline" in t
    assert "a\\newline B & 5 \\%\\tabularnewline" in t and "\\endhead" not in t  # en-tête avec note : pas répété à chaque page
    assert "\\endhead" in md_to_tex("| Un | Deux |\n| --- | --- |\n| a | b |\n")


def test_title_just_before_a_table_goes_with_it_to_the_next_page():
    """Titre suivi d'un tableau (directive comprise) : \\avanttableau{titre + en-tête + 2 lignes} ; pas devant un paragraphe."""
    table = "| Un | Deux |\n| --- | --- |\n| a | b |\n"
    assert "\\avanttableau{6}\n\\section{T}" in md_to_tex("# C\n\n## T\n\n" + table)
    assert "\\avanttableau{7}\n\\section{T}" in md_to_tex("# C\n\n## T\n\n<!-- tableau: 2 lignes d'en-tête -->\n" + table)
    assert "avanttableau" not in md_to_tex("# C\n\n## T\n\nTexte.\n\n" + table)


def test_table_merged_cells_and_header_rows():
    t = md_to_tex("<!-- tableau: 2 lignes d'en-tête -->\n| Année | Lettres | < |\n| --- | --- | --- |\n| | reçues | expédiées |\n"
                  "| 1870 | 6 135 | 6 292 |\n")
    assert "{\\textbf{Année}} & \\multicolumn{2}{>{\\centering\\arraybackslash}p{" in t and "@{}}{\\textbf{Lettres}}\\tabularnewline" in t
    assert "{\\textbf{Reçues}} & \\multicolumn" in t and "@{}}{\\textbf{Expédiées}}\\tabularnewline\n\\hline\\endhead\n1870 & " in t
    # sans indication juste avant le tableau : une seule ligne d'en-tête
    assert "\\endhead\n & reçues" in md_to_tex("<!-- tableau: 2 lignes d'en-tête -->\n\nTexte.\n\n| A | B |\n| --- | --- |\n| | reçues |\n")
    assert "\\endhead" not in md_to_tex("<!-- tableau: 0 lignes d'en-tête -->\n| a | b |\n| --- | --- |\n| c | d |\n")


def test_table_layout_header_and_title():
    """Réglages `tables:` : largeur naturelle ou pleine, chiffres à droite, en-tête harmonisé (sauf « en-tête d'origine »), titre du tableau."""
    md = "<!-- titre du tableau -->\nDépôts\n\n| *année* | km | Banque |\n| --- | --- | --- |\n| 1907-1908 | 1 247 | Deutsche Bank |\n"
    t = md_to_tex(md)
    widths = [float(w.split("\\linewidth")[0]) for w in re.findall(r"\\begin\{longtable\}.*", t)[0].split("dimexpr")[1:]]
    assert sum(widths) < 0.6 and t.count("\\raggedleft") == 2   # tableau étroit : centré à sa largeur ; deux colonnes de chiffres
    assert "{\\textbf{Année}}" in t and "{\\textbf{km}}" in t and "emph" not in t        # unité laissée en minuscule
    assert "@{}}{\\bfseries Dépôts}\\tabularnewline\n\\hline\n" in t   # titre : 1re ligne du tableau, au-dessus du filet
    assert "{\\noindent\\centering\\tablestyle\\bfseries Seul\\par}" in md_to_tex("<!-- titre du tableau -->\nSeul\n\nTexte.\n")  # sans tableau
    full = md_to_tex(md.replace("<!-- titre du tableau -->\n", "<!-- tableau: en-tête d'origine -->\n").replace("Dépôts\n\n", ""),
                     tables={"width": "full", "numbers_right": False})
    widths = [float(w.split("\\linewidth")[0]) for w in re.findall(r"\\begin\{longtable\}.*", full)[0].split("dimexpr")[1:]]
    assert abs(sum(widths) - 1) < 0.01 and "\\raggedleft" not in full and "\\emph{année}" in full


def test_bold_list_title_kept_with_its_text():
    t = md_to_tex("1. **Titre.**\n\n   corps\n2. **Seul.**\n3. **A** et **B**\n\n   corps\n\n**Hors liste.**\n\ntexte\n")
    assert t.count(r"\nopagebreak") == 1 and t.index(r"\nopagebreak") < t.index("corps")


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


def test_number_column_with_dashes_and_question_marks_is_right_aligned():
    """« \\- » (tiret échappé à l'import), « ? », « … » : cases sans valeur, ni pour ni contre (Impérialisme : colonnes restées à gauche)."""
    t = md_to_tex("| Pays | 1876 |\n| --- | --- |\n| Russie | \\- |\n| Japon | ? |\n| France | \\- |\n| Total | 12,5 |\n")
    spec = re.search(r"longtable\}\{(.*)", t).group(1)
    assert spec.count("raggedleft") == 1 and spec.index("raggedright") < spec.index("raggedleft")


def test_breaks_in_table_cells_joined_when_the_sentence_goes_on():
    """`<br>` d'une case : une espace si la suite commence par une minuscule, une parenthèse, ou après une virgule ; gardé sinon."""
    from editorium.mdtex import join_breaks
    assert join_breaks("| *Régions* <br> *du* <br>*monde* |") == "| *Régions* *du* *monde* |"
    assert join_breaks("| *Saint-Pétersbourg*, <br> *Azov-Don* |") == "| *Saint-Pétersbourg*, *Azov-Don* |"
    assert join_breaks("| puissances<br>(*en millions*) |") == "| puissances (*en millions*) |"
    for kept in ("| Siemens & Halske<br>Schuckert |", "| 1870<br>1890 |", "| participent à<br>34 autres |"):
        assert join_breaks(kept) == kept
    tex = md_to_tex("| A | B |\n| --- | --- |\n| Régions<br>du monde | Halske<br>Schuckert |\n")
    assert "Régions du monde" in tex and "Halske\\newline Schuckert" in tex


def test_table_line_follows_the_text_width_and_the_table_size():
    """Signes d'une ligne de tableau : 75 au corps 0,85 de la charte par défaut, plus quand le corps des tableaux diminue."""
    from editorium.build import table_line
    cfg = {"page": {"width_mm": 148}, "margins_mm": {"outer": 13, "inner": "auto"}, "font": {"size_pt": 11}, "tables": {"size_scale": 0.85}}
    assert table_line(cfg) == pytest.approx(75)
    assert table_line({**cfg, "tables": {"size_scale": 0.8}}) == pytest.approx(75 * 0.85 / 0.8)
    assert table_line({**cfg, "margins_mm": {"outer": 13, "inner": 27}}) == pytest.approx(75 * 108 / 120)


def test_column_widths_of_the_original_document():
    """« largeurs 50/50 » : la répartition d'origine remplace celle du contenu ; la largeur du tableau ne change pas."""
    table = "| Items negatius | Items positius |\n| --- | --- |\n| Ruralitat<br>Grossieretat | Modernitat, identitat, cultura |\n"
    spec = lambda tex: [float(w) for w in re.findall(r"p\{\\dimexpr([\d.]+)\\linewidth", tex)]
    own, kept = spec(md_to_tex(table)), spec(md_to_tex("<!-- tableau: largeurs 50/50 -->\n" + table))
    assert own[0] < own[1] and kept[0] == kept[1] and sum(kept) == pytest.approx(sum(own), abs=1e-3)
    words = ["Superficie", "Population", "Importations", "Marchande", "Cotonnière", "Principales", "Exportations", "Production", "Superficies"]
    wide = "| " + " | ".join(words) + " |\n|" + " --- |" * 9 + "\n|" + " 1 |" * 9 + "\n"
    assert min(spec(md_to_tex("<!-- tableau: largeurs 44/6/7/6/7/6/7/7/9 -->\n" + wide, tables={"head_scale": 0.75}))) > 0  # mots plus larges que la ligne


def test_header_of_a_too_wide_table_is_smaller():
    """En-tête réduit (`tables.head_scale`) seulement quand les mots les plus longs ne tiennent pas dans la ligne ; 1 : jamais."""
    words = ["Superficie", "Population", "Importations", "Marchande", "Cotonnière", "Principales", "Exportations", "Production", "Superficies"]
    wide = "| " + " | ".join(words) + " |\n|" + " --- |" * 9 + "\n|" + " 1 |" * 9 + "\n"
    narrow = "| Année | Total |\n| --- | --- |\n| 1870 | 4 |\n"
    reduced = md_to_tex(wide, tables={"head_scale": 0.75})
    assert reduced.count("{\\tableheadstyle\\bfseries ") == 9 and "{\\tableheadstyle\\bfseries Superficie\\par}}" in reduced
    assert "tableheadstyle" not in md_to_tex(narrow, tables={"head_scale": 0.75})
    assert "tableheadstyle" not in md_to_tex(wide, tables={"head_scale": 1})


def test_chapter_opening_and_scene_break():
    md = "# Un\n\nL'histoire commence.\n\nSuite.\n\n***\n\nAutre scène.\n\n## Section\n\nTexte.\n\n# Deux\n\n> Citation d'abord.\n\nPas d'ouverture.\n\n# Trois\n\n« Guillemet » d'abord.\n"
    tex = md_to_tex(md, opening=True)
    assert tex.count("\\ouverture{") == 1 and "\\ouverture{L}{'histoire} commence." in tex   # ni la section, ni après une citation
    assert "« Guillemet" in tex and "\\separateur" in tex
    assert "\\ouverture" not in md_to_tex(md)


def test_short_notes_go_to_the_margin_only_from_a_paragraph():
    md = ("# Titre[^1]\n\nTexte[^2] et[^3].\n\n| a[^4] | b |\n|---|---|\n| 1 | 2 |\n\n"
          "[^1]: Courte un.\n\n[^2]: Courte deux.\n\n[^3]: " + "Longue. " * 10 + "\n\n[^4]: Courte quatre.\n")
    tex = md_to_tex(md, margin_notes=40)
    assert tex.count("\\notemarge{") == 1 and "\\notemarge{Courte deux.}" in tex  # ni la longue, ni celles d'un titre ou d'un tableau
    assert tex.count("\\footnote{") == 3 and "\\notemarge" not in md_to_tex(md)


def test_fraction_bar():
    """{a//b} : fraction à barre, emboîtée ou dans une italique ; ni « et/ou », ni adresse, ni code, ni accolades seules."""
    tex = lambda md: md_to_tex(md).strip()
    assert tex("Soit {dx//dy} ici.") == r"Soit \barre{dx}{dy} ici."
    assert tex("{1//{a+b//2}}") == r"\barre{1}{\barre{a+b}{2}}"
    assert tex("*{dx//dy}* et {*a*//100 %}") == r"\emph{\barre{dx}{dy}} et \barre{\emph{a}}{100 \%}"
    for plain in ("{et/ou}", "{a}", "{//}", "https://a.fr/b", "`{a//b}`", "{*a//b*}"):
        assert r"\barre" not in tex(plain)


@pytest.mark.skipif(not shutil.which("lualatex"), reason="LuaLaTeX absent")
def test_fraction_bar_is_drawn_everywhere(tmp_path):
    """Texte, titre (table des matières, titre courant), tableau et note : composé sans caractère manquant, b sous a."""
    import pymupdf
    (tmp_path / "config").mkdir(), (tmp_path / "source").mkdir()
    (tmp_path / "config" / "publication.yaml").write_text("title: T\nauthor: A\n", encoding="utf-8")
    (tmp_path / "source" / "a.md").write_text(
        "# Le rapport {dx//dy}\n\nOn écrit HAUT {numer//denom} puis {1//{a+b//2}}[^1].\n\n| Cas | Valeur |\n| --- | --- |\n| un | {3//4} |\n\n[^1]: Ou {p//q}.\n",
        encoding="utf-8")
    with pymupdf.open(build(tmp_path)) as doc:
        words = {w[4]: w for p in doc for w in p.get_text("words")}
        bars = sum(len(p.get_drawings()) for p in doc)
    assert words["numer"][3] <= words["denom"][1] + 3 and abs(words["numer"][0] - words["denom"][0]) < 6 and bars >= 6
    log = (tmp_path / "output" / "interieur.log").read_text(encoding="utf-8", errors="replace")
    assert "Missing character" not in log
