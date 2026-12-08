Pré-version. Installateur Windows non signé : SmartScreen affichera un avertissement (« Informations complémentaires » > « Exécuter quand même »).

## Interface

- **Barre d'outils** : cliquez sur un paragraphe pour le choisir (Maj + clic : une série ; Ctrl + clic : en ajouter ou en retirer un ; Échap : aucun ; double-clic : modifier). La barre agit sur ce choix : Style, *I*, G, + Note, Modifier, Joindre, ＋ Titre, Supprimer.
- **Plusieurs paragraphes à la fois** : changer leur style, les joindre (s'ils se suivent) ou les supprimer, en une seule modification (un seul Ctrl + Z).
- **Bulles plus courtes** : la question et ses réponses ; l'explication derrière « ? », les choix rares derrière « Autres choix ».
- **Réglages en onglets** : Charte, Ajuster (un groupe à la fois, avec le nombre de réglages modifiés), Pages de début, Impression et couverture, Texte du livre.
- **Générer le PDF du livre** : bouton en haut à droite, avec une confirmation (la composition du livre entier prend du temps) ; « Aperçu » (le chapitre en cours) reste dans la barre.
- **Niveau d'une liste** : ⇥ fait passer les éléments choisis dans une liste intérieure, sous l'élément du dessus ; ⇤ les ressort d'un niveau (pour une liste dans une liste que l'import n'a pas vue).
- **Rechercher / remplacer** (bouton « Rechercher » ou Ctrl+F) : un mot ou une expression dans tout le livre et ses notes, de paragraphe en paragraphe ; « Remplacer ici » ou « Tout remplacer », annulable d'un Ctrl + Z.
- **Vos chartes** : « Enregistrer comme charte » garde la charte du livre et ses ajustements sous un nom, pour tous vos livres (`Documents\Editorium\Chartes`).

## Mise en page

- **Étape « Mise en page »** : après la relecture, le chemin vers le PDF final, point par point : charte (avec l'épreuve qui compose le livre avec chaque charte, côte à côte), format et titres courants, pages de début, PDF du livre, puis pages courtes, titres trop longs et couverture.
- **Format du livre** : liste des formats courants (de 11 x 18 cm à 17 x 24 cm) ou largeur et hauteur libres.
- **Titres courants** : titre du livre en haut des pages de gauche, chapitre à droite (réglable : auteur, section, petites capitales, numéro de page en haut). Un titre trop long pour la ligne fait l'objet d'une question (étape « Titres courants ») : on lui donne une forme courte.

- **Pages de début** : dédicace et épigraphe (citation en exergue), chacune sur sa page.
- **Marges proportionnelles au format** (option) : les marges de la charte, pensées pour l'A5, suivent la taille de la page.
- **Police Palatino** (TeX Gyre Pagella) au choix dans Réglages > Ajuster > Texte.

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

## Images

- Les images du texte sont composées : seule dans son paragraphe, une image devient une figure centrée avec sa légende dessous, à sa place dans le texte ; au milieu d'une ligne, elle reste dans la ligne (signes, petits dessins).
- À l'import (.odt, .docx, .rtf, .epub), les images deviennent des images du livre, à leur largeur dans le document d'origine. Avant, elles étaient remplacées par un repère.
- « Formule ou image manquante » : nouvelle réponse « Mettre l'image d'origine ».
- Le contrôle du PDF signale une image introuvable, ou de résolution insuffisante (moins de 300 points par pouce à sa taille dans le livre).
- Réglages > Ajuster > Images : place des figures, légende, hauteur maximale, seuil de résolution.

## Fiabilité et vitesse

- Interface plus rapide sur un livre longuement travaillé (un clic : 1,6 s -> 0,4 s mesuré avec 400 modifications dans l'historique).
- « Changer le texte » : l'ancien texte et ses réponses de relecture sont rangés ensemble dans `source/_anciens/<date heure>/` (un deuxième remplacement écrasait le premier texte rangé) ; la relecture du nouveau texte repart de zéro ; un fichier illisible est refusé sans toucher au livre.
- Une erreur imprévue affiche un message au lieu de figer la page.
- Le contrôle du PDF nomme les caractères absents de la police et signale les images et balises HTML du texte non reprises dans le livre.
