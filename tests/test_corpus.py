"""Contrôles automatiques sur chaque texte de corpus/ (aucun jugement humain ni LLM).

Chaque dossier corpus/<nom>/ est une publication complète (source/texte.md + config/publication.yaml).
Les contrôles sont ceux du moteur (src/editorium/validator.py), lus dans output/controle.yaml.
"""
import shutil
from pathlib import Path

import pytest
import yaml

from editorium.build import build

pytestmark = pytest.mark.slow  # 15 livres composés en entier : hors du lancement ordinaire (voir pyproject.toml)
CORPUS = Path(__file__).parents[1] / "corpus"
NAMES = sorted(p.name for p in CORPUS.iterdir() if (p / "config").is_dir()) if CORPUS.is_dir() else []  # dépôt public : pas de corpus, rien à tester
SHORT = ["politzer-revolutions", "salaire-prix-profit"]  # textes courts : testés avec toutes les chartes
STYLES = sorted(p.stem for p in (Path(__file__).parents[1] / "styles").glob("*.yaml") if p.stem != "defaut")
CASES = [(n, None) for n in NAMES] + [(n, st) for n in SHORT if n in NAMES for st in STYLES]


@pytest.fixture(scope="module", params=CASES, ids=[f"{n}-{st or 'defaut'}" for n, st in CASES])
def built(request, tmp_path_factory):
    if not shutil.which("lualatex"):
        pytest.skip("lualatex absent")
    import pymupdf
    name, style = request.param
    pub = tmp_path_factory.mktemp(name) / "pub"
    shutil.copytree(CORPUS / name, pub, ignore=shutil.ignore_patterns("output", "reference", "*.odt", "*.rtf", "*.docx"))
    pdf = build(pub, style)
    doc = pymupdf.open(pdf)
    out = pub / "output"
    return {"cfg": yaml.safe_load((out / "build.yaml").read_text(encoding="utf-8"))["config"],
            "cover": yaml.safe_load((out / "couverture.yaml").read_text(encoding="utf-8")),
            "issues": yaml.safe_load((out / "controle.yaml").read_text(encoding="utf-8")), "doc": doc}


def test_quality_control(built):
    # « marge intérieure large » décrit l'épaisseur du livre (marge auto d'un très gros livre), pas un défaut de mise en page
    issues = [i for i in built["issues"] if i["code"] != "marge_interieure_large"]
    assert not issues, "\n".join(f"[{i['level']}] {i['code']} : {i['message']}" for i in issues)


def test_cover_report_matches_pdf(built):
    c = built["cfg"]
    assert built["cover"]["pages"] == len(built["doc"])
    assert len(built["doc"]) % c["printing"]["page_multiple"] == 0
