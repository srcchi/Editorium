"""Une configuration invalide doit échouer avec un message clair, avant la compilation."""
import shutil
from pathlib import Path

import pytest

from editorium.build import load_config

DEMO = Path(__file__).parents[1] / "examples" / "Brochure_demo"


def _pub(tmp_path, yaml_text):
    shutil.copytree(DEMO, tmp_path / "p", ignore=shutil.ignore_patterns("output"))
    (tmp_path / "p" / "config" / "publication.yaml").write_text(yaml_text, encoding="utf-8")
    return tmp_path / "p"


def test_valid(tmp_path):
    load_config(_pub(tmp_path, "title: T\nnumbering: chapters\nprinting: {page_multiple: 4}\n"))


@pytest.mark.parametrize("yaml_text, message", [
    ("numbering: foo", "numbering = 'foo'"),
    ("numbring: none", "clé inconnue : numbring"),
    ("printing: {bleed_mm: -1}", "printing.bleed_mm doit être un nombre >= 0"),
    ("printing: {page_multiple: 0}", "printing.page_multiple doit être un nombre > 0"),
    ("printing: {interior: {papier: x}}", "clé inconnue : printing.interior.papier"),
    ("justify: oui-peut-etre", "justify doit être true ou false"),
    ("margins_mm: {inner: 90, outer: 90}", "marges trop grandes"),
    ("headings: 3", "headings doit être un bloc"),
])
def test_invalid(tmp_path, yaml_text, message):
    with pytest.raises(SystemExit, match=message):
        load_config(_pub(tmp_path, yaml_text))


@pytest.mark.parametrize("yaml_text, message", [
    ("quotes: {guillemets: oui}", "quotes.guillemets = 'oui'"),
    ("quotes: {italic: 1}", "quotes.italic doit être true ou false"),
    ("quotes: {indent_mm: -1}", "quotes.indent_mm doit être un nombre >= 0"),
    ("quotes: {indent_mm: 60}", "quotes.indent_mm trop grand"),
    ("lists: {indent_mm: 0}", "lists.indent_mm doit être un nombre > 0"),
    ("lists: {label_sep_mm: 9}", "lists.label_sep_mm doit être inférieur à lists.indent_mm"),
    ("lists: {bullet: ''}", "lists.bullet doit être un texte non vide"),
    ("lists: {espace: 3}", "clé inconnue : lists.espace"),
])
def test_invalid_quotes_and_lists(tmp_path, yaml_text, message):
    with pytest.raises(SystemExit, match=message):
        load_config(_pub(tmp_path, yaml_text))


def test_every_style_is_justified(tmp_path):
    """Règle de l'utilisateur : toutes les chartes fournies justifient le corps de texte."""
    from editorium.planche import available_styles
    pub = _pub(tmp_path, "title: T\n")
    assert all(load_config(pub, s)["justify"] is True for s in available_styles())


@pytest.mark.parametrize("yaml_text, message", [
    ("margins_mm: {inner: grand}", "margins_mm.inner doit être un nombre >= 0 ou auto"),
    ("printing: {gutter: {base_mm: -1}}", "printing.gutter.base_mm doit être un nombre >= 0"),
    ("printing: {gutter: {epais: 1}}", "clé inconnue : printing.gutter.epais"),
])
def test_invalid_inner_margin_and_gutter(tmp_path, yaml_text, message):
    with pytest.raises(SystemExit, match=message):
        load_config(_pub(tmp_path, yaml_text))


def test_auto_inner_margin_is_valid(tmp_path):
    assert load_config(_pub(tmp_path, "margins_mm: {inner: auto}\n"))["margins_mm"]["inner"] == "auto"


def test_bindings(tmp_path):
    cfg = load_config(_pub(tmp_path / "1", "title: T\nprinting: {binding: spiral, recto_only: true}\n"))
    assert cfg["printing"]["gutter"]["min_inner_mm"] == 20 and cfg["chapter_start"] == "any" and cfg["printing"]["page_multiple"] == 1
    assert load_config(_pub(tmp_path / "2", "title: T\nprinting: {binding: saddle}\n"))["printing"]["page_multiple"] == 4
    assert load_config(_pub(tmp_path / "3", "title: T\nprinting: {binding: saddle, page_multiple: 8}\n"))["printing"]["page_multiple"] == 8  # le livre décide
    assert load_config(_pub(tmp_path / "6", "title: T\nprinting: {binding: saddle, page_multiple: 2}\n"))["printing"]["page_multiple"] == 4  # jamais sous 4
    with pytest.raises(SystemExit, match="recto_only"):
        load_config(_pub(tmp_path / "4", "title: T\nprinting: {binding: perfect, recto_only: true}\n"))
    with pytest.raises(SystemExit, match="binding"):
        load_config(_pub(tmp_path / "5", "title: T\nprinting: {binding: cousu}\n"))
