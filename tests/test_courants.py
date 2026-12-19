"""Titres courants (haut des pages) et format du livre."""
import pymupdf
import yaml

from editorium import revision
from editorium.build import build
from editorium.interface import decide
from editorium.mdtyp import md_to_typ
from editorium.reglages import champs, set_champ

LONG = "Un très long titre de chapitre qui ne tiendra jamais sur la ligne du haut des pages du livre"


def test_marks_follow_chapters_and_sections():
    heads = {"short": {"Deux : la suite.": "Deux"}, "found": []}
    typ = md_to_typ("# Un[^1]\n\n## Section.\n\nTexte.\n\n# Deux : la suite.\n\nTexte.\n\n[^1]: Note.\n", heads=heads)
    assert '#titre("chapter", sans: [Un], rang: 1)[Un#note[Note.];]' in typ and '#titre("section", rang: 2)[Section.]' in typ
    assert heads["found"] == ["Un[^1]", "Section.", "Deux : la suite."]
    assert heads["texts"] == ["Un", "Section", "Deux"]  # sans note ni point final ; forme courte donnée par la relecture
    assert "rang" not in md_to_typ("# Un\n")  # sans `heads` : rien


def _pub(tmp_path, cfg=""):
    pub = tmp_path / "livre"
    (pub / "source").mkdir(parents=True), (pub / "config").mkdir()
    para = "Un paragraphe assez long pour remplir des pages, encore et encore, avec des mots ordinaires. " * 12
    md = f"# Premier\n\n{(para + chr(10) * 2) * 6}# {LONG}\n\n{(para + chr(10) * 2) * 6}"
    (pub / "source" / "texte.md").write_text(md, encoding="utf-8")
    (pub / "config" / "publication.yaml").write_text("title: Le livre\nauthor: A\nprinting: {interior: {caliper_mm: 0.1}}\n" + cfg, encoding="utf-8")
    return pub


def test_running_heads_long_title_question_and_short_form(tmp_path):
    """Par défaut : titre du livre à gauche, chapitre à droite, numéro en bas. Un titre trop long n'est pas imprimé et devient
    une question de la relecture (étape « Titres courants », non bloquante) ; la forme courte répondue est imprimée au PDF suivant."""
    pub = _pub(tmp_path)
    build(pub)
    with pymupdf.open(pub / "output" / "interieur.pdf") as doc:
        text = [p.get_text() for p in doc]
    # p. 1-4 : titre, table des matières ; p. 5 : ouverture du chapitre (pas de titre courant) ; verso : livre ; recto : chapitre
    assert [text[i].split("\n")[0] for i in (4, 5, 6)] == ["Premier", "Le livre", "Premier"]
    assert text[10].split()[0] not in ("Le", "Un", "Premier") and "très long" not in text[10]  # p. 11 : titre trop long, rien en haut
    assert yaml.safe_load((pub / "output" / "titres_courants.yaml").read_text(encoding="utf-8")) == [LONG]
    item = next(i for i in revision.collect(pub) if i.code == "courant_long")
    assert item.stage == "courants" and item.where == "texte.md:15" and item not in revision.open_items(pub)
    decide(pub, item.id, "courant", "Le long chapitre")
    assert yaml.safe_load((pub / "config" / "publication.yaml").read_text(encoding="utf-8"))["running_heads"]["short"] == {LONG: "Le long chapitre"}
    assert not [i for i in revision.collect(pub) if i.code == "courant_long"]  # répondu : plus de question
    build(pub)
    with pymupdf.open(pub / "output" / "interieur.pdf") as doc:
        assert any(p.get_text().lstrip().startswith("Le long chapitre") for p in doc)


def test_folio_in_head_and_no_heads(tmp_path):
    pub = _pub(tmp_path, "running_heads: {left: chapter, right: none, folio: head, style: smallcaps}\n")
    build(pub)  # le contrôle accepte le numéro en haut (sinon « folio_manquant »)
    ctl = yaml.safe_load((pub / "output" / "controle.yaml").read_text(encoding="utf-8")) or []
    assert not [i for i in ctl if i["code"] == "folio_manquant"]
    with pymupdf.open(pub / "output" / "interieur.pdf") as doc:
        assert doc[5].get_text().split()[0] == "6" and doc[4].get_text().split()[-1] == "5"  # en haut ; en bas à l'ouverture


def test_format_field(tmp_path):
    pub = _pub(tmp_path)
    fmt = lambda: next(f for g in champs(pub) for f in g["champs"] if f["chemin"] == "page.format")
    assert fmt()["valeur"] == "148x210" and not fmt()["modifie"]
    set_champ(pub, "page.format", "110x180")
    own = yaml.safe_load((pub / "config" / "publication.yaml").read_text(encoding="utf-8"))
    assert own["page"] == {"width_mm": 110, "height_mm": 180} and fmt()["modifie"]
    set_champ(pub, "page.width_mm", "152")  # hors liste : ajouté comme « autre »
    assert fmt()["valeur"] == "152x180" and fmt()["arg"][-1] == ["152x180", "autre : 152 x 180 mm"]
    set_champ(pub, "page.format", "")
    assert "page" not in (yaml.safe_load((pub / "config" / "publication.yaml").read_text(encoding="utf-8")) or {})
