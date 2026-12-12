"""Relecture avant génération : éléments (erreurs puis doutes), acceptation explicite, blocage du build en ligne de commande."""
import importlib.util
import shutil
import sys
from pathlib import Path

import pytest
import yaml

from editorium.revision import accept, accepted, collect, open_items, report

ROOT = Path(__file__).parents[1]
MD_BAD = ("# Premier\n\n## Section\n\nTexte.\n\n##### Saut vers le niveau cinq\n\nTexte.\n\n## Un titre " + "très long " * 12 + "\n\n"
          "#### Lecture\n\nA.\n\n#### Lectures\n\nB.\n\nTable des matières\n\n1\\. Un\n\n2\\. Deux\n\na) X\n\nb) Y\n\nd) Z\n")


def _pub(tmp_path, md, config="title: T\nauthor: A\ntop_level: chapter\n", caliper=True):
    pub = tmp_path / "p"
    (pub / "source").mkdir(parents=True), (pub / "config").mkdir()
    (pub / "source" / "texte.md").write_text(md, encoding="utf-8")
    extra = "printing: {interior: {caliper_mm: %s}}\n" % ("0.1" if caliper else "null")  # null : la relecture pose la question
    (pub / "config" / "publication.yaml").write_text(config + extra, encoding="utf-8")
    return pub


def _codes(items):
    return [(i.stage, i.level, i.code) for i in items]


def test_all_detectors_and_errors_come_first(tmp_path):
    items = collect(_pub(tmp_path, MD_BAD))
    codes = _codes(items)
    assert ("structure", "erreur", "saut_niveau") in codes and ("structure", "doute", "titre_long") in codes
    assert ("structure", "doute", "rubrique") in codes and ("table_des_matieres", "doute", "table_presente") in codes
    assert ("listes", "erreur", "numerotation_incoherente") in codes and ("listes", "doute", "suite_tapee") in codes
    levels = [i.level for i in items]
    assert levels == sorted(levels, key=lambda l: l != "erreur")             # toutes les erreurs avant les doutes
    stages = [i.stage for i in items if i.level == "doute"]
    assert stages == sorted(stages, key=list(__import__("editorium.revision", fromlist=["STAGES"]).STAGES).index)  # ordre de l'entonnoir


def test_clean_text_has_nothing_to_review(tmp_path):
    assert collect(_pub(tmp_path, "# Un\n\n## Deux\n\nTexte.\n\n### Trois\n\nTexte.\n\n# Quatre\n\nFin.\n")) == []


def test_missing_title_is_an_error_missing_author_a_doubt(tmp_path):
    items = collect(_pub(tmp_path, "# Un\n\nTexte.\n", config="top_level: chapter\n"))
    assert [(i.code, i.level) for i in items] == [("titre_absent", "erreur"), ("auteur_absent", "doute")]


def test_ids_are_stable_accentless_and_shell_safe(tmp_path):
    items = collect(_pub(tmp_path, "# Un\n\n### Réformes ou révolution ?\n\nTexte.\n\n### Réformes ou révolution ?\n\n# Fin\n"))
    ids = sorted(i.id for i in items)
    # un saut de niveau (le 2e « Réformes… » suit un niveau 3) et une rubrique (titre répété) : identifiants sans accent ni espace
    assert ids == ["structure:rubrique:reformes-ou-revolution", "structure:saut_niveau:reformes-ou-revolution"]
    assert all(" " not in i for i in ids)


def test_accept_by_id_and_by_stage(tmp_path):
    pub = _pub(tmp_path, MD_BAD)
    first = open_items(pub)[0]
    assert accept(pub, [first.id], motif="voulu") == [first.id]
    assert first.id not in [i.id for i in open_items(pub)] and accepted(pub)[first.id] == "voulu"
    n = len([i for i in open_items(pub) if i.stage == "listes"])
    assert len(accept(pub, stage="listes")) == n and not [i for i in open_items(pub) if i.stage == "listes"]
    assert yaml.safe_load((pub / "config" / "revision.yaml").read_text(encoding="utf-8"))["acceptes"][first.id] == "voulu"


def test_accept_unknown_id_or_stage_is_refused(tmp_path):
    pub = _pub(tmp_path, MD_BAD)
    with pytest.raises(SystemExit, match="Élément inconnu"):
        accept(pub, ["structure:saut_niveau:nope"])
    with pytest.raises(SystemExit, match="Étape inconnue"):
        accept(pub, stage="partout")


def test_fixing_the_text_removes_the_item_and_stale_acceptances_are_reported(tmp_path):
    pub = _pub(tmp_path, "# Un\n\n### Saut\n\nTexte.\n\n# Fin\n")
    (item,) = open_items(pub)
    accept(pub, [item.id])
    (pub / "source" / "texte.md").write_text("# Un\n\n## Saut\n\nTexte.\n\n# Fin\n", encoding="utf-8")   # corrigé dans le texte
    assert open_items(pub) == [] and "1 acceptation(s) obsolète(s)" in report(pub)


def test_report_content(tmp_path):
    text = report(_pub(tmp_path, MD_BAD))
    assert text.index("ERREURS") < text.index("À VÉRIFIER — Structure") < text.index("À VÉRIFIER — Puces et numérotations")
    assert "[structure:saut_niveau:" in text and "bloqué" in text and "--accepter-etape" in text
    assert "relecture terminée" in report(_pub(tmp_path / "ok", "# Un\n\nTexte.\n"))


def _cli(monkeypatch, *args):
    spec = importlib.util.spec_from_file_location("editorium_cli", ROOT / "main.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.setattr(sys, "argv", ["editorium", *map(str, args)])
    return cli.main()


def test_cli_build_is_blocked_until_the_review_is_done(tmp_path, monkeypatch, capsys):
    pub = _pub(tmp_path, "# Un\n\n### Saut\n\nTexte.\n\n# Fin\n")
    assert _cli(monkeypatch, "build", pub) == 1 and "Relecture non terminée" in capsys.readouterr().out
    assert not (pub / "output" / "interieur.pdf").exists()
    assert _cli(monkeypatch, "revision", pub, "--accepter-etape", "structure", "--motif", "voulu") == 0
    assert "relecture terminée" in capsys.readouterr().out
    if shutil.which("lualatex"):
        assert _cli(monkeypatch, "build", pub) == 0 and (pub / "output" / "interieur.pdf").exists()


def test_cli_force_bypasses_the_gate(tmp_path, monkeypatch):
    if not shutil.which("lualatex"):
        pytest.skip("lualatex absent")
    pub = _pub(tmp_path, "# Un\n\n### Saut\n\nTexte.\n\n# Fin\n")
    assert _cli(monkeypatch, "build", pub, "--force") == 0 and (pub / "output" / "interieur.pdf").exists()


def test_run_in_title_detection(tmp_path):
    md = ("# Un\n\n## Sec\n\nRemarque. — Nous devons faire attention.\n\n## Autre\n\nRemarque. Autre cas sans tiret.\n\n"
          "### Remarques.\n\nTexte.\n\nOui. Une phrase courte ordinaire.\n\nIII. - Marqueur de numérotation.\n\n> Remarque. — dans une citation\n")
    found = [i for i in collect(_pub(tmp_path, md)) if i.code == "intertitre_incorpore"]
    assert [i.key for i in found] == ["remarque", "remarque-2"]            # tiret OU même mot qu'un titre ; « Oui. », « III. », citations ignorés
    assert all(i.level == "doute" and "sous-titre" in i.message for i in found)
    fixed = md.replace("Remarque. — Nous", "#### Remarque.\n\nNous").replace("Remarque. Autre", "#### Remarque.\n\nAutre")
    assert not [i for i in collect(_pub(tmp_path / "ok", fixed)) if i.code == "intertitre_incorpore"]


def test_sentence_like_titles_are_doubts_but_questions_are_not(tmp_path):
    md = "# Livre\n\n## C'est pourquoi\n\nx\n\n## D'autres combinaisons de sensations que\n\nx\n\n## Qu'est-ce que la matière ? Qu'est-ce que l'esprit ?\n\nx\n"
    doubts = [i.message for i in collect(_pub(tmp_path, md)) if i.code == "titre_phrase"]
    assert len(doubts) == 2 and any("C'est pourquoi" in m for m in doubts) and not any("matière" in m for m in doubts)


def test_top_level_question_until_declared(tmp_path):
    md = "# Première partie – Un\n\n## Chapitre premier – Deux\n\nTexte.\n"
    asked = [i for i in collect(_pub(tmp_path, md, "title: T\nauthor: A\n")) if i.code == "niveau_superieur"]
    assert len(asked) == 1 and "parties" in asked[0].message and "ressemblent à des parties" in asked[0].message
    assert not [i for i in collect(_pub(tmp_path / "b", md, "title: T\nauthor: A\ntop_level: part\n")) if i.code == "niveau_superieur"]


def test_paper_thickness_is_asked_until_declared(tmp_path):
    asked = [i for i in collect(_pub(tmp_path, "# Un\n\nTexte.\n", caliper=False)) if i.code == "epaisseur_papier"]
    assert len(asked) == 1 and asked[0].stage == "impression" and "0.1" in asked[0].message and "standard_80" in asked[0].message
    assert not [i for i in collect(_pub(tmp_path / "b", "# Un\n\nTexte.\n")) if i.code == "epaisseur_papier"]


def test_tables_and_missing_images_are_submitted_to_the_user(tmp_path):
    md = "# Un\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\nSoit <!-- image ou équation absente --> ici.\n"
    assert _codes(collect(_pub(tmp_path, md))) == [("tableaux", "erreur", "image_absente"), ("tableaux", "doute", "tableau")]


def test_toc_file_titles_missing_from_text_are_an_error(tmp_path):
    pub = _pub(tmp_path, "# 1\\. Un\n\nTexte.\n")
    (pub / "source" / "table_des_matieres.txt").write_text("1. Un\n2. DEUX 12\nAppendice 3\n", encoding="utf-8")
    found = [i for i in collect(pub) if i.code == "titre_introuvable"]
    assert [(i.level, "DEUX" in i.message or "Appendice" in i.message) for i in found] == [("erreur", True), ("erreur", True)]  # une par ligne
    (pub / "source" / "suite.md").write_text("# 2\\. Deux\n\nTexte.\n\nAppendice\n\n# Hors table\n", encoding="utf-8")  # livre en plusieurs fichiers
    items = collect(pub)
    lost = [i for i in items if i.code == "titre_introuvable"]
    assert len(lost) == 1 and lost[0].where == "suite.md:5" and "paragraphe de même texte" in lost[0].message  # le paragraphe est proposé
    assert [(i.code, i.where) for i in items if i.code == "hors_table"] == [("hors_table", "suite.md:7")]


def test_isolated_lines_are_proposed_as_titles(tmp_path):
    long = "Un long paragraphe qui suit la ligne isolée et qui fait bien plus de cent vingt caractères pour ressembler à du texte courant. " * 2
    md = (f"# Un\n\nLa question agraire\n\n{long}\n\nC'est une phrase.\n\n{long}\n\nVoici la suite :\n\n{long}\n\n"
          f"Engels écrit\n\n“ {long} ”\n\nD'autres combinaisons nous donnent\n\n> d'autres idées : {long}\n")  # avant une citation : elle l'introduit
    items = [i for i in collect(_pub(tmp_path, md)) if i.code == "phrase_titre"]
    assert [(i.level, i.where) for i in items] == [("doute", "texte.md:3"), ("piste", "texte.md:7")]  # « … : » annonce la suite
    pub = tmp_path / "p"
    assert [i.code for i in open_items(pub)] == ["phrase_titre"]   # une piste ne bloque pas la génération
    assert "1 autre(s) phrase(s) isolée(s)" in report(pub)


def test_signaled_title_becomes_an_error(tmp_path):
    pub = _pub(tmp_path, "# Un\n\nTexte.\n\n# Deux\n\nTexte.\n")
    (pub / "config" / "revision.yaml").write_text("signales: [deux]\n", encoding="utf-8")
    assert [(i.code, i.where) for i in collect(pub)] == [("titre_signale", "texte.md:5")]


def test_levels_guessed_from_numbering_and_parts():
    from editorium.revision import _levels_guess
    md = "# 1. A\n\n### 1.1 B\n\n## 1.2 C\n\n# Partie I\n\n# Chapitre 1\n\n## Chapitre 2\n"
    got = [(i.message.split(" est ")[0], i.data["propose"]) for i in _levels_guess("t.md", md)]
    assert got == [("« 1.1 B »", 2), ("« Chapitre 1 »", 2)]
