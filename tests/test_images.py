"""Images : rendu LaTeX (figure seule dans son paragraphe, signe dans la ligne), préparation des fichiers pour LuaLaTeX, contrôles."""
import shutil

import pymupdf
import pytest
import yaml

from editorium.build import build, image_issues, prepare_images
from editorium.mdtex import french_quotes, md_to_tex

FIGS = {"placement": "here", "max_height": 0.6, "caption": "below", "files": {"originaux/a.jpg": {"file": "images/1-a.jpg", "w_cm": 2.16, "px": 255}}}


def test_lone_image_is_a_figure_and_others_stay_in_the_line():
    tex = md_to_tex('Avant.\n\n![Une *carte*](originaux/a.jpg "6,2 cm")\n\nTexte ![](originaux/a.jpg) et ![](absent.png).\n', figures=FIGS)
    assert r"\begin{minipage}{\linewidth}\centering \includegraphics[width=\figw{6.20cm},height=0.6\textheight" in tex  # largeur d'origine
    assert r"{\figcaptionstyle Une \emph{carte}\par}" in tex  # légende sous la figure
    assert r"Texte \raisebox{-.15em}{\includegraphics[width=2.16cm,height=2em" in tex  # taille naturelle, dans la ligne
    assert r"\fbox{\footnotesize image introuvable : absent.png}" in tex
    float_tex = md_to_tex("![x](originaux/a.jpg)\n", figures={**FIGS, "placement": "float", "caption": "none"})
    assert float_tex.startswith(r"\begin{figure}[tbp]") and "figcaptionstyle" not in float_tex
    assert md_to_tex("![x](originaux/a.jpg)\n").strip() == ""  # sans réglages d'images (ancien appel) : rien


def test_image_size_keeps_its_straight_quotes():
    assert french_quotes('![La "carte"](a.jpg "6,2 cm") et "ceci".') == '![La «carte»](a.jpg "6,2 cm") et «ceci».'


def test_images_are_prepared_for_lualatex_and_checked(tmp_path):
    src = tmp_path / "source" / "originaux"
    src.mkdir(parents=True)
    pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 600, 300), False).save(src / "photo-été.png")
    doc = pymupdf.open(); doc.new_page(width=144, height=72)  # dessin de 2 pouces (5,08 cm)
    (src / "plan.pdf").write_bytes(doc.tobytes())
    (src / "abime.png").write_bytes(b"pas une image")
    md = "![](originaux/photo-été.png)\n\n![](originaux/plan.pdf)\n\n![](originaux/abime.png)\n\n![](../config/x.png)\n"
    files = prepare_images(tmp_path, tmp_path / "out", [md], 300)
    photo = files["originaux/photo-été.png"]
    assert photo["file"] == "images/1-photo--t-.png" and (tmp_path / "out" / photo["file"]).is_file()  # nom sans accent pour LuaLaTeX
    assert round(photo["w_cm"], 2) == 5.08 and photo["px"] == 600  # 600 px à 300 points par pouce
    assert round(files["originaux/plan.pdf"]["w_cm"], 2) == 5.08 and files["originaux/plan.pdf"]["px"] is None
    assert "originaux/abime.png" not in files and "../config/x.png" not in files  # illisible, ou hors de source/
    issues = {i["code"]: i["message"] for i in image_issues([md, '![](originaux/photo-été.png "10 cm")'], files, 10.5, 300)}
    assert "originaux/abime.png" in issues["image_introuvable"] and "../config/x.png" in issues["image_introuvable"]
    assert issues["image_basse_resolution"].startswith("1 image(s) sous 300") and "(152)" in issues["image_basse_resolution"]  # 600 px sur 10 cm


@pytest.mark.skipif(not shutil.which("lualatex"), reason="lualatex absent")
def test_book_with_images_compiles(tmp_path):
    pub = tmp_path / "p"
    (pub / "source" / "originaux").mkdir(parents=True), (pub / "config").mkdir()
    (pub / "config" / "publication.yaml").write_text("title: T\nauthor: A\n", encoding="utf-8")
    pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 255, 197), False).save(pub / "source" / "originaux" / "couv.ppm")  # format que LuaLaTeX ne lit pas -> PNG (même code que le GIF)
    texte = "Un paragraphe de texte courant, assez long. " * 12
    (pub / "source" / "t.md").write_text(f'# Chapitre\n\n{texte}\n\n![Couverture de 1917](originaux/couv.ppm "6,2 cm")\n\n'
                                         f"Un signe ![](originaux/couv.ppm) dans la ligne. {texte}\n", encoding="utf-8")
    with pymupdf.open(build(pub)) as doc:
        page = next(p for p in doc if p.get_images())
        assert len(page.get_images()) >= 1 and "Couverture de 1917" in page.get_text()
    codes = {i["code"] for i in yaml.safe_load((pub / "output" / "controle.yaml").read_text(encoding="utf-8"))}
    assert "image_basse_resolution" in codes and "image_introuvable" not in codes  # 255 px sur 6,2 cm : 104 points par pouce
