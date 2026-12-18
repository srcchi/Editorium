"""Interface de relecture : livre découpé pour l'affichage, décisions qui changent le texte et leur annulation, serveur local."""
import http.client
import json
import re
import threading

import pytest
import yaml

from editorium import revision
from editorium.interface import LOT, book, decide, delete_block, delete_note, edit_block, edit_note, merge_block, next_note, serve, redo_edit, set_read, undo, undo_edit

LONG = "Un long paragraphe qui suit et fait bien plus de cent vingt caractères, pour ressembler à du texte courant de livre. " * 2
MD = ("# Première partie\n\n## Un\n\nTexte avec note[^1].\n\n### C'est pourquoi nous\n\n" + LONG + "\n\n## Deux\n\n"
      "<!-- liste: I. -->\n1. Premier\n\n2. Second\n\n### Section\n\nFin.\n\n[^1]: La note.\n")
CFG = "title: T\nauthor: A\ntop_level: part\nprinting: {interior: {caliper_mm: 0.1}}\n"


def _pub(tmp_path, md=MD, cfg=CFG):
    p = tmp_path / "livre"
    (p / "source").mkdir(parents=True), (p / "config").mkdir()
    (p / "source" / "texte.md").write_text(md, encoding="utf-8")
    (p / "config" / "publication.yaml").write_text(cfg, encoding="utf-8")
    return p


def _text(pub):
    return (pub / "source" / "texte.md").read_text(encoding="utf-8")


def _point(pub, start):
    return next(p for p in book(pub)["points"] if p["id"].startswith(start))


def test_book_sections_blocks_and_points(tmp_path):
    pub = _pub(tmp_path)
    b = book(pub)
    assert [s["nom"] for s in b["sections"]] == ["Première partie", "Un", "Deux"]   # partie : coupe aux niveaux 1 et 2
    deux = b["sections"][2]["blocs"]
    assert [x["niveau"] for x in deux] == [2, 0, 0, 3, 0] and deux[3]["texte"] == "Section"
    assert '<ol type="I">' in deux[1]["html"] and '<ol type="I" start="2">' in deux[2]["html"]  # « 2. » garde les romains de sa liste
    assert 'data-n="1"' in b["sections"][1]["blocs"][1]["html"] and b["notes"] == {"1": "La note."}
    assert not any("La note." in x["html"] for s in b["sections"] for x in s["blocs"])   # la définition n'est pas un paragraphe
    p = _point(pub, "structure:titre_phrase")
    assert p["bloc"] == "texte.md:7" and p["etape"] == "titres" and p["choisi"] is None and p["question"] == "Titre ou paragraphe ?"
    assert [c["libelle"] for c in p["choix"]] == ["Laisser tel quel", "Partie", "Chapitre", "Sous-intertitre", "Texte"]  # pas le niveau actuel
    lot = _point(pub, LOT)
    assert "sans table des matières" in lot["detail"] and b["table"]["avec_table"] is False


def test_title_decision_changes_the_text_and_is_undone_alone(tmp_path):
    pub = _pub(tmp_path)
    item = _point(pub, "structure:titre_phrase")["id"]
    decide(pub, item, "texte")
    assert "\nC'est pourquoi nous\n" in _text(pub)
    p = next(p for p in book(pub)["points"] if p["id"] == item)       # le point a disparu du moteur, la décision reste montrée
    assert p["choisi"] == "texte" and p["bloc"] == "texte.md:7"
    decide(pub, item, "niveau:4")                                      # changer d'avis : annule puis applique
    assert "\n#### C'est pourquoi nous\n" in _text(pub) and item in revision.accepted(pub)   # toujours un titre douteux : accepté
    (pub / "source" / "texte.md").write_text(_text(pub).replace("Fin.", "Fin modifiée."), encoding="utf-8")  # autre travail entre-temps
    undo(pub, item)
    assert "\n### C'est pourquoi nous\n" in _text(pub) and "Fin modifiée." in _text(pub) and item not in revision.accepted(pub)
    decide(pub, item, "texte")
    (pub / "source" / "texte.md").write_text(_text(pub).replace("C'est pourquoi nous", "C'est pourquoi"), encoding="utf-8")
    with pytest.raises(ValueError, match="Ce passage a été modifié"):                 # le passage lui-même a changé : on ne touche à rien
        undo(pub, item)


def test_list_with_inner_list_and_missing_formula(tmp_path):
    md = ("# Un\n\nI. Un\n\nII. Deux\n\nA. a\n\nB. b\n\nIII. Trois\n\n"
          "Soit <!-- image ou équation absente --> et <!-- image ou équation absente --> ici.\n")
    pub = _pub(tmp_path, md, CFG.replace("top_level: part\n", "top_level: chapter\n"))
    items = [p for p in book(pub)["points"] if p["etape"] == "listes"]
    assert len(items) == 1 and "à l'intérieur de son élément « 2 »" in items[0]["detail"]   # la liste intérieure n'est pas un point à part
    decide(pub, items[0]["id"], "convertir")
    assert "2. Deux\n\n   <!-- liste: A. -->\n   1. a" in _text(pub) and "\n3. Trois" in _text(pub)
    decide(pub, items[0]["id"], "convertir-plat")
    assert "\n<!-- liste: A. -->\n1. a" in _text(pub)
    undo(pub, items[0]["id"])
    assert _text(pub) == md
    formulas = [p for p in book(pub)["points"] if p["id"].startswith("tableaux:image_absente")]
    assert "√" in dict(formulas[0]["symboles"])["Opérations"]   # palette de signes pour écrire la formule
    second = formulas[1]["id"]
    decide(pub, second, "inserer", "√−1")
    assert "Soit <!-- image ou équation absente --> et √−1 ici." in _text(pub)
    first = next(p for p in book(pub)["points"] if p["id"].startswith("tableaux:image_absente") and not p["choisi"])["id"]
    decide(pub, first, "retirer")
    assert "Soit et √−1 ici." in _text(pub)
    with pytest.raises(ValueError, match="Écrivez d'abord"):
        decide(pub, second, "inserer", " ")


def test_missing_formula_shows_its_original_image(tmp_path):
    md = "# Un\n\nSoit <!-- image ou équation absente : originaux/formule-1.png --> ici.\n"
    pub = _pub(tmp_path, md, CFG.replace("top_level: part\n", "top_level: chapter\n"))
    (pub / "source" / "originaux").mkdir()
    (pub / "source" / "originaux" / "formule-1.png").write_bytes(b"\x89PNG")
    point = next(p for p in book(pub)["points"] if p["id"].startswith("tableaux:image_absente"))
    assert point["image"] == "/original/originaux/formule-1.png" and "telle qu'elle est" in point["detail"]
    s = serve(pub, open_browser=False)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        assert _ask(s, "GET", "/original/originaux/formule-1.png") == (200, b"\x89PNG")
        assert _ask(s, "GET", "/original/originaux/../../config/publication.yaml")[0] == 404   # rien d'autre que les images d'origine
    finally:
        s.shutdown()
    decide(pub, point["id"], "inserer", "√−1")
    assert "Soit √−1 ici." in _text(pub)


def test_original_image_replaces_the_marker_and_is_shown(tmp_path):
    """« Mettre l'image d'origine » : l'image remplace le repère ; seule dans son paragraphe, elle s'affiche en figure avec sa légende."""
    md = "# Un\n\nSoit <!-- image ou équation absente : originaux/f-1.png --> ici.\n\n<!-- image ou équation absente : originaux/g.png -->\n"
    pub = _pub(tmp_path, md, CFG.replace("top_level: part\n", "top_level: chapter\n"))
    (pub / "source" / "originaux").mkdir()
    for name in ("f-1.png", "g.png"):
        (pub / "source" / "originaux" / name).write_bytes(b"\x89PNG")
    points = [p for p in book(pub)["points"] if p["id"].startswith("tableaux:image_absente")]
    assert all("image" in [c["cle"] for c in p["choix"]] for p in points)
    for _ in points:  # l'identifiant d'une question dépend du texte qui précède : relu après chaque réponse, comme l'interface
        decide(pub, next(p for p in book(pub)["points"] if p["id"].startswith("tableaux:image_absente"))["id"], "image")
    assert "Soit ![](originaux/f-1.png) ici." in _text(pub) and "\n![](originaux/g.png)\n" in _text(pub)
    html = "".join(b["html"] for s in book(pub)["sections"] for b in s["blocs"])
    assert '<img src="/original/originaux/f-1.png"' in html and '<figure><img src="/original/originaux/g.png"' in html
    (pub / "source" / "texte.md").write_text("# Un\n\n![Une carte](images/c.png)\n", encoding="utf-8")
    (pub / "source" / "images").mkdir()
    (pub / "source" / "images" / "c.png").write_bytes(b"\x89PNG")
    assert '<figure><figcaption class="titre-figure">Une carte</figcaption><img' in "".join(b["html"] for s in book(pub)["sections"] for b in s["blocs"])  # titre au-dessus (défaut)
    s = serve(pub, open_browser=False)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        assert _ask(s, "GET", "/original/images/c.png") == (200, b"\x89PNG")  # toute image de source/
        assert _ask(s, "GET", "/original/images/../../config/x.png")[0] == 404
    finally:
        s.shutdown()


def test_config_decisions(tmp_path):
    pub = _pub(tmp_path, cfg="printing: {interior: {caliper_mm: 0.1}}\n")
    decide(pub, "structure:niveau_superieur:top", "top:chapter")
    decide(pub, "oeuvre:titre_absent:title", "titre", "Le « livre »")
    cfg = yaml.safe_load((pub / "config" / "publication.yaml").read_text(encoding="utf-8"))
    assert cfg["top_level"] == "chapter" and cfg["title"] == "Le « livre »"
    undo(pub, "structure:niveau_superieur:top")
    assert "top_level" not in yaml.safe_load((pub / "config" / "publication.yaml").read_text(encoding="utf-8"))


def test_repeated_title_answered_in_the_bubble(tmp_path):
    pub = _pub(tmp_path, md="# Un\n\n## Introduction\n\nA.\n\n# Deux\n\n## Introduction\n\nB.\n")
    p = next(p for p in book(pub)["points"] if p["id"].startswith("structure:rubrique:"))
    assert "« Introduction » revient 2 fois" in p["detail"] and "Le choix vaut pour les 2" in p["detail"] and p["bloc"] == "texte.md:3" and p["choix"][1]["cle"] == "rubrique:page"
    with pytest.raises(ValueError, match="inconnue"):
        decide(pub, p["id"], "rubrique:cousu")
    decide(pub, p["id"], "rubrique:page")
    assert yaml.safe_load((pub / "config" / "publication.yaml").read_text(encoding="utf-8"))["rubrics"] == {"Introduction": "page"}
    assert next(q for q in book(pub)["points"] if q["id"] == p["id"])["choisi"] == "rubrique:page"
    undo(pub, p["id"])
    assert "rubrics" not in yaml.safe_load((pub / "config" / "publication.yaml").read_text(encoding="utf-8"))


@pytest.fixture
def server(tmp_path):
    pub = _pub(tmp_path)
    s = serve(pub, open_browser=False)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s, pub
    s.shutdown()


def _ask(server, method, path, body=None, host=None, kind="application/json"):
    c = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    headers = {"Content-Type": kind}
    if host:
        headers["Host"] = host
    c.request(method, path, json.dumps(body) if body is not None else None, headers)
    r = c.getresponse()
    return r.status, r.read()


def test_server_actions(server):
    s, pub = server
    assert _ask(s, "GET", "/")[0] == 200
    status, body = _ask(s, "GET", "/api/livre")
    item = next(p["id"] for p in json.loads(body)["points"] if p["id"].startswith("structure:titre_phrase"))
    assert _ask(s, "POST", "/api/relu", {"section": "Un", "relu": True})[0] == 200
    assert _ask(s, "POST", "/api/decider", {"id": item, "choix": "accepter"})[0] == 200
    saved = yaml.safe_load((pub / "config" / "revision.yaml").read_text(encoding="utf-8"))
    assert item in saved["acceptes"] and saved["relu"] == ["Un"]                 # accepter garde les sections relues
    assert _ask(s, "POST", "/api/defaire", {"id": item})[0] == 200 and item not in revision.accepted(pub)
    assert _ask(s, "POST", "/api/titres", {})[0] == 200 and _point(pub, LOT)["choisi"] == "accepter"
    assert _ask(s, "POST", "/api/signaler", {"cle": "un", "oui": True})[0] == 200
    assert [p["id"] for p in book(pub)["points"] if p["id"].startswith("table_des_matieres:titre_signale")] == ["table_des_matieres:titre_signale:un"]
    status, body = _ask(s, "POST", "/api/decider", {"id": "inconnu", "choix": "accepter"})
    assert status == 400 and "rechargez" in json.loads(body)["erreur"]


def test_server_refuses_other_sites(server):
    s, _ = server
    assert _ask(s, "GET", "/api/livre", host="exemple.com")[0] == 403                   # DNS rebinding
    assert _ask(s, "POST", "/api/relu", {"section": "x", "relu": True}, kind="text/plain")[0] == 403   # formulaire d'un autre site


def test_edit_block_changes_only_that_paragraph_and_is_undone(tmp_path):
    pub = _pub(tmp_path)
    blocs = {b["md"]: b["id"] for s in book(pub)["sections"] for b in s["blocs"]}
    old = "Texte avec note[^1]."
    edit_block(pub, blocs[old], old, "Texte *corrigé* avec note[^1].\n\nUn second paragraphe.")  # peut aussi couper en deux
    assert _text(pub) == MD.replace(old, "Texte *corrigé* avec note[^1].\n\nUn second paragraphe.")
    assert book(pub)["modifications"] == 1
    fin = next(b["id"] for s in book(pub)["sections"] for b in s["blocs"] if b["md"] == "Fin.")  # les lignes ont bougé : recharger
    edit_block(pub, fin, "Fin.", "Fin !")
    undo_edit(pub)
    assert "Fin." in _text(pub) and "corrigé" in _text(pub)
    undo_edit(pub)
    assert _text(pub) == MD and book(pub)["modifications"] == 0
    with pytest.raises(ValueError, match="Aucune modification"):
        undo_edit(pub)
    redo_edit(pub)  # Ctrl+Y : dans l'ordre inverse des annulations
    assert "corrigé" in _text(pub) and "Fin." in _text(pub) and book(pub)["retablir"][0]["detail"] == "« Fin. » → « Fin ! »"
    redo_edit(pub)
    assert "Fin !" in _text(pub) and book(pub)["modifications"] == 2 and not book(pub)["retablir"]
    undo_edit(pub)
    edit_block(pub, fin, "Fin.", "Fin ?")  # une nouvelle modification vide « rétablir »
    with pytest.raises(ValueError, match="Rien à rétablir"):
        redo_edit(pub)


def test_edit_block_refuses_a_changed_or_empty_paragraph(tmp_path):
    pub = _pub(tmp_path)
    bid = next(b["id"] for s in book(pub)["sections"] for b in s["blocs"] if b["md"] == "Fin.")
    with pytest.raises(ValueError, match="a changé"):
        edit_block(pub, bid, "Autre texte.", "X")
    with pytest.raises(ValueError, match="vide"):
        edit_block(pub, bid, "Fin.", "  \n")
    assert _text(pub) == MD


def test_edit_never_touches_another_character_of_the_corpus():
    """Sur chaque texte du corpus : modifier un paragraphe du milieu ne change que lui, et l'annulation rend le fichier identique."""
    import shutil
    import tempfile
    from pathlib import Path
    for src in sorted(Path(__file__).parents[1].glob("corpus/*/source/texte.md")):
        with tempfile.TemporaryDirectory() as t:
            pub = _pub(Path(t), src.read_text(encoding="utf-8"))
            blocs = [b for s in book(pub)["sections"] for b in s["blocs"] if not b["niveau"] and len(b["md"]) > 40]
            b = blocs[len(blocs) // 2]
            before = _text(pub)
            edit_block(pub, b["id"], b["md"], b["md"] + " Ajout.")
            assert _text(pub) == before.replace(b["md"], b["md"] + " Ajout.", 1), src
            undo_edit(pub)
            assert _text(pub) == before, src


def test_restyle_paragraph_and_undo(tmp_path):
    from editorium.interface import restyle
    assert restyle("Un texte\nsur deux lignes", "citation") == "> Un texte\n> sur deux lignes"
    assert restyle("> Un texte\n> sur deux lignes", "texte") == "Un texte\nsur deux lignes"
    assert restyle("Un titre", "niveau:3") == "### Un titre" and restyle("## Un titre", "texte") == "Un titre"
    assert restyle("## 1. Titre", "texte") == r"1\. Titre"  # un ancien titre numéroté ne devient pas une liste
    assert restyle("> a\n> b", "niveau:2") == "## a b"
    for bad in ("1. Premier", "- puce", "| a | b |", "<!-- liste: I. -->\n1. x"):
        with pytest.raises(ValueError, match="liste"):
            restyle(bad, "citation")
    with pytest.raises(ValueError, match="inconnu"):
        restyle("Texte", "niveau:9")
    pub = _pub(tmp_path)
    fin = next(b for s in book(pub)["sections"] for b in s["blocs"] if b["md"] == "Fin.")
    edit_block(pub, fin["id"], "Fin.", restyle("Fin.", "niveau:2"))
    assert _text(pub) == MD.replace("\nFin.\n", "\n## Fin.\n")
    undo_edit(pub)
    assert _text(pub) == MD
    assert book(pub)["niveaux"] == {1: "Partie", 2: "Chapitre", 3: "Intertitre", 4: "Sous-intertitre"}


def _bloc(pub, md):
    return next(b["id"] for s in book(pub)["sections"] for b in s["blocs"] if b["md"] == md)


def test_merge_and_delete_paragraphs_and_undo(tmp_path):
    pub = _pub(tmp_path, MD.replace("Fin.\n", "Fin.\n\nEt la suite.\n"))
    start = _text(pub)
    merge_block(pub, _bloc(pub, "Fin."), "Fin.")
    assert "\nFin. Et la suite.\n" in _text(pub)
    undo_edit(pub)
    delete_block(pub, _bloc(pub, "Et la suite."), "Et la suite.")
    assert _text(pub) == start.replace("Et la suite.\n\n", "") and "Et la suite" not in _text(pub)
    undo_edit(pub)
    assert _text(pub) == start
    for bid, old in ((_bloc(pub, "Texte avec note[^1]."), "Texte avec note[^1]."), (_bloc(pub, "## Deux"), "## Deux")):  # le suivant n'est pas du texte courant, ou le paragraphe n'en est pas
        if old.startswith("#"):
            with pytest.raises(ValueError, match="joint"):
                merge_block(pub, bid, old)
    with pytest.raises(ValueError, match="joint"):
        merge_block(pub, _bloc(pub, "Et la suite."), "Et la suite.")  # dernier paragraphe : rien à joindre (la note suit)
    assert _text(pub) == start


def test_decision_still_undone_after_the_text_above_changed(tmp_path):
    pub = _pub(tmp_path)
    before = _text(pub)
    pid = _point(pub, "structure:titre_phrase")["id"]
    decide(pub, pid, "texte")
    edit_block(pub, _bloc(pub, "Texte avec note[^1]."), "Texte avec note[^1].", "Un début\n\nplus long\n\nque l'autre[^1].")  # les lignes au-dessous bougent
    undo(pub, pid)  # la décision retrouve son passage malgré le décalage
    assert "### C'est pourquoi nous" in _text(pub)
    undo_edit(pub)
    assert _text(pub) == before


def test_notes_edit_add_delete_and_undo_together(tmp_path):
    pub = _pub(tmp_path)
    start = _text(pub)
    assert next_note(pub) == 2
    edit_note(pub, '1', 'La note,  corrigée.')
    assert '[^1]: La note, corrigée.' in _text(pub) and book(pub)['notes'] == {'1': 'La note, corrigée.'}
    undo_edit(pub)
    assert _text(pub) == start
    old = 'Fin.'
    edit_block(pub, _bloc(pub, old), old, 'Fin[^2].', [{'label': 2, 'texte': 'Nouvelle'+chr(10)+'note.'}, {'label': 3, 'texte': 'Oubliée, sans appel'}])
    assert _text(pub) == start.replace('Fin.', 'Fin[^2].').rstrip('\n') + '\n[^2]: Nouvelle note.'+chr(10)  # l'appel et sa définition ; une note sans appel est ignorée
    assert book(pub)['modifications'] == 2
    undo_edit(pub)  # un seul clic défait l'appel et la définition
    assert _text(pub) == start and book(pub)['modifications'] == 0
    delete_note(pub, '1')
    assert '[^1]' not in _text(pub) and 'Texte avec note.' in _text(pub)
    undo_edit(pub)
    assert _text(pub) == start
    with pytest.raises(ValueError, match='existe plus'):
        edit_note(pub, '9', 'x')


def test_preview_of_a_chapter_is_composed_in_background(server):
    import time
    s, pub = server
    assert json.loads(_ask(s, "GET", "/api/apercu")[1])["etat"] == "aucun"
    assert _ask(s, "GET", "/apercu.pdf")[0] == 404
    assert _ask(s, "POST", "/api/apercu", {"livre": False, "section": 1})[0] == 200
    for _ in range(120):
        etat = json.loads(_ask(s, "GET", "/api/apercu")[1])
        if etat["etat"] != "en cours":
            break
        time.sleep(1)
    assert etat["etat"] == "pret" and etat["pages"] >= 1, etat
    status, pdf = _ask(s, "GET", "/apercu.pdf")
    assert status == 200 and pdf.startswith(b"%PDF")


def test_settings_and_cover_through_the_server(server):
    import time
    s, pub = server
    r = json.loads(_ask(s, "GET", "/api/reglages")[1])
    assert r["charte"] == "defaut" and "compact" in r["chartes"] and r["couverture"] is None and r["travail"]["etat"] == "aucun"
    assert _ask(s, "POST", "/api/reglage", {"cle": "style", "valeur": "compact"})[0] == 200
    assert _ask(s, "POST", "/api/reglage", {"cle": "epaisseur", "valeur": "0,12"})[0] == 200
    r = json.loads(_ask(s, "GET", "/api/reglages")[1])
    assert (r["charte"], r["epaisseur"]) == ("compact", 0.12) and "style: compact" in (pub / "config" / "publication.yaml").read_text(encoding="utf-8")
    assert _ask(s, "POST", "/api/reglage", {"cle": "style", "valeur": "inconnue"})[0] == 400
    assert _ask(s, "GET", "/couverture.svg")[0] == 404
    assert _ask(s, "POST", "/api/couverture", {})[0] == 200
    for _ in range(120):
        r = json.loads(_ask(s, "GET", "/api/reglages")[1])
        if r["travail"]["etat"] != "en cours":
            break
        time.sleep(1)
    assert r["travail"]["etat"] == "pret" and r["couverture"]["pages"] == r["travail"]["pages"] and r["couverture"]["caliper_source"] == "declared"
    assert _ask(s, "GET", "/couverture.svg")[1].startswith(b"<svg") or b"<svg" in _ask(s, "GET", "/couverture.svg")[1][:200]
    assert r["couverture_perimee"] is False  # la charte change : la couverture calculée n'est plus à jour, et le nombre de pages se recalcule
    time.sleep(0.05)
    assert _ask(s, "POST", "/api/charte", {"chemin": "font.leading", "valeur": "1,2"})[0] == 200
    assert _ask(s, "POST", "/api/charte", {"chemin": "font.leading", "valeur": "9"})[0] == 400
    r = json.loads(_ask(s, "GET", "/api/reglages")[1])
    row = next(f for g in r["champs"] for f in g["champs"] if f["chemin"] == "font.leading")
    assert row["valeur"] == 1.2 and row["modifie"] and r["couverture_perimee"] is True
    assert _ask(s, "POST", "/api/pages", {})[0] == 200
    for _ in range(120):
        r = json.loads(_ask(s, "GET", "/api/reglages")[1])
        if r["travail"]["etat"] != "en cours":
            break
        time.sleep(1)
    assert r["travail"]["etat"] == "pret" and r["travail"]["tache"] == "pages" and r["travail"]["pages"] > 0 and "problemes" in r["travail"]
    assert _ask(s, "POST", "/api/charte", {"chemin": "font.leading", "valeur": ""})[0] == 200
    assert json.loads(_ask(s, "GET", "/api/reglages")[1])["travail"]["etat"] == "aucun"  # l'ancien nombre de pages est effacé
    assert _ask(s, "GET", "/couverture.pdf")[1].startswith(b"%PDF")


def test_new_book_import_and_replacement_keep_the_old_text(tmp_path):
    import base64
    pub = tmp_path / "neuf"
    s = serve(pub, open_browser=False)  # dossier à créer : un livre vide naît
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        assert (pub / "config" / "publication.yaml").is_file() and book(pub)["sections"] == []
        txt = lambda t: base64.b64encode(t.encode("utf-8")).decode()
        body = "Un premier paragraphe assez long pour être du texte courant. " * 3
        status, answer = _ask(s, "POST", "/api/importer", {"nom": "livre.txt", "donnees": txt(f"{body}\n\n{body}\n")})
        assert status == 200 and "livre.txt -> livre.md" in json.loads(answer)["rapport"][0]
        assert [x["nom"] for x in book(pub)["sections"]] == ["livre"]
        assert _ask(s, "POST", "/api/importer", {"nom": "autre.txt", "donnees": txt("Autre.\n")})[0] == 400  # déjà un texte
        assert _ask(s, "POST", "/api/importer", {"nom": "x.exe", "donnees": txt("x")})[0] == 400
        set_read(pub, "livre", True)  # une réponse de relecture de l'ancien texte
        assert _ask(s, "POST", "/api/importer", {"nom": "autre.txt", "donnees": txt("Autre.\n"), "remplacer": True})[0] == 200
        anciens = lambda: sorted(sorted(p.name for p in d.iterdir()) for d in (pub / "source" / "_anciens").iterdir())
        assert anciens() == [["livre.md", "livre.txt", "revision.yaml"]]  # rien n'est détruit ; la relecture repart de zéro
        assert sorted(p.name for p in (pub / "source").glob("*.md")) == ["autre.md"] and book(pub)["relu"] == []
        # un fichier illisible : refusé, et le texte en place n'a pas bougé
        status, answer = _ask(s, "POST", "/api/importer", {"nom": "casse.odt", "donnees": txt("pas un odt"), "remplacer": True})
        assert status == 400 and sorted(p.name for p in (pub / "source").iterdir() if p.is_file()) == ["autre.md", "autre.txt"]
        assert len(anciens()) == 1
        assert _ask(s, "POST", "/api/importer", {"nom": "troisieme.txt", "donnees": txt("Trois.\n"), "remplacer": True})[0] == 200
        assert anciens() == [["autre.md", "autre.txt", "revision.yaml"], ["livre.md", "livre.txt", "revision.yaml"]]  # le premier texte rangé est gardé
    finally:
        s.shutdown()


def test_library_lists_creates_opens_and_closes_books(tmp_path):
    lib = tmp_path / "Editorium"
    (lib / "ancien" / "config").mkdir(parents=True)
    (lib / "ancien" / "config" / "publication.yaml").write_text("title: Un livre\nauthor: Moi\n", encoding="utf-8")
    (lib / "dossier-quelconque").mkdir()  # pas un livre : ignoré
    s = serve(None, open_browser=False, library=lib)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        status, body = _ask(s, "GET", "/api/livre")
        assert status == 409 and json.loads(body)["livres"] == [{"nom": "ancien", "titre": "Un livre", "auteur": "Moi", "texte": False}]
        assert _ask(s, "POST", "/api/decider", {"id": "x", "choix": "accepter"})[0] == 409  # aucun livre ouvert
        assert _ask(s, "POST", "/api/nouveau", {"nom": "ancien"})[0] == 400 and _ask(s, "POST", "/api/nouveau", {"nom": " ../ "})[0] == 400
        assert _ask(s, "POST", "/api/nouveau", {"nom": "Mon livre"})[0] == 200 and (lib / "Mon livre" / "source").is_dir()
        status, body = _ask(s, "GET", "/api/livre")
        assert status == 200 and json.loads(body)["bibliotheque"] is True
        assert _ask(s, "POST", "/api/accueil", {})[0] == 200 and _ask(s, "GET", "/api/livre")[0] == 409
        assert _ask(s, "POST", "/api/ouvrir", {"nom": "ancien"})[0] == 200 and _ask(s, "GET", "/api/livre")[0] == 200
        assert _ask(s, "POST", "/api/ouvrir", {"nom": "inconnu"})[0] == 400
    finally:
        s.shutdown()


def test_page_of_finds_the_page_where_a_section_starts(tmp_path):
    import pymupdf
    from editorium.interface import _page_of
    pdf = tmp_path / "l.pdf"
    with pymupdf.open() as doc:
        for texte in ("Table des matières", "Premier chapitre : le texte commence ici et continue", "Autre page"):
            doc.new_page().insert_text((72, 100), texte)
        doc.save(pdf)
    assert _page_of(pdf, "## Titre\n\nLe titre est ignoré\n\n*Premier chapitre : le texte* commence ici") == 2
    assert _page_of(pdf, "## Titre\n\nIntrouvable dans ce document du tout") is None


def test_an_older_modification_can_be_undone_alone(tmp_path):
    from editorium.interface import history
    pub = _pub(tmp_path)
    old = "Texte avec note[^1]."
    ids = lambda: {b["md"]: b["id"] for s in book(pub)["sections"] for b in s["blocs"]}
    edit_block(pub, ids()[old], old, "Texte *corrigé* avec note[^1].")
    edit_block(pub, ids()["Fin."], "Fin.", "Fin !")
    assert [(h["quoi"], h["detail"]) for h in history(pub)][0] == ("Paragraphe modifié", "« Fin. » → « Fin ! »") and len(history(pub)) == 2
    undo_edit(pub, history(pub)[1]["rang"])  # la plus ancienne, sans toucher à la dernière
    assert _text(pub) == MD.replace("Fin.", "Fin !") and book(pub)["modifications"] == 1
    undo_edit(pub)
    assert _text(pub) == MD
    edit_block(pub, ids()["Fin."], "Fin.", "Fin A")
    edit_block(pub, ids()["Fin A"], "Fin A", "Fin B")  # même passage retouché : l'ancienne ne peut plus s'annuler seule
    with pytest.raises(ValueError, match="Ce passage a été modifié"):
        undo_edit(pub, 0)
    with pytest.raises(ValueError, match="n'existe plus"):
        undo_edit(pub, 9)


def test_a_failing_action_answers_instead_of_dropping_the_connection(server, monkeypatch):
    import editorium.interface as itf
    s, pub = server
    monkeypatch.setattr(itf, "edit_note", lambda *a: (_ for _ in ()).throw(PermissionError("fichier ouvert dans un autre programme")))
    status, body = _ask(s, "POST", "/api/note", {"label": "1", "texte": "x"})[:2]
    assert status == 400 and "autre programme" in json.loads(body)["erreur"]
    assert _ask(s, "POST", "/api/relu", [1, 2])[0] == 400  # un JSON qui n'est pas un objet


def test_lualatex_has_a_time_limit(monkeypatch, tmp_path):
    import subprocess
    from editorium import build
    monkeypatch.setattr(build.shutil, "which", lambda n: "lualatex")
    class Bloque:  # LuaLaTeX qui ne finit jamais
        stdout, killed = iter([]), False
        def __init__(self, *a, **k): pass
        def wait(self, timeout): raise subprocess.TimeoutExpired("lualatex", timeout)
        def kill(self): Bloque.killed = True
    monkeypatch.setattr(build.subprocess, "Popen", Bloque)
    with pytest.raises(SystemExit, match="30 minutes"):
        build._compile(tmp_path, tmp_path / "interieur.tex")
    assert Bloque.killed


def test_lualatex_pages_are_counted_for_the_progress_bar(monkeypatch, tmp_path):
    from editorium import build
    class Fini:
        stdout = iter(["Package: fontspec [2026/01/02 v2.9]\n", "(./interieur.aux) [1{c:/map/pdftex.map}] [2] [3<./img.png>]\n",
                       "Overfull \\hbox in paragraph []\\TU/Libertinus [4]\n"])
        def __init__(self, *a, **k): pass
        def wait(self, timeout): return 0
    monkeypatch.setattr(build.shutil, "which", lambda n: "lualatex")
    monkeypatch.setattr(build.subprocess, "Popen", Fini)
    seen = []
    build._compile(tmp_path, tmp_path / "interieur.tex", seen.append)
    assert seen == [3, 4]  # une date de paquet ou « [] » ne comptent pas
    bar, got = build._Bar(None, 10, 2), []
    bar.report = got.append
    bar.page(5), bar.end_pass(10), bar.page(10), bar.end_pass(10), bar.page(5)  # une 3e passe imprévue
    assert got == [0.25, 0.99, 2.5 / 3]


def test_a_running_composition_can_be_cancelled_and_leaving_the_book_cancels_it(server):
    import time
    from editorium import build
    s, pub = server
    for leave in (False, True):
        assert _ask(s, "POST", "/api/pages", {})[0] == 200
        for _ in range(100):  # LuaLaTeX lancé
            if build._RUNNING:
                break
            time.sleep(0.1)
        if leave:
            assert _ask(s, "POST", "/api/accueil", {})[0] == 200         # quitter le livre annule sa composition
        else:
            assert json.loads(_ask(s, "POST", "/api/annuler-travail", {"travail": "calcul"})[1])["annule"]
            assert json.loads(_ask(s, "GET", "/api/reglages")[1])["travail"]["etat"] == "aucun"
        for _ in range(100):  # LuaLaTeX arrêté, sans erreur signalée
            if not build._RUNNING and not build._CANCELLED:
                break
            time.sleep(0.1)
        assert not build._RUNNING and not build._CANCELLED


def test_levels_of_several_titles_change_together_and_undo_as_one(tmp_path):
    from editorium.interface import set_levels
    pub = _pub(tmp_path)
    f = next((pub / "source").glob("*.md"))
    f.write_text("# Un\n\ntexte\n\n## Deux\n\ntexte\n\n### Trois\n\ntexte\n", encoding="utf-8")
    titres = [{"bloc": b["id"], "ancien": b["md"]} for s in book(pub)["sections"] for b in s["blocs"] if b["md"].startswith("#")]
    assert len(titres) == 3
    set_levels(pub, 2, titres)
    assert f.read_text(encoding="utf-8") == "## Un\n\ntexte\n\n## Deux\n\ntexte\n\n## Trois\n\ntexte\n"
    assert book(pub)["modifications"] == 2  # le titre déjà au bon niveau n'ajoute rien
    undo_edit(pub)
    assert f.read_text(encoding="utf-8").startswith("# Un\n") and "### Trois" in f.read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        set_levels(pub, 9, titres)
    with pytest.raises(ValueError, match="titres"):
        set_levels(pub, 1, [{"bloc": next(b["id"] for s in book(pub)["sections"] for b in s["blocs"] if b["md"] == "texte"), "ancien": "texte"}])


def test_an_inner_list_is_shown_indented_with_its_own_numbers(tmp_path):
    (tmp_path / "source").mkdir(), (tmp_path / "config").mkdir()
    (tmp_path / "config" / "publication.yaml").write_text("title: T\nauthor: A\n", encoding="utf-8")
    (tmp_path / "source" / "t.md").write_text("<!-- liste: a) -->\n1. Un\n\n2. Deux\n\n   1) x\n\n   2) y\n\n3. Trois\n\nFin.\n\n1. Autre\n", encoding="utf-8")
    tags = [re.search(r"<ol[^>]*>", b["html"]) for s in book(tmp_path)["sections"] for b in s["blocs"]]
    assert [t and t[0] for t in tags] == ['<ol type="a">', '<ol type="a" start="2">', '<ol style="margin-left:1.8em">', '<ol style="margin-left:1.8em" start="2">',
                                          '<ol type="a" start="3">', None, "<ol>"]


def test_books_can_be_put_in_the_bin_and_their_text_replaced_from_the_list(tmp_path):
    from editorium.interface import empty_trash, list_books, restore_book, trash_book
    import base64
    lib = tmp_path / "lib"
    for n in ("a", "b"):
        (lib / n / "config").mkdir(parents=True), (lib / n / "source").mkdir()
        (lib / n / "config" / "publication.yaml").write_text("title: " + n + "\n", encoding="utf-8")
    trash_book(lib, "a")
    assert [b["nom"] for b in list_books(lib)] == ["b"] and (lib / "_corbeille" / "a" / "config").is_dir()
    (lib / "a" / "config").mkdir(parents=True)  # un livre du même nom, remis puis retiré : le premier n'est pas écrasé
    (lib / "a" / "config" / "publication.yaml").write_text("title: a2\n", encoding="utf-8")
    trash_book(lib, "a")
    assert (lib / "_corbeille" / "a (2)").is_dir()
    with pytest.raises(ValueError):
        trash_book(lib, "inconnu")
    (lib / "_corbeille" / "b" / "config").mkdir(parents=True)  # un livre retiré dont le nom est repris : remis sans rien écraser
    (lib / "_corbeille" / "b" / "config" / "publication.yaml").write_text("title: b0\n", encoding="utf-8")
    restore_book(lib, "b")
    assert [(b["nom"], b["titre"]) for b in list_books(lib)] == [("b", "b"), ("b (2)", "b0")]
    trash_book(lib, "b (2)")
    for nom in ("../b", "inconnu"):  # seulement un livre de la corbeille
        with pytest.raises(ValueError):
            restore_book(lib, nom)
    (lib / "_corbeille" / "à moi").mkdir()  # pas un livre : jamais montré, donc jamais effacé
    empty_trash(lib)
    assert [d.name for d in (lib / "_corbeille").iterdir()] == ["à moi"] and [b["nom"] for b in list_books(lib)] == ["b"]
    s = serve(None, open_browser=False, library=lib)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        donnees = base64.b64encode("Un texte.\n\nUn autre.\n".encode()).decode()
        status, body = _ask(s, "POST", "/api/importer-livre", {"nom": "b", "fichier": "t.txt", "donnees": donnees})[:2]
        assert status == 200 and json.loads(body)["resume"][0] == "Aucun titre ni citation reconnus."
        assert (lib / "b" / "source" / "t.md").is_file()
        assert _ask(s, "POST", "/api/supprimer-livre", {"nom": "b"})[0] == 200 and list_books(lib) == []
    finally:
        s.shutdown()


def test_workshop_opens_the_sample_text_outside_the_book_list(tmp_path):
    """Atelier des chartes : le texte d'essai copié une fois dans `_atelier` (hors de la liste), ses réglages gardés ensuite ;
    il est ouvert comme un livre, sans question à la relecture."""
    lib = tmp_path / "lib"
    s = serve(None, open_browser=False, library=lib)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        assert _ask(s, "POST", "/api/atelier", {})[0] == 200
        status, body = _ask(s, "GET", "/api/livre")[:2]
        data = json.loads(body)
        assert status == 200 and data["atelier"] and data["titre"] == "Manifeste du parti communiste"
        assert not [p for p in data["points"] if p.get("gravite") == "erreur"]
        assert _ask(s, "POST", "/api/accueil", {})[0] == 200  # accueil : la liste des chartes pour l'onglet « Atelier des chartes »
        home = json.loads(_ask(s, "GET", "/api/livre")[1])
        assert home["accueil"] and {"nom": "compact", "perso": False} .items() <= next(c for c in home["chartes"] if c["nom"] == "compact").items()
        assert _ask(s, "POST", "/api/atelier", {"charte": "aeree"})[0] == 200  # « Essayer dans l'atelier » : la charte choisie
        assert json.loads(_ask(s, "GET", "/api/livre")[1])["atelier"]
        assert "style: aeree" in (lib / "_atelier" / "config" / "publication.yaml").read_text(encoding="utf-8")
    finally:
        s.shutdown()
    from editorium.interface import list_books, open_workshop
    f = lib / "_atelier" / "config" / "publication.yaml"
    f.write_text(f.read_text(encoding="utf-8") + "style: compact\n", encoding="utf-8")
    open_workshop(lib)
    assert "style: compact" in f.read_text(encoding="utf-8") and list_books(lib) == []


def test_table_shows_merged_cells_and_header_rows(tmp_path):
    """Le tableau s'affiche comme dans le livre ; l'indication d'en-tête reste hors du texte modifiable."""
    pub = _pub(tmp_path, "# T\n\n<!-- tableau: 2 lignes d'en-tête -->\n| Année | Lettres | < |\n| --- | --- | --- |\n"
                         "|  | reçues | expédiées |\n| 1870 | 6 135 | 6 292 |\n", "title: T\nauthor: A\n")
    b = next(b for s in book(pub)["sections"] for b in s["blocs"] if b["md"].startswith("|"))
    assert '<th colspan="2">Lettres</th>' in b["html"] and "<th>Reçues</th>" in b["html"] and "<td>1870</td>" in b["html"]
    assert "&lt;" not in b["html"] and "<!--" not in b["md"]
    edit_block(pub, b["id"], b["md"], b["md"].replace("6 135", "6 136"))
    assert "<!-- tableau: 2 lignes d'en-tête -->\n| Année" in _text(pub) and "6 136" in _text(pub)


def test_table_answers_header_rows_or_text(tmp_path):
    """« Ce tableau est-il correct ? » : nombre de lignes d'en-tête, ou ce n'est pas un tableau (chaque case devient un paragraphe)."""
    md = ("# T\n\n<!-- tableau: 2 lignes d'en-tête -->\n| Année | Lettres | < |\n| --- | --- | --- |\n"
          "|  | reçues | expédiées |\n| 1870 | 6 135<br>env. | a \\| b |\n\nFin.\n")
    pub = _pub(tmp_path, md, "title: T\nauthor: A\n")
    p = _point(pub, "tableaux:tableau")
    assert "3 lignes dont 2 lignes d'en-tête" in p["detail"]
    assert [c["cle"] for c in p["choix"]] == ["accepter", "entete:0", "entete:1", "entete-origine", "colonnes-egales", "pas-tableau"]  # 3 lignes : au plus 2 d'en-tête
    decide(pub, p["id"], "colonnes-egales")
    assert "<!-- tableau: 2 lignes d'en-tête, largeurs 1/1/1 -->\n| Année" in _text(pub)
    decide(pub, p["id"], "entete-origine")   # en-tête gardé tel que dans le fichier, pour ce tableau seulement
    b = next(b for s in book(pub)["sections"] for b in s["blocs"] if b["md"].startswith("|"))
    assert "<!-- tableau: 2 lignes d'en-tête, en-tête d'origine -->\n| Année" in _text(pub) and "<th>reçues</th>" in b["html"]
    decide(pub, p["id"], "entete:1")
    assert "<!--" not in _text(pub) and _point(pub, "tableaux:tableau")["choisi"] == "entete:1"
    decide(pub, p["id"], "entete:0")
    b = next(b for s in book(pub)["sections"] for b in s["blocs"] if b["md"].startswith("|"))
    assert "<!-- tableau: 0 lignes d'en-tête -->\n| Année" in _text(pub) and "<td>Année</td>" in b["html"]
    decide(pub, p["id"], "pas-tableau")
    assert _text(pub) == "# T\n\nAnnée\n\nLettres\n\nreçues\n\nexpédiées\n\n1870\n\n6 135\n\nenv.\n\na | b\n\nFin.\n"
    undo(pub, p["id"])
    assert _text(pub) == md


def test_table_title_question(tmp_path):
    """Ligne courte sans ponctuation finale juste au-dessus d'un tableau : « Titre du tableau ? » ; « Oui » la marque, montrée centrée."""
    md = ("# T\n\nCela donne le tableau suivant :\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n"
          "Texte.\n\nDépôts (en millions)\n\n<!-- tableau: 2 lignes d'en-tête -->\n| C | D |\n| --- | --- |\n| E | F |\n| 3 | 4 |\n")
    pub = _pub(tmp_path, md, "title: T\nauthor: A\n")
    titres = [p for p in book(pub)["points"] if p["id"].startswith("tableaux:titre_tableau")]
    assert len(titres) == 1 and titres[0]["bloc"] == "texte.md:11" and titres[0]["question"] == "Titre du tableau ?"
    decide(pub, titres[0]["id"], "titre-tableau")
    assert "Texte.\n\n<!-- titre du tableau -->\nDépôts (en millions)\n\n<!--" in _text(pub)
    b = next(b for s in book(pub)["sections"] for b in s["blocs"] if "Dépôts" in b["md"])
    assert b["md"] == "Dépôts (en millions)" and 'class="titre-tableau"' in b["html"]
    assert not [p for p in book(pub)["points"] if p["id"].startswith("tableaux:titre_tableau") and not p["choisi"]]
    undo(pub, titres[0]["id"])
    assert _text(pub) == md


def test_table_title_asked_once(tmp_path):
    """Ligne seule au-dessus d'un tableau suivi d'un long paragraphe : une seule question, dès « Titres à confirmer »."""
    md = "# T\n\n" + "Un premier paragraphe. " * 6 + "\n\nCapitaux placés\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n" + "Un long paragraphe de texte. " * 8 + "\n"
    md = md.replace("| 1 | 2 |\n", "| 1 | 2 |\n" + "| 100 000 | 200 000 |\n" * 6)
    pub = _pub(tmp_path, md, "title: T\nauthor: A\n")
    asked = lambda: [p for p in book(pub)["points"] if "titre" in p["id"].split(":")[1] and not p["choisi"]]
    p, = asked()
    assert p["id"].startswith("phrases:phrase_titre") and p["choix"][0]["cle"] == "titre-tableau" and p["choix"][-1]["cle"] == "accepter"
    decide(pub, p["id"], "titre-tableau")
    assert "<!-- titre du tableau -->\nCapitaux placés\n\n| A |" in _text(pub) and not asked()
    undo(pub, p["id"])
    assert _text(pub) == md and [q["id"] for q in asked()] == [p["id"]]
    decide(pub, p["id"], "accepter")   # « Texte » règle aussi l'étape des tableaux
    assert _text(pub) == md and not asked()


def test_preview_is_kept_until_something_changes(tmp_path, monkeypatch):
    """Rouvrir un aperçu ne le recompose pas ; texte, réglage, ou PDF du livre refait ailleurs : recomposé."""
    from editorium import build, interface
    pub, faits = _pub(tmp_path, "# Un\n\nTexte.\n\n# Deux\n\nFin.\n", "title: T\nauthor: A\n"), []
    pdf = tmp_path / "x.pdf"

    def compose(*args):
        faits.append(1)
        pdf.write_bytes(b"%d" % len(faits))
        return pdf, 3
    monkeypatch.setattr(build, "preview", compose)
    monkeypatch.setattr(interface, "_whole_book", lambda p, g=None: (compose()[0], {"pages": 3}))
    monkeypatch.setattr(interface, "_page_of", lambda pdf, md: 1)
    un = interface._chapter(pub, 0)
    assert interface._chapter(pub, 1)[0] == b"2" and interface._chapter(pub, 0) == un and un[0] == b"1" and len(faits) == 2
    (pub / "source" / "texte.md").write_text("# Un\n\nAutre.\n\n# Deux\n\nFin.\n", encoding="utf-8")
    assert interface._chapter(pub, 0)[0] == b"3"
    (pub / "config" / "publication.yaml").write_text("title: T\nauthor: B\n", encoding="utf-8")
    assert interface._chapter(pub, 0)[0] == b"4"
    interface._book_at(pub, 0), interface._book_at(pub, 1)   # le même PDF, ouvert à une autre page
    assert len(faits) == 5
    import os
    os.utime(pdf, (1, 1))
    interface._book_at(pub, 0)
    assert len(faits) == 6


def test_title_case(tmp_path):
    """Casse des titres : en phrase (numérotation, appels de note et caractères échappés gardés) ou en majuscules ; un seul Ctrl+Z."""
    from editorium.interface import recase, set_case
    assert recase("## IV. — L'IMPÉRIALISME, STADE[^Ab] SUPRÊME", "phrase") == "## IV. — L'impérialisme, stade[^Ab] suprême"
    assert recase(r"# a) « LA GUERRE » \A", "phrase") == r"# a) « La guerre » \A"   # caractère échappé : gardé
    assert recase("### L'œuvre de Marx[^n1]", "majuscules") == "### L'ŒUVRE DE MARX[^n1]"
    assert recase("## L'\"amoralisme\" de Lénine et l'URSS", "phrase") == "## L'\"amoralisme\" de Lénine et l'URSS"  # noms propres gardés
    assert recase("## la morale des Cafres", "phrase") == "## La morale des Cafres"
    pub = _pub(tmp_path, "# PREMIER TITRE\n\nTexte.\n\n# Second titre\n\nFin.\n", "title: T\nauthor: A\n")
    titres = [{"bloc": b["id"], "ancien": b["md"]} for s in book(pub)["sections"] for b in s["blocs"] if b["niveau"]]
    set_case(pub, "phrase", titres)
    assert _text(pub) == "# Premier titre\n\nTexte.\n\n# Second titre\n\nFin.\n"   # le second, déjà en phrase, n'est pas touché
    undo_edit(pub)
    assert _text(pub).startswith("# PREMIER TITRE")
    with pytest.raises(ValueError, match="Seuls des titres"):
        set_case(pub, "majuscules", [{"bloc": "texte.md:3", "ancien": "Texte."}])


def test_search_and_replace(tmp_path):
    """Rechercher / remplacer : tout le livre (notes comprises, deux fichiers) en un seul Ctrl+Z, ou un paragraphe ;
    appels de note et indications <!-- … --> jamais touchés."""
    from editorium.interface import replace_text
    pub = _pub(tmp_path, "# Etat\n\n<!-- liste: 1 -->\n1. Etat et 1[^1].\n\nL'Etat.\n\n[^1]: Note sur l'Etat.\n")
    (pub / "source" / "suite.md").write_text("Fin de l'Etat.\n", encoding="utf-8")
    assert replace_text(pub, "1", "un") == 2   # ni l'appel [^1], ni sa définition, ni l'indication de liste
    assert _text(pub).startswith("# Etat\n\n<!-- liste: 1 -->\nun. Etat et un[^1].") and "[^1]: Note" in _text(pub)
    undo_edit(pub)
    assert replace_text(pub, "Etat", "État") == 5
    assert "Etat" not in _text(pub) + (pub / "source" / "suite.md").read_text(encoding="utf-8")
    undo_edit(pub)   # un seul Ctrl+Z pour les deux fichiers
    assert _text(pub).count("Etat") == 4 and "Etat" in (pub / "source" / "suite.md").read_text(encoding="utf-8")
    assert replace_text(pub, "Etat", "État", [{"bloc": "texte.md:6", "ancien": "L'Etat."}]) == 1
    assert "L'État.\n" in _text(pub) and _text(pub).startswith("# Etat")
    with pytest.raises(ValueError, match="pas dans le texte"):
        replace_text(pub, "Royaume", "Empire")
    with pytest.raises(ValueError, match="a changé"):
        replace_text(pub, "Etat", "État", [{"bloc": "texte.md:6", "ancien": "L'Etat."}])


def test_table_title_from_a_neighbour_paragraph_and_from_the_first_row(tmp_path):
    """Menu de style « Titre du tableau » : la ligne juste avant (deux-points retirés) ou juste après (remontée au-dessus) ;
    « Texte » la remet en paragraphe. Question du tableau : sa 1re ligne, une seule case fusionnée, devient son titre."""
    from editorium.interface import set_style
    md = ("# T\n\nGroupements dans l'industrie :\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\nSource : Riesser.\n\nTexte.\n\n"
          "<!-- tableau: 2 lignes d'en-tête -->\n| Possessions | < |\n| --- | --- |\n| km | hab. |\n| 1 | 2 |\n| 3 | 4 |\n")
    pub = _pub(tmp_path, md, "title: T\nauthor: A\n")
    blocs = {b["md"]: b for s in book(pub)["sections"] for b in s["blocs"]}
    assert blocs["Source : Riesser."]["tableau_voisin"] and not blocs["# T"].get("tableau_voisin")
    set_style(pub, blocs["Groupements dans l'industrie :"]["id"], "Groupements dans l'industrie :", "titre-tableau")
    assert "# T\n\n<!-- titre du tableau -->\nGroupements dans l'industrie\n\n| A |" in _text(pub)
    b = next(b for s in book(pub)["sections"] for b in s["blocs"] if b["titre_tableau"])
    set_style(pub, b["id"], b["md"], "texte")
    assert "# T\n\nGroupements dans l'industrie\n\n| A |" in _text(pub)
    b = next(b for s in book(pub)["sections"] for b in s["blocs"] if b["md"] == "Source : Riesser.")
    set_style(pub, b["id"], b["md"], "titre-tableau")   # juste après le tableau : remonte au-dessus de lui
    assert "<!-- titre du tableau -->\nSource : Riesser.\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\nTexte." in _text(pub)
    p = next(p for p in book(pub)["points"] if p["id"].startswith("tableaux:tableau:possessions"))
    assert "titre-ligne1" in [c["cle"] for c in p["choix"]]
    decide(pub, p["id"], "titre-ligne1")
    assert "<!-- titre du tableau -->\nPossessions\n\n| km | hab. |\n| --- | --- |\n| 1 | 2 |\n| 3 | 4 |\n" in _text(pub)


def test_table_title_on_two_lines(tmp_path):
    """Titre de tableau coupé en deux paragraphes : « Oui, avec la ligne du dessus » dans la bulle ; après « Oui » sur la 2e ligne,
    la 1re peut encore y être ajoutée (menu de style ou « Joindre au paragraphe suivant ») ; un paragraphe sur plusieurs lignes aussi."""
    from editorium.interface import set_style
    table = "\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n"
    md = "# T\n\nTexte.\n\n*Possessions coloniales*\n\n(en millions de km²)" + table
    pub = _pub(tmp_path, md, "title: T\nauthor: A\n")
    p = next(p for p in book(pub)["points"] if p["id"].startswith("tableaux:titre_tableau"))
    assert [c["cle"] for c in p["choix"]] == ["titre-tableau", "titre-tableau-2", "accepter"]
    assert "(« Possessions coloniales »)" in p["detail"]
    decide(pub, p["id"], "titre-tableau-2")
    assert _text(pub) == "# T\n\nTexte.\n\n<!-- titre du tableau -->\n*Possessions coloniales* (en millions de km²)" + table
    undo(pub, p["id"])
    decide(pub, p["id"], "titre-tableau")   # seulement la 2e ligne : la 1re reste à part
    blocs = {b["md"]: b for s in book(pub)["sections"] for b in s["blocs"]}
    blocs["Possessions coloniales"] = blocs["*Possessions coloniales*"]
    assert blocs["Possessions coloniales"]["tableau_voisin"] and not blocs["Texte."].get("tableau_voisin")
    with pytest.raises(ValueError, match="Seul le paragraphe juste avant ou juste après"):
        set_style(pub, blocs["Texte."]["id"], "Texte.", "titre-tableau")
    set_style(pub, blocs["Possessions coloniales"]["id"], "*Possessions coloniales*", "titre-tableau")
    assert _text(pub) == "# T\n\nTexte.\n\n<!-- titre du tableau -->\n*Possessions coloniales* (en millions de km²)" + table
    undo_edit(pub)
    merge_block(pub, blocs["Possessions coloniales"]["id"], "*Possessions coloniales*")   # même résultat par « Joindre »
    assert _text(pub) == "# T\n\nTexte.\n\n<!-- titre du tableau -->\n*Possessions coloniales* (en millions de km²)" + table
    pub = _pub(tmp_path / "b", "# T\n\nPossessions coloniales\n(en millions)" + table, "title: T\nauthor: A\n")
    b = next(b for s in book(pub)["sections"] for b in s["blocs"] if b["md"].startswith("Possessions"))
    set_style(pub, b["id"], b["md"], "titre-tableau")
    assert _text(pub) == "# T\n\n<!-- titre du tableau -->\nPossessions coloniales (en millions)" + table


def test_section_text_keeps_the_directives(tmp_path):
    """Aperçu d'un chapitre : le texte garde les indications du fichier (lignes d'en-tête, titre du tableau, type de liste) ;
    sans elles, un en-tête de 2 lignes à cases fusionnées était composé plus large que la page."""
    from editorium.interface import section_md
    md = ("# T\n\n<!-- titre du tableau -->\nDépôts\n\n<!-- tableau: 2 lignes d'en-tête -->\n| A | < |\n| --- | --- |\n| b | c |\n| 1 | 2 |\n\n"
          "<!-- liste: a) -->\n1. un\n2. deux[^1]\n\n[^1]: Note.\n")
    pub = _pub(tmp_path, md, "title: T\nauthor: A\n")
    assert section_md(pub, 0).startswith(md.split("\n\n[^1]")[0]) and section_md(pub, 0).endswith("[^1]: Note.\n")


def test_insert_a_missing_title(tmp_path):
    """« ＋ Titre avant » : un titre absent du texte, au niveau du titre qui précède ; un seul Ctrl+Z."""
    from editorium.interface import insert_title
    md = "# Préface\n\nTexte.\n\nN. Lénine\n\nDans ces 15 ou 20 dernières années.\n"
    pub = _pub(tmp_path, md, "title: T\nauthor: A\n")
    b = next(b for s in book(pub)["sections"] for b in s["blocs"] if b["md"].startswith("Dans ces"))
    insert_title(pub, b["id"], b["md"], "  Introduction ")
    assert _text(pub) == "# Préface\n\nTexte.\n\nN. Lénine\n\n# Introduction\n\nDans ces 15 ou 20 dernières années.\n"
    assert [s["nom"] for s in book(pub)["sections"]] == ["Préface", "Introduction"]
    undo_edit(pub)
    assert _text(pub) == md
    with pytest.raises(ValueError, match="Écrivez"):
        insert_title(pub, b["id"], b["md"], " ")


def test_several_paragraphs_at_once(tmp_path):
    """Barre d'outils, plusieurs paragraphes choisis : supprimer, joindre, changer de style en une modification (un seul Ctrl+Z) ;
    un refus en chemin défait ce qui a déjà été fait, sans rien laisser à rétablir."""
    from editorium.interface import apply_many
    md = "# T\n\nUn.\n\nDeux.\n\nTrois.\n\nQuatre.\n"
    pub = _pub(tmp_path, md, "title: T\nauthor: A\n")
    blocs = lambda *ts: [{"bloc": b["id"], "ancien": b["md"]} for s in book(pub)["sections"] for b in s["blocs"] if b["md"] in ts]
    apply_many(pub, "supprimer", blocs("Deux.", "Quatre."))
    assert _text(pub) == "# T\n\nUn.\n\nTrois.\n"
    assert book(pub)["historique"][0]["quoi"] == "2 paragraphes supprimés"
    undo_edit(pub)
    assert _text(pub) == md
    apply_many(pub, "fusionner", blocs("Un.", "Deux."))   # Un, Deux et Trois : le dernier de la série n'est pas envoyé
    assert _text(pub) == "# T\n\nUn. Deux. Trois.\n\nQuatre.\n" and book(pub)["historique"][0]["quoi"] == "3 paragraphes joints en un"
    undo_edit(pub)
    apply_many(pub, "style", blocs("Deux.", "Trois."), style="citation")
    assert _text(pub) == "# T\n\n> Deux.\n\n> Trois.\n\nQuatre.\n".replace("# T\n\n", "# T\n\nUn.\n\n")
    undo_edit(pub)
    assert _text(pub) == md
    avant = book(pub)["retablir"]   # le style annulé juste avant peut encore se rétablir
    with pytest.raises(ValueError):   # « Trois » se joint à « Quatre », puis le titre refuse : rien ne reste
        apply_many(pub, "fusionner", blocs("# T", "Trois."))
    assert _text(pub) == md and book(pub)["retablir"] == avant
    with pytest.raises(ValueError, match="Un seul paragraphe"):
        apply_many(pub, "style", blocs("Un.", "Deux."), style="titre-tableau")


def test_join_leaves_one_space(tmp_path):
    """« Joindre » : une seule espace entre les deux paragraphes, même si le premier finit par une espace."""
    pub = _pub(tmp_path, "# T\n\nTitre en deux (1910) \n\nEn milliards\n", "title: T\nauthor: A\n")
    merge_block(pub, "texte.md:3", "Titre en deux (1910) ")
    assert _text(pub) == "# T\n\nTitre en deux (1910) En milliards\n"


def test_unexpected_error_answers_with_a_message(tmp_path, capsys):
    """Une erreur imprévue (ici un revision.yaml abîmé) répond 500 avec un message, au lieu de couper la connexion (page figée)."""
    pub = _pub(tmp_path)
    (pub / "config" / "revision.yaml").write_text("relu: [\n", encoding="utf-8")
    s = serve(pub, open_browser=False)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        for method, path, body in (("GET", "/api/livre", None), ("POST", "/api/relu", {"section": "x", "relu": True})):
            status, answer = _ask(s, method, path, body)
            assert status == 500 and json.loads(answer)["erreur"].startswith("Erreur inattendue")
    finally:
        s.shutdown()


def test_list_items_go_down_or_up_one_level(tmp_path):
    """Barre d'outils ⇥ / ⇤ : un élément de liste passe dans une liste intérieure (sous l'élément de même niveau au-dessus) ou en
    ressort ; seul le décalage change (mêmes lignes), un seul Ctrl+Z ; refus clairs sinon."""
    from editorium.interface import apply_many
    md = "# T\n\nDeux groupes :\n\n1. Le premier, en trois :\n\n2. Allemand,\n\n3. Anglais.\n\nSuite du texte.\n"
    pub = _pub(tmp_path, md, "title: T\nauthor: A\n")
    blocs = lambda *ts: [{"bloc": b["id"], "ancien": b["md"]} for s in book(pub)["sections"] for b in s["blocs"]
                         if b["md"].strip() in ts]
    apply_many(pub, "niveau-plus", blocs("2. Allemand,", "3. Anglais."))
    assert _text(pub) == "# T\n\nDeux groupes :\n\n1. Le premier, en trois :\n\n   2. Allemand,\n\n   3. Anglais.\n\nSuite du texte.\n"
    html = "".join(b["html"] for s in book(pub)["sections"] for b in s["blocs"])
    assert book(pub)["historique"][0]["quoi"] == "Liste : 2 élément(s) un niveau plus bas"
    from editorium.mdtex import md_to_tex
    tex = md_to_tex(_text(pub))
    assert r"\item Le premier, en trois :" in tex and r"\begin{liste}{B}{1}{\arabic{listeB}.}" in tex  # liste dans la liste (commence à 2)
    assert "<li>Le premier, en trois :" in html or "Le premier" in html
    apply_many(pub, "niveau-moins", blocs("3. Anglais."))
    assert "\n   2. Allemand,\n\n3. Anglais.\n" in _text(pub)
    undo_edit(pub)
    undo_edit(pub)
    assert _text(pub) == md  # un Ctrl+Z par action
    with pytest.raises(ValueError, match="du même niveau"):
        apply_many(pub, "niveau-plus", blocs("1. Le premier, en trois :"))  # rien au-dessus pour l'accueillir
    with pytest.raises(ValueError, match="pas un élément de liste"):
        apply_many(pub, "niveau-plus", blocs("Suite du texte."))
    with pytest.raises(ValueError, match="premier niveau"):
        apply_many(pub, "niveau-moins", blocs("2. Allemand,"))
    assert _text(pub) == md and html
    # Liste précédée d'une indication (« liste: 1) ») : l'identifiant du bloc vise l'indication ; elle suit les éléments.
    md2 = "# T\n\n<!-- liste: a) -->\n1. Les unes ;\n\n2. celles-ci :\n\n<!-- liste: 1) -->\n1. allemande,\n\n2. anglaise.\n"
    pub2 = _pub(tmp_path / "b", md2, "title: T\nauthor: A\n")
    pub = pub2
    apply_many(pub2, "niveau-plus", blocs("1. allemande,", "2. anglaise."))
    assert "\n\n   <!-- liste: 1) -->\n   1. allemande,\n\n   2. anglaise.\n" in _text(pub2)


def test_typed_heading_numbers_question_writes_the_book_configuration(tmp_path):
    """La charte numérote et le texte aussi : question « Numéros des titres en double » ; la réponse va dans la configuration, annulable ;
    composés, les numéros tapés disparaissent et un titre sans numéro tapé (préambule) reste sans numéro."""
    from editorium.build import load_config, typed_numbers, UNNUMBERED
    md = "# Préambule\n\nA.\n\n# I. Un\n\nB.\n\n# II. — Deux\n\nC.\n"
    pub = _pub(tmp_path, md, "title: T\nauthor: A\ntop_level: chapter\nnumbering: chapters\n")
    p = _point(pub, "structure:numeros_tapes")
    assert p["question"] == "Numéros des titres en double" and "I. Un" in p["detail"]
    decide(pub, p["id"], "typed:hide")
    assert load_config(pub)["numbers"]["typed"] == "hide" and _point(pub, p["id"])["choisi"] == "typed:hide"  # gardée, répondue
    assert typed_numbers(md, load_config(pub)) == f"{UNNUMBERED}\n# Préambule\n\nA.\n\n# Un\n\nB.\n\n# Deux\n\nC.\n"
    undo(pub, p["id"])
    assert "typed" not in (yaml.safe_load((pub / "config" / "publication.yaml").read_text(encoding="utf-8")).get("numbers") or {})
    decide(pub, p["id"], "typed:none")
    assert load_config(pub)["numbering"] == "none" and typed_numbers(md, load_config(pub)) == md


def test_table_block_gives_its_header_rows_to_the_grid_editor(tmp_path):
    """La grille de modification d'un tableau met en gras ses lignes d'en-tête : le bloc les donne (indication <!-- tableau: … -->)."""
    pub = _pub(tmp_path, "# C\n\n<!-- tableau: 2 lignes d'en-tête -->\n| A | < |\n|---|---|\n| a | b |\n| 1 | 2 |\n\n| X |\n|---|\n| y |\n")
    tables = [b for s in book(pub)["sections"] for b in s["blocs"] if b["md"].startswith("|")]
    assert [b["entete"] for b in tables] == [2, 1] and tables[0]["md"].startswith("| A |")


def test_backups_are_throttled_kept_and_restored(tmp_path):
    import editorium.interface as itf
    pub = _pub(tmp_path)
    first = itf.backup(pub)
    assert (first / "source" / "texte.md").read_text(encoding="utf-8") == MD and (first / "config" / "publication.yaml").is_file()
    assert itf.backup(pub) is None                                    # une seule par demi-heure…
    (pub / "source" / "texte.md").write_text("# Autre\n", encoding="utf-8")
    (pub / "source" / "ajout.md").write_text("x\n", encoding="utf-8")
    itf.restore(pub, first.name)                                      # …sauf avant un retour en arrière
    assert _text(pub) == MD and not (pub / "source" / "ajout.md").exists()
    assert len(itf.backups(pub)) == 2 and itf.backups(pub)[0] != first.name   # l'état remplacé est sauvegardé
    with pytest.raises(ValueError):
        itf.restore(pub, "../../ailleurs")
    for _ in range(4):
        itf.backup(pub, force=True, keep=3)
    assert len(itf.backups(pub)) == 3


def test_server_backs_up_before_a_change_and_reports_errors_anonymously(server, monkeypatch):
    import os
    from pathlib import Path
    import editorium.interface as itf
    s, pub = server
    assert _ask(s, "POST", "/api/relu", {"section": "Un", "relu": True})[0] == 200
    assert len(itf.backups(pub)) == 1
    itf.ERRORS.append(("2026-01-01", f"Fichier {Path.home() / 'x.md'} de {os.environ.get('USERNAME') or os.environ.get('USER') or 'moi'}"))
    status, body = _ask(s, "GET", "/api/rapport")
    r = json.loads(body)
    assert status == 200 and r["adresse"].endswith("/issues/new") and "Editorium" in r["texte"] and "charte defaut" in r["texte"]
    assert str(Path.home()) not in r["texte"]
    status, body = _ask(s, "GET", "/guide")
    assert status == 200 and "Guide d" in body.decode("utf-8")
    assert json.loads(_ask(s, "GET", "/api/reglages")[1])["sauvegardes"] == itf.backups(pub)


def test_empty_home_offers_an_example_book_kept_in_the_list(tmp_path):
    lib = tmp_path / "lib"
    s = serve(None, open_browser=False, library=lib)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        assert _ask(s, "POST", "/api/nouveau", {"exemple": True})[0] == 200
        data = json.loads(_ask(s, "GET", "/api/livre")[1])
        assert data["titre"] == "Manifeste du parti communiste" and not data.get("atelier") and data["sections"]
        f = lib / "Livre d'exemple" / "config" / "publication.yaml"
        f.write_text(f.read_text(encoding="utf-8") + "density: airy\n", encoding="utf-8")
        assert _ask(s, "POST", "/api/nouveau", {"exemple": True})[0] == 200  # rouvert, pas recopié
        assert "density: airy" in f.read_text(encoding="utf-8")
    finally:
        s.shutdown()
    from editorium.interface import list_books
    assert [b["nom"] for b in list_books(lib)] == ["Livre d'exemple"]


def test_compare_only_the_checked_styles(tmp_path, monkeypatch):
    """« Compter les pages des chartes cochées » : le livre n'est composé qu'avec celles-là."""
    from editorium import planche as module
    from editorium.interface import _compare_styles
    seen = []
    monkeypatch.setattr(module, "planche", lambda pub, styles, progress=None: (seen.extend(styles), ("p.pdf", [
        {"style": x, "ok": True, "pages": 10, "issues": "aucun problème"} for x in styles]))[1])
    out, data = _compare_styles(tmp_path, ["sobre", "repere"])
    assert seen == ["sobre", "repere"] and [(r["charte"], r["pages"]) for r in data["resultats"]] == [("sobre", 10), ("repere", 10)]



def _open(pub, code):
    from editorium.revision import open_items
    return [i.id for i in open_items(pub) if i.code == code]


def test_answering_a_question_keeps_its_twin_open(tmp_path):
    """Deux passages identiques : régler le premier ne donne ni son identifiant ni sa réponse au second, dans un ordre ou dans l'autre."""
    pub = _pub(tmp_path, md=f"# Un\n\n{LONG}\n\nBilan partiel\n\n{LONG}\n\n# Deux\n\n{LONG}\n\nBilan partiel\n\n{LONG}\n")
    first, second = _open(pub, "phrase_titre")
    for a, b in ((first, second), (second, first)):
        decide(pub, a, "niveau:2")
        assert _open(pub, "phrase_titre") == [b]
        assert {p["id"]: p["choisi"] for p in book(pub)["points"] if p["id"] in (a, b)} == {a: "niveau:2", b: None}
        undo(pub, a)
        assert _open(pub, "phrase_titre") == [first, second]
    decide(pub, first, "niveau:2"), decide(pub, second, "niveau:2")
    assert (pub / "source" / "texte.md").read_text(encoding="utf-8").count("## Bilan partiel") == 2 and _open(pub, "phrase_titre") == []
    undo(pub, first)
    assert _open(pub, "phrase_titre") == [first]


def test_twin_tables_and_lists(tmp_path):
    table = "| Année | Total |\n| --- | --- |\n| 1900 | 12 |"
    pub = _pub(tmp_path, md=f"# Un\n\n{LONG}\n\n{table}\n\n{LONG}\n\n{table}\n\n{LONG}\n")
    first, second = _open(pub, "tableau")
    decide(pub, first, "entete:0")        # une indication s'ajoute au-dessus : la question demeure, la réponse vaut acceptation
    assert _open(pub, "tableau") == [second]
    decide(pub, first, "pas-tableau")     # le tableau disparaît
    assert _open(pub, "tableau") == [second]
    pub = _pub(tmp_path / "b", md=f"# Un\n\n1\\) Un point.\n\n2\\) Deux.\n\n{LONG}\n\n1\\) Un point.\n\n2\\) Deux.\n\n{LONG}\n")
    first, second = _open(pub, "suite_tapee")
    decide(pub, second, "convertir")
    md = (pub / "source" / "texte.md").read_text(encoding="utf-8")
    assert _open(pub, "suite_tapee") == [first] and md.startswith("# Un\n\n1\\) Un point.\n\n2\\) Deux.")


def test_restore_drops_the_answers_given_since(tmp_path):
    from editorium.interface import backup, backups, restore
    pub = _pub(tmp_path, md="# Un\n\nPremier texte.\n")
    (pub / "config" / "revision.yaml").unlink(missing_ok=True)
    backup(pub)
    edit_block(pub, "texte.md:3", "Premier texte.", "Autre texte.")
    restore(pub, backups(pub)[-1])
    assert not (pub / "config" / "revision.yaml").exists() and book(pub)["modifications"] == 0
    assert (pub / "config" / "revision.yaml").exists() is False and len(backups(pub)) == 2  # l'état quitté reste dans sa sauvegarde


def test_html_of_the_text_is_shown_not_run(tmp_path):
    pub = _pub(tmp_path, md="# Un\n\nA <img src=x onerror=alert(1)> b<br>c[^1].\n\n<script>x</script>\n\n<!--> <img src=x onerror=y> -->\n\n[^1]: N.\n")
    shown = "".join(b["html"] for s in book(pub)["sections"] for b in s["blocs"])
    assert "<img" not in shown and "<script" not in shown and "&lt;img src=x" in shown
    assert "b<br>c" in shown and '<sup class="note" data-n="1" tabindex="0">1</sup>' in shown


def test_unreadable_settings_do_not_block_the_library(tmp_path):
    from editorium.interface import list_books
    for name, text in (("a", "title: Bon\n"), ("b", "title: 'coupé\n"), ("c", "- liste\n")):
        (tmp_path / name / "config").mkdir(parents=True)
        (tmp_path / name / "config" / "publication.yaml").write_text(text, encoding="utf-8")
    books = list_books(tmp_path)
    assert [(b["titre"], "erreur" in b) for b in books] == [("Bon", False), ("b", True), ("c", True)]
    assert "publication.yaml" in books[1]["erreur"]


def test_title_answered_in_a_one_line_config(tmp_path):
    pub = _pub(tmp_path, cfg="{author: A}\n")
    decide(pub, "oeuvre:titre_absent:title", "titre", "Mon titre")
    assert yaml.safe_load((pub / "config" / "publication.yaml").read_text(encoding="utf-8")) == {"author": "A", "title": "Mon titre"}


def test_replace_everywhere_keeps_small_zones_and_undoes_at_once(tmp_path):
    from editorium.interface import replace_text
    from editorium.revision import read_state
    md = "# Un mot\n\n" + "\n\n".join(f"Le mot {i}, un mot, puis {LONG}" for i in range(40)) + "\n"
    pub = _pub(tmp_path, md=md)
    text = lambda: (pub / "source" / "texte.md").read_text(encoding="utf-8")
    assert replace_text(pub, "mot", "terme long") == 81
    after, mods = text(), read_state(pub)["modifications"]
    assert len(mods) == 41 and sum(len(m["avant"]) for m in mods) < len(md) / 10  # pas le livre entier
    undo_edit(pub)
    assert text() == md
    redo_edit(pub)
    assert text() == after
    edit_block(pub, "texte.md:7", after.split("\n")[6], "Tout autre chose.")
    with pytest.raises(ValueError, match="modifié depuis"):
        undo_edit(pub, 40)  # un passage ne se retrouve plus : rien n'est défait à moitié
    assert text().count("terme long") == 79 and len(read_state(pub)["modifications"]) == 42


def test_backup_leaves_the_imported_file_out(tmp_path):
    from editorium.interface import backup
    from editorium.importers import TOC_FILE
    pub = _pub(tmp_path)
    for name in ("livre.PDF", TOC_FILE):
        (pub / "source" / name).write_text("x", encoding="utf-8")
    assert sorted(f.name for f in (backup(pub) / "source").iterdir()) == sorted([TOC_FILE, "texte.md"])


def test_book_name_never_hidden(tmp_path):
    from editorium.interface import _library_book, list_books
    _library_book(tmp_path, " _Notes. ", create=True)
    assert [b["nom"] for b in list_books(tmp_path)] == ["Notes"]
    with pytest.raises(ValueError, match="Donnez un nom"):
        _library_book(tmp_path, "__", create=True)


def test_write_is_all_or_nothing(tmp_path, monkeypatch):
    from editorium import build
    f = tmp_path / "a.md"
    build.write(f, "ancien\n")
    def cut(*a):
        raise OSError("coupure")
    monkeypatch.setattr(build.os, "fsync", cut)
    with pytest.raises(OSError):
        build.write(f, "nouveau\n")
    assert f.read_bytes() == b"ancien\n"
    monkeypatch.undo()
    monkeypatch.setattr(build.time, "sleep", lambda s: None)
    def locked(*a):
        raise PermissionError
    monkeypatch.setattr(build.os, "replace", locked)  # gardé ouvert par un autre programme : écrit sur place
    build.write(f, "nouveau\n")
    assert f.read_bytes() == b"nouveau\n" and [p.name for p in tmp_path.iterdir()] == ["a.md"]


def test_lists_made_by_hand(tmp_path):
    """Menu « Style » : des paragraphes deviennent une liste à puces ou numérotée (signe tapé remplacé, numéros qui se suivent), et l'inverse."""
    from editorium.interface import apply_many, book, set_style, undo_edit
    start = "# T\n\nAvant.\n\nb) Un.\n\n— Deux,\nsuite.\n\nTrois.\n\nAprès.\n"
    pub = _pub(tmp_path, md=start)
    f = pub / "source" / "texte.md"
    text = lambda: f.read_text(encoding="utf-8")
    blocs = lambda *k: [{"bloc": b["id"], "ancien": b["md"]} for b in book(pub)["sections"][0]["blocs"] if any(x in b["md"] for x in k)]
    apply_many(pub, "style", blocs("Un.", "Deux", "Trois"), style="numeros")
    assert text() == "# T\n\nAvant.\n\n1. Un.\n\n2. Deux,\n   suite.\n\n3. Trois.\n\nAprès.\n"
    (b,) = blocs("Après")
    set_style(pub, b["bloc"], b["ancien"], "numeros")  # seul : suit l'élément du dessus
    assert "4. Après." in text()
    undo_edit(pub)
    apply_many(pub, "style", blocs("Un.", "Deux", "Trois"), style="puces")
    assert text() == "# T\n\nAvant.\n\n- Un.\n\n- Deux,\n  suite.\n\n- Trois.\n\nAprès.\n"
    (b,) = blocs("Trois")
    apply_many(pub, "niveau-plus", [b])
    (b,) = blocs("Deux")
    with pytest.raises(ValueError, match="en retrait"):
        set_style(pub, b["bloc"], b["ancien"], "texte")
    apply_many(pub, "style", blocs("Un.", "Deux", "Trois"), style="texte")
    assert text() == "# T\n\nAvant.\n\nUn.\n\nDeux,\nsuite.\n\nTrois.\n\nAprès.\n"
    for _ in range(4):
        undo_edit(pub)
    assert text() == start


def test_list_back_to_text_keeps_its_neighbours(tmp_path):
    """« a) » remis en texte : l'indication de la liste passe à l'élément suivant ; une liste serrée donne un paragraphe par élément."""
    from editorium.interface import _relist
    md = "<!-- liste: a) -->\n1. Un.\n\n2. Deux.\n"
    assert _relist(md, md.index("1. Un"), "1. Un.", "texte") == "\nUn.\n\n<!-- liste: a) -->\n2. Deux.\n"
    assert _relist("- a\n- b\n", 0, "- a\n- b", "texte") == "a\n\nb\n"
    assert _relist("- a\n- b\n", 0, "- a\n- b", "numeros") == "1. a\n2. b\n"


def test_inline_image_can_become_a_formula(tmp_path):
    from editorium.interface import book, decide, undo
    img = '![](originaux/r.png "0,5 cm")'
    pub = _pub(tmp_path, md=f"# T\n\nOn pose {img} et {img} ici.\n\n{img}\n")
    asked = lambda: [p for p in book(pub)["points"] if ":formule_image:" in p["id"]]
    text = lambda: (pub / "source" / "texte.md").read_text(encoding="utf-8")
    first, second = asked()  # l'image seule sur sa ligne est une figure : pas de question
    assert first["image"] == "/original/originaux/r.png" and first["symboles"]
    decide(pub, second["id"], "accepter")
    decide(pub, first["id"], "inserer", "{1//2}")
    assert f"On pose {{1//2}} et {img} ici." in text()
    assert all(p["choisi"] for p in asked())  # l'autre reste acceptée
    undo(pub, first["id"])
    assert text().count(img) == 3


def test_own_style_is_deleted_only_when_no_book_uses_it(tmp_path):
    from editorium import build
    from editorium.interface import _new_book, delete_style, open_workshop, trash_book
    from editorium.reglages import set_setting
    build.USER_STYLES.mkdir(exist_ok=True)
    (build.USER_STYLES / "mienne.yaml").write_text("# Mienne : essai.\nopening: lettrine\n", encoding="utf-8")
    shop = open_workshop(tmp_path)
    _new_book(tmp_path / "Livre")
    for pub in (shop, tmp_path / "Livre"):
        set_setting(pub, "style", "mienne")
    trash_book(tmp_path, "Livre")
    with pytest.raises(ValueError, match="Livre"):  # même retiré de la liste : il ne s'ouvrirait plus
        delete_style(tmp_path, "mienne")
    set_setting(tmp_path / "_corbeille" / "Livre", "style", "sobre")
    with pytest.raises(ValueError, match="pas une des vôtres"):
        delete_style(tmp_path, "sobre")
    delete_style(tmp_path, "mienne")
    assert "mienne" not in build.style_names() and build.load_config(shop)["style"] == "defaut"
    assert (build.USER_STYLES / "_corbeille" / "mienne.yaml").is_file()


def test_a_book_is_born_from_its_file_and_loads_step_by_step(tmp_path):
    """Nouveau livre : fichier -> titre et auteur proposés puis confirmés (le dossier prend le titre) -> structure -> mise en page."""
    import base64
    lib = tmp_path / "lib"
    lib.mkdir()
    s = serve(None, open_browser=False, library=lib)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    b64 = lambda x: base64.b64encode(x.encode()).decode()
    livre = lambda: json.loads(_ask(s, "GET", "/api/livre")[1])
    try:
        assert _ask(s, "POST", "/api/nouveau-livre", {"fichier": "casse.odt", "donnees": b64("pas un odt")})[0] == 400
        assert list(lib.iterdir()) == []  # import refusé : aucun livre vide ne reste
        long = "Un vrai paragraphe de texte courant, assez long pour ne pas passer pour une ligne de la page de titre du livre."
        assert _ask(s, "POST", "/api/nouveau-livre", {"fichier": "scan_01.txt", "donnees": b64(f"Karl Marx\n\nLe Capital\n\n1867\n\n{long}\n")})[0] == 200
        b = livre()
        assert b["chargement"] == 2 and b["propose"] == {"titre": "Le Capital", "auteur": "Karl Marx"} and b["import"]
        assert _ask(s, "POST", "/api/oeuvre", {"titre": " ", "auteur": ""})[0] == 400 and livre()["chargement"] == 2
        assert _ask(s, "POST", "/api/oeuvre", {"titre": "Le Capital : livre I", "auteur": ""})[0] == 200
        b = livre()
        assert (b["chargement"], b["titre"], b["auteur"]) == (3, "Le Capital : livre I", "")
        assert [d.name for d in lib.iterdir()] == ["Le Capital  livre I"]  # sans le « : », interdit par Windows
        assert any(p["id"].startswith("oeuvre:auteur_absent") for p in b["points"])  # un auteur laissé vide reste une question
        assert _ask(s, "POST", "/api/reglage", {"cle": "haut", "valeur": "part"})[0] == 200 and livre()["niveaux"]["1"] == "Partie"
        assert _ask(s, "POST", "/api/reglage", {"cle": "haut", "valeur": "chapter"})[0] == 200 and livre()["niveaux"]["1"] == "Chapitre"  # on change d'avis
        assert _ask(s, "POST", "/api/chargement", {"etape": 0})[0] == 200 and livre()["chargement"] == 0
        # une fois le livre chargé, changer son titre ne déplace plus son dossier
        assert _ask(s, "POST", "/api/oeuvre", {"titre": "Autre", "auteur": "X"})[0] == 200 and [d.name for d in lib.iterdir()] == ["Le Capital  livre I"]
    finally:
        s.shutdown()


def test_same_finds_the_common_ends():
    from editorium.interface import _same
    for old, new in [("", ""), ("abc", "abc"), ("aaa", "aa"), ("abXcd", "abYYcd"), ("abc", "xyz"), ("é" * 1000 + "a", "é" * 1000 + "b")]:
        p, s = _same(old, new)
        assert old[:p] == new[:p] and (not s or old[-s:] == new[-s:]) and p + s <= min(len(old), len(new))
        assert p == min(len(old), len(new)) or old[p] != new[p]  # le plus long possible
