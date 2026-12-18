# Guide d'Editorium

Editorium transforme un texte (traitement de texte, PDF, livre numérique) en livre prêt à imprimer : un PDF de l'intérieur, au
format de poche (A5 ou autre), et les mesures de la couverture. Tout se passe sur votre ordinateur : rien n'est envoyé sur Internet.

Le chemin, en bref : **créer un livre → charger le texte → répondre aux questions → choisir l'aspect → générer le PDF**.

Au premier lancement, une **visite guidée** suit ce chemin avec vous, bulle par bulle, de l'accueil au PDF : chaque bulle parle de l'écran
affiché. Pour la revoir : « Revoir la visite guidée » sur l'accueil, ou « ? » (Aide), puis « Visite guidée ».

## 1. Lancer Editorium

Double-cliquez sur **Editorium** (raccourci créé par l'installation, ou `Editorium.bat` dans le dossier portable). Une fenêtre noire
s'ouvre (le moteur : laissez-la ouverte), puis votre navigateur affiche Editorium. Pour quitter, fermez l'onglet puis la fenêtre noire.

La page d'accueil a deux onglets :

- **Atelier des livres** : vos livres. Au premier lancement, la liste est vide : « Essayer avec un livre d'exemple » ouvre
  un court livre déjà chargé, pour découvrir Editorium avec la visite guidée. « Ouvrir », « Changer le texte », « Retirer de la liste » (le dossier n'est pas effacé).
- **Atelier des chartes** : pour essayer les chartes (l'aspect du livre) sur un texte d'essai et créer la vôtre (voir § 8).

## 2. Créer un livre et charger son texte

En haut de la page d'accueil, **Nouveau livre** > « Choisir le fichier du texte » : **.odt** (LibreOffice), **.docx** (Word), .rtf, .txt,
.epub ou .pdf. Le chargement se fait en quatre étapes ; on peut le quitter, il reprendra au même endroit.

1. **Fichier** : Editorium le lit (quelques secondes, parfois plus pour un PDF).
2. **Titre et auteur** : proposés d'après le fichier, à confirmer ou à corriger. Dessous : ce qui a été trouvé, et ce qui n'a pas pu être repris.
3. **Table des matières** : dites si vos plus grands titres sont des parties ou des chapitres, répondez aux titres douteux, puis corrigez la
   liste si besoin : texte d'un titre, niveau, « Retirer », « ＋ » (ajouter avant), recherche d'un titre manquant.
4. **Mise en page** : format, reliure, papier et charte. Les valeurs proposées conviennent dans la plupart des cas.

Editorium annonce ensuite le nombre de vérifications à réaliser ; il reste affiché en haut de la page.

**Conseil, avant d'importer** : dans Word ou LibreOffice, appliquez les styles « Titre 1 », « Titre 2 »… aux titres et le style
« Citation » aux citations. Editorium les reconnaît alors sans erreur. Sans ces styles, il devine : les titres sont retrouvés, mais leur
niveau (partie, chapitre, section) est souvent à corriger.

Le fichier d'origine n'est jamais modifié : Editorium travaille sur sa propre copie, dans `Documents\Editorium\<titre du livre>` (`source` : le
texte ; `config` : réglages et réponses ; `output` : PDF et couverture ; `_sauvegardes` : versions précédentes). Rien n'est envoyé sur Internet.

## 3. Relire : répondre aux questions

Le livre s'ouvre sur la **relecture**. En haut, les étapes (Structure, Listes, Tableaux et formules, Titre, auteur,
papier…) ; à gauche, le plan du livre ; au centre, le texte ; à droite, des **bulles** : chacune pose une question sur un passage
(« Ce paragraphe est-il un titre ? », « Ce tableau est-il correct ? »…). Cliquez sur la réponse qui convient. « ? » dans une bulle
explique pourquoi la question est posée. **Rien ne change sans votre réponse.**

L'étape **Structure** est un écran à part : parties ou chapitres, titres à vérifier tous ensemble, liste de tous les titres.

Quand une étape est finie, **Étape suivante →**. Vous pouvez passer une étape sans répondre à tout et y revenir plus tard.

Corriger le texte vous-même :

- **Choisir un paragraphe** : un clic. **Plusieurs à la suite** : clic sur le premier, puis touche Maj enfoncée et clic sur le dernier. **Plusieurs séparés** : touche Ctrl enfoncée et clic sur chacun. Échap : ne plus rien choisir.
- **La barre du haut** agit sur les paragraphes choisis : changer le style (texte, citation, liste à puces ou numérotée, titre de tel niveau), **✎ Modifier**
  (ou double-clic), joindre au paragraphe suivant, ajouter un titre avant, supprimer, ⇤ ⇥ (niveau d'une liste).
- **Italique, gras, formule** : pendant la modification. **√ Formule** ouvre les signes à insérer (fraction, exposants, lettres grecques…).
- **Notes** : un clic sur un petit chiffre vert ouvre la note ; le bouton « Notes » les liste toutes.
- **Tableaux** : ✎ Modifier ouvre une grille, une case par champ ; « + Ligne », « + Colonne », ✕ pour retirer.
- **Rechercher et remplacer** : Ctrl+F (ou « Rechercher »), dans tout le livre.
- **Annuler** : ↶ (Ctrl+Z) ; **rétablir** : ↷ (Ctrl+Y). **Historique** liste toutes les modifications, chacune annulable.

Pour voir ce que donne le passage affiché : **Aperçu** (quelques secondes). Toute composition en cours peut s'arrêter : « Annuler la composition ».

## 4. Choisir l'aspect : étape « Mise en page »

- **Charte** : l'organisation de la page (place des titres, numéros, notes). Six chartes : Classique, Littéraire, Roman, Sobre, Repère,
  Moderne ; puis les vôtres.
- **L'essentiel**, juste en dessous : taille du texte, interligne, marges et blanc autour des titres, quatre choix chacun,
  puis les options (numéros, et, désactivés au départ : lettrine, ornement ⁂, notes dans la marge…). Tout marche avec toutes les chartes. Texte plus petit, interligne plus
  serré ou marges plus étroites : moins de pages. Après un premier PDF du livre, chaque choix indique « env. 212 p. » : un nombre approché,
  pour comparer ; le nombre exact vient du PDF.
- **Comparer des chartes** : cochez-en quelques-unes ; Editorium compose le livre entier avec chacune, donne leurs pages et les montre
  côte à côte : utile quand le nombre de pages compte (prix d'impression). Plus vous en cochez, plus c'est long.
- **Fascicule d'essai** : 8 pages du passage affiché par charte, à imprimer recto verso et plier, pour juger sur papier.
- **Ajuster** (⚙ Réglages) : changer pour ce livre seulement la taille du texte, l'interligne, les marges, les titres, les numéros des
  titres… « rétablir » remet la valeur de la charte. **Compter les pages** montre l'effet sur le nombre de pages.
- **Format et titres courants** (le titre rappelé en haut des pages), **pages de début** (faux-titre, page de titre, mentions
  légales, dédicace, épigraphe ; désactivées par défaut).

## 5. Générer le PDF : étape « PDF provisoire »

**Générer le PDF provisoire** compose le livre entier : d'une à quelques minutes, une barre montre l'avancement. C'est possible à tout
moment, même s'il reste des questions ; « Générer le PDF du livre », en haut à droite, fait la même chose.

Quand il est prêt, il s'affiche : « Télécharger le PDF » l'enregistre. Il est aussi dans le dossier du livre, sous `output/interieur.pdf`.

## 6. Étape « Finitions », puis le PDF final

Certains défauts ne se voient qu'une fois le livre composé : un titre trop long pour le haut des pages, par exemple. L'étape « Finitions »
les montre ; proposez une version courte du titre. Puis **Générer le PDF final** : c'est le fichier à donner à l'imprimeur.

Un petit blanc en bas d'une page est normal : il évite qu'une ligne d'un paragraphe se retrouve seule sur une page.

## 7. Couverture et impression

⚙ Réglages, onglet **Impression et couverture** : reliure (dos carré collé, agrafée, spirale), papier, épaisseur de la feuille
(demandez-la à l'imprimeur : l'épaisseur du dos en dépend ; sans elle, la valeur est estimée, sans garantie). **Calculer la
couverture** donne l'épaisseur du dos et un gabarit (SVG ou PDF) pour dessiner la couverture à la bonne taille. Editorium conseille
une autre reliure si le nombre de pages s'y prête mieux.

## 8. Atelier des chartes

Page d'accueil, onglet « Atelier des chartes » : « Essayer dans l'atelier » ouvre un texte d'essai avec la charte choisie. À gauche
les réglages (l'essentiel, puis « Réglages détaillés »), à droite l'aperçu, recomposé à chaque changement. **Enregistrer comme charte** la garde sous un nom : elle est ensuite
proposée pour tous vos livres. Les chartes fournies ne sont jamais modifiées ni supprimées ; une charte à vous se supprime
si aucun livre ne l'utilise.

## 9. Sauvegardes

Avant de modifier le texte ou les réglages, Editorium en garde une copie datée (au plus une toutes les 30 minutes, et toujours avant
« Tout remplacer »). Les 30 dernières sont gardées, dans le dossier `_sauvegardes` du livre.

Pour revenir à une copie : ⚙ Réglages, onglet **Texte du livre**, « Revenir à cette version ». L'état actuel est sauvegardé avant :
on peut donc revenir en arrière.

Pour une vraie sécurité, copiez aussi de temps en temps le dossier du livre ailleurs (clé USB, autre disque).

## 10. Où sont mes fichiers ?

Chaque livre est un dossier de `Documents\Editorium` :

- `source/` : le texte (fichier `.md`, lisible dans n'importe quel éditeur de texte) et les images ;
- `config/` : les réglages du livre et les réponses aux questions ;
- `output/` : les PDF produits ;
- `_sauvegardes/` : les sauvegardes automatiques.

Vos chartes sont dans `Documents\Editorium\Chartes`.

## 11. Un problème ?

« ? » (Aide, en haut à droite), puis **Signaler un problème** (le même bouton s'affiche à côté d'une erreur). Décrivez ce que vous faisiez ; des renseignements techniques sont joints
(version, système, dernières erreurs ; pas le texte de votre livre, et votre nom d'utilisateur est masqué). Ensuite :

- **Signaler sur GitHub** ouvre la page du projet, message déjà rempli (compte GitHub gratuit nécessaire ; le message est public) ;
- sans compte, **Copier le rapport**, puis collez-le (Ctrl+V) dans un mail à la personne qui vous a donné Editorium.
