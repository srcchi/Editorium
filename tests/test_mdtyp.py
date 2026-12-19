import re
import shutil
from pathlib import Path

import pytest

from editorium.build import build, typst_exe
from editorium.mdtyp import LINE_CHARS, citations, escape, md_to_typ, number, typo


def test_escape():
    assert escape("50 % & a_b [x] #y $z") == r"50 % & a\_b \[x\] \#y \$z"
    assert escape("1. Un... a@b // c") == r"1\. Un\.\.. a\@b \/\/ c"  # ni liste, ni points de suspension, ni référence, ni commentaire


def test_french_spaces():
    """Fine insécable devant ; ! ?, insécable devant : et dans « » ; ni dans une heure, ni dans une adresse."""
    assert typo("Oui ; non! Quoi ? Ceci : « mot ».") == "Oui\u202f; non\u202f! Quoi\u202f? Ceci\u00a0: «\u00a0mot\u00a0»."
    assert typo("«mot» l'un -- https://a.fr 12:30") == "«\u00a0mot\u00a0» l’un – https://a.fr 12:30"
    assert "#emph[mot];\u202f;" in md_to_typ("*mot*; suite\n")  # « ; » du code, puis celui du texte


def test_structure():
    t = md_to_typ("# T\n\nun *mot* **fort**\n\n- a\n- b\n")
    assert '#titre("chapter")[T]' in t and "#emph[mot];" in t and "#strong[fort];" in t
    assert t.count("#element(puce)[") == 2


def test_hostile_text_is_printed_as_is(tmp_path):
    """Aucun signe du texte n'est lu comme du code : il se retrouve tel quel dans le PDF."""
    import pymupdf
    if not typst_exe():
        pytest.skip("Typst absent")
    (tmp_path / "config").mkdir(), (tmp_path / "source").mkdir()
    (tmp_path / "config" / "publication.yaml").write_text('title: "T #1 [x"\nauthor: "A & $B"\n', encoding="utf-8")
    (tmp_path / "source" / "a.md").write_text("# Le #titre [1 $x$\n\n#let a = 1 // rien\n\n*mot*(suite) et *mot*.nom et *mot*; fin <a@b> \\*\\_ `#x` ~ ] [\n\n= pas un titre\n\n/ terme: x\n", encoding="utf-8")
    with pymupdf.open(build(tmp_path)) as doc:
        text = re.sub(r"\s+", " ", " ".join(p.get_text() for p in doc))
    for part in ("Le #titre [1 $x$", "#let a = 1 // rien", "mot(suite) et mot.nom et mot", "*_ #x ~ ] [", "= pas un titre", "/ terme", "T #1 [x"):
        assert part in text, (part, text)


@pytest.mark.skipif(not typst_exe(), reason="Typst absent")
def test_build_demo(tmp_path):
    pub = tmp_path / "pub"
    shutil.copytree(Path(__file__).parents[1] / "examples" / "Brochure_demo", pub)
    pdf = build(pub)
    assert pdf.exists() and pdf.stat().st_size > 0


@pytest.mark.skipif(not typst_exe(), reason="Typst absent")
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
    typ = md_to_typ("Un mot[^a] et[^2].\n\n[^a]: Note *un* & 5 %.\n[^2]: Deux.\n")
    assert "Un mot#note[Note #emph[un]; & 5 %.]; et#note[Deux.];." in typ and "[^" not in typ


def test_footnote_in_a_title_stays_out_of_the_table_of_contents():
    assert '#titre("chapter", sans: [Titre])[Titre #note[Note.];]' in md_to_typ("# Titre [^1]\n\n[^1]: Note.\n")
    assert '#titre("chapter")[Titre]' in md_to_typ("# Titre\n")


def test_table():
    t = md_to_typ("| Un | Deux[^1] |\n| --- | --- |\n| a<br>B | 5 % |\n\n[^1]: N.\n")
    assert "[Un], [Deux#note[N.];], \n), (\n[a \\\nB], [5 %], \n))" in t
    assert "repete: false" in t  # en-tête avec note : pas répété à chaque page
    assert "repete: true" in md_to_typ("| Un | Deux |\n| --- | --- |\n| a | b |\n")


def test_table_merged_cells_and_header_rows():
    t = md_to_typ("<!-- tableau: 2 lignes d'en-tête -->\n| Année | Lettres | < |\n| --- | --- | --- |\n| | reçues | expédiées |\n"
                  "| 1870 | 6 135 | 6 292 |\n")
    assert "[Année], table.cell(colspan: 2, align: center)[Lettres], \n[], [Reçues], [Expédiées], \n), (\n[1870], [6\u00a0135]" in t
    # sans indication juste avant le tableau : une seule ligne d'en-tête
    assert "[A], [B], \n), (\n[], [reçues]" in md_to_typ("<!-- tableau: 2 lignes d'en-tête -->\n\nTexte.\n\n| A | B |\n| --- | --- |\n| | reçues |\n")
    assert "(\n), (\n[a], [b]" in md_to_typ("<!-- tableau: 0 lignes d'en-tête -->\n| a | b |\n| --- | --- |\n| c | d |\n")


def _widths(typ):
    return [float(w) for w in re.findall(r"([\d.]+)%", re.search(r"#tableau\(\((.*?)\)", typ)[1])]


def test_table_layout_header_and_title():
    """Réglages `tables:` : largeur naturelle ou pleine, chiffres à droite, en-tête harmonisé (sauf « en-tête d'origine »), titre du tableau."""
    md = "<!-- titre du tableau -->\nDépôts\n\n| *année* | km | Banque |\n| --- | --- | --- |\n| 1907-1908 | 1 247 | Deutsche Bank |\n"
    t = md_to_typ(md)
    assert sum(_widths(t)) < 60 and "(right, right, left,)" in t   # tableau étroit : centré à sa largeur ; deux colonnes de chiffres
    assert "[Année], [km]," in t and "emph" not in t        # unité laissée en minuscule
    assert "titre: [Dépôts]" in t   # 1re ligne du tableau, au-dessus du filet
    assert "#titretableau[Seul]" in md_to_typ("<!-- titre du tableau -->\nSeul\n\nTexte.\n")  # sans tableau
    full = md_to_typ(md.replace("<!-- titre du tableau -->\n", "<!-- tableau: en-tête d'origine -->\n").replace("Dépôts\n\n", ""),
                     tables={"width": "full", "numbers_right": False})
    assert abs(sum(_widths(full)) - 100) < 0.1 and "right" not in full and "#emph[année];" in full


def test_bold_list_title_kept_with_its_text():
    t = md_to_typ("1. **Titre.**\n\n   corps\n2. **Seul.**\n3. **A** et **B**\n\n   corps\n\n**Hors liste.**\n\ntexte\n")
    assert t.count("#solidaire[") == 1 and t.index("#solidaire[") < t.index("corps")


def test_lists_types_nesting_and_start():
    typ = md_to_typ("<!-- liste: a) -->\n3. Un\n4. Deux\n   - sous\n\n1) Num\n\n- puce\n")
    assert '#element("c)")[Un' in typ and '#element("d)")[Deux' in typ            # lettrée, commence à c
    assert typ.index("Deux") < typ.index("#element(puce)[sous") < typ.index('#element("1)")[Num')  # imbriquée ; « 1) » conservé
    assert typ.count("#liste[") == 4 and "<!--" not in typ


def test_numbers_are_written_in_every_style():
    assert [number(4, s) for s in ("arabic", "Roman", "roman", "Alph", "alph")] == ["4", "IV", "iv", "D", "d"] and number(28, "alph") == "ab"


def test_quote_guillemets_added_once_and_never_doubled():
    q = lambda md, g=True: md_to_typ(md, guillemets=g)
    assert "« Une citation. »" in q("> Une citation.\n")
    two = q("> Un.\n>\n> Deux.\n")                                     # multi-paragraphe : ouvrante au début, fermante à la fin
    assert two.count("«") == 1 and two.count("»") == 1 and two.index("«") < two.index("Un.") < two.index("Deux.") < two.index("»")
    assert q("> « Déjà ».\n").count("»") == 1                           # déjà fermée (même suivie d'un point)
    assert "«" not in q("> Une citation.\n", g=False)                   # guillemets: never


def test_quote_keeps_emphasis_as_emph():
    assert "#emph[mot];" in md_to_typ("> Un *mot* ici.\n")


def test_quotes_french_long_in_block_short_in_italics():
    long = "mot " * 60
    md = f'Il dit "court" et “ autre ”.\n\nEngels écrit « {long}»[^1]. Et la suite.\n\n- liste « {long}»\n\n[^1]: Note.\n'
    typ = md_to_typ(citations(md, 3 * LINE_CHARS, True)).replace("\u00a0", " ")
    assert "Il dit « #emph[court]; » et « #emph[autre]; »." in typ
    assert "Engels écrit\n\n#citation[\n« mot" in typ and "»#note[Note.];.\n\n]" in typ
    assert "#sansalinea[Et la suite.]" in typ
    assert "[liste « #emph[" in typ   # une liste n'est jamais coupée
    assert citations("« Un “intérieur” »", 0, False) == "« Un “intérieur” »"   # guillemets intérieurs gardés


def test_short_quote_joins_the_paragraph_before_and_a_continuation_after():
    from editorium.mdtyp import inline_short_quotes
    md = "Engels écrit :\n\n> Une courte citation.\n\net la suite.\n\nNouveau.\n\n> Autre.\n\n## Titre\n\n> Après un titre.\n\n> " + "Longue citation. " * 20 + "\n"
    out = inline_short_quotes(md, 210)
    assert out.startswith("Engels écrit : « Une courte citation. » et la suite.\n\nNouveau. « Autre. »\n\n## Titre\n\n> Après un titre.\n\n> Longue")
    assert inline_short_quotes(md, 0) == md  # block_lines: 0 : jamais en bloc, rien n'est réuni


def test_number_column_with_dashes_and_question_marks_is_right_aligned():
    """« \\- » (tiret échappé à l'import), « ? », « … » : cases sans valeur, ni pour ni contre (Impérialisme : colonnes restées à gauche)."""
    t = md_to_typ("| Pays | 1876 |\n| --- | --- |\n| Russie | \\- |\n| Japon | ? |\n| France | \\- |\n| Total | 12,5 |\n")
    assert "(left, right,)" in t


def test_breaks_in_table_cells_joined_when_the_sentence_goes_on():
    """`<br>` d'une case : une espace si la suite commence par une minuscule, une parenthèse, ou après une virgule ; gardé sinon."""
    from editorium.mdtyp import join_breaks
    assert join_breaks("| *Régions* <br> *du* <br>*monde* |") == "| *Régions* *du* *monde* |"
    assert join_breaks("| *Saint-Pétersbourg*, <br> *Azov-Don* |") == "| *Saint-Pétersbourg*, *Azov-Don* |"
    assert join_breaks("| puissances<br>(*en millions*) |") == "| puissances (*en millions*) |"
    for kept in ("| Siemens & Halske<br>Schuckert |", "| 1870<br>1890 |", "| participent à<br>34 autres |"):
        assert join_breaks(kept) == kept
    tex = md_to_typ("| A | B |\n| --- | --- |\n| Régions<br>du monde | Halske<br>Schuckert |\n")
    assert "Régions du monde" in tex and "Halske \\\nSchuckert" in tex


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
    spec = _widths
    own, kept = spec(md_to_typ(table)), spec(md_to_typ("<!-- tableau: largeurs 50/50 -->\n" + table))
    assert own[0] < own[1] and kept[0] == kept[1] and sum(kept) == pytest.approx(sum(own), abs=0.1)
    words = ["Superficie", "Population", "Importations", "Marchande", "Cotonnière", "Principales", "Exportations", "Production", "Superficies"]
    wide = "| " + " | ".join(words) + " |\n|" + " --- |" * 9 + "\n|" + " 1 |" * 9 + "\n"
    assert min(spec(md_to_typ("<!-- tableau: largeurs 44/6/7/6/7/6/7/7/9 -->\n" + wide, tables={"head_scale": 0.75}))) > 0  # mots plus larges que la ligne


def test_header_of_a_too_wide_table_is_smaller():
    """En-tête réduit (`tables.head_scale`) seulement quand les mots les plus longs ne tiennent pas dans la ligne ; 1 : jamais."""
    words = ["Superficie", "Population", "Importations", "Marchande", "Cotonnière", "Principales", "Exportations", "Production", "Superficies"]
    wide = "| " + " | ".join(words) + " |\n|" + " --- |" * 9 + "\n|" + " 1 |" * 9 + "\n"
    narrow = "| Année | Total |\n| --- | --- |\n| 1870 | 4 |\n"
    reduced = md_to_typ(wide, tables={"head_scale": 0.75})
    assert "reduit: true" in reduced
    assert "reduit: false" in md_to_typ(narrow, tables={"head_scale": 0.75})
    assert "reduit: false" in md_to_typ(wide, tables={"head_scale": 1})


def test_chapter_opening_and_scene_break():
    md = "# Un\n\nL'histoire commence.\n\nSuite.\n\n***\n\nAutre scène.\n\n## Section\n\nTexte.\n\n# Deux\n\n> Citation d'abord.\n\nPas d'ouverture.\n\n# Trois\n\n« Guillemet » d'abord.\n"
    typ = md_to_typ(md, opening="smallcaps")
    assert typ.count("#ouverture[") == 1 and "#ouverture[L][’histoire]; commence." in typ   # ni la section, ni après une citation
    assert "#separateur" in typ and "#ouverture" not in md_to_typ(md)
    assert "#lettrine[L][’histoire][ commence.]" in md_to_typ(md, opening="lettrine")


def test_short_notes_go_to_the_margin_only_from_a_paragraph():
    md = ("# Titre[^1]\n\nTexte[^2] et[^3].\n\n| a[^4] | b |\n|---|---|\n| 1 | 2 |\n\n"
          "[^1]: Courte un.\n\n[^2]: Courte deux.\n\n[^3]: " + "Longue. " * 10 + "\n\n[^4]: Courte quatre.\n")
    typ = md_to_typ(md, margin_notes=40)
    assert typ.count("#notemarge[") == 1 and "#notemarge[Courte deux.]" in typ  # ni la longue, ni celles d'un titre ou d'un tableau
    assert typ.count("#note[") == 3 and "#notemarge" not in md_to_typ(md)


def test_fraction_bar():
    """{a//b} : fraction à barre, emboîtée ou dans une italique ; ni « et/ou », ni adresse, ni code, ni accolades seules."""
    typ = lambda md: md_to_typ(md).strip()
    assert typ("Soit {dx//dy} ici.") == "Soit #barre[dx][dy]; ici."
    assert typ("{1//{a+b//2}}") == r"#barre[1][#barre[a\+b][2];];"
    assert typ("*{dx//dy}* et {*a*//100 %}") == "#emph[#barre[dx][dy];]; et #barre[#emph[a];][100 %];"
    for plain in ("{et/ou}", "{a}", "{//}", "https://a.fr/b", "`{a//b}`", "{*a//b*}"):
        assert "#barre" not in typ(plain)


@pytest.mark.skipif(not typst_exe(), reason="Typst absent")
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
    assert "glyphe_manquant" not in (tmp_path / "output" / "controle.yaml").read_text(encoding="utf-8")
