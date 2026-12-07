"""Importeurs (src/editorium/importers) : titres natifs et notes de bas de page."""
import sys
import zipfile
from pathlib import Path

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


def test_odt_tables_and_missing_images(tmp_path):
    cell = lambda *ps: "<table:table-cell>" + "".join(f'<text:p text:style-name="a">{p}</text:p>' for p in ps) + "</table:table-cell>"
    row = lambda *cs: "<table:table-row>" + "".join(cs) + "</table:table-row>"
    xml = ('<text:h text:outline-level="1">T</text:h><table:table table:name="cadre">' + row(cell("Cadre")) + '</table:table>'
           '<table:table table:name="t"><table:table-column/>' + row(cell("Moniste"), cell("Dualiste")) + row(cell("3. Oui", "suite"), "<table:table-cell/>")
           + '</table:table><text:p text:style-name="a">Soit <draw:frame draw:name="o"><draw:object/></draw:frame> ici.</text:p>')
    path = tmp_path / "a.odt"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("content.xml", xml)
    md, stats = odt2md.convert_native(list(odt2md.paragraphs(path, [], native=True)))
    assert md == ("# T\n\nCadre\n\n| Moniste | Dualiste |\n| --- | --- |\n| 3\\. Oui<br>suite |  |\n\n"
                  "Soit <!-- image ou équation absente --> ici.\n") and stats["tableaux"] == 1


def test_docx_table_is_kept(tmp_path):
    p = lambda t: f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>"
    row = lambda *cs: "<w:tr>" + "".join(f"<w:tc>{p(c)}</w:tc>" for c in cs) + "</w:tr>"
    path = tmp_path / "a.docx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                   + p("Avant") + "<w:tbl>" + row("A", "B") + row("1", "2") + "</w:tbl>" + p("Après") + "</w:body></w:document>")
    assert docx2md.convert(path)[0] == "Avant\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\nAprès\n"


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


def test_guessed_titles_skip_sentence_openers():
    body = ("Un long paragraphe de texte courant. " * 5).strip()
    paras = [body, "Allons plus loin.", body, "Une vraie section.", body]
    md, _ = odt2md.convert(paras)
    assert "## Une vraie section." in md and "Allons plus loin." in md and "## Allons" not in md


def test_consecutive_numbered_lines_are_a_list_not_titles():
    body = ("Un long paragraphe de texte courant. " * 5).strip()
    md, _ = odt2md.convert([body, "1. Première question ?", "2. Seconde question ?", body, "3. Un vrai titre", body])
    assert r"## 3\. Un vrai titre" in md and "## 1" not in md and "## 2" not in md
