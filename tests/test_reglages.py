"""Réglages du livre écrits dans config/publication.yaml par l'interface : une seule ligne change, le reste est gardé."""
import pytest
import yaml

from editorium.reglages import compare_table, read, set_setting, set_yaml_value

BLOCK = "title: T  # le titre\nprinting:\n  interior:\n    caliper_mm: 0.10    # valeur réelle\n    paper: standard_80\n  bleed_mm: 3\ntop_level: chapter\n"


def test_set_yaml_value_changes_one_line_and_keeps_the_rest():
    assert set_yaml_value(BLOCK, ["printing", "interior", "caliper_mm"], 0.12) == BLOCK.replace("0.10    # valeur réelle", "0.12")
    assert set_yaml_value(BLOCK, ["printing", "interior", "caliper_mm"], None).count("caliper_mm: null") == 1
    assert set_yaml_value(BLOCK, ["style"], "compact") == BLOCK + "style: compact\n"
    assert set_yaml_value(BLOCK, ["printing", "gutter", "min_inner_mm"], 16) == BLOCK.replace("  bleed_mm: 3\n", "  bleed_mm: 3\n  gutter:\n    min_inner_mm: 16\n")
    assert yaml.safe_load(set_yaml_value("", ["printing", "interior", "paper"], "bouffant_80")) == {"printing": {"interior": {"paper": "bouffant_80"}}}
    flow = "printing: {interior: {caliper_mm: 0.1}}\n"  # notation sur une ligne : fichier réécrit
    assert yaml.safe_load(set_yaml_value(flow, ["printing", "interior", "caliper_mm"], 0.2)) == {"printing": {"interior": {"caliper_mm": 0.2}}}


def test_set_setting_validates_and_reads_back(tmp_path):
    (tmp_path / "config").mkdir()
    f = tmp_path / "config" / "publication.yaml"
    f.write_text("title: T\nauthor: A\ntop_level: chapter\n", encoding="utf-8")
    set_setting(tmp_path, "style", "compact")
    set_setting(tmp_path, "papier", "bouffant_80")
    set_setting(tmp_path, "epaisseur", "0,13")
    set_setting(tmp_path, "multiple", 4)
    r = read(tmp_path)
    assert (r["charte"], r["papier"], r["epaisseur"], r["multiple"]) == ("compact", "bouffant_80", 0.13, 4) and "compact" in r["chartes"]
    set_setting(tmp_path, "epaisseur", "")  # vide : retour à l'estimation du papier
    assert read(tmp_path)["epaisseur"] is None
    before = f.read_text(encoding="utf-8")
    for key, bad in (("style", "inconnue"), ("papier", "carton"), ("epaisseur", "épais"), ("epaisseur", "3"), ("multiple", 3), ("couleur", "x")):
        with pytest.raises(ValueError):
            set_setting(tmp_path, key, bad)
    assert f.read_text(encoding="utf-8") == before


def test_set_champ_writes_one_line_resets_and_refuses(tmp_path):
    from editorium.reglages import champs, set_champ
    (tmp_path / "config").mkdir()
    f = tmp_path / "config" / "publication.yaml"
    f.write_text("title: T  # le titre\nauthor: A\ntop_level: chapter\n", encoding="utf-8")
    set_champ(tmp_path, "font.size_pt", "10,5")
    set_champ(tmp_path, "justify", False)
    set_champ(tmp_path, "margins_mm.inner", "auto")
    rows = {r["chemin"]: r for g in champs(tmp_path) for r in g["champs"]}
    assert rows["font.size_pt"]["valeur"] == 10.5 and rows["font.size_pt"]["modifie"] and rows["font.size_pt"]["base"] != 10.5
    assert rows["justify"]["valeur"] is False and not rows["font.leading"]["modifie"]
    assert "# le titre" in f.read_text(encoding="utf-8")
    set_champ(tmp_path, "font.size_pt", "")  # rétablir : la ligne et son parent vide disparaissent
    set_champ(tmp_path, "margins_mm.inner", None)
    set_champ(tmp_path, "justify", None)
    assert yaml.safe_load(f.read_text(encoding="utf-8")) == {"title": "T", "author": "A", "top_level": "chapter"}
    before = f.read_text(encoding="utf-8")
    for chemin, bad in (("font.size_pt", "30"), ("font.size_pt", "gros"), ("justify", "oui"), ("headings.align", "right"), ("quotes.block_lines", "2,5"), ("couleur", 1)):
        with pytest.raises(ValueError):
            set_champ(tmp_path, chemin, bad)
    assert f.read_text(encoding="utf-8") == before


def test_set_champ_front_pages(tmp_path):
    from editorium.reglages import set_champ
    (tmp_path / "config").mkdir()
    f = tmp_path / "config" / "publication.yaml"
    f.write_text("title: T\nauthor: A\n", encoding="utf-8")
    with pytest.raises(ValueError, match="front.legal"):  # exige la page de titre : refusé, fichier intact
        set_champ(tmp_path, "front.legal", True)
    set_champ(tmp_path, "front.title_page", True)
    set_champ(tmp_path, "front.legal", True)
    set_champ(tmp_path, "front.isbn", " 978-2: x ")
    assert yaml.safe_load(f.read_text(encoding="utf-8"))["front"] == {"title_page": True, "legal": True, "isbn": "978-2: x"}
    with pytest.raises(ValueError):  # retirer la page de titre alors que les mentions restent : refusé
        set_champ(tmp_path, "front.title_page", None)


def test_long_text_is_written_whole_and_flow_style_files_still_work(tmp_path):
    from editorium.reglages import set_champ
    (tmp_path / "config").mkdir()
    f = tmp_path / "config" / "publication.yaml"
    f.write_text("title: T\nauthor: A\n", encoding="utf-8")
    long = "© 2026 Les Éditions du Soleil. Tous droits réservés. Reproduction interdite sans autorisation écrite de l'éditeur, pour tous pays."
    set_champ(tmp_path, "front.copyright", long)
    assert yaml.safe_load(f.read_text(encoding="utf-8"))["front"]["copyright"] == long
    f.write_text("title: T\nauthor: A\nfront: {isbn: x}\n", encoding="utf-8")  # notation sur une ligne : fichier réécrit, texte long entier aussi
    set_champ(tmp_path, "front.publisher", long)
    set_champ(tmp_path, "front.isbn", "")
    assert yaml.safe_load(f.read_text(encoding="utf-8"))["front"] == {"publisher": long}


def test_compare_table_reads_each_chart_over_a_fresh_default():
    t = compare_table()
    assert t["compact"]["Interligne"] == "1,2" and t["compact"]["Titres de chapitre"] == "à gauche, sans empattement"
    assert t["compromis"]["Titres de chapitre"] == "centrés, avec empattement"  # rien d'hérité de la charte lue avant


def test_save_the_adjusted_style_under_a_name(tmp_path):
    """« Enregistrer comme charte » : charte du livre + ajustements (hors pages de début) dans USER_STYLES, livre passé sur elle,
    proposée aux autres livres ; nom d'une charte fournie refusé ; même nom remplacé seulement sur demande."""
    from editorium import build
    from editorium.reglages import save_style, styles
    pub = tmp_path / "livre"
    (pub / "config").mkdir(parents=True)
    (pub / "config" / "publication.yaml").write_text("title: Impérialisme\nstyle: compact\ntables:\n  size_scale: 0.75\nfront:\n  isbn: \"123\"\n",
                                                     encoding="utf-8")
    assert save_style(pub, "  Ma charte  Lénine ") == "ma-charte-lenine"
    f = build.USER_STYLES / "ma-charte-lenine.yaml"
    assert f.read_text(encoding="utf-8").startswith("# Ma charte Lénine : charte personnelle, d'après « Compact », ajustée sur « Impérialisme ».")
    assert (pub / "config" / "publication.yaml").read_text(encoding="utf-8") == "title: Impérialisme\nstyle: ma-charte-lenine\nfront:\n  isbn: \"123\"\n"
    cfg = build.load_config(pub)
    assert cfg["tables"]["size_scale"] == 0.75 and cfg["font"]["leading"] == 1.2 and "isbn" not in build._yaml(f).get("front", {})
    assert list(styles())[-1] == "ma-charte-lenine" and styles()["ma-charte-lenine"].startswith("Ma charte Lénine :")
    other = tmp_path / "autre"
    (other / "config").mkdir(parents=True)
    (other / "config" / "publication.yaml").write_text("style: ma-charte-lenine\n", encoding="utf-8")
    assert build.load_config(other)["tables"]["size_scale"] == 0.75
    with pytest.raises(ValueError, match="fournie avec Editorium"):
        save_style(pub, "Compact")
    with pytest.raises(ValueError, match="déjà une charte"):
        save_style(pub, "Ma charte Lénine")
    (pub / "config" / "publication.yaml").write_text("style: ma-charte-lenine\nfont:\n  size_pt: 10\n", encoding="utf-8")
    save_style(pub, "Ma charte Lénine", remplacer=True)   # mise à jour de sa propre charte
    assert build.load_config(other)["font"]["size_pt"] == 10 and build.load_config(other)["tables"]["size_scale"] == 0.75
    assert f.read_text(encoding="utf-8").startswith("# Ma charte Lénine : charte personnelle, d'après « Compact »")   # origine gardée


def test_prepare_writes_everything_or_nothing(tmp_path):
    from editorium.reglages import prepare
    (tmp_path / "config").mkdir()
    conf = tmp_path / "config" / "publication.yaml"
    conf.write_text("title: Mémoire\n", encoding="utf-8")
    prepare(tmp_path, {"charte": "memoire", "format": "210x297", "reliure": "spiral", "recto": True, "papier": "standard_90"})
    r = read(tmp_path)
    assert (r["charte"], r["format"], r["reliure"], r["recto"], r["papier"]) == ("memoire", "210x297", "spiral", True, "standard_90")
    prepare(tmp_path, {"charte": "defaut", "format": "148x210", "reliure": "perfect", "recto": True, "papier": "standard_80"})
    assert read(tmp_path)["recto"] is False  # recto seul : spirale ou sans reliure seulement
    before = conf.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="Reliure inconnue"):
        prepare(tmp_path, {"charte": "memoire", "format": "210x297", "reliure": "cousu", "papier": "standard_80"})
    assert conf.read_text(encoding="utf-8") == before
