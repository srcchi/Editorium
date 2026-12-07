# Master prompt — Editorium

(Synthèse du « Pitch Editorium.odt », qui reste la source de référence détaillée.)

## Mission
Développer en Python un logiciel qui automatise la mise en page de documents d'autoédition (brochures, livrets, essais) : l'utilisateur fournit un texte Markdown, des illustrations éventuelles et un YAML ; le logiciel produit un PDF intérieur prêt pour l'imprimeur et calcule les dimensions de la couverture (dos carré collé). Usage personnel d'abord, mais modulaire pour une distribution future.

## Principes
1. Séparer moteur et contenu ; réutilisable sans modifier le code.
2. Séparer paramètres éditoriaux et paramètres techniques d'impression.
3. Automatiser composition et mise en page.
4. Formats ouverts et modifiables.
5. Architecture modulaire sans complexité inutile.
6. Progression par étapes testées ; version simple d'abord.

## Stack
Python (logique) · LuaLaTeX + fontspec (composition ; installé hors Python) · Markdown (source) · YAML (config) · SVG (gabarit couverture) · PyYAML, PyMuPDF, pypdf, pytest (à confirmer, sans dépendance injustifiée) · Git/GitHub.
Typo de départ : Libertinus Serif, typographie française, OpenType. Points de départ, pas des contraintes.

## Paramètres éditoriaux par défaut (modifiables)
A5 148×210 portrait · dos carré collé · papier ~80 g/m² · N&B · corps 10,5 pt · interligne 1,15 · justifié · marges int. 20 / ext. 16 / haut 17 / bas 20 mm · Libertinus Serif · pagination en pied · nombre de pages variable.

## Paramètres d'impression (YAML indicatif)
```yaml
printing:
  binding: perfect
  interior: {paper_name: standard_80, grammage: 80, caliper_mm: null, color: grayscale}
  cover: {grammage: 250, caliper_mm: null, color: cmyk}
  bleed_mm: 3
  safety_margin_mm: 5
```
Le grammage ne détermine pas l'épaisseur : `caliper_mm` = valeur fabricant/imprimeur ; à défaut, estimation explicitement signalée non garantie.

## Couverture
Pages N (paire) → feuilles N/2 → tranche = feuilles × épaisseur d'une feuille.
Largeur déployée = 2 × largeur + tranche + 2 × fond perdu ; hauteur = hauteur + 2 × fond perdu.
Ex. A5, 100 p., 0,10 mm/feuille, 3 mm de fond perdu : tranche 5 mm → 307 × 216 mm.
Base théorique : tenir compte des tolérances, rainage, zones de sécurité, exigences de l'imprimeur. N = pages du PDF réellement compilé (pages blanches auto incluses). Couverture graphique réalisée à la main ; le logiciel peut générer un gabarit technique (SVG, éventuellement PDF) : 1re/4e, tranche, fonds perdus, marges de sécurité, traits de coupe.

## Organisation
Dépôt logiciel indépendant des publications. Chaque publication = un dossier `source/ config/publication.yaml assets/ output/`. Garder dans chaque publication les paramètres et la version du moteur utilisés (reproductibilité). PDF finaux non nécessairement versionnés.

## Usage visé
`python main.py build <dossier_publication> [--style essais --profile imprimeur_local]` (options plus tard).
Chaîne : dossier → sources → YAML → charte → LaTeX → LuaLaTeX → vérification → nombre de pages → dimensions de couverture → `output/`.

## Hors première version
GUI, exécutable, installateur, éditeur intégré, création graphique de couverture, publication en ligne. Ne pas empêcher leur ajout ultérieur.

## Méthode de travail (Claude Code)
- Ne pas tout développer d'un coup. Par étape : présenter, expliquer les choix non évidents, créer le strict nécessaire, tester, signaler limites, mettre à jour la doc.
- Économie de contexte : pas d'analyses répétées du dépôt, modifications ciblées, décisions documentées (`docs/DECISIONS.md`), CLAUDE.md concis, commit à chaque étape.
- L'utilisateur veut comprendre et garder la maîtrise : explications conceptuelles, propositions argumentées, solutions simples. Pas de questions déjà tranchées ; hypothèse raisonnable explicitée pour les choix secondaires ; question seulement si l'information bloque une décision importante.

## Première tâche
Examiner l'environnement (Python, LuaLaTeX, outils), proposer une architecture minimale, lister les choix restants, proposer les premières étapes. Priorité : Markdown → LaTeX → LuaLaTeX → PDF A5.

## Phase 2 (lointain)
Entrées PDF/docx/odt/epub/txt ; identification des sections sans LLM ; liste des vérifications à confirmer par l'utilisateur.
