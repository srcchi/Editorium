# Installation sur une nouvelle machine

Prérequis : Git, Python >= 3.10 (Windows, Linux ou macOS), Typst 0.15 ou plus récent (un seul fichier, installé hors Python).

```
git clone https://github.com/srcchi/Editorium.git
cd Editorium
# Option conda (Miniconda / Anaconda) :
conda create -n editorium python=3.12 -c conda-forge
conda activate editorium
# Option sans conda : python -m venv .venv, puis l'activer
#   (Windows : .venv\Scripts\activate ; Linux/macOS : source .venv/bin/activate)
pip install -e ".[dev]"
python main.py doctor     # vérifie Python et Typst
```

Typst : télécharger l'archive de la machine sur https://github.com/typst/typst/releases et mettre `typst` (`typst.exe` sous Windows) dans le dossier
`bin/` du dépôt (non versionné), ou l'installer autrement (`winget install Typst.Typst`, `brew install typst`, `cargo install typst-cli`) s'il est dans le PATH.
Les polices des chartes (Libertinus, TeX Gyre Pagella) sont dans `fonts/` : rien d'autre à installer.

Tests : `python -m pytest` (~35 s, en parallèle : `pytest-xdist`, installé par `pip install -e ".[dev]"` ; à relancer sur une machine installée avant le 2026-12-14, sinon « unrecognized arguments: -n »). Tout, corpus compris, avant une version : `python -m pytest -m ""` (quelques minutes). Sans conda activé, appeler directement `<env>/bin/python -m pytest`.

Règles de portabilité :
- Dépendances Python uniquement dans `pyproject.toml` ; l'environnement (conda `editorium` ou `.venv/`) est local à chaque machine (non versionné) et jetable.
- Aucun chemin absolu dans le dépôt ni dans les YAML ; le chemin d'une publication est passé en argument.
- Les fins de ligne sont normalisées en LF (`.gitattributes`).
- Seul Typst dépend de la machine. `python main.py doctor` vérifie Python et Typst.
