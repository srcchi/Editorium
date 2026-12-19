"""Table des matières en début (par défaut) ou en fin d'ouvrage : présence, numéros de page exacts, profondeur, titre, validation."""
import re
from pathlib import Path

import pymupdf
import pytest
import yaml

from editorium.build import build, load_config, typst_exe
from editorium.validator import _norm

pytestmark = pytest.mark.skipif(not typst_exe(), reason="Typst absent")
PARA = "Un paragraphe de texte courant, assez long pour remplir des lignes et des pages. " * 12


def _md():
    out = []
    for p in range(1, 3):
        out.append(f"# Partie {p} : titre\n\n")
        for c in range(1, 3):
            out.append(f"## Chapitre {p}.{c}\n\n")
            for s in range(1, 3):
                out.append(f"### Section {p}.{c}.{s}\n\n" + "".join(f"{PARA}\n\n" for _ in range(8)))
    return "".join(out)


def _pub(tmp_path, toc="toc: {position: end}\n", extra=""):
    pub = tmp_path / "p"
    (pub / "source").mkdir(parents=True), (pub / "config").mkdir()
    (pub / "source" / "texte.md").write_text(_md(), encoding="utf-8")
    (pub / "config" / "publication.yaml").write_text(f"title: T\nauthor: A\ntop_level: part\n{toc}{extra}", encoding="utf-8")
    return pub


def _entries(doc, start):
    """[(titre normalisé, numéro de page imprimé)] lu dans les pages de la table : « titre . . . . » puis le numéro sur la ligne
    suivante ; un titre long peut tenir sur plusieurs lignes."""
    out, buf, pending = [], "", None
    for page in doc[start:]:
        for line in page.get_text().split("\n"):
            text = line.strip()
            if text.isdigit() and pending is not None:
                out.append((_norm(pending), int(text)))
                pending = None
                continue
            m = re.match(r"^(.*?)(?:\s*\.){3,}\s*$", text)
            if m:
                pending, buf = buf + m.group(1), ""
            elif text and text != "Table des matières":
                buf += text + " "
    return out


@pytest.mark.slow  # compose des PDF avec Typst (plus de 20 s)
def test_toc_at_the_end_with_exact_page_numbers(tmp_path):
    pub = _pub(tmp_path)
    doc = pymupdf.open(build(pub))
    start = next(i for i, p in enumerate(doc) if p.get_text().strip().startswith("Table des matières"))
    assert start > len(doc) // 2 and not yaml.safe_load((pub / "output" / "controle.yaml").read_text(encoding="utf-8"))
    entries = _entries(doc, start)
    titles = {_norm(t): n for t, n in entries}
    assert len(entries) == 6                                         # 2 parties + 4 chapitres (profondeur par défaut)
    for title in ("Partie 1 : titre", "Chapitre 1.2", "Partie 2 : titre", "Chapitre 2.2"):
        want = next(i for i, p in enumerate(doc) if i < start and any(_norm(line) == _norm(title) for line in p.get_text().split("\n")))
        assert titles[_norm(title)] == want + 1, title              # le numéro de la table = la page où le titre s'ouvre
    assert not any("section" in t for t, _ in entries)


@pytest.mark.slow  # compose des PDF avec Typst (plus de 20 s)
def test_toc_depth_title_and_none(tmp_path):
    doc = pymupdf.open(build(_pub(tmp_path, "toc: {position: end, depth: section, title: Sommaire}\n")))
    assert any(p.get_text().strip().startswith("Sommaire") for p in doc)
    text = "\n".join(p.get_text() for p in doc[len(doc) - 4:])
    assert "Section 1.1.1" in text and "Section 2.2.2" in text
    doc2 = pymupdf.open(build(_pub(tmp_path / "b", "toc: {position: none}\n")))
    assert not any("Table des matières" in p.get_text() for p in doc2)


@pytest.mark.slow  # compose des PDF avec Typst (plus de 20 s)
def test_toc_adds_pages_and_book_stays_even(tmp_path):
    n_none = len(pymupdf.open(build(_pub(tmp_path / "a", "toc: {position: none}\n"))))
    n_end = len(pymupdf.open(build(_pub(tmp_path / "b"))))
    assert n_end > n_none and n_end % 2 == 0
    pub = _pub(tmp_path / "c", "")  # par défaut : au début, juste après la page de titre ; pas d'erreur de folio sur les pages de partie
    doc = pymupdf.open(build(pub))
    assert doc[2].get_text().strip().startswith("Table des matières") and len(doc) == n_end  # recto qui suit le titre
    assert not yaml.safe_load((pub / "output" / "controle.yaml").read_text(encoding="utf-8"))


def test_invalid_toc_config(tmp_path):
    for yaml_text, message in [("toc: {position: debut}\n", "toc.position = 'debut'"), ("toc: {depth: tout}\n", "toc.depth = 'tout'"),
                               ("toc: {title: ''}\n", "toc.title doit être un texte non vide ou null")]:
        with pytest.raises(SystemExit, match=message):
            load_config(_pub(tmp_path / message[:8], yaml_text))


def test_no_empty_toc_page(tmp_path):
    pub = _pub(tmp_path, "toc: {position: start}\n")
    (pub / "source" / "texte.md").write_text("Texte sans titre.\n", encoding="utf-8")
    with pymupdf.open(build(pub)) as doc:
        assert not any("Table des matières" in p.get_text() for p in doc)


def test_long_toc_at_the_start_has_the_right_pages_at_once(tmp_path):
    """Marge intérieure fixe (donc pas d'autre recomposition) et table de plus de 2 pages : elle décale les chapitres à la 2e passe."""
    pub = tmp_path / "p"
    (pub / "source").mkdir(parents=True), (pub / "config").mkdir()
    (pub / "config" / "publication.yaml").write_text("title: T\nauthor: A\nmargins_mm: {inner: 17}\ntoc: {position: start, depth: section}\n", encoding="utf-8")
    (pub / "source" / "t.md").write_text("\n\n".join(f"# Chapitre {c}\n\n" + "\n\n".join(f"## Section {c}.{s}\n\nTexte." for s in range(12)) for c in "ABCDEFGH"), encoding="utf-8")
    with pymupdf.open(build(pub)) as doc:
        toc = [i for i, p in enumerate(doc) if re.search(r"(\. ){5}", p.get_text())]
        assert len(toc) > 2
        real = next(i for i in range(toc[-1] + 1, len(doc)) if "Chapitre H" in doc[i].get_text())
        said = re.search(r"Chapitre H[\s.]*(\d+)", "\n".join(doc[i].get_text() for i in toc))[1]
    assert int(said) == real + 1


def test_a_long_note_spilling_before_a_chapter_keeps_its_page_number(tmp_path):
    """La page qui ne porte que la fin d'une note n'est pas une page blanche : elle a son numéro ; la vraie page blanche n'en a pas."""
    for n in (45, 75):  # la note finit sur une page impaire, puis paire
        pub = _pub(tmp_path / str(n), "toc: {position: none}\n")
        (pub / "source" / "texte.md").write_text("# P\n\n## Un\n\nMot[^1].\n\n## Deux\n\nFin.\n\n[^1]: " + PARA[:81] * n + "\n", encoding="utf-8")
        with pymupdf.open(build(pub)) as doc:
            for i, p in enumerate(doc):
                text = p.get_text().split()
                assert not text or text[-1] == str(i + 1) or len(text) < 3, (n, i + 1)
        assert not yaml.safe_load((pub / "output" / "controle.yaml").read_text(encoding="utf-8"))
