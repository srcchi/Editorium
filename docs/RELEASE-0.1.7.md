Pré-version. Installateur Windows non signé : SmartScreen affichera un avertissement (« Informations complémentaires » > « Exécuter quand même »).

Retours d'essai de la 0.1.6.

- **Formats de livre seulement** : le format A4 et la charte « mémoire » sont retirés (les chartes sont pensées pour des formats de livre). Un livre réglé sur la charte « mémoire » doit repasser sur une autre charte dans `config/publication.yaml`.
- **Chartes renommées** : « Compromis » et « Aérée » perdent leur ancien nom entre parenthèses.
- **Panneau « Notes (N) »** en haut à droite : toutes les notes de bas de page détectées, avec un lien « Voir dans … » vers le paragraphe qui porte l'appel.
- **Même titre plusieurs fois** : la question explique ce qui se passe selon la réponse (ne rien changer, sur une page à part, petit titre centré).
- **Étapes renommées** : « Titres à confirmer » (titres dont le moteur doute) et « Titre, auteur, papier ».
- **Titres oubliés** : la ligne juste avant une citation (`>`) n'est plus proposée comme titre.
- **Plus rapide** : chaque clic recharge le livre deux fois plus vite ; une nouvelle composition du livre ne refait plus de passes inutiles (environ 4 fois plus rapide quand la table des matières n'a pas changé).
