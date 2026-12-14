# Installation sur une nouvelle machine

Prérequis : Git, Python >= 3.10 (Windows, Linux ou macOS), TeX Live (LuaLaTeX + Libertinus) installé hors Python.

```
git clone https://github.com/srcchi/Editorium.git
cd Editorium
# Option conda (Miniconda / Anaconda) :
conda create -n editorium python=3.12 -c conda-forge
conda activate editorium
# Option sans conda : python -m venv .venv, puis l'activer
#   (Windows : .venv\Scripts\activate ; Linux/macOS : source .venv/bin/activate)
pip install -e ".[dev]"
python main.py doctor     # vérifie Python et lualatex ; sinon ajouter TeX Live au PATH
```

TeX Live sous Linux (Debian/Ubuntu) : `sudo apt install texlive-luatex texlive-latex-extra texlive-lang-french texlive-fonts-extra`
(la police Libertinus vient de `texlive-fonts-extra` ; il n'existe pas de paquet `fonts-libertinus`). Version apt : TeX Live 2025, suffisante.
Sous Windows/macOS : installeur officiel (tug.org), puis `tlmgr install fontspec libertinus-fonts babel-french hyphen-french microtype csquotes fancyhdr geometry setspace titlesec xcolor lettrine marginfix tex-gyre` (`tex-gyre` : police Palatino, facultative ; sous Linux, dans `texlive-fonts-recommended`).

Tests : `python -m pytest` (~2 min, en parallèle : `pytest-xdist`, installé par `pip install -e ".[dev]"` ; à relancer sur une machine installée avant le 2026-12-14, sinon « unrecognized arguments: -n »). Tout, corpus compris, avant une version : `python -m pytest -m ""` (~10 min). Sans conda activé, appeler directement `<env>/bin/python -m pytest`.

Règles de portabilité :
- Dépendances Python uniquement dans `pyproject.toml` ; l'environnement (conda `editorium` ou `.venv/`) est local à chaque machine (non versionné) et jetable.
- Aucun chemin absolu dans le dépôt ni dans les YAML ; le chemin d'une publication est passé en argument.
- Les fins de ligne sont normalisées en LF (`.gitattributes`).
- Seuls TeX Live et le PATH dépendent de la machine. `python main.py doctor` vérifie Python et lualatex (la police n'est pas encore testée).
