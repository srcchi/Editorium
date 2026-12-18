"""Relecture avant génération : l'entonnoir de validation de phase 2 (voir docs/PHASE2_CAHIER_DES_CHARGES.md).

Les détecteurs (œuvre, table des matières, structure, numérotations) produisent des ÉLÉMENTS de relecture : des ERREURS
(contradictions prouvées, présentées d'abord) et des DOUTES. L'utilisateur les corrige dans le texte ou la configuration
(l'élément disparaît alors), ou les ACCEPTE explicitement (`config/revision.yaml`, avec un motif). `main.py build` refuse
de générer tant qu'un élément reste ouvert (`--force` pour passer outre). Rien n'est jamais corrigé en silence.
"""
import functools
import pickle
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .numerotations import detect as numbering_runs, markers
from .rubriques import key as title_key, pending as pending_rubrics

STAGES = {"oeuvre": "Œuvre", "table_des_matieres": "Table des matières",
          "structure": "Structure (parties, chapitres, sections, rubriques)", "phrases": "Phrases isolées (titres possibles)",
          "listes": "Puces et numérotations",
          "tableaux": "Tableaux, images et équations", "impression": "Impression (papier)",
          "courants": "Titres courants trop longs (dernier PDF généré ; ne bloquent pas la génération)"}
LONG_TITLE = 100  # au-delà : « titre » probablement un paragraphe
_OPENERS = {"c'est", "mais", "on", "voilà", "donc", "car", "or", "ainsi", "alors", "il", "elle", "nous", "je", "enfin"}  # débuts de phrase de corps
_CUT = {"nous", "les", "la", "le", "l'", "de", "des", "du", "que", "qui", "où", "et", "ou", "un", "une", "à", "en", "d'", "pour", "par", "avec"}


def _sentence_title(text: str) -> str | None:
    """Raison pour laquelle un titre ressemble à une phrase du corps (None si rien de net). Prudent : un titre peut être une question."""
    t = text.replace("\\", "").replace("’", "'")
    w = t.split()
    if w[0].lower() in _OPENERS:
        return "commence comme une phrase du texte"
    if len(w) >= 3 and t[-1] not in ".?!»:)\"" and w[-1].lower() in _CUT:
        return "semble coupé (finit par un mot-outil)"
    return None


@dataclass
class Item:
    stage: str
    level: str      # "erreur" | "doute" | "piste" (proposition peu probable : montrée sur demande, ne bloque rien)
    code: str
    key: str        # identifiant stable (indépendant des numéros de ligne)
    message: str
    where: str = ""
    data: dict = field(default_factory=dict)  # précisions pour l'interface (ex. rang d'un repère dans sa ligne)

    @property
    def id(self) -> str:
        return f"{self.stage}:{self.code}:{self.key}"


def _slug(text: str, n: int = 40) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))  # sans accents
    return re.sub(r"[^a-z0-9]+", "-", plain.replace("\\", "").lower()).strip("-")[:n]


class _Key(str):
    """Clé d'un élément ; `base` : la même sans son suffixe d'occurrence."""
    base = ""


class _Seen(dict):
    """Occurrences déjà comptées d'un texte. `gone` {clé sans suffixe : [(fichier, ligne)]} : passages dont la réponse a fait disparaître la
    question ; ils gardent leur place, sinon la question jumelle suivante prendrait leur identifiant, et donc leur réponse."""
    def __init__(self, gone: dict | None = None):
        super().__init__()
        self.gone = gone or {}


def _once(seen: dict, slug: str, at: tuple | None = None) -> str:
    """Suffixe d'occurrence pour que deux titres identiques aient des identifiants distincts ; `at` : (fichier, ligne) du passage."""
    gone = seen.gone.get(slug, []) if at and isinstance(seen, _Seen) else []
    while gone and gone[0] <= at:
        seen[slug] = seen.get(slug, 0) + (gone.pop(0) < at)  # même ligne : le passage est encore compté, pas deux fois
    seen[slug] = seen.get(slug, 0) + 1
    key = _Key(slug if seen[slug] == 1 else f"{slug}-{seen[slug]}")
    key.base = slug
    return key


def find(text: str, rec: dict) -> int | None:
    """Position (caractère) du contexte suivi de la zone d'après, la plus proche de la ligne de la décision."""
    for target, lead in ((rec["contexte"] + rec["apres"] + rec["suite"], 0), (rec["apres"] + rec["suite"], len(rec["contexte"])) if len(rec["apres"] + rec["suite"]) >= 10 else ("", 0),
                         (rec["contexte"] + rec["apres"], 0) if len(rec["apres"]) >= 10 else ("", 0)):
        hits, i = [], text.find(target)  # essais suivants sans le contexte, puis sans la suite : le texte voisin a pu être modifié depuis
        while i >= 0 and target:
            hits.append(i - lead)  # position où le contexte AURAIT commencé : les appelants y ajoutent sa longueur
            i = text.find(target, i + 1)
        if hits:
            return min(hits, key=lambda i: abs(text.count("\n", 0, max(i + lead, 0)) + 1 - rec["ligne"]))
    return None


def _gone(state: dict, texts: list, *codes: str) -> _Seen:
    """Compteur d'occurrences pour les questions `codes` des fichiers `texts` [(nom, Markdown)], avec les passages déjà réglés."""
    out, mds = {}, dict(texts)
    for k, rec in state.get("decisions", {}).items():
        name = rec["fichier"].rsplit("/", 1)[-1]
        if rec.get("base") and k.split(":")[1] in codes and name in mds:
            i = find(mds[name], rec)
            ln = rec["ligne"] if i is None else mds[name].count("\n", 0, i + len(rec["contexte"])) + 1
            out.setdefault(rec["base"], []).append((name, ln))
    return _Seen({k: sorted(v) for k, v in out.items()})


_LEAD = re.compile(r"^([A-ZÀ-Ý][^.!?:;\n]{2,28})\.\s+(?P<dash>[—–-]\s+)?\S")  # « Remarque. — Nous devons… »


def _run_in_titles(name: str, md: str, state: dict = {}) -> list[Item]:
    """Paragraphe qui s'ouvre comme un intertitre (« Remarque. — … ») : introduit par un tiret, ou même mot qu'un vrai titre du texte."""
    lines = md.split("\n")
    heads = {title_key(m.group(2)) for l in lines if (m := re.match(r"^(#{1,6}) (.+)$", l))}
    items, seen, fence = [], _gone(state, [(name, md)], "intertitre_incorpore"), False
    for ln, line in enumerate(lines, 1):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        m = _LEAD.match(line) if not fence and (ln == 1 or not lines[ln - 2].strip()) else None
        if not m or len(m.group(1).split()) > 3 or markers(line) or re.match(r"^(#|>|[-*+] |\d|<!--|\[\^)", line):
            continue
        if m.group("dash") or title_key(m.group(1)) in heads:
            lead = m.group(1)
            items.append(Item("structure", "doute", "intertitre_incorpore", _once(seen, _slug(lead), (name, ln)),
                              f"« {lead}. » ouvre ce paragraphe comme un intertitre : en faire un sous-titre ?", f"{name}:{ln}"))
    return items


_NOT_PROSE = re.compile(r"^(#|>|[-*+] |\d+[.)] |\||<!--|\[\^|```|~~~|    )")


def isolated_lines(md: str) -> list[tuple[int, str, bool]]:
    """Lignes seules entre deux lignes vides, courtes, suivies d'un long paragraphe : des titres non marqués possibles.
    [(ligne, texte, probable)] ; probable = sans ponctuation finale de phrase (une question reste probable)."""
    blocks, cur, start = [], [], 0
    for n, line in enumerate(md.split("\n") + [""], 1):
        if line.strip():
            start, cur = (n if not cur else start), cur + [line]
        elif cur:
            blocks.append((start, cur))
            cur = []
    out = []
    for k, (ln, lines) in enumerate(blocks):
        t = lines[0].strip()
        if len(lines) > 1 or _NOT_PROSE.match(t) or not 2 <= len(t) <= 90 or not (t[0].isupper() or t[0].isdigit() or t[0] in "«“\""):
            continue
        nxt = k + 1  # un titre peut être suivi d'un autre (chapitre puis intertitre) avant le texte
        while nxt < len(blocks) and nxt <= k + 2 and len(blocks[nxt][1]) == 1 and len(blocks[nxt][1][0]) <= 90:
            nxt += 1
        after = " ".join(blocks[nxt][1]) if nxt < len(blocks) else ""
        before = " ".join(blocks[k - 1][1]) if k else ""
        end = t.rstrip("*_ ")[-1]
        # une ligne qui annonce la suite (« … : ») n'est pas un titre, ni celle qui suit une annonce
        # ni celle qui précède une citation (« Engels écrit » puis « … », ou une citation en retrait `>`) : elle l'introduit
        if after.startswith("#") or len(after) < 120 or before.rstrip().endswith(":") or end == ":" or after[:1] in "«“\">":
            continue
        out.append((ln, t, end not in ".,;…" and not _sentence_title(t)))
    return out


def _phrases(name: str, md: str, state: dict = {}) -> list[Item]:
    seen = _gone(state, [(name, md)], "phrase_titre")
    return [Item("phrases", "doute" if probable else "piste", "phrase_titre", _once(seen, _slug(text), (name, ln)),
                 f"« {text[:60]} » est seule sur sa ligne, avant un long paragraphe : un titre non marqué ?", f"{name}:{ln}")
            for ln, text, probable in isolated_lines(md)]


def _signaled(name: str, md: str, signals: list) -> list[Item]:
    """Titres que l'utilisateur a signalés comme différents de la table des matières (config/revision.yaml, `signales:`)."""
    seen, items = {}, []
    for ln, line in enumerate(md.split("\n"), 1):
        if (m := re.match(r"^#{1,6} (.+)$", line)) and (key := _once(seen, _slug(m.group(1).strip()))) in signals:
            items.append(Item("table_des_matieres", "erreur", "titre_signale", key,
                              f"« {m.group(1).strip()[:60]} » : signalé comme différent de la table des matières ; corriger le titre", f"{name}:{ln}"))
    return items


def _structure(name: str, md: str, rubrics: dict | None, state: dict = {}) -> list[Item]:
    items, prev, seen = _run_in_titles(name, md, state), None, _gone(state, [(name, md)], "saut_niveau", "titre_long", "titre_phrase")
    for ln, line in enumerate(md.split("\n"), 1):
        m = re.match(r"^(#{1,6}) (.+)$", line)
        if not m:
            continue
        level, text = len(m.group(1)), m.group(2).strip()
        key = _once(seen, _slug(text), (name, ln))
        if prev is not None and level > prev + 1:
            items.append(Item("structure", "erreur", "saut_niveau", key,
                              f"saut de niveau : titre de niveau {prev} puis de niveau {level} (« {text[:50]} »)", f"{name}:{ln}"))
        if len(text) > LONG_TITLE:
            items.append(Item("structure", "doute", "titre_long", key,
                              f"titre de {len(text)} caractères (« {text[:40]}… ») : un titre ou un paragraphe ?", f"{name}:{ln}"))
        if reason := _sentence_title(text):
            items.append(Item("structure", "doute", "titre_phrase", key,
                              f"« {text[:50]} » {reason} : un titre ou un paragraphe ?", f"{name}:{ln}"))
        prev = level
    heads = [(n, title_key(m.group(1))) for n, l in enumerate(md.split("\n"), 1) if (m := re.match(r"#{1,6} (.+)$", l))]
    for c in pending_rubrics(md, rubrics):
        first = next((n for n, k in heads if k == c["key"]), 0)  # bulle à côté de la première occurrence
        lv = ", ".join(f"niveau {l} x{n}" for l, n in c["levels"].items())
        items.append(Item("structure", "erreur" if c["irregular"] else "doute", "rubrique", _slug(c["key"]),
                          f"« {c['title']} » : {c['count']} fois ({lv}"
                          + (", niveaux différents" if c["irregular"] else "") + ") : choisir sa mise en page (python main.py rubriques)", f"{name}:{first}" if first else name, {"titre": c["title"], "fois": c["count"]}))
    return items


_DECIMAL = re.compile(r"^(\d+(?:\.\d+)+)\.?\s")
_NUMBERED = re.compile(r"^(\d+)\\?[.)]\s")


def _levels_guess(name: str, md: str, state: dict = {}) -> list[Item]:
    """Niveaux de titres que la numérotation ou l'ordre Partie > Chapitre contredit (sans style, l'import ne sait pas les donner) :
    « 1.2 » sous « 1 », un « Chapitre » sous sa « Partie ». Proposition seulement."""
    from .importers.odt import CHAPTER, PART
    items, seen, last_num, part = [], _gone(state, [(name, md)], "niveau_suppose"), {}, None  # last_num : numéro -> niveau
    for ln, line in enumerate(md.split("\n"), 1):
        m = re.match(r"^(#{1,6}) (.+)$", line)
        if not m:
            continue
        level, text = len(m.group(1)), m.group(2).strip()
        plain, want, why = text.replace("\\", ""), None, ""
        if (d := _DECIMAL.match(plain)):
            up = d.group(1).rsplit(".", 1)[0]
            if up in last_num:
                want, why = last_num[up] + 1, f"« {up} » est au niveau {last_num[up]}"
            last_num[d.group(1)] = want or level
        elif (n := _NUMBERED.match(plain)):
            last_num[n.group(1)] = level
        if PART.match(plain):
            part = level
        elif part is not None and CHAPTER.match(plain) and level <= part and want is None:
            want, why = part + 1, f"elle suit une partie de niveau {part}"
        if want and want != level and want <= 6:
            items.append(Item("structure", "doute", "niveau_suppose", _once(seen, _slug(text), (name, ln)),
                              f"« {text[:50]} » est au niveau {level}, mais {why} : niveau {want} ?", f"{name}:{ln}", {"propose": want}))
    return items


def _top_level(name: str, md: str, declared: bool) -> list[Item]:
    """Que représente le niveau supérieur (`#`) : une partie ou un chapitre ? Question posée tant que `top_level:` n'est pas écrit dans
    config/publication.yaml (hiérarchie relative : le moteur ne présuppose pas le nom des niveaux)."""
    tops = [m.group(1).strip() for l in md.splitlines() if (m := re.match(r"^# (.+)$", l))]
    if declared or not tops:
        return []
    from .importers.odt import CHAPTER, PART
    hint = ("les titres de niveau 1 ressemblent à des parties (« %s »)" % tops[0][:40] if any(PART.match(t.replace("\\", "")) for t in tops)
            else "les titres de niveau 1 ressemblent à des chapitres (« %s »)" % tops[0][:40] if any(CHAPTER.match(t.replace("\\", "")) for t in tops)
            else "exemple : « %s »" % tops[0][:40])
    return [Item("structure", "doute", "niveau_superieur", "top",
                 f"{len(tops)} titre(s) de niveau 1 ({hint}) : représentent-ils des parties ou des chapitres ? "
                 "Répondre par `top_level: part` ou `top_level: chapter` dans config/publication.yaml.", name)]


def _typed(name: str, md: str, cfg: dict, declared: bool) -> list[Item]:
    """La charte numérote les titres et le texte a déjà des numéros tapés (« I. Bourgeois… ») : lesquels garder ? Question posée tant que
    `numbers.typed` n'est pas écrit dans config/publication.yaml (cf. build.typed_numbers)."""
    from .build import _NUMBERING
    if declared or cfg["numbering"] == "none":
        return []
    deepest = _NUMBERING[cfg["numbering"]] + 1 + (cfg["top_level"] == "part")
    runs = [r for r in numbering_runs(md) if r.kind == "titres" and r.level <= deepest]
    if not runs:
        return []
    first = md.split("\n")[runs[0].items[0].line - 1].lstrip("# ")
    return [Item("structure", "doute", "numeros_tapes", "numeros",
                 f"{sum(len(r.items) for r in runs)} titre(s) ont un numéro tapé (« {first[:50]} ») et la charte numérote aussi : "
                 "`numbers.typed: hide` (ceux de la charte), `keep` (les deux) ou `numbering: none` (ceux du texte) dans config/publication.yaml.",
                 f"{name}:{runs[0].items[0].line}", {"exemple": first[:60]})]


def _toc(name: str, md: str) -> list[Item]:
    return [Item("table_des_matieres", "doute", "table_presente", "toc",
                 "une « Table des matières » figure dans le texte : la garder, la retirer ou la régénérer ?", f"{name}:{ln}")
            for ln, line in enumerate(md.split("\n"), 1)
            if re.fullmatch(r"(#+ )?table des mati[èe]res\.?", line.strip().lower())][:1]


def _toc_file(source: Path, mds: list[tuple[str, str]], state: dict = {}) -> list[Item]:
    """Recoupe la table des matières fournie avec les titres de TOUT le livre : une ligne sans titre correspondant est un titre non marqué
    (le paragraphe de même texte est proposé s'il existe) ; un titre absent de la table est un doute."""
    from .importers import TOC_FILE, odt
    if not (source / TOC_FILE).is_file():
        return []
    # même retrait du nombre final que read_toc_file : « Chapitre 3 » y devient « Chapitre »
    norm = lambda s: _slug(re.sub(r"\s*(\[\^[^\]]+\]|\d{1,4})$", "", s.strip()), 200)
    toc = odt.read_toc_file(source / TOC_FILE)
    wanted = {_slug(x, 200) for x in toc}
    heads, paras, items, seen = set(), {}, [], _gone(state, mds, "hors_table")
    for name, md in mds:
        for ln, line in enumerate(md.split("\n"), 1):
            if m := re.match(r"^#{1,6} (.+)$", line):
                heads.add(norm(m.group(1)))
                if norm(m.group(1)) not in wanted:
                    items.append(Item("table_des_matieres", "doute", "hors_table", _once(seen, _slug(m.group(1)), (name, ln)),
                                      f"« {m.group(1).strip()[:60]} » est un titre du texte, mais pas une ligne de la table des matières", f"{name}:{ln}"))
            elif line.strip():
                paras.setdefault(norm(line), f"{name}:{ln}")
    for x in toc:
        if _slug(x, 200) not in heads:
            where = paras.get(_slug(x, 200), "")
            items.append(Item("table_des_matieres", "erreur", "titre_introuvable", _once(seen, _slug(x)),
                              f"« {x[:60]} » est dans la table des matières, mais n'est pas un titre du texte"
                              + (" : le paragraphe de même texte est-il ce titre ?" if where else " (aucun paragraphe de même texte)"),
                              where or TOC_FILE))
    return items


def _lists(name: str, md: str, state: dict = {}) -> list[Item]:
    items, seen = [], _gone(state, [(name, md)], "numerotation_incoherente", "suite_tapee")
    for r in numbering_runs(md):
        if r.kind != "liste" or r.nested and not r.parent.errors:  # une liste intérieure se règle avec celle qui la contient
            continue
        first = md.split("\n")[r.items[0].line - 1]
        key = _once(seen, f"{r.label()}-{_slug(first, 30)}", (name, r.items[0].line))
        span = f"lignes {r.items[0].line}-{r.items[-1].line}"
        where = f"{name}:{r.items[0].line}"
        if r.errors:
            items.append(Item("listes", "erreur", "numerotation_incoherente", key,
                              f"suite « {r.label()} » ({span}) : " + " ; ".join(r.errors), where))
        else:
            items.append(Item("listes", "doute", "suite_tapee", key,
                              f"suite « {r.label()} » de {len(r.items)} éléments tapée à la main ({span}) : la convertir en liste "
                              "(python main.py numerotations --propose)", where))
    return items


INLINE_IMAGE = re.compile(r'!\[(?:[^\]\\]|\\.)*\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)')  # image, avec sa taille éventuelle ; dans une ligne : signe ou formule
LONE_IMAGE = re.compile(r"!\[\]\([^)]*\)\s*")  # figure sans texte : image seule sur sa ligne, crochets vides
_FIG_WORD = re.compile(r"(fig(ure)?|illustration|carte|graphique|planche|sch[ée]ma|photo)\b", re.I)


def _figure_caption(lines: list, i: int):
    """(indice, "dessous" | "dessus") du paragraphe d'une ligne, court, juste sous l'image de la ligne d'indice `i` (sinon juste
    au-dessus), qui peut être son titre ; None sinon. Une phrase finie (« … la carte suivante : ») n'en est pas un, sauf si elle
    commence par « Fig. », « Carte »…"""
    for j, sens in ((i + 2, "dessous"), (i - 2, "dessus")):
        if not 0 <= j < len(lines) or (j and lines[j - 1].strip()) or (j + 1 < len(lines) and lines[j + 1].strip()):
            continue
        c = lines[j].strip()
        if (c and len(c) <= 120 and not re.match(r"(#|\||<!--|>|\[\^|[-*+] |\d+[.)] |!\[)", c)
                and (c[-1] not in ".:;,!?…" or _FIG_WORD.match(c))):
            return j, sens
    return None


def _tables(name: str, md: str, state: dict = {}) -> list[Item]:
    """Chaque tableau (ou texte en colonnes) est à vérifier ; chaque image ou équation perdue à l'import est signalée à sa place."""
    from .importers.odt import MISSING_RE, TABLE_HEAD
    items, seen, lines = [], _gone(state, [(name, md)], "tableau", "titre_tableau", "titre_figure", "image_absente", "formule_image"), md.splitlines()
    wanted = {m[1] for d in state.get("decisions", {}).values() if d.get("choix") == "image" for m in INLINE_IMAGE.finditer(d["apres"])}  # image d'origine choisie dans une bulle : déjà répondu
    for ln, line in enumerate(lines, 1):
        if ln > 1 and "|" in lines[ln - 2] and re.fullmatch(r"\|?(\s*:?-+:?\s*\|)+(\s*:?-+:?\s*)?", line):
            head = lines[ln - 2].strip("| ")
            items.append(Item("tableaux", "doute", "tableau", _once(seen, _slug(head), (name, ln - 1)),
                              f"tableau de {line.count('---')} colonnes (« {head[:60]} ») : vérifier les lignes, les colonnes et l'en-tête", f"{name}:{ln - 1}"))
            # titre possible : paragraphe d'une seule ligne, court, sans ponctuation finale, juste au-dessus du tableau (ou de son indication).
            # Déjà marqué (TABLE_TITLE au-dessus) : la ligne d'avant n'est pas vide, plus de question.
            top = ln - 2 - bool(ln >= 3 and TABLE_HEAD.fullmatch(lines[ln - 3].strip()))  # indice (de 0) de la 1re ligne du tableau
            cand = lines[top - 2] if top >= 2 and not lines[top - 1].strip() else ""
            if (cand.strip() and (top == 2 or not lines[top - 3].strip()) and len(cand) <= 120
                    and not re.match(r"\s*(#|\||<!--|>|\[\^|[-*+] |\d+[.)] )", cand) and not re.sub(r"[\s*]|\[\^[^\]]*\]", "", cand)[-1:] in ".:;,!?…"):
                items.append(Item("tableaux", "doute", "titre_tableau", _once(seen, _slug(cand), (name, top - 1)),
                                  f"« {cand.strip()[:60]} », juste au-dessus d'un tableau : titre du tableau ou texte ?", f"{name}:{top - 1}"))
        if LONE_IMAGE.fullmatch(line) and (cap := _figure_caption(lines, ln - 1)):
            j, sens = cap
            items.append(Item("tableaux", "doute", "titre_figure", _once(seen, _slug(lines[j]), (name, j + 1)),
                              f"« {lines[j].strip()[:60]} », juste {'sous' if sens == 'dessous' else 'au-dessus d'} une image : titre de la figure ou texte ?",
                              f"{name}:{j + 1}", {"sens": sens}))
        for k, m in enumerate([] if INLINE_IMAGE.fullmatch(line.strip()) else INLINE_IMAGE.finditer(line)):
            if m[1] not in wanted:
                items.append(Item("tableaux", "doute", "formule_image", _once(seen, _slug(m[1].rsplit("/", 1)[-1]), (name, ln)),
                                  f"image dans la ligne ({m[1]}) : un signe ou une formule à écrire en texte ?", f"{name}:{ln}", {"rang": k, "image": m[1]}))
        for k, m in enumerate(MISSING_RE.finditer(line)):
            near = (MISSING_RE.sub(" ", line[:m.start()]).strip() or next((l for l in reversed(lines[:ln - 1]) if l.strip()), ""))[-60:]
            items.append(Item("tableaux", "erreur", "image_absente", _once(seen, _slug(near), (name, ln)),
                              f"image ou équation de l'original absente après « …{near} » : la réécrire en texte, ou supprimer le repère si elle est inutile",
                              f"{name}:{ln}", {"rang": k, **({"image": m[1]} if m[1] else {}), **({"texte": m[2]} if m[2] else {})}))
    return items


def _work(cfg: dict) -> list[Item]:
    items = []
    if not str(cfg.get("title", "")).strip():
        items.append(Item("oeuvre", "erreur", "titre_absent", "title", "aucun titre : renseigner `title:` dans config/publication.yaml"))
    if not str(cfg.get("author", "")).strip():
        items.append(Item("oeuvre", "doute", "auteur_absent", "author", "aucun auteur : renseigner `author:` (ou accepter si anonyme)"))
    inner = cfg.get("printing", {}).get("interior", {})
    if inner.get("caliper_mm") is None:  # donnée à demander à l'utilisateur : tranche et marge intérieure en dépendent
        from .build import ROOT, _yaml
        paper = _yaml(ROOT / "profiles" / "papiers.yaml").get(inner.get("paper"), {})
        items.append(Item("impression", "doute", "epaisseur_papier", "caliper",
                          f"épaisseur du papier non renseignée : estimée à {paper.get('estimated_caliper_mm', '?')} mm par feuille "
                          f"({inner.get('paper')}, valeur générique non garantie) ; la tranche et la marge intérieure en dépendent. "
                          "Renseigner `printing: {interior: {caliper_mm: …}}` (valeur de l'imprimeur) ou accepter l'estimation."))
    return items


def _long_heads(pub, texts: list, cfg: dict) -> list[Item]:
    """Titres trop longs pour le titre courant dans le dernier PDF (output/titres_courants.yaml, écrit par build), sauf ceux qui ont
    déjà une forme courte (`running_heads.short`) : placés sur leur ligne de titre."""
    f = Path(pub) / "output" / "titres_courants.yaml"
    short = cfg["running_heads"].get("short") or {}
    items, seen = [], {}
    for title in (yaml.safe_load(f.read_text(encoding="utf-8")) or []) if f.is_file() else []:
        if title in short:
            continue
        where = next((f"{name}:{k}" for name, md in texts for k, l in enumerate(md.split("\n"), 1)
                      if l.startswith("#") and l.lstrip("#").strip() == title), "")
        items.append(Item("courants", "doute", "courant_long", _once(seen, _slug(title)),
                          f"titre trop long pour le haut des pages (rien n'y est imprimé) : « {title} »", where, {"titre": title}))
    return items


def _title_lines(phrases: list, tables: list) -> list[Item]:
    """Une même ligne, seule et juste au-dessus d'un tableau : une seule question, la première (« Titres à confirmer »), qui propose
    aussi « Titre du tableau ». Sa réponse, « Texte » compris, règle les deux."""
    titles, asked = {i.where for i in tables if i.code == "titre_tableau"}, {i.where for i in phrases}
    for i in phrases:
        if i.where in titles:
            i.level, i.data = "doute", {"tableau": True}
    return phrases + [i for i in tables if i.code != "titre_tableau" or i.where not in asked]


_LAST = {}  # {livre: (tout ce dont dépend collect, ses éléments)} : une réponse de l'interface le demande trois fois sur le même texte


def collect(pub) -> list[Item]:
    """Tous les éléments de relecture (acceptés ou non), erreurs d'abord puis dans l'ordre de l'entonnoir. Éléments partagés : lecture seule."""
    from .build import load_config
    from .importers import TOC_FILE
    pub = Path(pub)
    cfg = load_config(pub)
    texts = [(f.name, f.read_text(encoding="utf-8")) for f in sorted((pub / "source").glob("*.md"))]
    full = read_state(pub)
    state = {k: full[k] for k in ("decisions", "signales") if k in full}  # les seules réponses dont dépendent les questions
    own = yaml.load((pub / "config" / "publication.yaml").read_text(encoding="utf-8"), Loader=_LOADER) or {}
    side = [f.read_bytes() if f.is_file() else b"" for f in (pub / "source" / TOC_FILE, pub / "output" / "titres_courants.yaml")]
    key = (texts, cfg, own, state, side)
    last = _LAST.get(str(pub))
    if not last or last[0] != key:
        if len(_LAST) > 3:
            _LAST.clear()
        last = _LAST[str(pub)] = (key, _collect(pub, cfg, texts, own, state))
    return list(last[1])


def _collect(pub: Path, cfg: dict, texts: list, own: dict, state: dict) -> list[Item]:
    items = _work(cfg) + _toc_file(pub / "source", texts, state)
    signals = state.get("signales", [])
    declared, typed = "top_level" in own, "typed" in (own.get("numbers") or {})
    for name, md in texts:
        items += _top_level(name, md, declared) + _typed(name, md, cfg, typed) + _toc(name, md) + _structure(name, md, cfg.get("rubrics"), state) + _levels_guess(name, md, state) + _signaled(name, md, signals)
        items += _lists(name, md, state) + _title_lines(_phrases(name, md, state), _tables(name, md, state))
    items += _long_heads(pub, texts, cfg)
    order = list(STAGES)
    return sorted(items, key=lambda i: (i.level != "erreur", i.level == "piste", order.index(i.stage)))


def _file(pub) -> Path:
    return Path(pub) / "config" / "revision.yaml"


# revision.yaml grossit à chaque modification (300 ko après un long travail) et se relit à chaque clic de l'interface : lecteur et
# écrivain en C de PyYAML (8 fois plus rapides), ceux en Python s'ils manquent
_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_DUMPER = getattr(yaml, "CSafeDumper", yaml.SafeDumper)


@functools.lru_cache(maxsize=2)
def _parsed(text: str) -> bytes:
    return pickle.dumps(yaml.load(text, Loader=_LOADER) or {})


def read_state(pub) -> dict:
    """Contenu de config/revision.yaml ({} s'il n'existe pas). Lu plusieurs fois par action : le même texte n'est analysé qu'une fois ; chaque
    appel reçoit sa copie, que l'appelant peut modifier."""
    f = _file(pub)
    return pickle.loads(_parsed(f.read_text(encoding="utf-8"))) if f.is_file() else {}


def accepted(pub) -> dict:
    return read_state(pub).get("acceptes", {})


def open_items(pub) -> list[Item]:
    done = accepted(pub)
    return [i for i in collect(pub) if i.id not in done and i.level != "piste" and i.stage != "courants"]  # connues après la génération


def accept(pub, ids: list[str] | None = None, stage: str | None = None, motif: str = "accepté") -> list[str]:
    """Accepte des éléments (identifiants) ou tous ceux d'une étape ; écrit config/revision.yaml. Renvoie les identifiants acceptés."""
    items = {i.id: i for i in collect(pub)}
    if stage is not None and stage not in STAGES:
        raise SystemExit(f"Étape inconnue : {stage!r}. Étapes : {', '.join(STAGES)}")
    targets = [i.id for i in items.values() if i.stage == stage] if stage else list(ids or [])
    unknown = [t for t in targets if t not in items]
    if unknown:
        raise SystemExit("Élément inconnu (déjà corrigé, ou faute de frappe) : " + ", ".join(unknown))
    done = accepted(pub)
    done.update({t: motif for t in targets})
    save(pub, {"acceptes": done})
    return targets


def unaccept(pub, item_id: str) -> None:
    """Retire une acceptation (l'élément redevient ouvert) ; sans effet s'il n'était pas accepté."""
    done = accepted(pub)
    done.pop(item_id, None)
    save(pub, {"acceptes": done})


def save(pub, data: dict) -> None:
    """Écrit config/revision.yaml en gardant les clés que `data` ne remplace pas (ex. `relu:` de l'interface)."""
    f = _file(pub)
    f.parent.mkdir(exist_ok=True)
    from .build import write
    write(f, yaml.dump({**read_state(pub), **data}, Dumper=_DUMPER, allow_unicode=True, sort_keys=True))


def report(pub) -> str:
    """Texte de la relecture : œuvre, erreurs ouvertes, doutes ouverts par étape, bilan et commandes pour accepter."""
    from .build import load_config
    cfg = load_config(Path(pub))
    done = accepted(pub)
    items = collect(pub)
    hints = [i for i in items if i.level == "piste" and i.id not in done]
    opened = [i for i in items if i.id not in done and i.level != "piste"]
    lines = [f"Relecture de « {cfg.get('title') or '(sans titre)'} » — {cfg.get('author') or '(sans auteur)'}"]
    errors = [i for i in opened if i.level == "erreur"]
    if errors:
        lines += ["", "ERREURS (à corriger dans le texte, ou à accepter explicitement) :"]
        lines += [f"  [{i.id}]\n      {i.where + ' — ' if i.where else ''}{i.message}" for i in errors]
    doubts = [i for i in opened if i.level == "doute"]
    for stage, name in STAGES.items():
        mine = [i for i in doubts if i.stage == stage]
        if mine:
            lines += ["", f"À VÉRIFIER — {name} :"]
            lines += [f"  [{i.id}]\n      {i.where + ' — ' if i.where else ''}{i.message}" for i in mine]
    if hints:
        lines += ["", f"{len(hints)} autre(s) phrase(s) isolée(s), peu probables comme titres : voir l'interface (python main.py interface)."]
    accepted_now = [i for i in items if i.id in done]
    obsolete = [k for k in done if k not in {i.id for i in items}]
    lines += ["", f"Bilan : {len(opened)} élément(s) ouvert(s) ({len(errors)} erreur(s), {len(doubts)} doute(s)) ; {len(accepted_now)} accepté(s)"
              + (f" ; {len(obsolete)} acceptation(s) obsolète(s) à retirer de config/revision.yaml" if obsolete else "")]
    lines.append("build : bloqué tant qu'il reste des éléments ouverts (--force pour passer outre)." if opened
                 else "build : relecture terminée, rien ne bloque.")
    if opened:
        lines.append('Accepter : python main.py revision <dossier> --accepter ID [ID…] [--motif "…"]  ou  --accepter-etape ETAPE '
                     f"({', '.join(STAGES)})")
    return "\n".join(lines)
