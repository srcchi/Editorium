# Phase 2 — Importation et relecture de la structure (cahier des charges)

Statut (fin de session du 2026-12-02) : cadré avec l'utilisateur et PARTIELLEMENT mis en œuvre : voir les paragraphes « MISE EN ŒUVRE » ci-dessous
(relecture `revision`, rubriques, numérotations, intertitres incorporés, niveau « partie »). Reste à faire : titres non marqués dans un texte sans styles
(confrontés à la table des matières), question « niveau supérieur = partie ou chapitre ? », importeurs dans le moteur, formats txt / epub / pdf.
Les trois points qui étaient « à trancher » l'ont été (section « Décisions »).

## Constat de départ
- Le moteur ne détecte aucune structure : il met en page le Markdown reçu. Un texte sans titre devient un livre continu (cas `corpus/revolution-trahie`).
- Les heuristiques existent seulement dans `src/editorium/importers/odt.py` (prototype) : peu fiables (origine-famille : 69 titres trouvés, 15 réels).
- Les styles natifs (.odt `<text:h>`, .rtf « Titre n ») sont fiables quand ils sont corrects, mais une erreur de style n'est ni détectée ni corrigée (titre en forme directe non vu, paragraphe mal stylé promu en chapitre, saut de niveau).
- La numérotation des titres générée par les listes du document (« I. », « 1. ») n'est pas dans le texte extrait (materialisme.odt).

## Principe
Aucune correction silencieuse. L'import produit une **proposition** que l'utilisateur **relit et confirme** avant la génération du livre. Aucun LLM (règle du projet).

## Trois niveaux de certitude (ordre de présentation)
1. **Erreurs détectées** — contradictions prouvées : entrée de la table des matières introuvable dans le texte, numérotation qui saute ou s'interrompt, saut de niveau (H1 puis H3), suite « a) b) » rompue.
2. **Doutes** — indices partiels : ligne courte en majuscules sans point final en style « Standard », « titre » trop long ou terminé par un point, numéro isolé.
3. **Validé par élimination** — quand chaque étape de l'entonnoir est confirmée, le reste est le corps de texte.
La validation croisée (style, table des matières, indices typographiques, numérotation) est fondamentale mais ne garantit rien : la confirmation humaine reste la dernière étape.

## Entonnoir de validation (chaque étape confirmée avant la suivante)
1. Œuvre : titre, auteur (métadonnées, premières lignes).
2. Table des matières : présente ou non ; sert de référence aux étapes suivantes, puis retirée du corps (régénérée par le moteur).
3. Chapitres. 4. Parties. 5. Sous-parties (sections, sous-sections).
6. Puces et numérotations.
Chaque niveau validé devient un repère pour le suivant.

## Détection des numérotations
- Familles : `1.` `1)` `1.1` `I.` `II)` `a)` `A.` `A)` etc., en début de paragraphe.
- Un candidat n'est crédible que s'il appartient à une **suite cohérente** (1,2,3 ; a,b,c ; I,II,III) dans une même portée. Écarte les faux positifs (« 1914. La guerre… », « I. Kant »).
- Titre numéroté : court, isolé, suivi de texte, schéma identique à celui de la table des matières. Puce : suite serrée d'éléments du même gabarit.
- Numérotation générée par les listes d'un .odt/.docx : lue dans la structure de liste du fichier.
- Appels de note collés aux mots (`fidéisme8`) : détection voisine, croisée avec le texte des notes quand il existe.

## Signalement à l'utilisateur (première version : fichiers texte)
- `texte.md` proposé, chaque point douteux précédé d'un marqueur de commentaire, par ex. `<!--? titre niveau 1 ? ligne courte, majuscules, absente de la table -->` ; l'utilisateur corrige les `#` et supprime le marqueur.
- `revision.yaml` : liste classée (erreurs puis doutes) avec ligne, raison, et statut par étape de l'entonnoir (`a_verifier` | `ok`).
- `build` refuse de produire le PDF final tant qu'une étape n'est pas `ok` (option `--force`).
- Une interface interactive (point par point) pourra se superposer plus tard sans changer ce format.

## Formats d'entrée
Priorité proposée : `.odt`, `.docx`, `.rtf`, `.txt`, puis `.epub`, puis `.pdf` (structure à reconstruire, le plus difficile). Convertisseurs existants (prototypes) : `src/editorium/importers/odt.py` (`--native`, `--toc`), `src/editorium/importers/rtf.py`.

## Rubriques récurrentes et questions de mise en page (décision utilisateur, 2026-12-02)
Principe : quand une particularité du texte appelle un choix de mise en page qu'aucune règle ne tranche, le moteur la
DÉTECTE, la formule comme une question avec une proposition par défaut, et mémorise la réponse dans la configuration de la
publication (la question n'est posée qu'une fois par livre). La relecture en entonnoir est le canal de ces questions ; la
planche d'essai (rendus côte à côte) aide à choisir.
Exemple : `corpus/politzer-principes` (voir `docs/MAQUETTE_POLITZER.md`). Détection : un titre identique, répété (>= 2) au même
niveau et parmi les derniers titres de chapitres, est une RUBRIQUE (« Lecture(s) » x10, « Questions de contrôle » x6, « Note des
éditeurs »). Question : section ordinaire / rubrique avec petit titre centré et saut de page / rubrique sans saut de page.
MISE EN ŒUVRE (1re instance du principe, hors entonnoir) : `src/editorium/rubriques.py` + `python main.py rubriques` (détection >= 2 occurrences,
question, effet sur le nombre de pages), réponse mémorisée dans `rubrics:` de `publication.yaml`, avertissement `rubrique_a_confirmer` tant qu'il n'y a
pas de réponse. La même mécanique servira pour « Remarque. » et pour l'entonnoir.
MISE EN ŒUVRE (étape 6 de l'entonnoir, 1re brique) : `src/editorium/numerotations.py` + `python main.py numerotations [--propose]` (suites tapées
à la main, erreurs d'abord, proposition en listes dans `output/`, sources intactes). Reste : relier à l'orchestration de l'entonnoir et à
la détection des numérotations dans les titres (confrontation avec la table des matières).
MISE EN ŒUVRE (orchestration, 1re version) : `src/editorium/revision.py` + `python main.py revision` : éléments (erreurs d'abord puis doutes) par étape
(oeuvre, table_des_matieres, structure, listes), acceptation explicite dans `config/revision.yaml`, blocage de `build` (CLI) tant qu'un élément
reste ouvert, `--force` pour passer outre. Les étapes « chapitres / parties / sous-parties » sont regroupées en `structure` (niveaux relatifs).
Reste : détection des titres probables non marqués dans un texte sans styles (avec confrontation à la table des matières), question
« que représente le niveau supérieur ? », lecture de la table des matières pour recouper les titres.
MISE EN ŒUVRE (intertitres incorporés) : la relecture détecte un paragraphe qui s'ouvre comme un intertitre (« Remarque. — … » : introduit par un tiret, ou
même mot qu'un vrai titre du texte) et propose d'en faire un sous-titre ; décision de l'utilisateur pour le Politzer : sous-titre de niveau 4.
Irrégularités à signaler : même titre à des niveaux différents (« Lectures » niveau 4 puis 6 ; « Conclusion » niveau 3 puis 5),
même niveau portant deux rôles (niveau 4 = rubrique ET sous-section). Un critère strict « dernier titre du chapitre » est trop
fragile : « Lecture » est souvent suivie de « Questions de contrôle » puis d'un devoir.

Autres cas relevés dans le Politzer (à traiter par la même mécanique question + proposition) :
- « Remarque. » en début de paragraphe (2 occurrences, texte courant sans gras ni style) alors que « Remarques. » est un vrai titre
  de niveau 3 ailleurs : intertitre incorporé non marqué. Question posée à l'utilisateur (décision : toujours demander) ; proposition PAR DÉFAUT : sous-titre sur sa propre ligne ; autres choix : intitulé en gras dans le paragraphe / texte courant.
- Énumérations dont les numéros sont tapés à la main (« 1\.  Quelle… » dans « Questions de contrôle ») : non reconnues comme listes.
- Listes lettrées, numérotées, à puces et citations en retrait : désormais LUES depuis les styles Word par `src/editorium/importers/docx.py`
  (directive `<!-- liste: a) -->`, blocs `>`) ; une détection pour les textes sans style reste à faire.

## Décisions (utilisateur, 2026-12-02)
1. **Hiérarchie** : la détection travaille sur des niveaux RELATIFS (1 = le plus haut, 2, 3…), sans présupposer leur nom. Ce qui compte est que la hiérarchie soit juste. Au moment de la confirmation (étapes 3 à 5), l'utilisateur dit ce que représente le niveau supérieur (partie ou chapitre) ; le moteur en déduit la correspondance avec la mise en page (partie > chapitre > section > sous-section). Conséquence moteur (FAIT, `top_level: part`) : ajouter un niveau « partie » (`\part`, page de titre de partie, numérotation) à la mise en page, car un texte à trois niveaux peut être partie/chapitre/section aussi bien que chapitre/section/sous-section.
2. **Blocage** : `build` refuse de générer le PDF final tant que la relecture n'est pas terminée (`--force` pour passer outre).
3. **Portée** : la relecture s'applique à TOUT texte, y compris un Markdown écrit par l'utilisateur (un Markdown déjà structuré passe simplement les étapes plus vite : ses `#` sont des niveaux déclarés, vérifiés par les mêmes contrôles croisés).
