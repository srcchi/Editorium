# Editorium
Assistant à l'auto-édition : à partir d'un texte Markdown et d'une configuration YAML, produit un PDF intérieur A5 (LuaLaTeX) prêt pour l'imprimeur, calcule les dimensions de la couverture et fournit un gabarit de couverture (SVG/PDF).

**Statut : version 0.1.** Moteur complet (Markdown + YAML → PDF A5), relecture de la structure avant génération, et interface dans le navigateur (elle tourne sur votre ordinateur, rien n'est envoyé sur Internet). Mode d'emploi : `docs/UTILISATION.md`. Cadrage, feuille de route, décisions : `docs/`. Dans `docs/`, « V1 », « V2 », « V3 » sont des phases de travail (V1 moteur, V2 relecture, V3 interface), pas des numéros de version : la version du logiciel est 0.1.0.

## Installer
- **Windows, sans rien connaître à Python** : télécharger l'installateur `Editorium-Setup-<version>.exe` (ou le dossier portable `.zip`) dans les « Releases » du dépôt. Python et LuaLaTeX sont inclus. L'installateur n'est pas signé : Windows peut afficher un avertissement (« Informations complémentaires », puis « Exécuter quand même »).
- **Sinon** : Python >= 3.10 et TeX Live (LuaLaTeX), voir `docs/SETUP.md`.

## Lancer l'interface
```
python main.py interface            # liste de vos livres (dossier Documents/Editorium)
python main.py interface MonLivre/  # ouvre ce livre (dossier vide ou inexistant : nouveau livre)
```
Sous Windows, `Editorium.bat` fait la même chose d'un double-clic.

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
