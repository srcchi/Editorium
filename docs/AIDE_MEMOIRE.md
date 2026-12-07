# Aide-mémoire (PowerShell, depuis `D:\Projet\Editorium`)

Environnement : sans rien activer, `.\.venv\Scripts\python.exe main.py …` (partout, aucun réglage Windows).
Raccourci pour la session : `Set-Alias editorium "D:\Projet\Editorium\.venv\Scripts\python.exe"` puis `editorium main.py …`.
Activation (`.\.venv\Scripts\Activate.ps1`) : refusée par Windows tant que `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` n'a pas été lancé une fois.
Les commandes ci-dessous s'écrivent `python main.py …` : remplacer `python` par l'un des deux appels ci-dessus.
Dans tout ce qui suit, `<livre>` = un dossier de publication, ex. `corpus\salaire-prix-profit`.

## Flux d'un nouveau texte
```
python main.py importer <livre>              # source\<fichier brut> -> source\<nom>.md (odt, docx, rtf, txt, epub, pdf)
python main.py revision <livre>              # rapport : erreurs d'abord, puis doutes ; chaque élément a un [identifiant]
python main.py numerotations <livre> --propose   # propose de vraies listes pour les « 1. 2. 3. » tapés à la main (output\*.propose.md)
python main.py build <livre>                 # PDF intérieur + dimensions de couverture (refusé tant que la relecture n'est pas terminée)
```

## Relecture : répondre aux éléments
| Je veux… | Commande |
|---|---|
| voir ce qui reste | `python main.py revision <livre>` |
| accepter un élément | `python main.py revision <livre> --accepter ID --motif "pourquoi"` |
| accepter plusieurs éléments | `python main.py revision <livre> --accepter ID1 ID2 ID3` |
| accepter toute une étape | `python main.py revision <livre> --accepter-etape listes` |
| générer quand même | `python main.py build <livre> --force` |

Étapes : `oeuvre`, `table_des_matieres`, `structure`, `listes`, `impression`.
Les acceptations sont écrites dans `<livre>\config\revision.yaml`. Corriger le texte ou la configuration fait disparaître l'élément.

Réponses qui s'écrivent dans `<livre>\config\publication.yaml` :
```yaml
top_level: part          # # = partie, ## = chapitre…   |   top_level: chapter : # = chapitre, ## = section…
printing:
  interior:
    caliper_mm: 0.10     # épaisseur réelle d'une feuille (valeur de l'imprimeur) ; absente = estimation signalée
```

## Autres commandes
```
python main.py doctor                                        # vérifie Python et LuaLaTeX
python main.py rubriques <livre> [--pages]                   # titres récurrents (« Lecture »…) : réponse et effet sur les pages
python main.py planche <livre> --chartes defaut,compact,compromis,aeree [--epreuve [--types "Corps de texte,Chapitre"]]
python main.py build <livre> --style compromis               # une charte (defaut | compact | compromis | aeree)
python -m pytest -q                                          # tous les tests (long : le corpus est compilé)
```
