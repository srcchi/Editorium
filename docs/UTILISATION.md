# Utilisation d'Editorium

Installation : voir `SETUP.md`. Vérification : `python main.py doctor`.

Pour l'interface, pas à pas et sans ligne de commande : `GUIDE.md` (aussi dans l'Aide, « Lire le guide complet »). Sauvegardes automatiques du livre dans `<livre>/_sauvegardes/` (Réglages > Texte du livre pour y revenir) ; « Signaler un problème » et « Visite guidée » (bulles pas à pas, montrée à la 1re ouverture d'un livre) dans l'Aide.

Commandes : `build` (génère), `revision` (relecture avant génération), `rubriques` et `numerotations` (choix et corrections détectés),
`planche` (comparer des maquettes, épreuve à imprimer), `doctor`. Flux conseillé pour un nouveau texte : importer
(`python main.py importer <dossier>` : .odt, .docx, .rtf, .txt, .epub, .pdf -> `source/<nom>.md`) -> `numerotations --propose` -> `revision` -> `build`.

Avant d'importer : un fichier pré-traité est bien mieux détecté. Dans Word ou LibreOffice, appliquer les styles « Titre 1, 2, 3… » aux titres et le style « Citation » aux citations, plutôt qu'une mise en forme à la main (gras, centré, retrait). Sans styles, le moteur devine les titres (retrouvés, mais leur niveau est souvent faux) et ne retrouve pas les citations sans guillemets.

Un .pdf s'importe aussi : notes de bas de page (sous le filet) et citations en petit corps retrouvées, titres d'après la table des
matières du PDF quand il en a une (sinon d'après la taille du texte), exposants gardés (mv²). Les tableaux d'un PDF ne sont pas
repris (leurs cases deviennent des lignes de texte) : l'import signale les pages où il y en a ; ceux des .odt, .docx, .rtf et .epub
sont repris. Une formule, une image ou une
équation qui ne peut pas devenir du texte laisse un repère `<!-- image ou équation absente -->` : la relecture (étape « Tableaux
et formules ») pose la question en montrant l'image d'origine, rangée dans `source/originaux/` (tous les formats sauf .txt ;
pas pour les images .wmf/.emf ni les équations natives de Word, signalées sans image). Une équation native de Word arrive à sa place
avec son texte (`{a+b//2}`, `x²`, `√(x)`), proposé dans le champ de la question : à vérifier, puis « Insérer ».

**Fraction à barre** : `{a//b}` dans le texte imprime a au-dessus de b, avec une barre ; `{1//{a//b}}` pour une fraction dans une fraction.
Dans l'interface : bouton « a sur b » de la barre du haut (pendant une modification) ou des signes de la bulle « Formule ou image manquante ».
Pas de fraction en exposant (puissance ½).

## Une publication = un dossier
```
MaPublication/
  source/texte.md          # le texte en Markdown (tous les source/*.md, par ordre alphabétique)
  config/publication.yaml  # titre, auteur, réglages (tout est facultatif sauf si on veut changer un défaut)
  output/                  # produit par le moteur (ignoré par Git)
```
Markdown : `#` chapitre, `##` section, `###` sous-section (ou `#` partie, `##` chapitre… avec `top_level: part`) ; *italique*, **gras**, citations `>`, listes.
**Citations** : blocs `>` ; rendues en italique, avec un retrait réduit des deux côtés, de l'espace avant et après, et des
guillemets français ajoutés si absents (réglages `quotes:` : `indent_mm`, `italic`, `guillemets: auto|never`, `space_pt`).
Un mot en `*emphase*` dans une citation s'affiche droit (convention typographique).
**Énumérations** : listes Markdown (`- puce`, `1. un`, `1) un`) ; pour d'autres étiquettes, une directive juste avant la liste :
`<!-- liste: a) -->` (types `1 a A i I`, délimiteur `.` ou `)`), puis les éléments écrits `1. …`. Retrait, espacement et puce :
`lists:` (`indent_mm`, `label_sep_mm`, `item_gap_pt`, `space_pt`, `bullet`).
**Rubriques récurrentes** (« Lecture(s) », « Questions de contrôle »… : un même titre répété) : leur mise en page est un choix.
`python main.py rubriques chemin/MaPublication [--pages] [--titres "Lecture,…"]` les liste, avec leur réponse actuelle, et avec
`--pages` donne le nombre de pages du livre pour chaque réponse. La réponse se donne dans `publication.yaml` :
```yaml
rubrics:
  Lecture: page            # section = titre ordinaire | page = bloc isolé sur sa page (saut avant ET après), petit titre centré | inline = petit titre à la suite
  Conclusion: section
```
Sans réponse, le titre est ordinaire et le contrôle qualité signale `rubrique_a_confirmer`. Le titre de rubrique se règle par
`headings.levels.rubric` (défaut : sans empattement, 0,95x, centré, gras).
**Numérotations tapées à la main** (« 1.  Quelle… », « a) Une lutte… », « II. … » écrits comme du texte) :
`python main.py numerotations chemin/MaPublication [--propose]` les détecte, erreurs d'abord. Une suite n'est crédible que si elle
commence à 1 (ou a, A, I) et progresse sans saut ; « I. Kant » ou « 1914. La guerre » isolés sont ignorés. `--propose` écrit
`output/<fichier>.propose.md` (suites converties en vraies listes, avec la directive `<!-- liste: a) -->` si besoin) sans toucher
`source/` : relire la différence, puis remplacer le fichier. Les titres numérotés sont signalés, jamais convertis. Une suite
qui saute ou répète un numéro n'est pas convertie ; le contrôle qualité la signale (`numerotation_incoherente`).
**Table des matières** : `toc: {position: start, depth: chapter, title: Sommaire}` dans `publication.yaml` (défaut : `start`, en début
d'ouvrage après les pages de début ; `end` : en fin d'ouvrage ; `none` : aucune ; aussi dans l'interface, « Ajuster la charte >
Table des matières »). Elle est générée par le moteur sur une page de droite, avec points de conduite et numéros de page exacts (le livre est
compilé deux fois). `depth` : `chapter` (parties et chapitres), `section`, `subsection`. Les rubriques (« Lecture »…) n'y figurent pas.
Elle ajoute quelques pages (le livre reste pair, la tranche et la marge intérieure en tiennent compte). Une « Table des matières »
déjà écrite dans le texte est signalée par la relecture (`table_presente`) : la retirer pour éviter un doublon.
**Notes de bas de page** : `[^1]` dans le texte, et `[^1]: texte de la note` en fin de fichier (les étiquettes peuvent
être des nombres ou des mots ; la numérotation imprimée est automatique et recommence à chaque chapitre).
Page de partie (`top_level: part`) : titre centré au milieu exact de la page de droite, sans folio, suivi d'une page blanche ; taille : `headings.part_scale`.
Corps de la note réglable (`footnotes.size_scale`). Limite : pas de note dans un titre.
**Tableaux** (`tables:` de la charte, aussi dans « Ajuster la charte > Tableaux ») : `width: natural` (un petit tableau garde sa largeur
et il est centré ; `full` : toujours toute la largeur), `numbers_right: true` (colonnes de chiffres à droite, en-têtes centrés),
`header: harmonized` (en-tête en gras droit, majuscule initiale ; `original` : tel que dans le fichier ; pour un seul tableau :
`<!-- tableau: en-tête d'origine -->` avant lui). Un paragraphe précédé de `<!-- titre du tableau -->` est le titre du tableau qui
suit : première ligne du tableau, centrée, en gras, répétée en haut de chaque page du tableau.
Corps des tableaux : `size_scale: 0.8` (× corps du texte). Tableau trop large pour la page (ses mots les plus longs ne tiennent pas
côte à côte, ex. 9 colonnes en A5) : son en-tête seul passe à `head_scale: 0.75` (× corps du tableau), pour éviter les mots coupés ;
`1` : jamais réduit. Un retour à la ligne dans une case (`<br>`) devient une espace quand la phrase
continue (suite en minuscule ou entre parenthèses, après une virgule) ; il est gardé entre deux noms, deux chiffres ou devant un nombre.
**Bas de page** : une page raccourcie pour ne pas laisser une ligne isolée (veuve ou orpheline) garde le blanc en bas
(`ragged_bottom: true`) ; `false` : l'espace est réparti entre les paragraphes de la page.

## Compiler
```
python main.py build chemin/MaPublication [--style NOM] [--profile NOM] [--force]
```
**Relecture avant génération** : `build` refuse de produire le PDF tant que la relecture n'est pas terminée (`--force` pour passer
outre). `python main.py revision chemin/MaPublication` affiche d'abord les ERREURS détectées (sauts de niveau, suites de numéros
incohérentes, titre absent, même titre à des niveaux différents), puis les DOUTES par étape de l'entonnoir : œuvre, table des
matières, structure (rubriques, titres trop longs), puces et numérotations. Chaque élément a un identifiant entre crochets.
Deux façons de le résoudre : le corriger dans le texte ou la configuration (il disparaît au prochain passage), ou l'ACCEPTER
explicitement : `python main.py revision <dossier> --accepter ID [ID…] --motif "voulu"` ou `--accepter-etape structure`
(écrit `config/revision.yaml`, à versionner avec le livre). Rien n'est jamais corrigé en silence.

La même relecture s'ouvre dans le navigateur : `python main.py interface chemin/MaPublication` (serveur local, sans internet ;
Ctrl+C pour l'arrêter). Plan du livre, texte section par section, points en bulles, par étapes : Structure (écran à part : parties ou
chapitres, titres à vérifier tous ensemble, liste modifiable de tous les titres), Listes, Tableaux et formules (dont « Titre du tableau ? » ; une ligne déjà demandée dans « Structure », où « Titre du tableau » est proposé, ne l'est pas une seconde fois), Titre, auteur, papier,
Finitions (après la génération du PDF du livre : titres trop longs pour le haut des pages ; ils ne bloquent pas la
génération). Chaque paragraphe se modifie (✎), change de style (texte, citation, liste à puces ou numérotée, titre, titre du tableau voisin), se joint au
suivant, se supprime, ou reçoit un titre avant lui (« ＋ Titre avant »). Le plan change le niveau ou la casse de plusieurs titres (« Première lettre seule en majuscule » : un titre tout en majuscules passe en minuscules, noms propres compris ; un titre qui a déjà des minuscules garde ses majuscules, « Lénine », « URSS »). « Rechercher » (ou Ctrl+F ; Ctrl+F une seconde fois : la recherche du navigateur) cherche un texte exact, majuscules comprises, dans tout le livre et ses notes, de paragraphe en paragraphe (Entrée, Maj+Entrée) ; « Remplacer ici » (le paragraphe surligné) ou « Tout remplacer », en une modification annulable (Ctrl+Z) ; appels de note et indications `<!-- … -->` ne sont jamais touchés, un mot à cheval sur de l'italique n'est pas trouvé. Chaque réponse s'applique
au texte (`source/*.md`) ou à `config/publication.yaml` et reste annulable seule (« Annuler » après la décision, ou un
autre choix dans la bulle) ; elle est gardée sous `decisions:` dans `config/revision.yaml`. « J'ai relu » marque une section.

Résultats dans `output/` :

| Fichier | Contenu |
|---|---|
| `interieur.pdf` | PDF intérieur A5, prêt à imprimer |
| `couverture.yaml` | pages, tranche, dimensions de la couverture déployée, avertissements |
| `couverture.svg` / `.pdf` | gabarit de couverture (fond perdu, sécurité, plis, traits de coupe) |
| `controle.yaml` | résultat du contrôle qualité |
| `build.yaml` | configuration finale utilisée |
| `interieur.typ`, `modele.typ`, `reglages.json`, `interieur.log` | ce que Typst compose (texte, gabarit, réglages) et ses messages |

## Comparer des maquettes (planche d'essai)
```
python main.py planche chemin/MaPublication [--chartes defaut,compact,macharte]
```
Compile le livre avec chaque charte (toutes celles de `styles/` si `--chartes` est omis) et produit
`output/planche/planche.pdf` : une ligne par charte, une colonne par type de page (première page de chaque niveau de titre,
puis une page de corps de texte), plus un PDF complet par charte. Une charte qui ne compile pas (police inconnue…) est signalée,
les autres continuent. **Épreuve à imprimer** : `python main.py planche <dossier> --chartes a,b,c --epreuve [--types "Corps de texte,Chapitre"]` écrit aussi
`output/planche/epreuve.pdf` : pour chaque type de page, la DOUBLE PAGE (verso à gauche, recto à droite) de chaque charte, à taille
réelle, avec une légende discrète en haut et des repères du dos. Pour un livre A5, chaque feuille mesure 296 x 210 mm : imprimer
en A4 paysage, à 100 % (« taille réelle », jamais « ajuster à la page »), puis plier au milieu pour juger la marge de reliure et
le rythme du texte. À type de page égal, les chartes sont à la suite pour être comparées ; le corps de texte est pris sur le même
passage dans chaque charte. Types : Partie (si `top_level: part`), Chapitre, Section, Sous-section, Corps de texte.

**Fascicule d'essai** (interface : Réglages > Charte, ou étape « Mise en page ») : distinct du comptage des pages, qui compose le
livre entier avec chaque charte. Le fascicule compose seulement 8 pages du passage affiché (et de la suite), avec chaque charte cochée,
et les met en cahier dans `output/fascicule/fascicule.pdf` : 2 feuilles A4 paysage par charte (A3 si le format du livre est plus grand
que l'A5), à imprimer recto verso, retournement sur le bord court, à taille réelle, puis plier au milieu et emboîter : les pages se
suivent comme dans le livre. Un format plus petit que l'A5 a ses traits de coupe et de pli, et une règle de 100 mm pour vérifier que
l'imprimante n'a pas réduit. La page de titre de l'aperçu est sautée : le fascicule commence au passage choisi.

Pour tester une idée : copier une charte en `styles/test1.yaml`, y changer `headings.levels`,
`paragraph.indent_mm`, `font.size_pt`…, puis relancer la planche (~4 s par charte pour un livre de 200 pages).

## Réglages (`config/publication.yaml`)
Ordre de priorité : `styles/defaut.yaml` < charte (`style:`) < `publication.yaml`. Exemple :
```yaml
title: Mon livre
author: Moi
style: compact        # defaut | litteraire | moderne | sobre | compact | aeree | canon | brochure | poche | roman | lettrine | repere | manchettes | une charte à vous dans styles/
profile: cahiers      # profil d'impression (profiles/<nom>.yaml)
numbering: sections   # none | chapters | sections | subsections : titres numérotés par Editorium
numbers:              # forme des numéros ; les intertitres repartent à 1 à chaque chapitre
  chapter: {style: Roman, label: "Chapitre {n}", line: own}  # arabic | Roman | roman | Alph | alph ; {n} = le numéro ; own = seul au-dessus du titre
  section: {style: arabic, label: "{n}."}
  typed: hide         # numéros tapés dans les titres : keep (gardés) | hide (remplacés par ceux de la charte ; un titre sans
                      # numéro tapé, comme une préface, reste alors sans numéro). Question « Numéros des titres en double » à la relecture.
top_level: part       # chapter (défaut : # = chapitre) | part (# = partie, ## = chapitre, ### = section…)
chapter_start: right  # right (page impaire) | any
margins_mm: {inner: 22, outer: 15}
printing:
  binding: perfect    # perfect (dos carré collé) | saddle (agrafé) | spiral (spirale, anneaux) | none (feuilles, impression maison)
  recto_only: false   # true (spiral ou none seulement) : recto seul, une feuille par page, pas de page blanche ajoutée
  interior: {paper: standard_90, caliper_mm: 0.105}
```
**Reliures** : seul le dos carré collé a une tranche (couverture 1re + dos + 4e, marge intérieure `auto` selon l'épaisseur). Agrafé :
pages par multiple de 4, marge intérieure `auto` = extérieure + 2 mm (12 mm au moins). Spirale :
marge intérieure `auto` de 20 mm au moins, 1re et 4e de couverture séparées. Sans reliure : marge intérieure `auto` = extérieure, pas
de couverture. Ces valeurs sont dans `profiles/defaut.yaml` (`printing.bindings`) ; les réglages `printing:` du livre passent après.
**Conseil de reliure** : d'après le nombre de pages du PDF, un dos carré collé de moins de 40 pages fait proposer l'agrafé, un agrafé de plus de 64 pages le dos carré collé (avertissement de `build`, et bouton « Passer en … » dans Réglages > Impression et couverture). Seuils : `printing.bindings.perfect.min_pages`, `printing.bindings.saddle.max_pages`.
**Largeur des colonnes d'un tableau** : reprise du document d'origine (.odt, .docx) par l'indication `<!-- tableau: largeurs 30/70 -->` avant le tableau ; sans elle, chaque colonne prend la place de son contenu. Réponse « Colonnes de même largeur » dans la question « Ce tableau est-il correct ? ».
**Début de chapitre et changement de scène** : `opening: none | smallcaps | lettrine` (premier mot du premier paragraphe de chaque
chapitre : tel quel, en petites capitales, ou avec une grande initiale) ; `scene_break: rule | blank | <texte>` (ce que devient `***` dans le
texte : un filet, un blanc, ou ce texte centré, par exemple `"* * *"`). Les titres et la table des matières ne coupent jamais un mot en fin de ligne.

**Dans la marge** : `numbers: {chapter: {line: margin}}` met le numéro du chapitre dans la marge extérieure ; `footnotes: {place: margin}` y met les
notes d'au plus `margin_max_chars` signes (240). Restent en bas de page : les notes plus longues et celles d'un titre ou d'un tableau. Il faut une marge
extérieure d'au moins 30 mm (`margins_mm.outer`), sinon le réglage est refusé. Les notes gardent une seule numérotation.

**Typographie par niveau** (pour comparer des maquettes) : `headings.levels.<niveau>` avec `part`, `chapter`, `section`,
`subsection`, `subsubsection` ; chacun accepte `family` (`serif`, `sans` ou le nom d'une police installée, ex.
`"Libertinus Sans"`), `scale` (taille / corps), `align` (`left`, `center`, `right`, `justify`), `bold`, `italic`. Seuls les
réglages donnés changent, le reste garde le défaut. `paragraph.indent_mm` règle l'alinéa (défaut : 5 mm).
```yaml
paragraph: {indent_mm: 5}
headings:
  levels:
    chapter: {family: sans, align: center, scale: 1.8}
    section: {family: "Libertinus Sans", align: left, scale: 1.2}
```
(`h1_scale`, `h2_scale`, `part_scale` restent les tailles de base du chapitre, de la section et de la partie.)

Plan du livre > « Changer le niveau de plusieurs titres » : cocher des titres (Maj + clic pour une série ; la case « Tous les titres », au-dessus, les coche ou les décoche tous), choisir le niveau, « Appliquer » ; la flèche ↶ en haut à droite (Ctrl+Z) les rétablit ensemble, ↷ (Ctrl+Y) refait. Aide (« ? ») et « ⚙ Réglages » sont aussi en haut à droite. Liste des livres : « Changer le texte » remplace le texte d'un livre (l'ancien texte, son fichier, ses images d'origine et ses réponses de relecture sont rangés ensemble dans `source/_anciens/<date heure>/` ; la relecture repart de zéro ; un fichier illisible est refusé sans toucher au livre), « Retirer de la liste » range son dossier dans `_corbeille/`.
Barre d'outils, listes : ⇥ fait passer le ou les éléments de liste choisis dans une liste intérieure, sous l'élément de même niveau juste au-dessus (dans le texte : un retrait de la largeur de son numéro, indication `<!-- liste: … -->` comprise) ; ⇤ les remonte d'un niveau. « Générer le PDF du livre » (en haut à droite, après confirmation) compose le livre entier ; « Aperçu » ne compose que la section en cours.
Dans l'interface, « ⚙ Réglages » > onglet « Ajuster » modifie les plus courants (corps, interligne, alinéa, marges, titres, citations) sans écrire le YAML.
Pages de début (facultatives, `front:` dans publication.yaml ou panneau « Pages de début ») : `half_title` (faux-titre + verso blanc), `title_page` (page de titre + verso), `legal` (mentions légales au verso, exige `title_page`), puis `subtitle`, `translator`, `publisher`, `copyright`, `isbn`, `legal_deposit`, `printer` (textes écrits tels quels) ; `dedication` (dédicace) et `epigraph` + `epigraph_author` (épigraphe, citation en exergue) : chacune sur une page de droite, verso blanc, après la page de titre.

Marges proportionnelles au format : `margins_follow_format: true` (défaut `false`) ; les marges de la charte sont alors celles de l'A5, multipliées par largeur / 148 (extérieure, intérieure fixée) et hauteur / 210 (haut, bas), jamais sous `quality.min_outer_mm` (10 mm). Politzer en 12 x 19 : 340 pages au lieu de 362.

Police Palatino : `font: {main: TeX Gyre Pagella}` (Réglages > Ajuster > Texte) ; plus large que Libertinus à corps égal (Politzer : 278 pages au lieu de 258). Fournie dans `fonts/` (docs/SETUP.md).
La liste complète des réglages et leurs valeurs permises : `styles/defaut.yaml` et `profiles/defaut.yaml`.
Une clé inconnue ou une valeur invalide arrête le build avec un message clair.

**Charte par défaut** (`styles/defaut.yaml`) : A5, corps 11 pt, interligne 1,45, alinéa 5 mm, justifié, marges 13 mm extérieure / 18 haut / 20 bas /
intérieure `auto`, chapitres centrés, sections en sans empattement. Les 6 chartes proposées (organisations de page, toutes justifiées) : `defaut` (Classique), `litteraire` (« Chapitre I » au-dessus du titre, intertitres « 1. » centrés), `roman`, `sobre` (tout à gauche, chapitres et intertitres numérotés, chapitre sur la page suivante), `repere`, `moderne` (« 1. » seul à droite, intertitres « A. », numéro de page en haut). Lettrine, séparateur « ⁂ » et notes dans la marge sont désactivés au départ : à activer dans « L'essentiel », avec n'importe quelle charte. **« L'essentiel »** (interface) : 4 mesures à 4 choix, valables avec toutes : taille (10, 10,5, 11, 12 pt), interligne (1,2, 1,35, 1,45, 1,55), marges (étroites, normales, larges, livre ancien), blanc des titres (serré, moyen, normal, grand), puis les options. Des notes ou le grand numéro dans la marge l'élargissent (42 ou 24 mm en A5) ; elle reprend sa largeur ensuite. `density: tight | normal | airy` (interligne × 0,85 | × 1 | × 1,08) reste lu dans les livres qui l'ont, mais n'est plus dans l'interface. Détail des autres chartes ; `lettrine`, `manchettes`, `compact`, `aeree`, `canon`, `brochure` et `poche` ne sont plus proposées dans l'interface mais restent utilisables (`style: compact`) : `compact` (1,2 ; 4 mm), `aeree` (1,55 ; 5 mm), `canon` (marges anciennes 2 : 3 : 4 : 6, grand blanc en bas), `brochure` (10,5 pt, titres gras à gauche numérotés, sans titres courants), `poche` (format 11 x 18 cm, 10 pt), `roman` (pour la fiction : sans numéro, premier mot en petites capitales, table des matières à la fin), `lettrine` (grande initiale sur deux lignes au début du chapitre ; paquet TeX `lettrine`), `repere` (numéro du chapitre, grand, dans la marge extérieure), `manchettes` (notes courtes dans la marge, en face du texte ; corps 10 pt ; paquet TeX `marginfix`) ; elles ne surchargent que ce qui change. Le format d'une charte (Poche) ne s'applique que si le livre n'a pas choisi le sien. « Comparer les chartes » compose chacune au format du livre (le format est celui du livre, la charte n'en change que l'allure).
**Chartes** : copier `styles/compact.yaml` en `styles/macharte.yaml`, ne garder que ce qui change, puis `style: macharte`.
**Vos chartes** (interface : « ⚙ Réglages » > onglet « Ajuster » > « Enregistrer comme charte ») : la charte du livre et ses
ajustements (sauf les pages de début, propres au livre) sont enregistrés sous un nom dans `Documents/Editorium/Chartes/<nom>.yaml`, hors du
programme (gardés d'une version à l'autre), et proposés pour tous les livres, en ligne de commande aussi (`--style <nom>`). Le livre passe sur
cette charte. Le même nom met à jour la charte (après confirmation). Pour en supprimer une : effacer son fichier (aucun livre ne doit
plus l'utiliser).
**Profils d'impression** : même principe dans `profiles/` (`page_multiple`, fonds perdus, marge de sécurité, papier).

## Format et titres courants

Format : `page: {width_mm: 148, height_mm: 210}` (A5 par défaut). Dans l'interface : étape « Mise en page » ou Réglages > Ajuster > Page,
liste des formats courants en France (11 x 18 poche, 13 x 20, 13,5 x 21,5, 14 x 20,5, 14,8 x 21, 15 x 23, 17 x 24) ou largeur et hauteur
à la main. Les marges restent en millimètres : un format plus petit donne plus de pages (Politzer : 258 p. en A5, 362 en 12 x 19, 206 en 17 x 24).

Titres courants (`running_heads:`), par défaut : titre du livre en haut des pages de gauche, titre du chapitre à droite, en italique,
numéro de page en bas au centre. Ni sur l'ouverture d'un chapitre, ni sur les pages blanches ; le point final d'un titre est retiré.
`left: none|title|author|chapter`, `right: none|chapter|section` (section en cours, sinon le chapitre), `style: italic|smallcaps|upright`,
`size_scale`, `folio: bottom|head` (en haut, côté extérieur ; reste en bas à l'ouverture d'un chapitre), `gap_mm`.
Un titre trop long pour la ligne n'est pas imprimé ; après le PDF du livre, l'étape « Titres courants » de la relecture demande une forme
courte, gardée dans `running_heads: {short: {"Titre long": "Titre court"}}` (le titre et la table des matières ne changent pas).

## Étape « Mise en page » (interface)

Après la relecture, trois étapes : « Mise en page » (charte, avec l'épreuve des chartes ; l'essentiel ; pages de début) ; « PDF provisoire »
(le livre entier composé une première fois, puis la couverture : dos, gabarit SVG et PDF) ; « Finitions » (ce que seul le PDF révèle : titres
trop longs pour le haut des pages). Les finitions réglées, on refait le PDF : c'est le PDF final.

## Modifier un tableau (interface)
« ✎ Modifier » (ou double-clic) sur un tableau ouvre une grille : une case = un champ (Tab : case suivante ; un retour à la ligne dans une case = `<br>`), « + Ligne », « + Colonne », ✕ pour retirer une ligne ou une colonne ; l'en-tête est en gras ; une case fusionnée s'affiche en une seule case large (on ne crée pas de fusion ici). « Enregistrer » réécrit le tableau Markdown (un Ctrl+Z défait tout) ; « Modifier le texte brut » donne le Markdown.

## Atelier des chartes (interface)

Page d'accueil, onglet « Atelier des chartes » (l'autre onglet, « Atelier des livres », est la liste des livres) : chaque charte a un bouton « Essayer dans l'atelier », « Reprendre l'atelier » rouvre la dernière séance. Le texte d'essai (`examples/texte-essai` : *Manifeste du parti communiste*, traduction de
Laura Lafargue, 1897, libre de droits ; notes et annexe ajoutées pour l'essai : citation longue, tableau, image, listes à plusieurs
niveaux) s'ouvre comme un livre, sur l'étape « Charte et mise en page ». On y choisit une charte, on l'ajuste (Réglages > Ajuster), on
regarde l'aperçu ou le PDF, puis « Enregistrer comme nouvelle charte » (rangée dans `Documents/Editorium/Chartes/`, proposée ensuite à
tous les livres). Les chartes fournies ne sont jamais modifiées : on les copie sous un autre nom. Le texte d'essai est copié une fois dans
`Documents/Editorium/_atelier/` (hors de la liste des livres) ; ses réglages y restent d'une séance à l'autre.

## Images
Une image s'écrit `![légende](originaux/nom.png "6,2 cm")` (chemin relatif à `source/`, taille facultative). Seule dans son paragraphe, elle
devient une **figure** : centrée, à la taille indiquée (sinon sa taille naturelle à 300 points par pouce), jamais plus large que la ligne ni
plus haute que 0,6 × la hauteur du texte, son texte (entre les crochets) en **titre au-dessus**, sans numéro, centré en gras comme
celui d'un tableau (`caption: below` : légende dessous en petit italique), **à sa place** dans le texte (s'il n'y a pas la place, elle
passe à la page suivante : blanc en bas de page). Au milieu d'un paragraphe, elle reste **dans la ligne** (signe, petit dessin). Formats :
PNG, JPEG, PDF ; GIF et SVG sont convertis à la composition. Réglages `images:` (placement `here` | `float`, `caption` `above` | `below` | `none`,
`max_height`) et `quality.min_image_dpi` (300) ; dans l'interface : Réglages > Ajuster > Images.
À l'import (.odt, .docx, .rtf, .epub), les images du texte deviennent des images du livre (`source/originaux/`), à leur largeur dans le
document d'origine (.odt, .docx) ; celles de la page de titre ne sont pas reprises ; les .wmf/.emf de Word restent un repère « image ou
équation absente ». Dans la relecture, « Formule ou image manquante » propose « Mettre l'image d'origine » quand le document l'avait.
Une courte ligne juste sous une image sans texte (ou juste au-dessus), comme « Fig. 3 — Courbe des prix », fait poser la question
« Titre de la figure ? » (étape « Tableaux et formules ») : « Oui » la met entre les crochets de l'image ; une phrase qui annonce l'image
(« … la carte suivante : ») n'est pas proposée.
Le contrôle du PDF signale une image introuvable (erreur) et une image sous 300 points par pouce à sa taille dans le livre (floue à
l'impression).

## Impression et couverture
- **Marge intérieure selon l'épaisseur** (c'est le défaut de la charte par défaut) : `margins_mm: {inner: auto, outer: 13}`. La marge intérieure devient la marge extérieure
  + un supplément de reliure = `printing.gutter.base_mm` (3 mm) + `per_spine_mm` (0,25) x épaisseur de la tranche (profil
  d'impression). Comme le nombre de pages dépend des marges, le livre est recomposé jusqu'à stabilité (2 à 3 passes). La valeur
  retenue est affichée et écrite dans `couverture.yaml` ; elle est marquée ESTIMÉE tant que `caliper_mm` n'est pas fourni.
  Le résultat n'est jamais inférieur à `printing.gutter.min_inner_mm` (15 mm).
  Exemples : 100 p. ~4,3 mm de supplément, 200 p. ~5,5 mm, 400 p. ~8 mm.
- Le nombre de pages est lu dans le PDF compilé. Si l'imprimeur exige un multiple de N (`page_multiple`), des pages
  blanches sont ajoutées en fin de livre et signalées.
- **Épaisseur du papier** : sans `caliper_mm` (valeur fournie par l'imprimeur), la tranche est une ESTIMATION générique,
  signalée comme non garantie. Toujours confirmer les dimensions de couverture auprès de l'imprimeur.

## Contrôle qualité
À chaque build, `controle.yaml` liste les problèmes et le terminal les affiche :
`error` = à corriger avant d'envoyer ; `warning` = à regarder.

| Code | Signification |
|---|---|
| `pages_impaires`, `multiple_imprimeur` | nombre de pages incompatible |
| `format` | le PDF n'a pas le format configuré |
| `glyphe_manquant` | caractère absent de la police |
| `lignes_trop_larges` | trop de lignes dépassent la justification (seuil : `quality:`) |
| `titre_absent`, `sous_titre_absent` | un titre du Markdown n'est pas dans le PDF |
| `note_sans_definition`, `note_absente` | appel `[^x]` sans définition ; texte de la note absent du PDF |
| `note_non_appelee` | note définie mais jamais appelée |
| `folio_manquant` | page de corps de texte sans numéro (page de titre et pages de partie exemptées) |
| `marge_faible`, `marge_interieure_large` | marge extérieure/haut/bas sous 10 mm, intérieure sous 15 mm ou au-delà de 20 mm (repères imprimeur, seuils `quality:`) |
| `rubrique_a_confirmer` | titre répété dont la mise en page n'a pas encore été choisie (clé `rubrics:`) |
| `numerotation_incoherente` | suite de numéros tapés qui saute ou répète un numéro (lignes indiquées) |
| `chapitre_page_paire` | chapitre qui devrait commencer à droite |
| `page_blanche` | page blanche non justifiée |

Les contrôles sont mécaniques : ils ne remplacent pas une relecture du PDF.

## Tests (développement)
`python -m pytest` (~2 min) : tests ordinaires. `python -m pytest -m ""` (~10 min), avant une version : compile aussi tout le corpus (`corpus/`) et les planches de chartes.
