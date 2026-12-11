"""Rubriques récurrentes : détection, question à l'utilisateur, mise en page choisie."""
import shutil
from pathlib import Path

import pymupdf
import pytest
import yaml

from editorium.build import build, load_config
from editorium.mdtex import md_to_tex
from editorium.rubriques import answers, detect, key, pending, report
from editorium.validator import validate

MD = ("# Premier\n\n## Sec A\n\nTexte A.\n\n#### Lecture\n\nBerkeley.\n\n# Second\n\n## Sec B\n\nTexte B.\n\n"
      "#### Lectures.\n\nLénine.\n\n###### Lecture\n\nAutre.\n\n## Conclusion\n\nFin.\n")


def test_key_ignores_case_punctuation_and_plural():
    assert key("Lectures.") == key("lecture") == key("  LECTURE  ") == "lecture" and key("Questions de contrôle") == "questions de contrôle"


def test_detect_counts_levels_and_irregularities():
    c = {x["key"]: x for x in detect(MD)}
    assert set(c) == {"lecture"}                       # « Conclusion » n'apparaît qu'une fois ; titres numérotés exclus
    assert c["lecture"]["count"] == 3 and c["lecture"]["levels"] == {4: 2, 6: 1} and c["lecture"]["irregular"]
    assert detect("# Chapitre 1\n\n# Chapitre 2\n\n## 1. Un\n\n## 1. Un\n") == []


def test_pending_and_answers():
    assert [c["key"] for c in pending(MD, None)] == ["lecture"]
    assert pending(MD, {"Lectures": "page"}) == [] and answers({"Lectures.": "inline"}) == {"lecture": "inline"}


def test_rubric_rendering_by_mode():
    page = md_to_tex(MD, rubrics=answers({"Lecture": "page"}))
    assert page.count("\\rubriquepage{") == 3 and "\\subsubsection" not in page
    inline = md_to_tex(MD, rubrics=answers({"Lecture": "inline"}))
    assert inline.count("\\rubriqueinline{") == 3
    section = md_to_tex(MD, rubrics=answers({"Lecture": "section"}))
    assert "rubrique" not in section and "rubrique" not in md_to_tex(MD)  # `section` ou sans réponse : titre ordinaire
    assert "\\subsubsection{Lecture}" in section


def test_validator_asks_until_answered():
    cfg = load_config(Path(__file__).parents[1] / "examples" / "Brochure_demo")
    doc = pymupdf.open()
    doc.new_page(), doc.new_page()
    issue = [i for i in validate(doc, "", MD, cfg) if i["code"] == "rubrique_a_confirmer"]
    assert len(issue) == 1 and "Lecture" in issue[0]["message"] and "niveaux différents" in issue[0]["message"]
    cfg["rubrics"] = {"Lecture": "page"}
    assert not [i for i in validate(doc, "", MD, cfg) if i["code"] == "rubrique_a_confirmer"]


@pytest.mark.parametrize("yaml_text, message", [
    ("rubrics: {Lecture: partout}", "rubrics.Lecture = 'partout' : valeurs permises section, page, inline"),
    ("rubrics: 3", "rubrics doit être un bloc"),
    ("headings: {levels: {rubric: {scale: 0}}}", "headings.levels.rubric.scale doit être un nombre > 0"),
])
def test_invalid_rubrics_config(tmp_path, yaml_text, message):
    shutil.copytree(Path(__file__).parents[1] / "examples" / "Brochure_demo", tmp_path / "p", ignore=shutil.ignore_patterns("output"))
    (tmp_path / "p" / "config" / "publication.yaml").write_text(yaml_text, encoding="utf-8")
    with pytest.raises(SystemExit, match=message):
        load_config(tmp_path / "p")


def _pub(tmp_path, rubrics):
    pub = tmp_path / "p"
    (pub / "source").mkdir(parents=True), (pub / "config").mkdir()
    (pub / "source" / "texte.md").write_text(MD, encoding="utf-8")
    (pub / "config" / "publication.yaml").write_text(yaml.safe_dump({"title": "T", "rubrics": rubrics}), encoding="utf-8")
    return pub


@pytest.mark.skipif(not shutil.which("lualatex"), reason="lualatex absent")
@pytest.mark.slow  # compose des PDF avec LuaLaTeX (plus de 20 s)
def test_page_mode_starts_a_new_page_and_report_counts_pages(tmp_path):
    pub = _pub(tmp_path, {"Lecture": "page"})
    with pymupdf.open(build(pub)) as doc:
        top = 18 * 72 / 25.4  # sous la marge du haut : le titre courant est au-dessus
        starts = [(p.get_text(clip=pymupdf.Rect(0, top, p.rect.width, p.rect.height)).strip() or "-").split("\n")[0] for p in doc]
    assert starts.count("Lecture") + starts.count("Lectures") + starts.count("Lecture.") >= 2  # chaque rubrique ouvre une page
    assert not yaml.safe_load((pub / "output" / "controle.yaml").read_text(encoding="utf-8"))
    text = report(pub, pages=True)
    assert "réponse actuelle : page" in text and "pages si : section" in text and "inline" in text
    sizes = [int(x.split()[-1]) for x in text.split("pages si : ")[1].split("\n")[0].split(" | ")]
    assert sizes[1] >= sizes[0]  # `page` ne peut pas donner moins de pages que `section`


def test_page_rubric_breaks_after_but_not_before_its_own_subtitles():
    md = "# Ch\n\n## Sec\n\nT.\n\n#### Lecture\n\nA.\n\n## Suite\n\nB.\n\n#### Questions de contrôle\n\n##### Intro\n\nQ.\n\n##### Chap\n\nR.\n\n# Fin\n"
    tex = md_to_tex(md, rubrics=answers({"Lecture": "page", "Questions de contrôle": "page"}))
    # saut après « Lecture » (avant « Suite », niveau supérieur) ; aucun saut devant les titres internes de « Questions de contrôle »
    assert tex.index("\\rubriquepage{Lecture}") < tex.index("\\clearpage\n\\section{Suite}")
    assert tex.count("\\clearpage\n") == 2                                   # avant « Suite » et avant le chapitre « Fin »
    assert "\\clearpage\n\\subsubsection{Intro}" not in tex and "\\clearpage\n\\subsubsection{Chap}" not in tex
    assert "\\clearpage\n\\chapter{Fin}" in tex
