# Editorium
Assistant à l'auto-édition : à partir d'un texte Markdown et d'une configuration YAML, produit un PDF intérieur A5 (LuaLaTeX) prêt pour l'imprimeur, calcule les dimensions de la couverture et fournit un gabarit de couverture (SVG/PDF).

**Statut : V1.0 terminée, V2.0 (relecture de la structure) en cours.** Mode d'emploi : `docs/UTILISATION.md`. Reprise de travail : `CLAUDE.md`. Cadrage, feuille de route, décisions : `docs/`.

## Prérequis
Python >= 3.10, LuaLaTeX (TeX Live) installé séparément. Voir `docs/SETUP.md`.

## Commandes
```
python main.py doctor                                   # vérifie l'environnement
python main.py revision chemin/vers/Publication/        # relecture : erreurs et doutes à résoudre ou accepter
python main.py build chemin/vers/Publication/           # PDF intérieur + couverture (bloqué tant que la relecture n'est pas terminée)
python main.py planche chemin/vers/Publication/ --chartes a,b --epreuve   # comparer des maquettes, épreuve à imprimer
python main.py rubriques|numerotations chemin/vers/Publication/            # titres récurrents, numéros tapés à la main
```

## Structure
- `src/editorium/` moteur · `styles/` chartes graphiques · `profiles/` profils d'impression · `templates/` gabarit LaTeX · `src/editorium/importers/` importeurs (odt, rtf, docx)
- `tests/` · `examples/` publication de démonstration · `docs/` cadrage, feuille de route, décisions, mode d'emploi

## Licence
Editorium est un logiciel libre, publié sous licence GNU Affero General Public License v3 ou ultérieure (voir `LICENSE`).

Ce dépôt ne contient que le logiciel : aucun texte de publication (hormis la démonstration de `examples/`). Les documents de `docs/` qui
parlent du « corpus » décrivent les textes de test de l'auteur, qui ne sont pas diffusés ici.
