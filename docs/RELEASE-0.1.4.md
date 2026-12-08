Pré-version. Installateur Windows non signé : SmartScreen affichera un avertissement (« Informations complémentaires » > « Exécuter quand même »).

## Interface

- **Barre d'outils** : cliquez sur un paragraphe pour le choisir (Maj + clic : une série ; Ctrl + clic : en ajouter ou en retirer un ; Échap : aucun ; double-clic : modifier). La barre agit sur ce choix : Style, *I*, G, + Note, Modifier, Joindre, ＋ Titre, Supprimer.
- **Plusieurs paragraphes à la fois** : changer leur style, les joindre (s'ils se suivent) ou les supprimer, en une seule modification (un seul Ctrl + Z).
- **Bulles plus courtes** : la question et ses réponses ; l'explication derrière « ? », les choix rares derrière « Autres choix ».
- **Réglages en onglets** : Charte, Ajuster (un groupe à la fois, avec le nombre de réglages modifiés), Pages de début, Impression et couverture, Texte du livre.
- **Vos chartes** : « Enregistrer comme charte » garde la charte du livre et ses ajustements sous un nom, pour tous vos livres (`Documents\Editorium\Chartes`).

## Tableaux

- Texte des tableaux à 0,8 fois le corps du texte (réglable).
- Retours à la ligne dans les cases réunis quand la phrase continue.
- En-tête réduit à 75 % quand ses mots ne tiennent pas dans la largeur de la page (réglable).
- Titre de tableau sur deux lignes : « Oui, avec la ligne du dessus », ou style « Titre du tableau » / « Joindre » vers le titre.
- Aperçu d'un chapitre : les tableaux ne dépassent plus à droite.
- Jonction de deux paragraphes : plus de double espace.
- Réglages : la fenêtre ne se ferme plus quand on choisit une valeur dans une liste (table des matières, en-tête des tableaux…).
- Plan du livre, « Changer le niveau ou la casse de titres » : case « Tous les titres » pour tout cocher ou tout décocher.
- Casse des titres : « Première lettre seule en majuscule » garde les noms propres (« Lénine ») et les sigles d'un titre qui a déjà des minuscules.

## Fiabilité et vitesse

- Interface plus rapide sur un livre longuement travaillé (un clic : 1,6 s -> 0,4 s mesuré avec 400 modifications dans l'historique).
- « Changer le texte » : l'ancien texte et ses réponses de relecture sont rangés ensemble dans `source/_anciens/<date heure>/` (un deuxième remplacement écrasait le premier texte rangé) ; la relecture du nouveau texte repart de zéro ; un fichier illisible est refusé sans toucher au livre.
- Une erreur imprévue affiche un message au lieu de figer la page.
- Le contrôle du PDF nomme les caractères absents de la police et signale les images et balises HTML du texte non reprises dans le livre.
