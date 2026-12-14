# Feuille de route
Chaque étape : fonctionnelle et testée avant de passer à la suivante.

- **Étape 0 — Environnement (faite)** : vérifier Python, lualatex, polices (Libertinus Serif).
- **V0.1 (faite)** : dépôt, lecture Markdown + YAML, génération LaTeX, compilation LuaLaTeX, premier PDF A5.
- **V0.2 (faite)** : titres/chapitres/sections, pagination, marges, typographie française, pages blanches.
- **V0.3 (faite)** : séparation moteur / chartes graphiques ; styles interchangeables.
- **V0.4 (faite)** : analyse du PDF (nb de pages réel), profils de papier, tranche, dimensions de couverture, signalement des données manquantes/estimées.
- **V0.5 (faite)** : gabarit de couverture SVG (+ PDF éventuel) : fonds perdus, marges de sécurité, traits de coupe.
- **Phase 1 (faite)** : contrôle qualité, profils d'impression configurables, documentation.
- **Phase 1, suite (faite, 2026-12-02)** : maquette et mise en page éditoriale : notes de bas de page, niveau « partie », réglages typographiques par niveau, citations et énumérations, marge intérieure selon l'épaisseur, table des matières en fin d'ouvrage, rubriques de fin de chapitre, planche et épreuve à imprimer, chartes de départ ; charte par défaut choisie sur le corpus Politzer.
- **Phase 2 (en cours)** : entrées multiples (PDF, docx, odt, epub, txt), détection de structure sans LLM, relecture confirmée par l'utilisateur. Cahier des charges : `PHASE2_CAHIER_DES_CHARGES.md`.
  - Fait : relecture avant génération (`revision`, acceptation explicite, `build` bloqué), rubriques récurrentes, numérotations tapées à la main, intertitres incorporés, importeurs odt/docx/rtf/txt/epub/pdf dans le moteur (`importer`).
  - Reste : détection fine des titres non marqués (intertitres hors table des matières), importeurs dans le moteur, formats txt / epub / pdf.

- **Phase 3 (cahier des charges à valider)** : interface locale de relecture et de modification, puis diffusion. Voir `PHASE3_INTERFACE.md`.

Reporté : création graphique de couvertures (le gabarit sert à la concevoir à la main), publication en ligne.

## Backlog (demandes de l'utilisateur, à faire plus tard)
- **Moins de chartes dans la liste** : FAIT le 2026-12-14 (6 chartes, options spéciales désactivées au départ ; DECISIONS.md).
- **Créer une liste à la main**, **formules et barre d'outils** (bouton unique, italique, formules en image) : FAIT le 2026-12-14 (DECISIONS.md).
