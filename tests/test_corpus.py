"""Contrôles automatiques sur chaque texte de corpus/ (aucun jugement humain ni LLM).

Chaque dossier corpus/<nom>/ est une publication complète (source/texte.md + config/publication.yaml).
Les contrôles sont ceux du moteur (src/editorium/validator.py), lus dans output/controle.yaml.
"""
import shutil
from pathlib import Path

import pytest
import yaml

from editorium.build import build

pytestmark = pytest.mark.slow  # livres composés en entier : hors du lancement ordinaire (voir pyproject.toml)
CORPUS = Path(__file__).parents[1] / "corpus"
NAMES = sorted(p.name for p in CORPUS.iterdir() if (p / "config").is_dir()) if CORPUS.is_dir() else []  # dépôt public : pas de corpus, rien à tester
SHORT = "salaire-prix-profit"  # texte court à deux niveaux de titres : testé avec toutes les chartes
STYLES = sorted(p.stem for p in (Path(__file__).parents[1] / "styles").glob("*.yaml") if p.stem != "defaut")
CASES = [(n, None) for n in NAMES] + [(SHORT, st) for st in STYLES if SHORT in NAMES]


@pytest.mark.parametrize("name, style", CASES, ids=[f"{n}-{st or 'defaut'}" for n, st in CASES])
def test_book(name, style, tmp_path):
    """Un livre = un seul test (composé une fois, même quand les tests sont répartis sur plusieurs processus)."""
    if not shutil.which("lualatex"):
        pytest.skip("lualatex absent")
    import pymupdf
    pub = tmp_path / "pub"
    shutil.copytree(CORPUS / name, pub, ignore=shutil.ignore_patterns("output", "reference", "*.odt", "*.rtf", "*.docx"))
    with pymupdf.open(build(pub, style)) as doc:
        pages = len(doc)
    read = lambda f: yaml.safe_load((pub / "output" / f).read_text(encoding="utf-8"))
    assert read("couverture.yaml")["pages"] == pages
    assert pages % read("build.yaml")["config"]["printing"]["page_multiple"] == 0
    # « marge intérieure large » décrit l'épaisseur du livre (marge auto d'un très gros livre), pas un défaut de mise en page
    issues = [i for i in read("controle.yaml") if i["code"] != "marge_interieure_large"]
    assert not issues, "\n".join(f"[{i['level']}] {i['code']} : {i['message']}" for i in issues)
