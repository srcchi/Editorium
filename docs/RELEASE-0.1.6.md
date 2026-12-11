Pré-version. Installateur Windows non signé : SmartScreen affichera un avertissement (« Informations complémentaires » > « Exécuter quand même »).

Corrections de la 0.1.5 (nouveautés de la 0.1.5 : voir ses notes).

- **Tableaux larges** importés d'un .odt ou d'un .docx : une colonne pouvait recevoir une largeur négative (tableau qui déborde ou se chevauche). Quand les mots les plus longs prennent déjà toute la ligne, la largeur se calcule d'après le contenu.
- **Import .odt** : un tableau caché sous sa version corrigée (deux versions superposées dans le document) sortait en double ; il est de nouveau écarté, et signalé au résumé d'import. Deux tableaux côte à côte de même forme ne sont plus confondus avec deux versions : les deux sont gardés.
- **Brochure agrafée** : le nombre de pages est toujours un multiple de 4 (un « multiple de 2 » choisi avant restait) ; le choix du multiple n'est plus proposé pour l'agrafé.
