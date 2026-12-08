# Phase 3 — Interface de relecture (cahier des charges)

Statut : **validé** par l'utilisateur le 2026-12-03. Étape en cours : 0 (maquette, `docs/maquette.html`).

## But
Une personne sans connaissance technique dépose un texte (.odt, .docx, .pdf…), tranche les points douteux, corrige le texte en cliquant dessus, et obtient un PDF prêt à imprimer avec le gabarit de couverture.

## Décisions prises
| Sujet | Décision |
|---|---|
| Utilisateurs | N'importe qui (donc, à terme, un installateur avec LaTeX inclus) |
| Forme | Un installateur pose le programme ; un double-clic ouvre l'interface dans le navigateur. Tout reste sur l'ordinateur, sans internet |
| Écran | Le texte, avec chaque question dans une bulle à côté du passage concerné |
| Parcours | Étapes proposées dans l'ordre, retour libre ; seul le PDF final exige que tout soit tranché |
| Avancement | Deux pourcentages : points tranchés, texte relu |
| Aperçu PDF | Seulement sur demande, par un bouton |
| Annulation | Chaque décision peut être annulée séparément, à tout moment |
| Première version | Import, relecture, choix de la charte, papier et impression, gabarit de couverture |
| Licence | AGPL (code public), compatible avec PyMuPDF |
| Publication du code | Nouveau dépôt public contenant le logiciel seul, sans `corpus/` ni son historique ; le dépôt actuel reste privé |

## L'écran
```
+----------------------------------------------------------------------+
| Anti-Dühring  Points 68 %  Relu 20 %   [Décisions] [Page] [Annuler]  |
| 1 Titres > 2 Phrases isolées > 3 Listes > 4 Tableaux > 5 Livre       |
| 2 points à trancher            [Point précédent] [Point suivant]     |
+----------------------------------------------------------------------+
|  II. Révolution capitaliste...                                       |
|                                          +------------------------+  |
|  [A. Séparation du producteur...]       <  Où placer A. B. C. D. ? | |
|  B. Manifestation de plus en plus...     | [Dans II.] [Même niveau]| |
|                                          +------------------------+  |
+----------------------------------------------------------------------+
```
- Chaque question est une bulle, en face du passage concerné.
- Après la réponse, la bulle garde tous les choix et marque celui retenu ; cliquer sur un autre le remplace, sans toucher au reste du travail.
- À gauche, le plan du livre entier (parties, chapitres, intertitres en retrait, repliables) montre combien de points restent dans chaque section, en gris à 0 ; un clic y mène. Il suit les décisions (une phrase devenue intertitre y apparaît). La liste « Mes décisions » est abandonnée.
- L'étape « Titres » s'ouvre sur la comparaison avec la table des matières, à valider en premier.
- « Précédent » et « Suivant » parcourent les points dans l'ordre du texte, sans boucler, avec « Point 3 sur 12 ». Après une réponse, le logiciel passe au prochain point à trancher plus bas ; s'il revient plus haut à un point oublié, il le dit.
- Les phrases isolées n'ont que les boutons de réponse, sans explication.
- Une réponse groupée (« Tous en intertitres ») ne porte que sur les points à trancher du chapitre affiché, et l'écran dit combien.
- La page du livre ne s'affiche que sur demande, à l'endroit où l'on travaille.

## Les cinq fonctions demandées

### 1. Table des matières contre titres du texte
- Les deux listes sont côte à côte ; les lignes identiques se valident d'un seul clic. Une ligne qui diffère en réalité se signale sur sa ligne et se règle ensuite dans le texte.
- Chaque écart demande une décision. Titre de la table introuvable : le chercher dans le texte, ou l'ignorer. Titre absent de la table : le garder, ou en faire du texte.
- Sans table des matières dans le document : la liste des titres trouvés est montrée seule, à valider.
- **Réussi si** : sur l'Anti-Dühring, les titres présents des deux côtés se valident en un clic et seuls les écarts restent.

### 2. Phrases isolées qui pourraient être des titres
- Les plus probables d'abord ; un bouton montre les autres, qui ne comptent pas dans l'avancement.
- Réponses : titre (avec son niveau) ou texte normal. Chaque proposition dit pourquoi elle est faite (« ligne courte, sans point final »).
- **Réussi si** : sur *La Révolution trahie* privée de ses marques de titre, les 53 titres sont proposés, dont au moins 45 parmi les « probables ».

### 3. Listes
- Toutes les listes sont montrées telles qu'elles seront imprimées ; celles sans problème se valident ensemble.
- Les suites douteuses (numéro sauté ou répété, numéros tapés à la main) se règlent une par une.
- Le niveau de chaque liste se change par deux boutons, ou par Tab et Maj+Tab.
- Moteur (fait le 2026-12-05) : `numerotations --propose` reconnaît une liste à l'intérieur d'une autre quand la liste extérieure reprend juste après (II., A. à D., III.). Sans reprise, rien ne prouve l'imbrication : les deux listes restent séparées, et l'utilisateur peut changer le niveau.
- **Réussi si** : dans l'Anti-Dühring, chapitre 26, A. B. C. D. est proposée à l'intérieur de II., et III. à la suite de II.

### Tableaux, images et équations
- **Tableaux et textes en colonnes** : repris depuis les .odt et .docx, montrés tels qu'ils seront imprimés, à vérifier un par un. Limite : une cellule fusionnée n'occupe qu'une colonne.
- **Images et équations** : pas reprises dans la première version. Chaque absence est signalée à sa place dans le texte et bloque le PDF final tant qu'elle n'est pas tranchée.
- **Retrouver l'original** : la bulle montre l'image d'origine quand elle est lisible, la page approximative, le chapitre et les mots qui précèdent.
- **PDF, texte brut, .epub** : tableaux et colonnes non reconnus (à faire).

### 4. Avancement
- **Points** : points tranchés / points à trancher, par étape et au total. Peut baisser si une correction fait apparaître un nouveau point.
- **Relu** : l'utilisateur coche les chapitres qu'il a relus ; le pourcentage tient compte de leur longueur. Il n'est pas exigé pour produire le PDF.

### 5. Modifier le texte en cliquant dessus
- Mots et orthographe (correcteur du navigateur), italique et gras, style du paragraphe (titre et son niveau, texte, citation, liste), notes de bas de page, couper ou fusionner des paragraphes.
- Enregistrement automatique, annulation possible. Le fichier d'origine n'est jamais modifié.
- **Réussi si** : modifier un paragraphe ne change aucun autre caractère du livre (test automatique sur tout le corpus).

## Le reste de la première version
- **Import** : déposer un fichier crée le livre. Les pertes possibles (page de titre, italiques…) sont affichées.
- **Charte** : comparer les mises en page côte à côte, avec le nombre de pages de chacune.
- **Papier et impression** : épaisseur du papier, reliure, tranche ; une valeur estimée est signalée comme telle.
- **Couverture** : télécharger le gabarit. Aucune création graphique.

## Choix techniques proposés
- Serveur local avec la bibliothèque standard de Python, page en HTML et JavaScript simples : **aucune nouvelle dépendance**. Accessible seulement depuis l'ordinateur lui-même.
- L'interface appelle le moteur existant ; le terminal continue de fonctionner. Le texte reste un fichier Markdown et les réponses restent en YAML : tout est lisible sans le logiciel.
- Aperçu mesuré sur l'Anti-Dühring : **2,7 s** pour un chapitre de 16 pages, **18 s** par passe pour les 500 pages (un livre demande plusieurs passes). Dans l'aperçu d'un chapitre, les numéros de page et de note sont provisoires.

## Étapes
Chacune est utilisable et testée avant la suivante.

0. **Maquette cliquable** de l'écran, sans moteur, pour valider la disposition.
1. **Relecture** : ouvrir un livre existant, voir le texte, trancher titres, phrases isolées et listes ; avancement.
   - 1a (fait le 2026-12-05) : `python main.py interface <dossier>` : plan, texte par section, points du moteur en bulles, accepter / annuler, « J'ai relu », avancement.
   - 1b (fait le 2026-12-05) : décisions qui modifient le texte ou la configuration (niveau d'un titre, titre ou texte, liste convertie avec ou sans liste intérieure, formule insérée ou repère retiré, intertitre incorporé, parties ou chapitres, titre et auteur), chacune annulable seule ; questions écrites pour l'utilisateur.
   - 1c (fait le 2026-12-05) : comparaison avec la table des matières (validation groupée, signalement d'une ligne, un point par ligne introuvable, titres absents de la table) ; phrases isolées proposées comme titres (étape « Phrases isolées », les moins probables sur demande). Mesure : *La Révolution trahie* sans ses marques de titre, 53 titres proposés sur 53, dont 52 probables.
   - Reste pour l'étape 1 : rien de bloquant. Limites : image d'origine et page approximative des formules non montrées (l'import ne garde pas le lien vers l'image) ; chaque action recharge le livre entier (environ 1 à 3 s sur 500 pages).
2. **Modification du texte**, avec annulation.
   - 2a (fait le 2026-12-06, jamais essayé dans un navigateur) : bouton « Modifier » sur chaque paragraphe : le texte s'écrit en Markdown dans une zone corrigée par le navigateur (boutons Italique et Gras), enregistré dans `source/*.md` ; la dernière modification s'annule depuis le bandeau (`modifications:` dans config/revision.yaml). Un paragraphe peut être coupé en deux (ligne vide) mais pas supprimé. Testé sur tout le corpus : une modification ne change que son paragraphe, l'annulation rend le fichier identique.
   - 2b (fait le 2026-12-06, jamais essayé dans un navigateur) : sélecteur de style au survol de chaque paragraphe (Texte, Citation, Titre : partie / chapitre / intertitre…), annulable comme le reste. Une liste, un tableau ou un bloc spécial ne change pas de style ici (refusé avec un message).
   - 2c (fait le 2026-12-06, jamais essayé dans un navigateur) : « Réunir » (avec le paragraphe de texte qui suit) et « Supprimer » (avec confirmation), annulables comme le reste. Les décisions de relecture et les modifications retrouvent leur passage même si le texte voisin a changé (recherche sans le contexte, puis sans la suite, tant que la zone changée est assez longue pour ne pas se tromper).
   - 2d (fait le 2026-12-06, jamais essayé dans un navigateur) : notes de bas de page. Un clic sur l'appel d'une note ouvre son texte, modifiable, avec « Supprimer la note » (appel et définition, une seule annulation). Dans l'éditeur d'un paragraphe, « + Note » insère un appel à l'endroit du curseur et la définition est ajoutée en fin de texte à l'enregistrement. Le livre garde les numéros de ses notes (une nouvelle prend le premier numéro libre) ; l'impression les recompte dans l'ordre.
   - Fait le 2026-12-06 : « Historique » (bandeau) liste les modifications du texte, une ligne par lot ; chacune s'annule seule (`undo_edit(pub, rang)`), refusée avec le numéro de ligne si son passage a été retouché depuis.
   - Fait le 2026-12-06 : « Aperçu du livre » s'ouvre à la page où commence la section en cours (recherche de ses premiers mots dans le PDF ; page 1 si introuvable).
3. **Aperçu PDF** du chapitre, puis du livre entier.
   - Fait le 2026-12-06 (jamais essayé dans un navigateur) : boutons « Aperçu du chapitre » et « Aperçu du livre » dans le bandeau ; le PDF se fabrique en arrière-plan (état relu chaque seconde) et s'affiche dans la page. Chapitre : `build.preview` (`output/apercu/`), marge intérieure estimée, numéros de page et de note provisoires, sans table des matières (Salaire, 4 pages : 5 s). Livre : la vraie chaîne `build` (Salaire, 70 pages : 21 s) ; il écrit `output/` comme la commande `build`. Un seul aperçu à la fois. Reste : ouvrir le livre à la page du passage travaillé.
4. **Import, charte, papier, couverture** dans l'interface.
   - Fait le 2026-12-06 (jamais essayé dans un navigateur) : `python main.py interface <dossier>` sur un dossier vide ou inexistant crée un livre ; l'écran propose alors de choisir le fichier du texte (avec le conseil de pré-traitement). « Réglages du livre » (bandeau) : importer un autre texte (l'ancien texte et l'ancien fichier sont rangés dans `source/_anciens/`, rien n'est détruit) ; charte (comparaison des nombres de pages par la planche, mises en page côte à côte en PDF, choix écrit dans `style:`) ; papier, épaisseur d'une feuille (vide = estimation signalée comme non garantie) et multiple de pages ; couverture (calcul sur le livre composé, gabarit SVG et PDF à télécharger). Les réglages changent UNE ligne de `config/publication.yaml` (`src/editorium/reglages.py`), commentaires gardés. Pas fait : liste des livres dans `Documents/Editorium`, pages de début (traducteur, mentions légales).
5. **Diffusion** : installateur avec LaTeX réduit au nécessaire, aide, essais par d'autres personnes.
   - 5a (fait le 2026-12-06, jamais essayé dans un navigateur) : `python main.py interface` sans dossier ouvre la liste des livres de `Documents/Editorium` (ouvrir, créer ; « ← Mes livres » pour revenir) ; `Editorium.bat` à la racine l'ouvre par double-clic (Python et LuaLaTeX déjà installés) ; bouton « Aide » (cinq étapes en quelques lignes).
   - Mesure pour le LaTeX réduit (2026-12-06) : composer un livre de 70 pages lit 100 fichiers TeX, 15 Mo (hors binaires, polices et formats) : paquets seulement unicode-data, luaotfload, lualibs, babel, microtype, fontspec, titlesec, geometry, fancyhdr, etoolbox, babel-french ; polices Libertinus 4 Mo. Sur cette machine, TeX Live complet pour ce projet = 275 Mo (bin 23 Mo, texmf-dist 99 Mo, cache 31 Mo). Un arbre réduit (binaires + ces paquets + polices + format) devrait tenir en 50 à 60 Mo : FAISABLE, à construire et à tester sur une machine sans TeX.
   - 5b (fait le 2026-12-06) : `python tools/build_portable.py [--zip]` construit `dist/Editorium-portable/` (non versionné) : Python 3.13 embarqué, dépendances, LuaLaTeX copié du TeX Live de développement (sans tlpkg ni cache de polices), programme sans corpus ni tests ni maquette, `Editorium.bat`, `LISEZMOI.txt`. 217 Mo (zip : 97 Mo). Vérifié avec un PATH réduit à ce dossier et à Windows (ni Python ni TeX du système) : `build` de Salaire, prix et profit = 70 pages, contrôle qualité sans problème ; le serveur de l'interface démarre et crée un livre. PAS vérifié : une autre machine, le premier lancement du cache des polices dans le navigateur de bout en bout, un chemin d'installation avec espaces ou accents.
   - 5c (fait le 2026-12-06) : `python tools/build_installer.py` -> `dist/Editorium-Setup-<version>.exe` (69 Mo, Inno Setup 6.7.4, français, installation PAR UTILISATEUR sans droits d'administrateur dans `%LOCALAPPDATA%\Programs\Editorium`, icône du menu Démarrer, icône Bureau facultative, désinstallation qui retire tout le dossier mais jamais `Documents\Editorium`). Inno Setup n'était pas installé : téléchargé depuis GitHub (jrsoftware/issrc, signature Authenticode valide) et installé dans `dist/_tools/innosetup` seulement (rien dans le système). Vérifié : installation silencieuse dans un dossier à espace et accent (`Éditorium test`), `build` de Salaire avec le Python et le TeX installés et un PATH réduit (70 pages), désinstallation silencieuse (dossier supprimé). PAS vérifié : l'assistant à l'écran, une autre machine, SmartScreen (l'installateur n'est pas signé : Windows affichera un avertissement). Version : lue dans pyproject.toml (0.0.0 pour l'instant).
   - 5d (fait le 2026-12-06, EN LOCAL SEULEMENT) : `python tools/export_public.py <dossier>` prépare le dépôt public hors de ce dépôt : fichiers versionnés sans `corpus/`, `docs/maquette.html`, `docs/MAQUETTE_POLITZER.md`, `CLAUDE.md`, `Pitch Editorium.odt` ; `LICENSE` = texte officiel de la GNU AGPL v3 ; classifier AGPL dans `pyproject.toml` ; adresse du dépôt privé retirée de `docs/SETUP.md` ; un seul commit, sans dépôt distant, avec une identité NEUTRE (`Editorium <noreply@editorium.invalid>`) : l'auteur et son adresse sont à choisir par l'utilisateur avant toute publication. Les tests qui lisent `corpus/` s'ignorent quand il manque. Dépôt préparé : `D:\Projet\Editorium-public` (non versionné ici).
   - 6 (fait le 2026-12-06) : « Personnaliser la charte » dans les Réglages du livre : 4 groupes (Texte, Page, Titres, Citations), chaque réglage = UNE ligne de config/publication.yaml (`reglages.set_champ`, bornes vérifiées, commentaires gardés), « rétablir » retire la ligne, bouton « Voir l'effet sur le nombre de pages » (compose le livre, affiche pages et problèmes de contrôle), avertissement si la couverture est périmée. Pas de charte personnalisée enregistrée (décision : à voir à l'usage). Listes, tableaux, notes, table des matières : à la main.
   - 7 (fait le 2026-12-06) : pages de début, choix de l'utilisateur : faux-titre + verso blanc, page de titre (titre, sous-titre, auteur, « traduit par », éditeur) + verso de mentions légales (copyright, ISBN, dépôt légal, imprimeur). Réglages `front:` (désactivés par défaut : les livres existants gardent leur nombre de pages), panneau « Pages de début » dans Personnaliser la charte. Pages sans numéro, exemptées du contrôle `folio_manquant` ; le chapitre commence au recto suivant. `legal` exige `title_page`.
   - 8 (fait le 2026-12-06, demandes de l'utilisateur après première vue à l'écran ; jamais testé par lui) : texte plus grand et plus contrasté ; fenêtres fermées par un clic à côté ; barres de chargement (va-et-vient : LuaLaTeX ne donne pas de pourcentage) pour aperçu, import, calculs ; résumé d'import en phrases courtes (`importers.summary`) ; réglages en 4 cartes numérotées ; en bas de section : état, case « relu », bouton « Section suivante » ; « Étape suivante » dans le bandeau quand tout est tranché ; liste des livres : « Changer le texte » et « Retirer de la liste » (dossier rangé dans `_corbeille/`, rien n'est détruit) ; plan : « Modifier le niveau de plusieurs titres » (cases, Maj + clic, `/api/niveaux`, une seule annulation).
   - 9 (fait le 2026-12-08, choix de l'utilisateur sur deux maquettes : « B avec les bulles courtes ») : **barre d'outils** à la place du bandeau. À gauche, ce qui agit sur le ou les paragraphes choisis : un clic choisit un paragraphe, Maj+clic une série, Ctrl+clic en ajoute ou en retire un, Échap n'en garde aucun, double-clic = modifier ; Style, *I* G + Note (actifs pendant la modification du texte), ✎ Modifier, Joindre, ＋ Titre, Supprimer ; grisé ce qui ne s'applique pas. Plusieurs paragraphes : style, joindre (s'ils se suivent) ou supprimer en UNE modification (`interface.apply_many`, `/api/plusieurs` ; un refus en chemin défait le reste). À droite : questions restantes, ← n / N →, Aperçu, PDF, Étape suivante. Plus de commandes au survol. **Bulles courtes** : la question et ses boutons ; l'explication derrière « ? » ; au-delà de 3 choix, les rares derrière « Autres choix (n) ». Essayé dans Firefox (scénario WebDriver : sélection, style de 3 paragraphes, jonction, ↶, « ? », « Autres choix », double-clic).
   - 10 (fait le 2026-12-08, demandes de l'utilisateur) : le bouton PDF de la barre devient « Générer le PDF du livre » en haut à droite, avec une fenêtre de confirmation (composer tout le livre est long) ; « Aperçu » reste dans la barre. Boutons ⇤ / ⇥ : niveau des éléments de liste choisis (`interface.list_level`, actions `niveau-moins` / `niveau-plus` de `apply_many`, un seul Ctrl+Z) ; ⇥ demande un élément de même niveau juste au-dessus et décale du retrait de son numéro (« 1. » : 3 espaces), l'indication `<!-- liste: 1) -->` qui précède les éléments est décalée avec eux (l'identifiant du bloc vise cette indication, le texte commence en dessous). Essayé dans Firefox sur Impérialisme : « 1) 2) 3) participation… » sous « b) ».
   - 11 (fait le 2026-12-08, demande de l'utilisateur) : étape « Mise en page » (`STEPS["mise"]`, sans question) : `misePage()` lit `/api/reglages` et résume charte + épreuve des chartes, format et titres courants, pages de début, PDF du livre, après le PDF (questions « Pages courtes » et « Titres courants » restantes, couverture) ; les boutons ouvrent l'onglet des Réglages (`data-onglet-r`, et `data-groupe-r` pour un groupe d'« Ajuster »). Barre d'outils du texte masquée sur cette étape. Réglages : groupe « Titres courants », « Format du livre » (champ `format` : largeur et hauteur ensemble, un format hors liste ajouté en « autre ») ; un champ à choix peut avoir ses propres libellés (`[valeur, libellé]`). Essayé dans Firefox (Politzer).
   - 9b (fait le 2026-12-08, demande de l'utilisateur : « découpe aussi la fenêtre Réglages ») : **Réglages en onglets** : Charte (tableau comparatif), Ajuster (un groupe à la fois : Texte, Page, Titres, Citations, Tableaux, Table des matières ; pastille = nombre de réglages modifiés, sur l'onglet et sur le groupe ; puis « Compter les pages » et « Votre charte »), Pages de début, Impression et couverture, Texte du livre. L'onglet et le groupe ouverts restent après un réglage ; la fenêtre garde une hauteur minimale (elle ne saute pas d'un onglet à l'autre). Essayé dans Firefox.
   - Reste, à décider avec l'utilisateur (rien n'est fait) : dépôt public (AGPL, sans `corpus/`, `docs/maquette.html` ni historique) ; personnes pour les essais.

## Risques
- **Réponses qui se décalent** : une décision est aujourd'hui retrouvée par le début du texte concerné. Après une modification, elle doit rester attachée au bon passage (à traiter dès l'étape 2).
- **LaTeX embarqué** : taille et mise à jour à étudier à l'étape 5 ; c'est la partie la plus incertaine.

## Précisions de l'utilisateur
- Premier installateur : Windows, puis Linux.
- Livres rangés dans `Documents/Editorium`, modifiable.
- Pages de début : traducteur et mentions légales dès l'étape 4 ; ISBN ensuite.
- Images et équations dans le livre : reportées après la première version.
- Une personne, un ordinateur : pas de travail à plusieurs (proposition retenue, à corriger si besoin).

- Interface en français pour l'instant.
