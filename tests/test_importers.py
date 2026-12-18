"""Importeurs (src/editorium/importers) : titres natifs et notes de bas de page."""
import re
import sys
import zipfile
from pathlib import Path

import pytest

from editorium.importers import odt as odt2md, rtf as rtf2md, docx as docx2md  # noqa: E402

RTF = (r"{\rtf1\ansi{\fonttbl{\f0 Arial;}}{\stylesheet{\s1 Normal;}{" "\n" r"\s18\qc{\*\pn x}\snext1 Titre 1;}}"
       r"\pard\plain\s1 Avant.\par\pard\plain\s18 Un titre\par\pard\plain\s1 Texte \'e9t\'e9"
       r"{\super \chftn {\footnote \pard \s43 {\super \chftn } La note.}} suite.\par}")


def test_rtf_headings_and_notes():
    paras, notes = rtf2md.parse(RTF)
    assert paras == ["Avant.", "\x011 Un titre", "Texte été[^1] suite."] and notes == ["La note."]


def test_odt_native_headings_and_notes(tmp_path):
    xml = ('<office:document-content xmlns:office="o" xmlns:text="t"><text:p text:style-name="a">Titre de page</text:p>'
           '<text:p text:style-name="a"/><text:h text:outline-level="2">Section</text:h>'
           '<text:p text:style-name="a">Mot<text:note text:id="f1" text:note-class="footnote"><text:note-citation>1'
           '</text:note-citation><text:note-body><text:p text:style-name="b">Ma note.</text:p></text:note-body>'
           '</text:note> fin.</text:p></office:document-content>')
    path = tmp_path / "a.odt"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("content.xml", xml)
    notes = []
    md, stats = odt2md.convert_native(list(odt2md.paragraphs(path, notes, native=True)))
    assert notes == ["Ma note."] and md == "## Section\n\nMot[^1] fin.\n" and stats == {"h2": 1}


def test_odt_italics_numbered_headings_and_heading_style(tmp_path):
    lst = '<text:list text:style-name="L"{}><text:list-item><text:h text:outline-level="1">{}</text:h></text:list-item></text:list>'
    xml = ('<style:style style:name="T1" style:family="text"><style:text-properties fo:font-style="italic"/></style:style>'
           '<text:list-style style:name="L"><text:list-level-style-number text:level="1" style:num-suffix="." style:num-format="1"/></text:list-style>'
           + lst.format("", "Un") + '<text:p text:style-name="Heading_20_4">Intertitre</text:p>'
           '<text:p text:style-name="a">Dans <text:span text:style-name="T1">Neue Zeit, </text:span>1895 et <text:span text:style-name="T2">droit</text:span>.</text:p>'
           + lst.format(' text:continue-numbering="true"', "Deux"))
    path = tmp_path / "a.odt"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("content.xml", xml)
    md, _ = odt2md.convert_native(list(odt2md.paragraphs(path, [], native=True)))
    assert md == "# 1\\. Un\n\n## Intertitre\n\nDans *Neue Zeit*, 1895 et droit.\n\n# 2\\. Deux\n"


def test_odt_citation_style_becomes_blockquote(tmp_path):
    xml = ('<style:style style:name="P5" style:family="paragraph" style:parent-style-name="Citation"/>'
           '<text:h text:outline-level="1">T</text:h><text:p text:style-name="a">Texte.</text:p>'
           '<text:p text:style-name="Citation">Une citation.</text:p><text:p text:style-name="P5">Autre.</text:p>')
    path = tmp_path / "a.odt"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("content.xml", xml)
    md, stats = odt2md.convert_native(list(odt2md.paragraphs(path, [], native=True)))
    assert md == "# T\n\nTexte.\n\n> Une citation.\n\n> Autre.\n" and stats["citations"] == 2


def test_odt_lists_and_indented_quotes_without_styles(tmp_path):
    """Un .odt sans titres natifs ni style « Citation » : les listes gardent leurs numéros / puces, les paragraphes en retrait presque
    tout en italique deviennent des citations, un titre numéroté par la liste du plan reste un titre."""
    xml = ('<style:style style:name="Q" style:family="paragraph" style:parent-style-name="Standard"><style:paragraph-properties fo:margin-left="0.39in"/></style:style>'
           '<style:style style:name="I" style:family="text"><style:text-properties fo:font-style="italic"/></style:style>'
           '<style:style style:name="H" style:family="paragraph" style:parent-style-name="Heading_20_3" style:list-style-name="N"/>'
           '<text:list-style style:name="N"><text:list-level-style-number text:level="1" style:num-suffix=")" style:num-format="1"/></text:list-style>'
           '<text:list-style style:name="B"><text:list-level-style-bullet text:level="1"/>'
           '<text:list-level-style-number text:level="2" style:num-suffix="." style:num-format="a"/></text:list-style>'
           '<text:p text:style-name="Standard">Intro :</text:p>'
           '<text:list text:style-name="N"><text:list-item><text:p text:style-name="Standard">Un</text:p></text:list-item>'
           '<text:list-item><text:p text:style-name="Standard">Deux</text:p></text:list-item></text:list>'
           '<text:list text:style-name="B"><text:list-item><text:p text:style-name="Standard">Puce</text:p>'
           '<text:list><text:list-item><text:p text:style-name="Standard">Sous</text:p></text:list-item></text:list></text:list-item></text:list>'
           '<text:list text:style-name="N"><text:list-item><text:p text:style-name="H">Titre du plan</text:p></text:list-item></text:list>'
           '<text:p text:style-name="Q"><text:span text:style-name="I">Une citation.</text:span></text:p>'
           '<text:p text:style-name="Q">Retrait mais pas italique.</text:p>')
    path = tmp_path / "a.odt"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("content.xml", xml)
    md, stats = odt2md.convert(list(odt2md.paragraphs(path, [])))
    assert md == ("Intro :\n\n1) Un\n2) Deux\n\n- Puce\n    1. Sous\n\nTitre du plan\n\n> Une citation.\n\nRetrait mais pas italique.\n")
    assert stats["citations"] == 1 and stats["listes"] == 2


def test_odt_tables_and_missing_images(tmp_path):
    cell = lambda *ps: "<table:table-cell>" + "".join(f'<text:p text:style-name="a">{p}</text:p>' for p in ps) + "</table:table-cell>"
    row = lambda *cs: "<table:table-row>" + "".join(cs) + "</table:table-row>"
    xml = ('<text:h text:outline-level="1">T</text:h><table:table table:name="cadre">' + row(cell("Cadre")) + '</table:table>'
           '<style:style style:name="t.A" style:family="table-column"><style:table-column-properties style:column-width="8cm" '
           'style:rel-column-width="4000*"/></style:style>'
           '<table:table table:name="t"><table:table-column table:style-name="t.A" table:number-columns-repeated="2"/>' + row(cell("Moniste"), cell("Dualiste")) + row(cell("3. Oui", "suite"), "<table:table-cell/>")
           + '</table:table><text:p text:style-name="a">Soit <draw:frame draw:name="o"><draw:object/></draw:frame> ici.</text:p>')
    path = tmp_path / "a.odt"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("content.xml", xml)
    md, stats = odt2md.convert_native(list(odt2md.paragraphs(path, [], native=True)))
    assert md == ("# T\n\nCadre\n\n<!-- tableau: largeurs 50/50 -->\n| Moniste | Dualiste |\n| --- | --- |\n| 3\\. Oui<br>suite |  |\n\n"
                  "Soit <!-- image ou équation absente --> ici.\n") and stats["tableaux"] == 1


def test_odt_frames_captions_sheets_and_lists(tmp_path):
    seq = lambda n: f'<text:sequence text:name="X">{n}</text:sequence>'
    cell = lambda t: f"<table:table-cell><text:p>{t}</text:p></table:table-cell>"
    table = lambda *rows, pad="": "<table:table>" + "".join("<table:table-row>" + "".join(map(cell, r)) + pad + "</table:table-row>" for r in rows) + "</table:table>"
    calc = lambda *rows: table(*rows, pad='<table:table-cell table:number-columns-repeated="3"/>')  # feuille sans bornes
    sheet = lambda name, at="": f'<draw:frame draw:name="{name}" {at}><draw:object xlink:href="./{name}"/><draw:image xlink:href="./ObjectReplacements/{name}"/></draw:frame>'
    box = lambda inner: f'<draw:frame draw:name="c"><draw:text-box>{inner}</draw:text-box></draw:frame>'
    xml = ('<text:list-style style:name="L1"><text:list-level-style-bullet text:level="1"/></text:list-style>'
           '<text:h text:outline-level="1">T</text:h>'
           '<text:h text:outline-level="2">' + box('<text:p><draw:frame svg:width="5cm"><draw:image xlink:href="Pictures/f.png"/></draw:frame>Figura ' + seq(1) + ': Carte</text:p>') + 'Section</text:h>'
           '<text:list text:style-name="L1"><text:list-item><text:p>Un￹</text:p></text:list-item><text:list-item><text:p>Deux</text:p></text:list-item></text:list>'
           + table(["A", "B"], ["1", "2"]) + '<text:p>Tablèu ' + seq(1) + ': Premier</text:p>'
           '<text:p>' + box('<text:p>' + sheet("Object 1", 'svg:width="11.2cm"') + '</text:p><text:p>' + sheet("Object 2", 'svg:x="1.5cm" svg:width="8.9cm"')
           + 'Tablèu ' + seq(2) + ': Second</text:p>') + 'Suite.</text:p>'  # comme le tableau 35 du mémoire : deux versions superposées
           '<text:p>' + box('<text:p>' + sheet("Object 3", 'svg:width="5cm"') + sheet("Object 4", 'svg:x="6cm" svg:width="5cm"') + '</text:p>') + 'Fin.</text:p>')
    path = tmp_path / "a.odt"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("content.xml", xml)
        z.writestr("Pictures/f.png", b"PNG")
        z.writestr("Object 1/content.xml", calc(["", "V"], ["a", "1"]))
        z.writestr("Object 2/content.xml", calc(["", "V"], ["b", "1"]))  # version corrigée, posée sur la première
        z.writestr("Object 3/content.xml", calc(["", "V"], ["h", "1"]))  # côte à côte, même forme : deux vrais tableaux
        z.writestr("Object 4/content.xml", calc(["", "V"], ["f", "2"]))
    hidden = []
    md, stats = odt2md.convert_native(list(odt2md.paragraphs(path, [], native=True, images={}, hidden=hidden)))
    assert len(hidden) == 1 and "\x06a\x06" not in hidden[0] and "a\x061" in hidden[0]
    assert md == ('# T\n\n![Figura 1: Carte](originaux/f.png "5,0 cm")\n\n## Section\n\n- Un\n- Deux\n\n'
                  "<!-- titre du tableau -->\nTablèu 1: Premier\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n"
                  "<!-- titre du tableau -->\nTablèu 2: Second\n\n|  | V |\n| --- | --- |\n| b | 1 |\n\nSuite.\n\n"
                  "|  | V |\n| --- | --- |\n| h | 1 |\n\n|  | V |\n| --- | --- |\n| f | 2 |\n\nFin.\n")


def test_odt_lost_image_keeps_its_original(tmp_path):
    from editorium.importers import import_source
    (tmp_path / "source").mkdir()
    cover = '<text:p text:style-name="a"><draw:frame draw:name="c"><draw:image xlink:href="Pictures/couv.png"/></draw:frame></text:p>'
    xml = (cover + '<text:h text:outline-level="1">T</text:h><text:p text:style-name="a">Soit <draw:frame draw:name="i" svg:width="6.152cm">'
           '<draw:image xlink:href="Pictures/abc.png"/></draw:frame> ici.</text:p>')
    with zipfile.ZipFile(tmp_path / "source" / "a.odt", "w") as z:
        z.writestr("content.xml", xml)
        z.writestr("Pictures/abc.png", b"PNG")
        z.writestr("Pictures/couv.png", b"PNG")
    import_source(tmp_path)
    # une image du document devient une image du livre, à sa largeur d'origine ; celle de la page de titre (écartée) n'est pas gardée
    assert 'Soit ![](originaux/abc.png "6,2 cm") ici.' in (tmp_path / "source" / "a.md").read_text(encoding="utf-8")
    assert [p.name for p in (tmp_path / "source" / "originaux").iterdir()] == ["abc.png"]
    assert [f.name for f in (tmp_path / "source" / "originaux").iterdir()] == ["abc.png"]  # couverture (page de titre non importée) : pas gardée


def test_docx_equations_become_a_proposed_text_at_their_place(tmp_path):
    """Équation Word (m:oMath) : repère À SA PLACE dans la phrase, avec son texte linéaire, proposé dans le champ de la question."""
    from editorium import revision
    from editorium.importers import convert
    from editorium.importers.docx import omml
    import xml.etree.ElementTree as ET
    NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
          'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"')
    t = lambda s: f"<m:r><m:t>{s}</m:t></m:r>"
    frac = f"<m:f><m:num>{t('a+b')}</m:num><m:den>{t('2')}</m:den></m:f>"
    sup = lambda base, s: f"<m:sSup><m:e>{t(base)}</m:e><m:sup>{t(s)}</m:sup></m:sSup>"
    rad = f"<m:rad><m:radPr><m:degHide m:val='1'/></m:radPr><m:deg/><m:e>{t('x+1')}</m:e></m:rad>"
    nary = f"<m:nary><m:naryPr><m:chr m:val='∑'/></m:naryPr><m:sub>{t('i=1')}</m:sub><m:sup>{t('n')}</m:sup><m:e>{t('i')}</m:e></m:nary>"
    delim = f"<m:d><m:dPr><m:begChr m:val='['/><m:endChr m:val=']'/></m:dPr><m:e>{t('0')}</m:e><m:e><m:d><m:e>{t('1')}</m:e></m:d></m:e></m:d>"
    math = lambda inner: ET.fromstring(f"<m:oMath {NS}>{inner}</m:oMath>")
    assert omml(math(frac)) == "{a+b//2}" and omml(math(frac.replace("<m:num>", "<m:fPr><m:type m:val='lin'/></m:fPr><m:num>"))) == "(a+b)/2" and omml(math(sup("x", "2") + t("+") + sup("e", "a+b"))) == "x²+e^(a+b)"
    assert omml(math(rad)) == "√(x+1)" and omml(math(nary)) == "∑₍ᵢ₌₁₎ⁿi".replace("₍ᵢ₌₁₎", "_(i=1)") and omml(math(delim)) == "[0|(1)]"
    with zipfile.ZipFile(tmp_path / "a.docx", "w") as z:
        z.writestr("word/document.xml", f"<w:document {NS}><w:body><w:p><w:r><w:t xml:space='preserve'>Soit </w:t></w:r>"
                   f"<m:oMath>{frac}</m:oMath><w:r><w:t xml:space='preserve'> et </w:t></w:r><m:oMathPara><m:oMath>{sup('x', '2')}</m:oMath></m:oMathPara>"
                   "<w:r><w:t xml:space='preserve'> ici.</w:t></w:r></w:p></w:body></w:document>")
    md = convert(tmp_path / "a.docx")[0]
    assert md == ("Soit <!-- image ou équation absente ; texte : {a+b//2} --> et <!-- image ou équation absente ; texte : x² --> ici.\n")
    items = revision._tables("a.md", md)
    assert [(i.data["rang"], i.data["texte"]) for i in items] == [(0, "{a+b//2}"), (1, "x²")]


def test_docx_rtf_epub_lost_images_keep_their_original(tmp_path):
    from editorium.importers import convert
    W = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
         'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:v="urn:schemas-microsoft-com:vml"')
    run = lambda inner: f"<w:r><w:drawing>{inner}</w:drawing></w:r>"
    with zipfile.ZipFile(tmp_path / "a.docx", "w") as z:
        z.writestr("word/document.xml", f'<w:document {W}><w:body><w:p><w:r><w:t>Soit </w:t></w:r>{run(chr(60) + "a:blip r:embed=\"rId5\"/>")}'
                   f'<w:r><w:t> ici.</w:t></w:r></w:p><w:p>{run("<v:imagedata r:id=\"rId6\"/>")}</w:p></w:body></w:document>')
        z.writestr("word/_rels/document.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId5" Target="media/image_1.png"/><Relationship Id="rId6" Target="media/image2.wmf"/></Relationships>')
        z.writestr("word/media/image_1.png", b"PNG")
        z.writestr("word/media/image2.wmf", b"WMF")
    images = {}
    md = convert(tmp_path / "a.docx", images)[0]
    # « _ » remplacé (Markdown l'échapperait) ; le .wmf, illisible par un navigateur, reste un repère sans image
    assert md == "Soit ![](originaux/image-1.png) ici.\n\n<!-- image ou équation absente -->\n"
    assert images == {"originaux/image-1.png": b"PNG"}

    rtf = (r"{\rtf1{\stylesheet{\s0 Normal;}{\s18 Titre 1;}}\pard\plain\s18 T\par\pard\plain\s0 Avant {\*\shppict{\pict{\*\blipuid 0a0b}\pngblip\picw10 "
           + b"PNG".hex() + r"}}{\nonshppict{\pict\wmetafile8 0102}} apr\'e8s.\par}")
    (tmp_path / "a.rtf").write_text(rtf, encoding="latin-1")
    images = {}
    assert convert(tmp_path / "a.rtf", images)[0] == "# T\n\nAvant ![](originaux/rtf-image-1.png) après.\n"
    assert images == {"originaux/rtf-image-1.png": b"PNG"}

    with zipfile.ZipFile(tmp_path / "a.epub", "w") as z:
        z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OEBPS/p.opf"/></rootfiles></container>')
        z.writestr("OEBPS/p.opf", '<package><manifest><item id="a" href="t/a.xhtml" media-type="application/xhtml+xml"/></manifest>'
                   '<spine><itemref idref="a"/></spine></package>')
        z.writestr("OEBPS/t/a.xhtml", '<html><body><h1>T</h1><p>Vu <img src="../img/f%201.jpeg"/> là.</p></body></html>')
        z.writestr("OEBPS/img/f 1.jpeg", b"JPG")
    images = {}
    assert convert(tmp_path / "a.epub", images)[0] == "# T\n\nVu ![](originaux/f-1.jpg) là.\n"
    assert images == {"originaux/f-1.jpg": b"JPG"}


def test_odt_merged_cells_and_header_rows(tmp_path):
    """Fusion en largeur -> `<` ; fusion en hauteur -> cellule vide ; ligne sous une ligne fusionnée = en-tête, sauf si ce sont des données."""
    cell = lambda t, a="": f'<table:table-cell{a}><text:p text:style-name="a">{t}</text:p></table:table-cell>'
    row = lambda *cs: "<table:table-row>" + "".join(cs) + "</table:table-row>"
    covered = '<table:covered-table-cell/>'
    xml = ('<text:h text:outline-level="1">T</text:h><table:table table:name="t">'
           + row(cell("Année", ' table:number-rows-spanned="2"'), cell("Lettres", ' table:number-columns-spanned="2"'), covered)
           + row(covered, cell("reçues"), cell("expédiées")) + row(cell("1870"), cell("6 135"), cell(" 6 292")) + '</table:table>')
    path = tmp_path / "a.odt"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("content.xml", xml)
    md, _ = odt2md.convert_native(list(odt2md.paragraphs(path, [], native=True)))
    assert md == ("# T\n\n<!-- tableau: 2 lignes d'en-tête -->\n| Année | Lettres | < |\n| --- | --- | --- |\n"
                  "|  | reçues | expédiées |\n| 1870 | 6 135 | 6 292 |\n")
    # données sous une ligne fusionnée (« 64 » sur deux colonnes, mais « 47 » seul) : une seule ligne d'en-tête
    assert odt2md.table_md([["Année", "Total", "<"], ["1870", "47", "<"], ["1890", "64", "<"]]).startswith("| Année")
    # années fusionnées (« 1876 » sur deux colonnes) : encore de l'en-tête
    assert odt2md.table_md([["Pays", "Colonies", "<"], ["", "1876", "<"], ["", "km2", "hab."], ["France", "0,9", "6,0"]]
                           ).startswith("<!-- tableau: 3 lignes d'en-tête -->")


IMPERIALISME = Path(__file__).parents[1] / "corpus" / "imperialisme.odt"


@pytest.mark.skipif(not IMPERIALISME.is_file(), reason="corpus absent (dépôt public)")
def test_imperialisme_tables():
    """Lénine, L'Impérialisme : 23 tableaux, dont 8 à en-tête sur plusieurs lignes (cellules fusionnées dans l'original)."""
    md, stats = odt2md.convert_native(list(odt2md.paragraphs(IMPERIALISME, [], native=True)))
    assert stats["tableaux"] == 23
    assert [int(n) for n in re.findall(r"<!-- tableau: (\d+) lignes d'en-tête(?:, largeurs [\d/]+)? -->", md)] == [2, 2, 2, 2, 2, 3, 4, 2]
    assert ("<!-- tableau: 2 lignes d'en-tête, largeurs 22/38/40 -->\n| *Année* | *Nombre de lettres* | < |\n| --- | --- | --- |\n"
            "|  | reçues | expédiées |\n| *1870* | 6 135 | 6 292 |") in md
    assert ("| *Pays* | *Colonies* | < | < | < | *Métropoles* | < | *Total* | < |\n"
            "|  | *1876* | < | *1914* | < | *1914* | < | *1914* | < |\n|  | km2 | hab. |") in md
    tables = re.findall(r"(?m)^\|.*\|$\n\| --- (?:\|.*\n?)+", md)
    assert len(tables) == 23 and all(len({l.count(" | ") for l in t.strip().split("\n")}) == 1 for t in tables)  # colonnes égales


def test_docx_table_is_kept(tmp_path):
    p = lambda t: f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>"
    row = lambda *cs: "<w:tr>" + "".join(f"<w:tc>{p(c)}</w:tc>" for c in cs) + "</w:tr>"
    span = '<w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr>' + p("AB") + "</w:tc>"
    path = tmp_path / "a.docx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                   + p("Avant") + '<w:tbl><w:tblGrid><w:gridCol w:w="3000"/><w:gridCol w:w="6000"/></w:tblGrid>' + row("A", "B") + row("1", "2") + "</w:tbl>"
                   + "<w:tbl><w:tr>" + span + "</w:tr>" + row("a", "b") + row("1", "2") + "</w:tbl>" + p("Après") + "</w:body></w:document>")
    assert docx2md.convert(path)[0] == ("Avant\n\n<!-- tableau: largeurs 33/67 -->\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n<!-- tableau: 2 lignes d'en-tête -->\n"
                                        "| AB | < |\n| --- | --- |\n| a | b |\n| 1 | 2 |\n\nAprès\n")


def test_docx_headings_emphasis_lists_and_skips(tmp_path):
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

    def p(text, style="", jc="", run=""):
        ppr = (f'<w:pStyle w:val="{style}"/>' if style else "") + (f'<w:jc w:val="{jc}"/>' if jc else "")
        return f'<w:p><w:pPr>{ppr}</w:pPr><w:r><w:rPr>{run}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'

    body = (p("Table des matières") + "<w:sdt><w:sdtContent>" + p("TOC") + "</w:sdtContent></w:sdt>"
            + p("Partie", "Heading1") + p("", "Heading2") + p("Chapitre", "Heading2") + p("Section", "Heading3")
            + p("Un mot en italique", run="<w:i/>") + p("1. Fin ")
            + p("Titre deviné", jc="center", run="<w:b/>") + p("Texte centré non gras", jc="center"))
    path = tmp_path / "a.docx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
    md, stats, guesses = docx2md.convert(path)
    assert md == ("# Partie\n\n## Chapitre\n\n### Section\n\n*Un mot en italique*\n\n1\\. Fin\n\n"
                  "#### Titre deviné\n\nTexte centré non gras\n")  # TOC et espaceur retirés ; deviné = frère sous la section
    assert stats == {"titres_vides_ignores": 1, "h1": 1, "h2": 1, "h3": 1} and guesses == ["Titre deviné (niveau 4)"]


def test_docx_lists_and_quotes(tmp_path):
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

    def lvl(fmt, text):
        return f'<w:lvl w:ilvl="0"><w:numFmt w:val="{fmt}"/><w:lvlText w:val="{text}"/></w:lvl>'

    numbering = (f"<w:numbering {W}>" + "".join(f'<w:abstractNum w:abstractNumId="{i}">{lvl(f, t)}</w:abstractNum>' for i, (f, t) in
                 enumerate([("lowerLetter", "%1)"), ("decimal", "%1)"), ("bullet", "●")]))
                 + "".join(f'<w:num w:numId="{i + 1}"><w:abstractNumId w:val="{i}"/></w:num>' for i in range(3)) + "</w:numbering>")

    def li(text, num):
        return f'<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="{num}"/></w:numPr></w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>'

    def q(runs, left="567"):
        r = "".join(f'<w:r><w:rPr>{"<w:i/>" if it else ""}</w:rPr><w:t xml:space="preserve">{t}</w:t></w:r>' for t, it in runs)
        return f'<w:p><w:pPr><w:ind w:left="{left}" w:right="567"/></w:pPr>{r}</w:p>'

    body = (li("Un", 1) + li("Deux", 1) + li("Num", 2) + li("Puce", 3) + q([("Citation avec ", True), ("mot", False), (" fin", True)])
            + q([("Seconde", True)]) + q([("Retrait mais pas italique", False)]))
    path = tmp_path / "a.docx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
        z.writestr("word/numbering.xml", numbering)
    md, _, _ = docx2md.convert(path)
    assert md == ("<!-- liste: a) -->\n1. Un\n2. Deux\n\n1) Num\n\n- Puce\n\n"
                  "> Citation avec *mot* fin\n>\n> Seconde\n\nRetrait mais pas italique\n")


def test_import_source_writes_md_and_refuses_overwrite(tmp_path):
    from editorium.importers import import_source
    src = tmp_path / "source"
    src.mkdir()
    xml = ('<office:document-content xmlns:office="o" xmlns:text="t"><text:h text:outline-level="1">Titre</text:h>'
           '<text:p text:style-name="a">Du texte.</text:p></office:document-content>')
    with zipfile.ZipFile(src / "livre.odt", "w") as z:
        z.writestr("content.xml", xml)
    import_source(tmp_path)
    assert (src / "livre.md").read_text(encoding="utf-8") == "# Titre\n\nDu texte.\n"
    with __import__("pytest").raises(SystemExit):
        import_source(tmp_path)  # un .md existe déjà
    (src / "autre.md").write_text("x")
    import_source(tmp_path, force=True)
    assert [p.name for p in src.glob("*.md")] == ["livre.md"]


def test_heuristic_titles_lexical_toc_and_page_numbers():
    long = "Une phrase de corps de texte assez longue pour n'être jamais prise pour un titre, " * 2 + "et qui finit."
    paras = ["Table des matières", "Première partie – Un 5", "21", "Chapitre premier – Deux 9", "24", "Première partie – Un", long,
             "Chapitre premier – Deux", long, "Le processus.", long, "21", long]
    md, stats = odt2md.convert(paras)
    assert md.splitlines()[0] == "# Première partie – Un" and "## Chapitre premier – Deux" in md
    assert "## Le processus." in md and "\n\n21\n\n" in md and "Table des" not in md


def test_toc_titles_are_found_in_order_and_guessed_ones_go_one_level_down():
    body = "Une phrase de corps de texte assez longue pour n'être jamais prise pour un titre, " * 2 + "et qui finit."
    paras = ["Table des matières", "Première partie – Un 3", "5", "Chapitre premier – Deux 7", "9", "Fin 11", "12",
             "Première partie – Un", body, "Chapitre premier – Deux", body, "Un intertitre deviné", body, "Fin", body]
    toc = odt2md.toc_titles(paras)
    assert toc == ["Première partie – Un", "Chapitre premier – Deux", "Fin"]
    md, stats = odt2md.convert(paras, 0, toc)
    heads = [l for l in md.splitlines() if l.startswith("#")]
    # « Chapitre premier » seul (mini-sommaire) n'est PAS un titre ; Partie 1, chapitre 2, intertitre deviné 3
    assert heads == ["# Première partie – Un", "## Chapitre premier – Deux", "### Un intertitre deviné", "### Fin"] and stats["introuvables"] == []


def test_txt_import_joins_wrapped_lines_and_ignores_toc_file(tmp_path):
    from editorium.importers import import_source
    src = tmp_path / "source"
    src.mkdir()
    body = "Une longue phrase de corps de texte qui court sur plusieurs lignes\nà largeur fixe et qui finit enfin par un point final."
    (src / "livre.txt").write_text(f"Chapitre premier – Un\n\n{body}\n\nChapitre II – Deux\n\n{body}\n", encoding="utf-8")
    (src / "table_des_matieres.txt").write_text("Chapitre premier – Un\nChapitre II – Deux\n", encoding="utf-8")
    import_source(tmp_path)
    md = (src / "livre.md").read_text(encoding="utf-8")
    assert md.startswith("# Chapitre premier – Un\n\nUne longue phrase de corps de texte qui court sur plusieurs lignes à largeur fixe")
    assert "# Chapitre II – Deux" in md


def test_epub_spine_order_native_headings_relative_levels_and_skips(tmp_path):
    path = tmp_path / "a.epub"
    opf = ('<package xmlns="http://www.idpf.org/2007/opf"><manifest>'
           '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
           '<item id="b" href="t/b.xhtml" media-type="application/xhtml+xml"/>'
           '<item id="a" href="t/a.xhtml" media-type="application/xhtml+xml"/></manifest>'
           '<spine><itemref idref="nav"/><itemref idref="a"/><itemref idref="b"/></spine></package>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OEBPS/p.opf"/></rootfiles></container>')
        z.writestr("OEBPS/p.opf", opf)
        z.writestr("OEBPS/nav.xhtml", "<html><body><h1>Sommaire</h1></body></html>")
        z.writestr("OEBPS/t/a.xhtml", "<html><head><title>x</title></head><body><h2>Partie</h2><p>Un <em>mot</em>\n  ici.</p></body></html>")
        z.writestr("OEBPS/t/b.xhtml", "<html><body><h3>Chapitre</h3><p>Texte.<aside>Note perdue</aside></p></body></html>")
    from editorium.importers import convert
    md, stats, warn = convert(path)
    assert md == "# Partie\n\nUn mot ici.\n\n## Chapitre\n\nTexte.\n" and stats == {"h1": 1, "h2": 1}


def test_rtf_and_epub_tables_are_kept_pdf_tables_are_reported(tmp_path):
    """Tableaux : repris du .rtf (\\cell, \\row ; alinéas d'une case) et de l'.epub (case fusionnée : colspan) ; dans un PDF, les pages
    à filets (au moins 3 hauteurs) sont signalées, pas des mots soulignés sur une ligne. Accent \\uN suivi de son remplaçant \\'xx."""
    from editorium.importers import convert, summary
    rtf = (r"{\rtf1\ansi\uc1 R\u233\'e9partition.\par"
           r"\trowd\pard\intbl Ann\u233\'e9e\cell Total\cell\row"
           r"\trowd\pard\intbl 1907\cell 47\par suite\cell\row"
           r"\pard Apr\u232\'e8s{\footnote Une note.}.\par}")
    (tmp_path / "a.rtf").write_text(rtf, encoding="latin-1")
    md, stats, _ = convert(tmp_path / "a.rtf")
    assert md == "Répartition.\n\n| Année | Total |\n| --- | --- |\n| 1907 | 47<br>suite |\n\nAprès[^1].\n\n[^1]: Une note.\n"
    assert stats == {"tableaux": 1, "notes": 1}   # sans styles de titre : la note n'est plus perdue
    path = tmp_path / "a.epub"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="p.opf"/></rootfiles></container>')
        z.writestr("p.opf", '<package><manifest><item id="a" href="a.xhtml" media-type="application/xhtml+xml"/></manifest>'
                            '<spine><itemref idref="a"/></spine></package>')
        z.writestr("a.xhtml", "<html><body><h1>Titre</h1><table><tr><th colspan='2'><p>Capitaux</p></th></tr><tr><td><p>Paris</p></td><td>12</td></tr>"
                              "</table><table><tr><td><p>Cadre seul.</p></td></tr></table><p>Fin.</p></body></html>")
    md, stats, _ = convert(path)
    assert md == "# Titre\n\n| Capitaux | < |\n| --- | --- |\n| Paris | 12 |\n\nCadre seul.\n\nFin.\n" and stats["tableaux"] == 1
    import pymupdf
    doc = pymupdf.open()
    for n in range(2):
        page = doc.new_page(width=420, height=595)
        page.insert_text((40, 70), "Un texte de livre assez long pour faire une ligne.", fontsize=11)
        for y in ((100, 120, 140) if n else (200,)):
            page.draw_line((40, y), (380, y))         # page 2 : filets de tableau
        page.draw_line((40, 300), (90, 300)), page.draw_line((100, 300), (150, 300)), page.draw_line((160, 300), (210, 300))  # mots soulignés
    doc.save(tmp_path / "a.pdf")
    warn = convert(tmp_path / "a.pdf")[2]
    assert "tableaux non repris (leurs cases sont devenues du texte), pages du PDF : 2" in warn
    assert "ceux de la page 2 du PDF sont devenus des lignes de texte" in " ".join(summary({}, warn))


def test_pdf_headings_by_size_paragraphs_hyphenation_and_noise(tmp_path):
    import pymupdf
    from editorium.importers import convert
    doc = pymupdf.open()
    for n in range(4):
        page = doc.new_page(width=420, height=595)
        page.insert_text((40, 30), "En-tête du livre", fontsize=9)           # répété : retiré
        page.insert_text((200, 580), str(n + 1), fontsize=9)                # numéro de page : retiré
        y = 70
        if n == 0:
            page.insert_text((40, y), "GRAND TITRE", fontsize=20); y += 40
        for line in (f"Une phrase {'z' * n} qui se termine par une cé-", f"sure puis continue ici {'w' * n}.", f"Fin du paragraphe {'x' * n}."):
            page.insert_text((40, y), line, fontsize=11); y += 14
        y += 14
        page.insert_text((52, y), f"Nouvel alinéa du texte {'y' * n}.", fontsize=11)   # alinéa : nouveau paragraphe
        page.insert_text((40, 540), f"1 Note de bas de page {'k' * n}.", fontsize=8)   # note : ignorée
    path = tmp_path / "a.pdf"
    doc.save(path)
    md, stats, warn = convert(path)
    assert md.startswith("# GRAND TITRE\n\n") and "une césure puis continue ici" in md  # titre par la taille, césure recollée
    assert "\n\nNouvel alinéa du texte" in md  # l'alinéa ouvre un paragraphe
    assert "En-tête" not in md and "Note de bas" not in md and any("notes de bas de page" in w for w in warn)


def test_pdf_footnotes_under_rule_and_quotes_above(tmp_path):
    import pymupdf
    from editorium.importers import convert
    doc = pymupdf.open()
    body = "Un texte courant assez long pour remplir plusieurs lignes du corps de la page, " * 3
    for n in range(3):
        page = doc.new_page(width=420, height=595)
        page.insert_text((40, 30), "En-tête du livre", fontsize=9)
        page.insert_text((40, 60), f"TITRE {n + 1}", fontsize=20)
        if n == 0:  # appel 1 ; « mv² » : exposant d'un autre style, ne prend pas la note 2
            page.insert_htmlbox(pymupdf.Rect(40, 80, 380, 200), f'<p style="font-size:11pt">{body}la force vive mv<sup style="font-size:7pt">2</sup> et le corps<sup>1</sup> continue.</p>')
            page.insert_text((60, 215), "Une citation en petit corps.", fontsize=8)  # petit corps AU-DESSUS du filet : citation
            page.insert_htmlbox(pymupdf.Rect(40, 230, 380, 330), f'<p style="font-size:11pt">{body}appel deux<sup>2</sup> ici.</p>')
        else:
            page.insert_htmlbox(pymupdf.Rect(40, 80, 380, 200), f'<p style="font-size:11pt">{body}autre appel<sup>1</sup> page {n + 1}.</p>')
        page.draw_line((40, 480), (150, 480))  # filet de notes
        page.insert_text((200, 580), str(n + 1), fontsize=9)  # numéro de page sous les notes : ni note ni texte
        y = 495
        if n == 1:  # suite de la note 2 de la page précédente : pas de numéro
            page.insert_text((52, y), "page suivante.", fontsize=8); y += 12
        page.insert_text((40, y), "1", fontsize=8); page.insert_text((52, y), f"Note {('alpha', 'beta', 'gamma')[n]}.", fontsize=8); y += 12
        if n == 0:
            page.insert_text((40, y), "2", fontsize=8); page.insert_text((52, y), "Deuxième note coupée par la", fontsize=8)
    path = tmp_path / "a.pdf"
    doc.save(path)
    md, stats, warn = convert(path)
    assert "mv² et" in md and "corps[^1] continue" in md and "appel deux[^2] ici" in md and "appel[^3] page 2" in md
    assert "[^2]: Deuxième note coupée par la page suivante." in md and "[^1]: Note alpha." in md and "[^3]: Note beta." in md
    assert "\n> Une citation en petit corps.\n" in md and stats["notes"] == 4 and stats["citations"] == 1
    assert not any("sans appel" in w for w in warn)


def test_pdf_exponents_formulas_and_separator(tmp_path):
    import pymupdf
    from editorium.importers import convert
    doc = pymupdf.open()
    body = "Un texte courant assez long pour remplir plusieurs lignes du corps de la page, " * 3
    for n in range(3):
        page = doc.new_page(width=420, height=595)
        page.insert_text((40, 60), f"TITRE {n + 1}", fontsize=20)
        page.insert_htmlbox(pymupdf.Rect(40, 80, 380, 200), f'<p style="font-size:11pt">{body}la force vive mv<sup style="font-size:7pt">2</sup> et a<sup style="font-size:7pt">x</sup> {"z" * n}.</p>')
        if n == 0:
            page.insert_text((40, 230), "Une dérivée :", fontsize=11)
            page.insert_text((130, 224), "dx", fontsize=11)  # fraction dessinée : dx sur dy, barre entre les deux
            page.draw_line((128, 228), (146, 228))
            page.insert_text((130, 240), "dy", fontsize=11)
            page.insert_text((150, 230), "suite de la phrase.", fontsize=11)
            page.insert_text((40, 270), "Mot souligné", fontsize=11)  # soulignement : pas une fraction
            page.draw_line((40, 272), (105, 272))
            page.insert_text((40, 284), "et la ligne suivante du texte courant.", fontsize=11)
            page.insert_text((200, 310), "*", fontsize=11)  # séparateur
            page.insert_text((197, 330), "**", fontsize=11)
    path = tmp_path / "a.pdf"
    doc.save(path)
    images = {}
    md, stats, warn = convert(path, images)
    assert "<!-- image ou équation absente : originaux/formule-1.png -->" in md and images["originaux/formule-1.png"].startswith(b"\x89PNG")
    md, stats, warn = convert(path)  # sans dictionnaire d'images : repère simple
    assert "mv² et aˣ" in md and "<!-- image ou équation absente -->" in md and "suite de la phrase" in md
    assert "dx" not in md and "dy" not in md and "Mot souligné" in md and md.count("\n* * *\n") == 1
    assert any("1 formules" in w for w in warn)


def test_pdf_titles_from_its_table_of_contents(tmp_path):
    import pymupdf
    from editorium.importers import convert
    doc = pymupdf.open()
    prose = '<p style="font-size:11pt; text-align:justify">' + "Un texte courant assez long pour remplir plusieurs lignes pleines de la page. " * 12 + "</p>"
    page = doc.new_page(width=420, height=595)  # page de titre : pas importée, ses tailles ne comptent pas
    page.insert_text((60, 200), "GRAND TITRE", fontsize=40)
    page.insert_text((60, 260), "Auteur", fontsize=16)
    page = doc.new_page(width=420, height=595)  # table : retrait = niveau ; pas de numéros de page (« 1453 » fait partie du titre)
    for y, (x, t) in enumerate([(40, "Table des matières"), (40, "Première partie"), (58, "Chapitre un"), (58, "Chapitre deux, 1453"), (40, "Seconde partie")]):
        page.insert_text((x, 60 + 16 * y), t, fontsize=18 if y == 0 else 11)
    for title, size in [("PREMIÈRE PARTIE", 24), ("CHAPITRE UN", 18), ("CHAPITRE DEUX, 1453", 14), ("SECONDE PARTIE", 24)]:
        page = doc.new_page(width=420, height=595)
        page.insert_text((40, 60), title, fontsize=size)  # « Chapitre deux » plus petit que « Chapitre un » : même niveau d'après la table
        y = 90
        if title == "CHAPITRE DEUX, 1453":  # section hors table : numéro seul sur sa ligne, puis le titre
            page.insert_text((40, 90), "I", fontsize=14); page.insert_text((60, 90), "Une section", fontsize=14); y = 110
        page.insert_htmlbox(pymupdf.Rect(40, y, 380, 560), prose)
    path = tmp_path / "a.pdf"
    doc.save(path)
    md, stats, warn = convert(path)
    heads = [l for l in md.splitlines() if l.startswith("#")]
    assert heads == ["# PREMIÈRE PARTIE", "## CHAPITRE UN", "## CHAPITRE DEUX, 1453", "### I Une section", "# SECONDE PARTIE"], heads
    assert "GRAND TITRE" not in md and "Table des matières" not in md and any("page de titre" in w for w in warn)
    assert any("4 sur 4 entrées" in w for w in warn)


def test_guessed_titles_skip_sentence_openers():
    body = ("Un long paragraphe de texte courant. " * 5).strip()
    paras = [body, "Allons plus loin.", body, "Une vraie section.", body]
    md, _ = odt2md.convert(paras)
    assert "## Une vraie section." in md and "Allons plus loin." in md and "## Allons" not in md


def test_consecutive_numbered_lines_are_a_list_not_titles():
    body = ("Un long paragraphe de texte courant. " * 5).strip()
    md, _ = odt2md.convert([body, "1. Première question ?", "2. Seconde question ?", body, "3. Un vrai titre", body])
    assert r"## 3\. Un vrai titre" in md and "## 1" not in md and "## 2" not in md


def test_import_summary_in_plain_words():
    """Le résumé d'import de l'interface : pas de texte brut de la page de titre, pluriels justes, l'étape où chaque chose se règle."""
    from editorium.importers import TIP, summary
    out = summary({"h1": 3, "h2": 8, "notes": 119, "tableaux": 23},
                  ["page de titre non importée (7 lignes avant le premier titre) : L’IMPÉRIALISME / <!-- image ou équation absente : originaux/1.png -->",
                   "aucun titre natif ni table des matières : titres devinés par heuristique (peu fiable), à relire avec `revision`", TIP,
                   "titres : 40 sur 42 entrées de la table des matières du PDF retrouvées (niveau d'après leur retrait dans la table), 5 autres d'après la taille"])
    assert out[0] == "Trouvé : 11 titres, 119 notes de bas de page et 23 tableaux."
    assert "<!--" not in "".join(out) and "IMPÉRIALISME" not in "".join(out) and "revision" not in "".join(out)
    assert out[1].startswith("La page de titre du fichier n'a pas été reprise") and "« Structure »" in out[2]
    assert out[4] == "40 titres sur 42 retrouvés grâce à la table des matières du PDF, 5 autres devinés : à vérifier à l'étape « Structure »."


def test_docx_endnotes_and_content_controls_are_kept(tmp_path):
    from editorium.importers import convert
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    p = lambda t, more="": f'<w:p><w:r><w:t xml:space="preserve">{t}</w:t></w:r>{more}</w:p>'
    sdt = lambda body, gallery="": (f'<w:sdt><w:sdtPr><w:docPartObj><w:docPartGallery w:val="{gallery}"/></w:docPartObj></w:sdtPr>'
                                    f"<w:sdtContent>{body}</w:sdtContent></w:sdt>")
    body = (sdt(p("Garde"), "Cover Pages") + p("Sommaire") + sdt(p("Un 3"), "Table of Contents")
            + p("Court.", '<w:r><w:endnoteReference w:id="1"/></w:r><w:r><w:footnoteReference w:id="1"/></w:r>')
            + sdt(p("Marx, 1867.") + sdt(p("Engels, 1878.")), "Bibliographies") + p("Si a &lt;b> c."))
    note = lambda kind, t: f'<w:{kind}s {W}><w:{kind} w:id="1">{p(t)}</w:{kind}></w:{kind}s>'
    path = tmp_path / "a.docx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
        z.writestr("word/endnotes.xml", note("endnote", "Fin.")), z.writestr("word/footnotes.xml", note("footnote", "Bas."))
    md, stats, warn = convert(path)
    assert md == "Court.[^1][^2]\n\nMarx, 1867.\n\nEngels, 1878.\n\nSi a \\<b> c.\n\n[^1]: Fin.\n[^2]: Bas.\n"
    assert stats == {"notes": 2} and warn[0].startswith("page de titre")


def test_title_and_author_are_guessed_or_left_empty(tmp_path):
    from editorium.importers.oeuvre import guess
    f = tmp_path / "x.txt"
    page = lambda *l: ["page de titre non importée (3 lignes avant le premier titre) : " + " / ".join(l)]
    assert guess(f, "", page("LA", "RÉVOLUTION", "PERMANENTE", "Léon Trotsky", "1928 - 1931")) == ("La révolution permanente", "Léon Trotsky")
    assert guess(f, "", page("Les", "Leçons", "d'Octobre", "Lénine", "1924")) == ("Les Leçons d'Octobre", "Lénine")
    assert guess(f, "Karl Marx\n\nFriedrich Engels\n\nLe manifeste\n\nTable des matières\n\nI 3", []) == ("Le manifeste", "Karl Marx, Friedrich Engels")
    assert guess(f, "Un long paragraphe. " * 20, []) == ("", "")  # rien de sûr : rien
