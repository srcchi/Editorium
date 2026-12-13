"""Numérotations tapées à la main : suites cohérentes, erreurs, faux positifs, proposition de listes."""
from pathlib import Path

import pytest

from editorium.mdtex import md_to_tex
from editorium.numerotations import _roman, detect, markers, propose, report


def test_markers_and_ambiguity():
    assert [(m.family, m.value, m.delim) for m in markers("1\\.  Quelle importance ?")] == [("1", 1, ".")]  # numéro échappé
    assert {(m.family, m.value) for m in markers("I) Un")} == {("A", 9), ("I", 1)}     # lettre 9 ou romain 1 : la suite tranche
    assert [(m.family, m.value) for m in markers("c) Trois")] == [("a", 3)] + ([("i", 100)] if _roman("c") else [])
    assert markers("1914. La guerre") == [] and markers("etc. et la suite") == [] and markers("Pas de marqueur") == []


@pytest.mark.parametrize("text, value", [("I", 1), ("IV", 4), ("ix", 9), ("XII", 12), ("XL", 40)])
def test_valid_roman(text, value):
    assert _roman(text) == value


@pytest.mark.parametrize("text", ["IIII", "VX", "IC", "ABC", ""])
def test_invalid_roman(text):
    assert _roman(text) is None


def _runs(md):
    return [(r.kind, r.label(), [i.line for i in r.items], r.errors) for r in detect(md)]


def test_coherent_runs_of_each_family():
    md = "1\\. Un\n\n2\\. Deux\n\n3\\. Trois\n\nTexte.\n\na) Un\n\nb) Deux\n\nI. Un\n\nII. Deux\n\nIII. Trois\n"
    assert _runs(md) == [("liste", "1.", [1, 3, 5], []), ("liste", "a)", [9, 11], []), ("liste", "I.", [13, 15, 17], [])]


def test_isolated_markers_and_false_positives_are_ignored():
    assert detect("I. Kant est un philosophe.\n\nDr. Dupont est venu.\n\n1914. La guerre.\n\n1\\. Un seul élément.\n") == []
    assert detect("A. Dupont le dit.\n\nB. Martin le contredit.\n")[0].label() == "A."  # suite plausible (a,b) : à confirmer par l'utilisateur


def test_errors_are_reported_first_and_not_converted():
    md = "a) Un\n\nb) Deux\n\nd) Quatre\n\n# Titre\n\n1\\. Un\n\n2\\. Deux\n\n2\\. Deux bis\n"
    runs = detect(md)
    assert runs[0].errors and "numéro 4 au lieu de 3" in runs[0].errors[0] and runs[1].errors and "répété" in runs[1].errors[0]
    new, n = propose(md, runs)
    assert n == 0 and new == md                     # aucune conversion tant qu'il y a une erreur


def test_gap_tolerance_and_headings_end_a_run():
    assert _runs("1\\. Un\n\nIntercalé.\n\n2\\. Deux\n") == [("liste", "1.", [1, 5], [])]               # 1 paragraphe d'écart toléré
    assert _runs("1\\. Un\n\nA.\n\nB.\n\nC.\n\n2\\. Deux\n") == []                                       # 3 paragraphes : suite coupée
    assert _runs("1\\. Un\n\n# Titre\n\n2\\. Deux\n") == []                                             # un titre coupe la suite


def test_real_lists_quotes_code_and_bullets_are_skipped():
    md = "1. Vraie liste\n2. Encore\n\n> 1\\. Dans une citation\n>\n> 2\\. Suite\n\n```\n1\\. code\n2\\. code\n```\n\n- 1\\. puce\n"
    assert detect(md) == []


def test_numbered_titles_are_reported_not_converted():
    md = "## 1\\. Premier\n\nTexte.\n\n## 2\\. Second\n\nTexte.\n\n### 1\\. Sous\n"
    runs = detect(md)
    assert [(r.kind, r.level, len(r.items)) for r in runs] == [("titres", 2, 2)]
    assert propose(md, runs) == (md, 0)


def test_propose_converts_to_markdown_lists():
    md = "Avant :\n\n1\\.  Un\n\n2\\.  Deux\n\nInter.\n\na) Lettre\n\nb) Lettre bis\n\nTexte.\n\nc) Reprise\n\nd) Suite\n"
    new, n = propose(md, detect(md))
    assert n == 2
    assert new == ("Avant :\n\n1. Un\n\n2. Deux\n\nInter.\n\n<!-- liste: a) -->\n1. Lettre\n\n2. Lettre bis\n\nTexte.\n\n"
                   "<!-- liste: a) -->\n3. Reprise\n\n4. Suite\n")  # un paragraphe intercalé coupe la liste : directive répétée, départ à c)


def test_propose_keeps_the_delimiter_and_marks_a_list_cut_by_a_paragraph():
    new, _ = propose("1) Un\n\nInter.\n\n2) Deux\n\n3) Trois\n", detect("1) Un\n\nInter.\n\n2) Deux\n\n3) Trois\n"))
    assert new == "1) Un\n\nInter.\n\n2) Deux\n\n3) Trois\n"
    new, _ = propose("a) Un\n\nInter.\n\nb) Deux\n", detect("a) Un\n\nInter.\n\nb) Deux\n"))
    assert new.count("<!-- liste: a) -->") == 2 and "1. Un" in new and "2. Deux" in new


def test_nested_list_when_the_outer_one_resumes():
    md = "I. Un\n\nII. Deux\n\nA. a\n\nB. b\n\nC. c\n\nIII. Trois\n"
    runs = detect(md)
    assert [(r.label(), len(r.items), r.nested) for r in runs] == [("I.", 3, False), ("A.", 3, True)]
    new, n = propose(md, runs)
    assert n == 2 and new == ("<!-- liste: I. -->\n1. Un\n\n2. Deux\n\n   <!-- liste: A. -->\n   1. a\n\n   2. b\n\n"
                              "   3. c\n\n3. Trois\n")
    tex = md_to_tex(new)
    assert tex.count("\\begin{liste}{A}") == 1 and "\\begin{liste}{B}{0}{\\Alph{listeB}.}" in tex  # III. dans la même liste
    dash = "a) - Un\n\nb) - Deux\n"
    assert propose(dash, detect(dash))[0].endswith("1. \\- Un\n\n2. \\- Deux\n")  # un tiret, pas une puce
    # une suite qui commence juste après le dernier élément d'une autre, sans reprise : le détail de cet élément (2026-12-13)
    md = "a) Un\n\nb) Deux\n\n1\\) x\n\n2\\) y\n\nTexte.\n"
    assert [(r.label(), r.nested) for r in detect(md)] == [("a)", False), ("1)", True)]
    assert "\n2. Deux\n\n   1) x\n\n   2) y\n\nTexte." in propose(md, detect(md))[0]
    # ni si un paragraphe les sépare, ni si la seconde est coupée de texte
    assert not any(r.nested for r in detect("a) Un\n\nb) Deux\n\nTexte.\n\n1\\) x\n\n2\\) y\n"))
    assert not any(r.nested for r in detect("a) Un\n\nb) Deux\n\n1\\) x\n\nTexte.\n\n2\\) y\n"))
    # un paragraphe ordinaire entre les deux : pas d'imbrication non plus
    assert not any(r.nested for r in detect("I. Un\n\nII. Deux\n\nTexte.\n\nA. a\n\nB. b\n\nIII. Trois\n"))


def test_report_and_propose_files(tmp_path):
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "texte.md").write_text("1\\. Un\n\n2\\. Deux\n\na) X\n\nb) Y\n\nd) Z\n", encoding="utf-8")
    text = report(tmp_path, propose_files=True)
    assert "! a)" in text and "ERREUR" in text and "proposée en liste" in text and "1 liste(s) converties" in text
    assert (tmp_path / "output" / "texte.propose.md").read_text(encoding="utf-8").startswith("1. Un\n\n2. Deux")
    assert (tmp_path / "source" / "texte.md").read_text(encoding="utf-8").startswith("1\\. Un")  # source intacte


def test_corpus_sanity():
    root = Path(__file__).parents[1] / "corpus"
    if not root.is_dir():
        pytest.skip("pas de corpus (dépôt public)")
    read = lambda name: (root / name / "source" / "texte.md").read_text(encoding="utf-8")
    assert detect(read("politzer-revolutions")) == []                                  # aucun faux positif
    duhring = detect(read("anti-duhring"))
    assert not any(r.kind == "liste" or r.errors for r in duhring)  # texte relu : listes converties, seuls restent les titres numérotés
    pol = detect(read("politzer-principes"))
    # ce texte a été relu : plus de liste tapée à la main ; restent deux groupes de sous-parties numérotées « 1. / 2. »
    # (titres de niveau 4, signalés seulement)
    assert [(r.kind, r.level) for r in pol] == [("titres", 4), ("titres", 4)] and not any(r.errors for r in pol)
