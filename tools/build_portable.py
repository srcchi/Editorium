"""Construit le dossier portable Windows `dist/Editorium-portable/` : Python embarqué + dépendances + LuaLaTeX réduit + le programme.

Tout est local (rien n'est publié). Seul réseau : le téléchargement, une fois, de Python « embeddable » depuis python.org (gardé dans
`dist/_cache`). Lancer depuis la racine du dépôt, avec le Python et le TeX Live qui servent au développement :
    python tools/build_portable.py [--zip]   (--zip : dist/Editorium-portable-<version>.zip, dossier Editorium-<version> dedans)
Le dossier obtenu se double-clique (`Editorium.bat`) sur un Windows 64 bits SANS Python ni TeX installés.
"""
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "Editorium-portable"
CACHE = ROOT / "dist" / "_cache"
DEPS = ["PyYAML", "markdown-it-py", "mdit-py-plugins"]  # pyproject.toml : dependencies (pymupdf à part, voir plus bas)
APP_DIRS = ["src", "styles", "profiles", "templates", "examples/texte-essai"]  # texte d'essai : atelier des chartes
APP_DOCS = ["README.md", "docs/GUIDE.md", "docs/UTILISATION.md", "docs/SETUP.md"]
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info", "output")

LAUNCHER = """@echo off
rem Editorium (portable) : double-clic. Rien n'est installe ; tout reste dans ce dossier.
set "ICI=%~dp0"
set "PATH=%ICI%tex\\bin\\windows;%PATH%"
set "TEXMFVAR=%ICI%tex\\texmf-var"
cd /d "%ICI%app"
echo Demarrage d'Editorium : le navigateur va s'ouvrir. La premiere fois, cela peut prendre une minute.
"%ICI%python\\python.exe" main.py interface
if errorlevel 1 pause
"""
HELLO = """Editorium (portable)

Double-cliquer sur Editorium.bat : la page s'ouvre dans le navigateur (liste des livres, dans Documents\\Editorium).
Aucune installation : ce dossier contient Python et LuaLaTeX. Il peut etre copie ou deplace (garder un emplacement ou
l'on peut ecrire : le premier lancement cree le cache des polices dans tex\\texmf-var).
Mode d'emploi : app\\docs\\UTILISATION.md. Tout reste sur l'ordinateur ; le texte d'un livre est le fichier source\\*.md.
"""


def embedded_python() -> Path:
    v = ".".join(map(str, sys.version_info[:3]))
    zipped = CACHE / f"python-{v}-embed-amd64.zip"
    if not zipped.is_file():
        CACHE.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(f"https://www.python.org/ftp/python/{v}/python-{v}-embed-amd64.zip", zipped)
    return zipped


def tex_root() -> Path:
    lua = shutil.which("lualatex")
    if not lua:
        raise SystemExit("lualatex introuvable : il faut un TeX Live pour le copier (docs/SETUP.md).")
    return Path(lua).resolve().parents[2]  # <racine>/bin/windows/lualatex.exe


def main() -> None:
    if sys.platform != "win32":
        raise SystemExit("Dossier portable Windows : à construire sous Windows.")
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    # 1. Python embarqué ; les chemins du programme et des dépendances sont dans python313._pth (mode isolé : ni PYTHONPATH ni dossier du script)
    with zipfile.ZipFile(embedded_python()) as z:
        z.extractall(OUT / "python")
    pth = next((OUT / "python").glob("python*._pth"))
    pth.write_text("\n".join([next((OUT / "python").glob("python*.zip")).name, ".", "..\\app\\src", "..\\site-packages", ""]), encoding="utf-8")
    # 2. dépendances : roues binaires de CE Python (même version mineure que l'embarqué)
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--target", str(OUT / "site-packages"), "--only-binary=:all:", *DEPS], check=True)
    # pymupdf SANS ses dépendances : les versions récentes tirent pymupdf4llm, pymupdf-layout, onnxruntime et numpy (200 Mo) que le programme n'utilise pas
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-deps", "--target", str(OUT / "site-packages"), "--only-binary=:all:", "pymupdf"], check=True)
    shutil.rmtree(OUT / "site-packages" / "pymupdf" / "layout", ignore_errors=True)  # 51 Mo de modèle de mise en page : inutile ici (essayé : build et import PDF sans lui)
    # 3. le programme (sans corpus, tests, maquette ni historique)
    app = OUT / "app"
    for d in APP_DIRS:
        shutil.copytree(ROOT / d, app / d, ignore=IGNORE)
    shutil.copy2(ROOT / "main.py", app / "main.py")
    for doc in APP_DOCS:
        (app / doc).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / doc, app / doc)
    # 4. LuaLaTeX : binaires, texmf-dist, formats ; ni tlpkg (installateur), ni cache des polices (propre au dossier, refait au 1er lancement)
    t, dest = tex_root(), OUT / "tex"
    shutil.copytree(t / "bin" / "windows", dest / "bin" / "windows")
    shutil.copytree(t / "texmf-dist", dest / "texmf-dist", ignore=shutil.ignore_patterns("doc", "source"))
    shutil.copytree(t / "texmf-var", dest / "texmf-var", ignore=shutil.ignore_patterns("luatex-cache"))
    for name in ("texmf-config", "texmf.cnf", "texmfcnf.lua"):
        if (t / name).is_dir():
            shutil.copytree(t / name, dest / name)
        elif (t / name).is_file():
            shutil.copy2(t / name, dest / name)
    (OUT / "Editorium.bat").write_text(LAUNCHER.replace("\n", "\r\n"), encoding="utf-8", newline="")
    (OUT / "LISEZMOI.txt").write_text(HELLO, encoding="utf-8")
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6
    print(f"{OUT} : {size:.0f} Mo")
    if "--zip" in sys.argv:  # dist/Editorium-portable-<version>.zip, qui s'extrait en un dossier Editorium-<version>
        version = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)[1]
        archive = ROOT / "dist" / f"Editorium-portable-{version}.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(OUT.rglob("*")):
                z.write(f, Path(f"Editorium-{version}") / f.relative_to(OUT))
        print(archive)


if __name__ == "__main__":
    main()
