"""Réglages du livre écrits dans config/publication.yaml par l'interface : une seule ligne change, le reste est gardé."""
import pytest
import yaml

from editorium.reglages import read, set_setting, set_yaml_value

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
    conf.write_text("title: Livre\n", encoding="utf-8")
    prepare(tmp_path, {"charte": "compact", "format": "170x240", "reliure": "spiral", "recto": True, "papier": "standard_90"})
    r = read(tmp_path)
    assert (r["charte"], r["format"], r["reliure"], r["recto"], r["papier"]) == ("compact", "170x240", "spiral", True, "standard_90")
    prepare(tmp_path, {"charte": "defaut", "format": "148x210", "reliure": "perfect", "recto": True, "papier": "standard_80"})
    assert read(tmp_path)["recto"] is False  # recto seul : spirale ou sans reliure seulement
    before = conf.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="Reliure inconnue"):
        prepare(tmp_path, {"charte": "compact", "format": "170x240", "reliure": "cousu", "papier": "standard_80"})
    assert conf.read_text(encoding="utf-8") == before


def _book(tmp_path, text):
    (tmp_path / "config").mkdir(exist_ok=True)
    f = tmp_path / "config" / "publication.yaml"
    f.write_text(text, encoding="utf-8")
    return f, lambda: {r["chemin"]: r for g in __import__("editorium.reglages", fromlist=["champs"]).champs(tmp_path) for r in g["champs"]}


def test_every_measure_works_with_every_base_style_and_resets(tmp_path):
    """« L'essentiel » : chaque choix s'applique à chacune des chartes proposées, se relit tel quel, et « rétablir » ne laisse rien dans le fichier."""
    from editorium.build import BASE_STYLES, load_config
    from editorium.reglages import LOTS, set_champ
    for style in BASE_STYLES:
        for chemin, choix in LOTS.items():
            for cle, _, _ in choix:
                f, rows = _book(tmp_path, f"title: T\nstyle: {style}\n")
                set_champ(tmp_path, chemin, cle)
                assert rows()[chemin]["valeur"] == cle, (style, chemin, cle)
                load_config(tmp_path)
                set_champ(tmp_path, chemin, "")
                assert f.read_text(encoding="utf-8") == f"title: T\nstyle: {style}\n", (style, chemin, cle)
    f, rows = _book(tmp_path, "title: T\nstyle: repere\n")
    assert rows()["mesure.blanc"]["valeur"] == "charte" and rows()["mesure.marges"]["valeur"] == "larges"  # valeur propre à la charte, hors des 4
    for bad in ("énormes", "1"):
        with pytest.raises(ValueError):
            set_champ(tmp_path, "mesure.marges", bad)
    with pytest.raises(ValueError):
        set_champ(tmp_path, "mesure.sans", 1)


def test_special_options_are_off_and_rebuild_the_hidden_styles(tmp_path):
    """Aucune charte proposée n'active lettrine, ornement ou notes en marge ; Classique + deux options = la charte Lettrine, retirée de la liste."""
    from editorium.build import BASE_STYLES, load_config, style_names
    from editorium.reglages import set_champ
    for style in BASE_STYLES:
        _book(tmp_path, f"title: T\nstyle: {style}\n")
        c = load_config(tmp_path)
        assert (c["opening"] != "lettrine", c["scene_break"], c["footnotes"]["place"]) == (True, "rule", "bottom"), style
    assert {"lettrine", "manchettes"} <= set(style_names()) - set(BASE_STYLES)  # encore là pour les livres qui les utilisent
    _book(tmp_path, "title: T\n")
    set_champ(tmp_path, "opening", "lettrine")
    set_champ(tmp_path, "scene_break", "⁂")
    same = load_config(tmp_path)
    _book(tmp_path, "title: T\nstyle: lettrine\n")
    assert {k: v for k, v in same.items() if k != "style"} == {k: v for k, v in load_config(tmp_path).items() if k != "style"}


def test_margins_follow_the_place_of_the_notes_and_the_style(tmp_path):
    from editorium.build import load_config
    from editorium.reglages import set_champ
    m = lambda: load_config(tmp_path)["margins_mm"]
    f, rows = _book(tmp_path, "title: T\n")
    set_champ(tmp_path, "mesure.marges", "etroites")
    set_champ(tmp_path, "footnotes.place", "margin")   # 10 mm : trop étroit pour des notes, la marge suit
    assert (m()["outer"], m()["inner"], m()["top"]) == (42, 16, 13) and rows()["mesure.marges"]["valeur"] == "etroites"
    set_champ(tmp_path, "footnotes.place", "bottom")
    assert (m()["outer"], m()["inner"]) == (10, "auto")
    set_champ(tmp_path, "footnotes.place", "")
    set_setting(tmp_path, "style", "manchettes")       # la charte met ses notes en marge : même règle, au lieu d'un refus
    assert m()["outer"] == 42 and rows()["mesure.marges"]["valeur"] == "etroites"
    set_setting(tmp_path, "style", "sobre")
    assert m()["outer"] == 10
    set_champ(tmp_path, "numbers.chapter.line", "margin")   # grand numéro dans la marge : 10 mm le couperait
    assert (m()["outer"], m()["inner"], rows()["mesure.marges"]["valeur"]) == (24, 17, "etroites")
    assert "élargie à 24 mm pour le numéro" in rows()["mesure.marges"]["libelle"]
    set_champ(tmp_path, "numbers.chapter.line", "")
    assert (m()["outer"], m()["inner"]) == (10, "auto")
    set_champ(tmp_path, "mesure.marges", "")
    assert yaml.safe_load(f.read_text(encoding="utf-8")) == {"title": "T", "style": "sobre"}


def test_approximate_page_counts_come_from_the_last_pdf(tmp_path):
    """« environ N pages » : rien sans PDF du livre ; avec, les réglages du PDF redonnent son nombre exact et plus serré = moins de pages."""
    from editorium.build import load_config
    from editorium.reglages import set_champ
    f, rows = _book(tmp_path, "title: T\n")
    assert "pages" not in rows()["mesure.taille"] and read(tmp_path)["pages"] is None
    out = tmp_path / "output"
    out.mkdir()
    (out / "build.yaml").write_text(yaml.safe_dump({"config": load_config(tmp_path)}), encoding="utf-8")
    (out / "couverture.yaml").write_text("pages: 232\n", encoding="utf-8")
    (out / "interieur.typ").write_text('#titre("chapter")[A]\n' * 13, encoding="utf-8")
    assert read(tmp_path)["pages"] == {"pdf": 232, "environ": 232} and rows()["mesure.taille"]["pages"]["11"] == 232
    for chemin in ("mesure.taille", "mesure.interligne", "mesure.blanc"):
        n = list(rows()[chemin]["pages"].values())
        assert n == sorted(n) and len(n) == 4, chemin
    m, fmt = rows()["mesure.marges"]["pages"], rows()["page.format"]["pages"]
    assert m["etroites"] < 232 < m["larges"] < m["anciennes"] and fmt["170x240"] < 232 < fmt["110x180"]
    set_champ(tmp_path, "mesure.taille", "10")
    assert 185 < read(tmp_path)["pages"]["environ"] < 210 and read(tmp_path)["pages"]["pdf"] == 232   # réel mesuré sur « Origine de la famille » : 198
    (out / "build.yaml").write_text("config: {font: {}}\n", encoding="utf-8")  # PDF d'une vieille version : pas d'estimation, pas d'erreur
    assert read(tmp_path)["pages"]["environ"] is None and rows()["mesure.taille"]["pages"] == {}


def test_old_density_and_heading_keys_are_replaced_and_saved(tmp_path):
    """Un livre d'avant (density, headings.align) garde son aspect ; le nouveau réglage les remplace ; une charte enregistrée les emporte."""
    from editorium import build
    from editorium.reglages import save_style, set_champ
    f, rows = _book(tmp_path, "title: T\ndensity: tight\nheadings:\n  align: left\n")
    assert rows()["mesure.interligne"]["valeur"] == "autre" and rows()["mesure.place"]["valeur"] == "left"
    before = build.load_config(tmp_path)
    save_style(tmp_path, "Essai ancien")
    after = build.load_config(tmp_path)
    assert after["font"]["leading"] == before["font"]["leading"] == 1.23 and after["headings"]["align"] == "left"
    set_champ(tmp_path, "mesure.interligne", "1.45")   # écrit même si c'est l'interligne du programme : la charte est resserrée
    save_style(tmp_path, "Essai ancien", remplacer=True)
    assert build.load_config(tmp_path)["font"]["leading"] == 1.45


def test_text_on_several_lines_keeps_the_file_readable():
    from editorium.reglages import set_yaml_value
    import yaml
    assert yaml.safe_load(set_yaml_value("title: T\n", ["front", "epigraph"], "un « é »\ndeux")) == {"title": "T", "front": {"epigraph": "un « é »\ndeux"}}
