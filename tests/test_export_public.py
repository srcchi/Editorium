"""Export du dépôt public : premier commit, mise à jour par un nouveau commit (jamais de réécriture), auteur exigé en local."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "export_public.py"
pytestmark = pytest.mark.skipif(not SCRIPT.is_file() or not (ROOT / "dist" / "_cache" / "agpl-3.0.txt").is_file(), reason="script d'export ou licence en cache absents")


def _run(target):
    return subprocess.run([sys.executable, str(SCRIPT), str(target)], capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})


def _git(target, *a):
    return subprocess.run(["git", *a], cwd=target, capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()


def test_public_export_adds_commits_instead_of_rewriting(tmp_path):
    pub = tmp_path / "public"
    assert _run(pub).returncode == 0
    assert _git(pub, "log", "--format=%ae") == "noreply@editorium.invalid" and (pub / "LICENSE").is_file() and not (pub / "corpus").exists()
    assert not (pub / "CLAUDE.md").exists()
    assert "rien à publier" in _run(pub).stdout  # rien n'a changé : pas de commit vide
    (pub / "README.md").write_text("modifié à la main", encoding="utf-8")  # un écart COMMITÉ dans le public : l'export le corrige par un nouveau commit
    _git(pub, "-c", "user.name=x", "-c", "user.email=x@x.invalid", "commit", "-qam", "écart")
    r = _run(pub)  # l'export remet le contenu du dépôt privé, mais exige un auteur configuré dans CE dépôt
    assert r.returncode != 0 and "auteur" in r.stderr
    _git(pub, "config", "user.name", "Test")
    _git(pub, "config", "user.email", "test@users.noreply.github.com")
    assert _run(pub).returncode == 0
    assert _git(pub, "rev-list", "--count", "HEAD") == "3" and _git(pub, "log", "-1", "--format=%ae") == "test@users.noreply.github.com"
    assert "modifié à la main" not in (pub / "README.md").read_text(encoding="utf-8")
