"""Interface de relecture (phase 3, étape 1) : un serveur local (bibliothèque standard) sert une page et le livre en JSON.

Le texte reste `source/*.md`, les réponses restent `config/revision.yaml` : tout est lisible et modifiable sans l'interface.
Une décision qui change le texte garde le passage d'avant et celui d'après (`decisions:` dans config/revision.yaml) : elle s'annule
seule, sans toucher au reste du travail, tant que ce passage n'a pas été modifié entre-temps.
Le serveur n'écoute que l'ordinateur lui-même (127.0.0.1) et refuse les requêtes venues d'un autre site.
"""
import collections
import functools
import html
import itertools
import json
import re
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import yaml
from markdown_it import MarkdownIt

from . import reglages, revision, rubriques
from . import build as _build
from .build import BASE_STYLES, ROOT, load_config, write
from .importers.odt import MERGED, MISSING_RE, TABLE_HEAD, TABLE_TITLE, table_directive, table_head
from .mdtex import EM_CLOSE, EM_OPEN, LINE_CHARS, NOINDENT, citations, head_case
from .numerotations import detect as numbering_runs, propose

_MD = MarkdownIt("commonmark", {"html": True}).enable("table")
# HTML laissé tel quel dans la page : `<br>`, les repères `<!-- … -->` et les appels de note de _render. Le reste est montré comme du texte :
# un fichier importé ne doit pas pouvoir agir dans l'interface (`<img onerror=…>`).
_SAFE_HTML = re.compile(r'(<br\s*/?>|<!--(?!-?>)(?:(?!--!?>)[\s\S])*-->|<sup class="note" data-n="[^"<>&]*" tabindex="0">|</sup>)')


def _html_token(self, tokens, idx, options, env) -> str:
    return "".join(p if k % 2 else html.escape(p) for k, p in enumerate(_SAFE_HTML.split(tokens[idx].content)))


_MD.add_render_rule("html_inline", _html_token)
_MD.add_render_rule("html_block", _html_token)
_DIRECTIVE = re.compile(r"<!--\s*liste\s*:\s*([1aAiI])\s*[.)]\s*-->")
_NOTE_REF = re.compile(r"\[\^([^\]]+)\]")
STEPS = {"titres": "Structure", "listes": "Listes", "tableaux": "Tableaux et formules", "livre": "Titre, auteur, papier", "mise": "Mise en page", "pdf": "PDF provisoire",
         "courants": "Finitions"}
_STEP_OF = {"table_des_matieres": "titres", "structure": "titres", "phrases": "titres", "listes": "listes", "tableaux": "tableaux",
            "oeuvre": "livre", "impression": "livre", "courants": "courants"}
# Palette pour écrire une formule sans copier-coller : seulement des signes que la police du livre (Libertinus) dessine
# « {//} » : fraction à barre (mdtex)
SYMBOLES = [("Opérations", "{//} + − × ÷ · ± = ≠ ≈ ≡ < > ≤ ≥ ∞ √ ∑ ∏ ∫ ∂ ∆ ∇ ° ′ ″ ‰ ½ ¼ ¾"),
            ("Exposants", "⁰ ¹ ² ³ ⁴ ⁵ ⁶ ⁷ ⁸ ⁹ ⁺ ⁻ ⁼ ⁽ ⁾ ⁿ ⁱ"), ("Indices", "₀ ₁ ₂ ₃ ₄ ₅ ₆ ₇ ₈ ₉ ₊ ₋ ₌ ₍ ₎ ₙ ₓ ₐ ₑ ₒ"),
            ("Flèches et logique", "→ ← ↔ ⇒ ⇐ ⇔ ↑ ↓ ∈ ∉ ⊂ ⊃ ∪ ∩ ∅ ∀ ∃ ¬ ∧ ∨ ∝ ∼"),
            ("Grec", "α β γ δ ε ζ η θ ι κ λ μ ν ξ π ρ σ τ υ φ χ ψ ω Γ Δ Θ Λ Ξ Π Σ Φ Ψ Ω")]
LOT = "titres:lot"  # validation groupée des titres (pas un élément du moteur : rien ne bloque la génération)
PALETTE = [[n, s.split()] for n, s in SYMBOLES]


def _blocks(md: str) -> list[tuple[int, str]]:
    """[(première ligne, texte)] : paragraphes séparés par une ligne vide ; un bloc de code reste entier."""
    out, cur, start, fence = [], [], 0, False
    for n, line in enumerate(md.split("\n"), 1):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        if line.strip() or fence:
            if not cur:
                start = n
            cur.append(line)
        elif cur:
            out.append((start, "\n".join(cur)))
            cur = []
    if cur:
        out.append((start, "\n".join(cur)))
    return out


def _table_html(html: str, head: int, harmonize: bool = False) -> str:
    """Tableau comme dans le livre : cellules fusionnées (MERGED) réunies à leur voisine de gauche, `head` lignes d'en-tête,
    en-tête sans italique et à majuscule initiale si `harmonize`."""
    n = itertools.count()  # rang de la ligne

    def row(m):
        r = re.sub(r"<(t[hd])[^>]*>((?:(?!</t[hd]>).)*)</t[hd]>((?:\s*<t[hd][^>]*>&lt;</t[hd]>)+)",
                   lambda c: f'<{c[1]} colspan="{c[3].count("&lt;") + 1}">{c[2]}</{c[1]}>', m[0], flags=re.S)
        is_head = next(n) < head
        if is_head and harmonize:
            r = re.sub(r"(<t[hd][^>]*>)(.*?)(</t[hd]>)", lambda c: c[1] + head_case(re.sub(r"</?em>", "", c[2])) + c[3], r, flags=re.S)
        return re.sub(r"<(/?)t[hd]\b", r"<\1" + ("th" if is_head else "td"), r)

    return re.sub(r"<tr>.*?</tr>", row, html, flags=re.S)


def _table_at(lines: list[str], ln: int) -> tuple[int, int, int, bool, list | None]:
    """Tableau dont la 1re ligne est `lines[ln - 1]` : (début, avec son indication éventuelle ; fin exclue ; lignes d'en-tête ; en-tête d'origine ;
    largeurs d'origine)."""
    m = TABLE_HEAD.fullmatch(lines[ln - 2].strip()) if ln >= 2 else None
    end = ln - 1
    while end < len(lines) and lines[end].strip():
        end += 1
    return (ln - 2 if m else ln - 1, end, *table_head(m))


def _cells(row: str) -> list[str]:
    """Cases d'une ligne de tableau Markdown (« \\| » est un trait dans une case, pas un séparateur)."""
    return [c.strip() for c in re.split(r"(?<!\\)\|", row.strip().strip("|"))]


def _table_text(rows: list[str]) -> list[str]:
    """Un faux tableau en paragraphes : chaque case non vide (et chaque alinéa d'une case), ligne après ligne."""
    cells = (c.strip().replace("\\|", "|") for r in rows for c in re.split(r"(?<!\\)\|", r.strip().strip("|")))
    return [p.strip() for c in cells if c and c != MERGED for p in re.split(r"<br\s*/?>", c) if p.strip()]


def _state(pub) -> dict:
    return revision.read_state(pub)


def _levels(cfg) -> dict:
    return ({1: "Partie", 2: "Chapitre", 3: "Intertitre", 4: "Sous-intertitre"} if cfg.get("top_level") == "part"
            else {1: "Chapitre", 2: "Intertitre", 3: "Sous-intertitre"})


def _line(pub, where: str) -> tuple[Path, int] | tuple[None, None]:
    if ":" not in where or where.endswith(".txt") or not where.rsplit(":", 1)[1].isdigit():
        return None, None
    name, ln = where.rsplit(":", 1)
    return Path(pub) / "source" / name, int(ln)


def _run_of(md: str, ln: int):
    """La suite de numéros d'un élément « listes », qui commence à la ligne `ln`, et ses suites intérieures."""
    runs = numbering_runs(md)
    run = next((r for r in runs if r.kind == "liste" and r.items[0].line == ln), None)
    inside = [r for r in runs if r.nested and r.parent is run] if run else []
    return run, inside


def describe(pub, item, cfg, texts: dict | None = None) -> dict:
    """Question, explication et choix proposés pour un élément de relecture (textes pour l'utilisateur, pas pour le terminal)."""
    lv, c = _levels(cfg), item.code
    keep = {"cle": "accepter", "libelle": "Laisser tel quel"}
    niveaux = lambda sauf=None: [{"cle": f"niveau:{n}", "libelle": nom} for n, nom in lv.items() if n != sauf]
    texte = {"cle": "texte", "libelle": "Texte"}
    path, ln = _line(pub, item.where)
    current, texts = None, texts if texts is not None else {}
    read = lambda f: texts[f.name] if f.name in texts else texts.setdefault(f.name, f.read_text(encoding="utf-8"))
    lines_of = lambda f: texts.get(("lignes", f.name)) or texts.setdefault(("lignes", f.name), read(f).split("\n"))  # découpé une fois pour toutes les bulles (lecture seule)
    if path and path.is_file() and ln:
        m = re.match(r"^(#{1,6}) ", lines_of(path)[ln - 1])
        current = len(m.group(1)) if m else None
    # textes de la bulle, à côté du passage : courts, sans répéter le passage (le message complet reste pour la ligne de commande)
    msg = lambda pat: (m.group(1) if (m := re.search(pat, item.message)) else "")
    nom = lambda n: lv.get(n, f"titre de niveau {n}").lower()
    d = {"question": "", "detail": item.message[:1].upper() + item.message[1:] + ("" if item.message.endswith(".") else "."), "choix": [keep], "champ": None}
    if c in ("titre_phrase", "titre_long"):
        why = f"Très long pour un titre ({msg(r'titre de (\d+) caractères')} signes)." if c == "titre_long" else msg(r"» (.+) : un titre ou un paragraphe").capitalize() + "."
        d.update(question="Titre ou paragraphe ?", detail=why, choix=[keep] + niveaux(current) + [texte])
    elif c == "niveau_suppose":
        want = item.data.get("propose")
        d.update(question="Quel niveau pour ce titre ?", detail=f"Suggéré : {nom(want)}, car " + re.sub(r"est au niveau (\d)", lambda m: f"est un {nom(int(m.group(1)))}",
                                                                                     msg(r"mais (.+) : niveau")) + ".",
                 choix=[o for o in niveaux(current) if o["cle"] == f"niveau:{want}"] + [keep])
    elif c == "saut_niveau":
        a, b = (int(x) for x in re.findall(r"niveau (\d)", item.message)[:2])
        d.update(question="Quel niveau pour ce titre ?", detail=f"Un niveau est sauté : {nom(b)} juste après un {nom(a)}.", choix=niveaux(current) + [keep])
    elif c == "phrase_titre":  # seulement les boutons, comme validé sur la maquette
        d.update(detail="", choix=niveaux() + [{"cle": "accepter", "libelle": "Texte"}])
        if item.data.get("tableau"):
            above = _caption_above(lines_of(path), ln) if path and path.is_file() and ln else ""
            d.update(detail="Cette ligne est juste au-dessus d'un tableau\u00a0: c'est peut-être son titre."
                     + (f" S'il commence à la ligne du dessus (« {_short(above)} »), choisissez « Titre du tableau, avec la ligne du dessus »." if above else ""),
                     choix=[{"cle": "titre-tableau", "libelle": "Titre du tableau"}]
                     + ([{"cle": "titre-tableau-2", "libelle": "Titre du tableau, avec la ligne du dessus"}] if above else []) + d["choix"])
    elif c == "hors_table":
        d.update(question="Absent de la table des matières", detail="Ce titre n'est pas dans la table des matières du document : est-ce bien un titre ?", choix=[{"cle": "accepter", "libelle": "Le garder"}] + niveaux(current) + [texte])
    elif c == "titre_introuvable":
        d.update(question="Titre de la table des matières introuvable", detail=f"« {msg(r'« (.*?) » est dans')} »" + (" : est-ce ce paragraphe ?" if path else "."),
                 choix=([{"cle": f"niveau:{n}", "libelle": f"Marquer comme {nom.lower()}"} for n, nom in lv.items()] if path else [])
                 + [{"cle": "accepter", "libelle": "Ignorer"}])
    elif c == "titre_signale":
        d.update(question="Différent de la table des matières", detail="Corrigez le titre (✎ Modifier), puis cliquez « Corrigé ».",
                 choix=[{"cle": "accepter", "libelle": "Corrigé"}, {"cle": "designaler", "libelle": "Ne plus signaler"}])
    elif c == "niveau_superieur":
        n, ex = msg(r"^(\d+) titre"), msg(r"« (.*?) »")
        like = " Ils ressemblent à des parties." if "à des parties" in item.message else " Ils ressemblent à des chapitres." if "à des chapitres" in item.message else ""
        d.update(question="Titres de premier niveau : parties ou chapitres ?",
                 detail=f"Le livre a {n} grand{'s' * (n != '1')} titre{'s' * (n != '1')}" + (f", comme « {ex} »" if ex else "") + f".{like} Une partie s'ouvre sur sa propre page et regroupe des chapitres.",
                 choix=[{"cle": "top:part", "libelle": "Des parties"}, {"cle": "top:chapter", "libelle": "Des chapitres"}])
    elif c == "rubrique":
        t, n = item.data.get("titre", ""), item.data.get("fois", 2)
        d.update(question="Même titre plusieurs fois",
                 detail=f"« {t} » revient {n} fois dans le livre : c'est une rubrique répétée (comme « Lecture » ou « Questions »). "
                 f"Comment l'imprimer ? Le choix vaut pour les {n} à la fois."
                 + (" Attention : ces titres ne sont pas tous au même niveau ; vérifiez-les dans le plan du livre." if item.level == "erreur" else ""),
                 choix=[{"cle": "rubrique:section", "libelle": "Comme les autres titres (conseillé)"},
                        {"cle": "rubrique:page", "libelle": "Seul sur sa page, le texte reprend à la page suivante"},
                        {"cle": "rubrique:inline", "libelle": "Petit titre centré, sans saut de page"}])
    elif c == "numeros_tapes":
        d.update(question="Numéros des titres en double",
                 detail=f"Les titres ont des numéros tapés dans le texte (« {item.data.get('exemple', '')} »), et la charte en met aussi : "
                 "on lirait les deux. Le choix vaut pour tout le livre ; le texte n'est pas modifié.",
                 choix=[{"cle": "typed:hide", "libelle": "Garder ceux de la charte (conseillé)"},
                        {"cle": "typed:none", "libelle": "Garder ceux du texte"}, {"cle": "typed:keep", "libelle": "Garder les deux"}])
    elif c == "table_presente":
        d.update(question="Table des matières écrite dans le texte", detail="Le livre a déjà sa propre table des matières (⚙ Réglages). Si celle-ci fait double emploi, supprimez-la.", choix=[{"cle": "accepter", "libelle": "La garder"}])
    elif c == "intertitre_incorpore":
        d.update(question="En faire un intertitre ?", detail=f"« {msg(r'« (.*?) » ouvre')} » ouvre le paragraphe.",
                 choix=[{"cle": "intertitre", "libelle": "En faire un intertitre"}, keep])
    elif c in ("suite_tapee", "numerotation_incoherente") and path and path.is_file():
        run, inside = _run_of(read(path), ln)
        if c == "numerotation_incoherente":  # « ligne 177 : numéro 9 au lieu de 7 (saut) » -> « Le numéro 9 vient après le 6 : il manque le 7. »
            said = []
            for e in item.message.split(" : ", 1)[-1].split(" ; "):
                if m := re.search(r"numéro (\w+) au lieu de (\w+)", e):
                    said.append(f"le numéro {m[1]} arrive à la place du {m[2]} : un numéro manque ou est mal tapé")
                elif m := re.search(r"numéro (\w+) répété", e):
                    said.append(f"le numéro {m[1]} revient deux fois")
            d.update(question="Numérotation à vérifier", detail=(" ; ".join(said) or "la suite des numéros n'est pas régulière").capitalize()
                     + ". Corrigez le numéro dans le texte (✎ Modifier), ou laissez tel quel.")
        elif run:
            more = "".join(f" Elle contient la liste « {r.label()} » ({len(r.items)} éléments), à l'intérieur de son élément "
                           f"« {r.parent_item.marker.value} »." for r in inside)
            d.update(question="Convertir en liste ?", detail=f"Une numérotation « {run.label()} » de {len(run.items)} éléments est tapée à la main. En liste, les numéros sont alignés et les lignes suivantes en retrait.{more}",
                     choix=[{"cle": "convertir", "libelle": "Convertir en liste" + (", avec la liste intérieure en retrait" if inside else "")}]
                     + ([{"cle": "convertir-plat", "libelle": "Convertir, tout au même niveau"}] if inside else []) + [keep])
    elif c == "tableau":
        rows, head, original, first, widths = 0, 1, False, [], None
        if path and path.is_file() and ln:
            lines = lines_of(path)
            _, end, head, original, widths = _table_at(lines, ln)
            rows, first = end - ln, _cells(lines[ln - 1])  # rows : sans la ligne de séparation « --- »
        # 1re ligne = une seule case fusionnée sur toute la largeur : c'est souvent le titre du tableau
        titled = rows >= 3 and len(first) > 1 and first[0] and all(c == MERGED for c in first[1:])
        en_tete = lambda n: "Pas d'en-tête" if n == 0 else f"{n} ligne{'s' * (n > 1)} d'en-tête"
        harmonized = cfg["tables"]["header"] == "harmonized" and head > 0  # sinon l'en-tête est déjà tel que dans le fichier
        d.update(question="Ce tableau est-il correct ?",
                 detail=f"{msg(r'tableau de (\d+) colonnes')} colonnes, {rows} lignes dont {en_tete(head).lower().replace('pas d', 'aucune ligne d')}. "
                        "L'en-tête est en gras et répété en haut de chaque page"
                        + ((", tel que dans le fichier d'origine." if original else ", sans italique, avec une majuscule initiale.") if harmonized else "."),
                 choix=[{"cle": "accepter", "libelle": "Oui, il est correct"}]
                 + ([{"cle": "titre-ligne1", "libelle": "La 1re ligne est son titre"}] if titled else [])
                 + [{"cle": f"entete:{n}", "libelle": en_tete(n)} for n in range(min(4, rows)) if n != head]
                 + ([{"cle": "entete-harmonise", "libelle": "Harmoniser l'en-tête"} if original else
                     {"cle": "entete-origine", "libelle": "En-tête tel que dans le fichier"}] if harmonized else [])
                 + ([{"cle": "colonnes-egales", "libelle": "Colonnes de même largeur"}] if len(first) > 1 and len(set(widths or [])) != 1 else [])
                 + [{"cle": "pas-tableau", "libelle": "Ce n'est pas un tableau : le mettre en texte"}])
    elif c == "titre_tableau":
        above = _caption_above(lines_of(path), ln) if path and path.is_file() and ln else ""
        d.update(question="Titre du tableau ?", detail="Cette ligne, juste au-dessus du tableau, en est-elle le titre ? "
                 "Si oui, elle sera centrée, en gras et toujours collée au tableau."
                 + (f" Si le titre commence à la ligne du dessus (« {_short(above)} »), choisissez « Oui, avec la ligne du dessus »." if above else ""),
                 choix=[{"cle": "titre-tableau", "libelle": "Oui, c'est son titre"}]
                 + ([{"cle": "titre-tableau-2", "libelle": "Oui, avec la ligne du dessus"}] if above else [])
                 + [{"cle": "accepter", "libelle": "Non, c'est du texte"}])
    elif c == "titre_figure":
        sens = "sous" if item.data.get("sens") == "dessous" else "au-dessus de"
        d.update(question="Titre de la figure ?", detail=f"Cette ligne, juste {sens} l'image, en est-elle le titre ? "
                 "Si oui, elle sera imprimée au-dessus de l'image, centrée, en gras, et toujours collée à elle.",
                 choix=[{"cle": "titre-figure", "libelle": "Oui, c'est son titre"}, {"cle": "accepter", "libelle": "Non, c'est du texte"}])
    elif c == "image_absente":
        near = re.search(r"après « …(.*) » :", item.message)
        image, texte = item.data.get("image"), item.data.get("texte", "")
        d.update(question="Formule ou image manquante", **({"image": "/original/" + image} if image else {}),
                 detail=f"Sa place est en orange dans le texte, après « …{near.group(1) if near else ''} ». "
                 + ("Ci-dessous, telle qu'elle est dans le document d'origine." if image else
                    "Le champ propose l'équation du document lue en texte : vérifiez-la (fractions, exposants) avant d'insérer." if texte else
                    "Retrouvez-la dans le document d'origine (cherchez ces mots), puis écrivez-la ici."),
                 champ={"libelle": "Formule ou texte", "valeur": texte}, rang=item.data.get("rang", 0), symboles=PALETTE,
                 choix=[{"cle": "inserer", "libelle": "Insérer"}] + ([{"cle": "image", "libelle": "Mettre l'image d'origine"}] if image else [])
                 + [{"cle": "retirer", "libelle": "Rien ne manque"}])
    elif c == "formule_image":
        d.update(question="Formule en image", image="/original/" + item.data["image"],
                 detail="Une petite image dans la ligne : c'est souvent un signe ou une formule que le fichier d'origine gardait en image. Écrite en texte, "
                 "elle a la police et la taille du livre. Sinon, l'image reste telle quelle.",
                 champ={"libelle": "Formule ou texte", "valeur": ""}, symboles=PALETTE,
                 choix=[{"cle": "inserer", "libelle": "Remplacer par ce texte"}, {"cle": "accepter", "libelle": "Garder l'image"}])
    elif c == "courant_long":
        titre = item.data.get("titre", "")
        d.update(question="Titre courant trop long", detail=f"« {titre} » est trop long pour le haut des pages : rien n'y est imprimé. "
                 "Écrivez une forme courte, qui ne servira qu'en haut des pages (le titre et la table des matières ne changent pas).",
                 champ={"libelle": "Forme courte", "valeur": titre}, choix=[{"cle": "courant", "libelle": "Enregistrer"},
                                                                         {"cle": "accepter", "libelle": "Rien en haut de ces pages"}])
    elif c == "titre_absent":
        d.update(question="Titre du livre", detail="", champ={"libelle": "Titre", "valeur": ""}, choix=[{"cle": "titre", "libelle": "Enregistrer"}])
    elif c == "auteur_absent":
        d.update(question="Auteur du livre", detail="", champ={"libelle": "Auteur", "valeur": ""},
                 choix=[{"cle": "auteur", "libelle": "Enregistrer"}, {"cle": "accepter", "libelle": "Pas d'auteur"}])
    elif c == "epaisseur_papier":
        d.update(question="Épaisseur du papier", detail=f"Estimée à {msg(r'estimée à ([\d.,]+ mm)').replace('.', ',')} par feuille, sans garantie. "
                 "L'épaisseur du dos en dépend : demandez la valeur exacte à l'imprimeur et saisissez-la dans ⚙ Réglages.",
                 choix=[{"cle": "accepter", "libelle": "Garder l'estimation"}])
    return d


def _escape_text(text: str) -> str:
    """Un ancien titre devenu paragraphe ne doit pas devenir une liste (« 1. Titre ») ni une puce."""
    return re.sub(r"^(\d+)([.)] )", r"\1\\\2", re.sub(r"^([-*+] )", r"\\\1", text))


def _short(text: str, n: int = 60) -> str:
    """Un passage cité dans une bulle : sans marques Markdown (*, _, \\), coupé à un mot, « … » s'il est coupé."""
    plain = " ".join(re.sub(r"[*_\\]", "", text).split())
    return plain if len(plain) <= n else plain[:n].rsplit(" ", 1)[0] + "…"


def _caption_above(lines: list, ln: int) -> str:
    """Le paragraphe d'une ligne, court, de texte, juste au-dessus de la ligne `ln` (1re ligne = 1) : début possible d'un titre de tableau
    coupé en deux à l'import ; "" sinon."""
    if ln < 3 or lines[ln - 2].strip() or (ln > 3 and lines[ln - 4].strip()):
        return ""
    above = lines[ln - 3].strip()
    ok = above and len(above) <= 120 and not _PLAIN.match(above) and above[-1] not in ".:;,!?…"  # une phrase n'est pas un début de titre
    return above if ok else ""


def _edit(pub, item, choice: str, value: str) -> tuple[Path, str]:
    """(fichier, nouveau contenu) pour une décision qui change le texte ou la configuration."""
    pub = Path(pub)
    if choice == "courant":  # forme courte du titre courant : running_heads.short dans la configuration du livre
        if not value.strip():
            raise ValueError("Écrivez d'abord la forme courte (ou choisissez « Rien en haut de ces pages »).")
        f = pub / "config" / "publication.yaml"
        key = reglages._scalar(item.data["titre"])  # entre guillemets si le titre en a besoin (« : », « # »…)
        return f, reglages.set_yaml_value(f.read_text(encoding="utf-8"), ["running_heads", "short", key], value.strip())
    if choice.startswith("rubrique:"):  # mise en page d'un titre répété : rubrics dans la configuration du livre
        if choice[9:] not in rubriques.MODES:  # sinon la configuration refuserait ensuite tout chargement du livre
            raise ValueError(f"Mise en page inconnue : {choice[9:]}")
        f = pub / "config" / "publication.yaml"
        key = reglages._scalar(item.data["titre"])
        return f, reglages.set_yaml_value(f.read_text(encoding="utf-8"), ["rubrics", key], choice[9:])
    if choice.startswith("typed:"):  # numéros des titres : ceux de la charte (hide), du texte (numbering: none) ou les deux (keep)
        f = pub / "config" / "publication.yaml"
        path, v = (["numbering"], "none") if choice == "typed:none" else (["numbers", "typed"], choice[6:])
        if v not in ("none", "hide", "keep"):
            raise ValueError(f"Choix inconnu : {choice}")
        return f, reglages.set_yaml_value(f.read_text(encoding="utf-8"), path, v)
    if choice.startswith("top:") or choice in ("titre", "auteur"):
        f = pub / "config" / "publication.yaml"
        key, v = ("top_level", choice[4:]) if choice.startswith("top:") else ("title" if choice == "titre" else "author", value)
        return f, reglages.set_yaml_value(f.read_text(encoding="utf-8"), [key], v)
    path, ln = _line(pub, item.where)
    if not path:
        raise ValueError("Cette question ne correspond à aucune ligne du texte.")
    md = path.read_text(encoding="utf-8")
    lines = md.split("\n")
    line = lines[ln - 1]
    title = re.sub(r"^#{1,6} ", "", line)
    if choice.startswith("niveau:"):
        lines[ln - 1] = "#" * int(choice[7:]) + " " + title
    elif choice == "texte":
        lines[ln - 1] = _escape_text(title)
    elif choice in ("inserer", "retirer", "image"):
        if choice == "image":  # l'image d'origine à la place du repère : figure si elle est seule dans son paragraphe, sinon dans la ligne
            if not item.data.get("image"):
                raise ValueError("Cette formule n'a pas d'image d'origine.")
            choice, value = "inserer", f"![]({item.data['image']})"
        if choice == "inserer" and not value.strip():
            raise ValueError("Écrivez d'abord la formule ou le texte.")
        marks = list((revision.INLINE_IMAGE if item.code == "formule_image" else MISSING_RE).finditer(line))
        k = item.data.get("rang", 0)
        if k >= len(marks):
            raise ValueError("La place de cette formule a changé : rechargez la page.")
        joined, rest = line[:marks[k].start()], line[marks[k].end():]
        if choice == "retirer" and (not rest or rest[0] in " ,.;:)"):  # sans laisser deux espaces ni d'espace avant la ponctuation
            joined = joined.rstrip()
        lines[ln - 1] = joined + (value.strip() if choice == "inserer" else "") + rest
    elif choice == "intertitre":
        m = revision._LEAD.match(line)
        prev = next((len(h.group(1)) for l in reversed(lines[:ln - 1]) if (h := re.match(r"^(#{1,6}) ", l))), 1)
        rest = re.sub(r"^[—–-]\s+", "", line[len(m.group(1)) + 1:].lstrip())
        lines[ln - 1:ln] = ["#" * min(prev + 1, 6) + " " + m.group(1), "", rest]
    elif choice in ("convertir", "convertir-plat"):
        run, inside = _run_of(md, ln)
        if not run:
            raise ValueError("Cette liste a changé : rechargez la page.")
        if choice == "convertir-plat":
            for r in inside:
                r.nested = False
        return path, propose(md, [run] + inside)[0]
    elif choice.startswith("entete") or choice in ("pas-tableau", "titre-ligne1", "colonnes-egales"):
        start, end, head, original, widths = _table_at(lines, ln)
        if choice == "pas-tableau":
            lines[start:end] = "\n\n".join(map(_escape_text, _table_text([lines[ln - 1]] + lines[ln + 1:end]))).split("\n")
        elif choice == "titre-ligne1":  # la case qui couvre la 1re ligne devient le titre, au-dessus ; une ligne d'en-tête de moins
            title = " ".join(_cells(lines[ln - 1])[0].replace("<br>", " ").split())
            lines[start:ln + 2] = [TABLE_TITLE, title, ""] + table_directive(max(head - 1, 0), original, widths) + [lines[ln + 1], lines[ln]]
        elif choice == "colonnes-egales":
            lines[start:ln - 1] = table_directive(head, original, [1] * len(_cells(lines[ln - 1])))
        elif choice.startswith("entete:"):
            lines[start:ln - 1] = table_directive(int(choice[7:]), original, widths)
        else:
            lines[start:ln - 1] = table_directive(head, choice == "entete-origine", widths)
    elif choice == "titre-tableau":
        lines[ln - 1:ln] = [TABLE_TITLE, line]
    elif choice == "titre-figure":  # le paragraphe devient le texte de l'image voisine (entre ses crochets) et disparaît du texte
        img = ln - 3 if item.data.get("sens") == "dessous" else ln + 1  # indice (de 0) de la ligne de l'image
        if not 0 <= img < len(lines) or not revision.LONE_IMAGE.fullmatch(lines[img]):
            raise ValueError("L'image a changé : rechargez la page.")
        new = "![" + line.strip().replace("]", "\\]") + "]" + lines[img][3:]  # « ![] » remplacé par « ![titre] »
        if img < ln:
            lines[img:ln] = [new]
        else:
            lines[ln - 1:img + 1] = [new]
    elif choice == "titre-tableau-2":
        above = _caption_above(lines, ln)
        if not above:
            raise ValueError("La ligne du dessus a changé : rechargez la page.")
        lines[ln - 3:ln] = [TABLE_TITLE, above + " " + line.strip()]
    else:
        raise ValueError(f"Choix inconnu : {choice}")
    return path, "\n".join(lines)


_CONTEXT = 40  # caractères gardés avant et après la zone changée, pour la retrouver même si elle est vide (repère retiré)


def _common(a: str, b: str) -> int:
    """Longueur du début commun, par moitiés : lettre par lettre, un livre de 500 pages prenait une seconde à chaque clic."""
    lo, hi = 0, min(len(a), len(b))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if a[lo:mid] == b[lo:mid] else (lo, mid - 1)
    return lo


def _same(old: str, new: str) -> tuple[int, int]:
    """Longueurs du début et de la fin communs (la fin ne recouvre pas le début)."""
    a = _common(old, new)
    return a, _common(old[a:][::-1], new[a:][::-1])


def _region(old: str, new: str) -> dict:
    """La plus petite zone qui change entre deux textes, au caractère près : {ligne, contexte, avant, apres, suite}."""
    p, s = _same(old, new)
    return {"ligne": new.count("\n", 0, p) + 1, "contexte": new[max(0, p - _CONTEXT):p], "avant": old[p:len(old) - s], "apres": new[p:len(new) - s],
            "suite": new[len(new) - s:len(new) - s + _CONTEXT]}


def _regions(old: str, new: str) -> list[dict]:
    """Une zone (cf. `_region`) par ligne changée, quand les deux textes ont les mêmes lignes, de la dernière à la première : leur contexte est
    celui du texte au moment où chacune serait changée, ce qui permet de les annuler dans l'ordre inverse. Une seule zone garderait, pour un mot
    remplacé partout, le livre entier deux fois."""
    out, i, j = [], len(old), len(new)  # fin de la ligne en cours, dans chaque texte
    lines = list(zip(old.split("\n"), new.split("\n"), strict=True))
    for n in range(len(lines), 0, -1):
        a, b = lines[n - 1]
        if a != b:
            p, s = _same(a, b)
            at = i - len(a) + p
            out.append({"ligne": n, "contexte": old[max(0, at - _CONTEXT):at], "avant": a[p:len(a) - s], "apres": b[p:len(b) - s],
                        "suite": new[j - s:j - s + _CONTEXT]})
        i, j = i - len(a) - 1, j - len(b) - 1
    return out


_find = revision.find


def decide(pub, item_id: str, choice: str, value: str = "") -> None:
    """Applique un choix : accepter, changer le texte ou la configuration, retirer un signalement. Un choix déjà fait est d'abord annulé."""
    pub = Path(pub)
    if choice == "inserer" and not value.strip():  # avant toute annulation : un choix refusé ne doit rien défaire
        raise ValueError("Écrivez d'abord la formule ou le texte.")
    if item_id in _state(pub).get("decisions", {}) or item_id in revision.accepted(pub):
        undo(pub, item_id)
    found = revision.collect(pub)
    items = {i.id: i for i in found}
    if item_id not in items:
        raise ValueError("Cette question n'existe plus (le texte a changé) : rechargez la page.")
    item = items[item_id]
    if choice == "accepter":
        revision.accept(pub, [item_id], motif="accepté dans l'interface")
        return
    if choice == "designaler":
        return set_signal(pub, item.key, False)
    point = describe(pub, item, load_config(pub)) | {"etape": _STEP_OF[item.stage], "niveau": item.level}
    f, new = _edit(pub, item, choice, value)
    zone = _region(f.read_text(encoding="utf-8"), new)
    write(f, new)
    decisions = _state(pub).get("decisions", {})
    decisions[item_id] = {"choix": choice, "valeur": value, "fichier": str(f.relative_to(pub)).replace("\\", "/"), **zone, "point": point}
    revision.save(pub, {"decisions": decisions})
    base = getattr(item.key, "base", "")
    alike = lambda l: sum(i.code == item.code and (i.id == item_id or base != "" and getattr(i.key, "base", "") == base) for i in l)
    left = revision.collect(pub)
    if alike(left) < alike(found):  # la question a disparu : sa place est gardée, pour qu'une jumelle ne prenne pas son identifiant (revision._Seen)
        decisions[item_id]["base"] = str(base)
        revision.save(pub, {"decisions": decisions})
    elif item_id in {i.id for i in left}:  # elle demeure (ex. titre gardé en titre) : la décision vaut acceptation
        revision.accept(pub, [item_id], motif=f"décision dans l'interface : {choice}")


def undo(pub, item_id: str) -> None:
    """Annule une décision : remet le passage d'avant (s'il n'a pas changé depuis) ou retire l'acceptation."""
    pub = Path(pub)
    decisions = _state(pub).get("decisions", {})
    rec = decisions.get(item_id)
    if rec:
        f = pub / rec["fichier"]
        text = f.read_text(encoding="utf-8")
        i = _find(text, rec)
        if i is None:
            raise ValueError("Ce passage a été modifié depuis cette réponse : impossible de l'annuler automatiquement. Corrigez-le à la main (✎ Modifier).")
        i += len(rec["contexte"])
        write(f, text[:i] + rec["avant"] + text[i + len(rec["apres"]):])
        decisions.pop(item_id)
        revision.save(pub, {"decisions": decisions})
    revision.unaccept(pub, item_id)


def _locate(pub, bloc: str, ancien: str):
    """(fichier, texte du fichier, position du paragraphe) ; refuse si le paragraphe n'est plus tel que l'utilisateur l'a vu."""
    name, ln = bloc.rsplit(":", 1)
    f = Path(pub) / "source" / Path(name).name
    md = f.read_text(encoding="utf-8")
    t = next((t for l, t in _blocks(md) if l == int(ln)), "")
    # le bloc affiché commence après ses indications (`<!-- liste: a) -->`, `<!-- tableau: … -->`), qui ne sont pas touchées
    if not (t == ancien or t.endswith("\n" + ancien) and re.fullmatch(r"(<!--.*?-->\n)+", t[:-len(ancien)])):
        raise ValueError("Ce paragraphe a changé entre-temps : rechargez la page.")
    return f, md, sum(len(l) + 1 for l in md.split("\n")[:int(ln) - 1]) + len(t) - len(ancien)


_GROUP = threading.local()  # action sur plusieurs paragraphes en cours (apply_many) : son lot et son libellé l'emportent


def _commit(pub, f: Path, md: str, new: str, lot: str | None = None, quoi: str = "Texte modifié") -> None:
    """Écrit le fichier et note la zone changée pour pouvoir annuler (la dernière modification d'abord). Plusieurs zones d'une même
    action (un appel de note et sa définition) portent le même `lot` et s'annulent ensemble. `quoi` : l'action en clair (flèches, historique)."""
    if new == md:
        return
    lot, quoi = getattr(_GROUP, "lot", None) or lot, getattr(_GROUP, "quoi", None) or quoi
    write(f, new)
    rec = {"fichier": f"source/{f.name}", **_region(md, new), "quoi": quoi, **({"lot": lot} if lot else {})}
    revision.save(pub, {"modifications": _state(pub).get("modifications", []) + [rec], "annulees": []})  # une nouvelle modification vide « rétablir »


def _add_notes(md: str, notes: list) -> str:
    """Ajoute des définitions `[^n]: texte` à la fin du texte (avec les autres, sinon après une ligne vide)."""
    body = md.rstrip("\n")
    for label, texte in notes:
        sep = "\n" if body.rsplit("\n", 1)[-1].startswith("[^") else "\n\n"
        body += f"{sep}[^{label}]: {' '.join(str(texte).split())}"
    return body + "\n"


def next_note(pub) -> int:
    """Premier numéro de note libre (le livre garde les numéros qu'il a ; l'impression les recompte dans l'ordre)."""
    return 1 + max((int(n) for f in (Path(pub) / "source").glob("*.md") for n in re.findall(r"\[\^(\d+)\]", f.read_text(encoding="utf-8"))), default=0)


def _note_file(pub, label: str):
    for f in sorted((Path(pub) / "source").glob("*.md")):
        md = f.read_text(encoding="utf-8")
        if (m := re.search(rf"^\[\^{re.escape(label)}\]: .*$", md, re.M)):
            return f, md, m
    raise ValueError("Cette note n'existe plus : rechargez la page.")


def edit_note(pub, label: str, texte: str) -> None:
    """Change le texte d'une note de bas de page."""
    texte = " ".join(texte.split())
    if not texte:
        raise ValueError("Une note vide ne peut pas être enregistrée : supprimez-la plutôt.")
    f, md, m = _note_file(pub, label)
    _commit(Path(pub), f, md, md[:m.start()] + f"[^{label}]: {texte}" + md[m.end():], quoi=f"Note {label} modifiée")


def delete_note(pub, label: str) -> None:
    """Supprime une note : son appel dans le texte et sa définition (une seule action à annuler)."""
    import uuid
    f, md, m = _note_file(pub, label)
    ref = f"[^{label}]"
    cut = md[:m.start()] + md[m.end() + (md[m.end():m.end() + 1] == "\n"):]  # la définition et sa fin de ligne
    if ref not in cut:
        raise ValueError("L'appel de cette note n'est plus dans le texte : rechargez la page.")
    i = cut.index(ref)
    lot = uuid.uuid4().hex[:8]
    _commit(Path(pub), f, md, cut, lot, f"Note {label} supprimée")
    _commit(Path(pub), f, cut, cut[:i] + cut[i + len(ref):], lot, f"Note {label} supprimée")


def edit_block(pub, bloc: str, ancien: str, nouveau: str, notes: list | None = None, quoi: str = "Paragraphe modifié") -> None:
    """Remplace le texte (Markdown) d'un paragraphe ; rien d'autre n'est touché dans le fichier. `ancien` doit être le texte que
    l'utilisateur a vu : s'il a changé depuis, on refuse. La modification s'annule (la dernière d'abord) avec `undo_edit`."""
    nouveau = nouveau.replace("\r\n", "\n").strip("\n")
    if not nouveau.strip():
        raise ValueError("Un paragraphe vide ne peut pas être enregistré : supprimez-le plutôt.")
    f, md, start = _locate(pub, bloc, ancien)
    new = md[:start] + nouveau + md[start + len(ancien):]
    if not notes:
        return _commit(Path(pub), f, md, new, quoi=quoi)
    import uuid  # appel de note (dans le paragraphe) et définition (en fin de texte) : deux zones, une seule annulation
    lot = uuid.uuid4().hex[:8]
    notes = [(n["label"], n["texte"]) for n in notes if f"[^{n['label']}]" in nouveau and str(n["texte"]).strip()]
    _commit(Path(pub), f, md, new, lot, quoi + ", note ajoutée")
    _commit(Path(pub), f, new, _add_notes(new, notes), lot, quoi + ", note ajoutée")


def delete_block(pub, bloc: str, ancien: str) -> None:
    """Supprime un paragraphe et la ligne vide qui le sépare d'un voisin."""
    f, md, start = _locate(pub, bloc, ancien)
    end = start + len(ancien)
    if md[end:end + 2] == "\n\n":
        new = md[:start] + md[end + 2:]
    elif md[max(0, start - 2):start] == "\n\n":
        new = md[:start - 2] + md[end:]
    else:
        new = md[:start] + md[end:].lstrip("\n")
    _commit(Path(pub), f, md, new, quoi="Paragraphe supprimé")


_PLAIN = re.compile(r"^(#{1,6} |\s*(\d+[.)]|[-*+]) |\||<!--|```|~~~|\[\^|>)")


def merge_block(pub, bloc: str, ancien: str) -> None:
    """Réunit un paragraphe et le suivant en un seul (un espace à la place de la ligne vide). Deux paragraphes de texte courant seulement."""
    f, md, start = _locate(pub, bloc, ancien)
    end = start + len(ancien)
    nxt = next((t for l, t in _blocks(md) if l == md.count("\n", 0, end + 2) + 1), None) if md[end:end + 2] == "\n\n" else None
    tag = TABLE_TITLE + "\n"
    if nxt and nxt.startswith(tag) and not _PLAIN.match(ancien) and md[max(0, start - len(tag)):start] != tag:
        # le suivant est le titre d'un tableau : ce paragraphe en devient le début (titre sur 2 lignes)
        return _commit(Path(pub), f, md, md[:start] + tag + " ".join(ancien.split()) + " " + md[end + 2 + len(tag):],
                       quoi="Ajouté au titre du tableau")
    if nxt is None or _PLAIN.match(ancien) or _PLAIN.match(nxt):
        raise ValueError("Ce paragraphe ne peut être joint qu'à un paragraphe de texte qui le suit directement.")
    # une espace entre les deux, pas plus (un paragraphe qui finit par une espace en laissait deux)
    _commit(Path(pub), f, md, md[:start] + ancien.rstrip() + " " + md[end + 2:].lstrip(" "), quoi="Paragraphe joint au suivant")


def restyle(text: str, style: str) -> str:
    """Le même paragraphe dans un autre style : « texte », « citation » ou « niveau:N » (titre). Listes (voir `_relist`), tableaux et directives : refusés."""
    if _ITEM.match(text):
        raise ValueError("C'est un élément de liste : mettez-le d'abord en « Texte », puis choisissez son style.")
    if re.match(r"^\||^<!--|^```", text):
        raise ValueError("Le style d'un tableau ou d'une suite en liste ne se change pas ici.")
    body = re.sub(r"^#{1,6} ", "", re.sub(r"^> ?", "", text, flags=re.M))
    if style.startswith("niveau:"):
        body = " ".join(body.split("\n"))
    if style == "citation":
        return "\n".join("> " + l for l in body.split("\n"))
    if style.startswith("niveau:") and style[7:] in "123456" and len(style) == 8:
        return "#" * int(style[7:]) + " " + body
    if style == "texte":
        return _escape_text(body)
    raise ValueError(f"Style inconnu : {style}")


LISTES = {"puces": "Mis en liste à puces", "numeros": "Mis en liste numérotée"}
_ITEM = re.compile(r"^( *)(?:\d+[.)]|[-*+])( +|$)")  # élément de liste Markdown : (décalage, numéro ou puce, espaces)
_TYPED = re.compile(r"^\s*(?:\\?[-*+–—•·]|\d{1,3}(?:\\?[.)]|°)|[a-zA-Z]\\?\))\s+")  # puce ou numéro tapé devant le texte : remplacé par celui de la liste


def _relist(md: str, start: int, ancien: str, style: str) -> str:
    """Le texte entier, le paragraphe `ancien` (à la position `start`) devenu élément de liste (« puces », « numeros ») ou, depuis une liste,
    remis en « texte » (sans sa puce ni son numéro). Un numéro suit celui de l'élément juste au-dessus. Vers une liste, le nombre de lignes
    ne change pas."""
    before, after = md[:start].split("\n"), md[start + len(ancien):]
    lines, follow = ancien.split("\n"), next((l for l in after.split("\n") if l.strip()), "")
    was = _ITEM.match(ancien)
    if was and (follow.startswith(" " * (len(was[1]) + 1)) or style in LISTES and any((m := _ITEM.match(l)) and len(m[1]) > len(was[1]) for l in lines)):
        raise ValueError("L'élément suivant est en retrait sous celui-ci : choisissez-les ensemble, ou ressortez-le d'abord (⇤).")
    if was and len(before) > 1 and _DIRECTIVE.fullmatch(before[-2].strip()):  # « a) », « I) »… : l'indication passe à l'élément suivant, s'il y en a un
        mark, before[-2] = before[-2], ""
        if style == "texte" and (n := _ITEM.match(follow)) and n[1] == was[1]:
            after = "\n\n" + mark + "\n" + after.lstrip("\n")
    if style == "texte":
        items = []
        for l in lines:  # liste serrée : un paragraphe par élément
            if (m := _ITEM.match(l)) or not items:
                items.append(l[m.end():] if m else l)
            else:
                items[-1] += "\n" + l.strip()
        return "\n".join(before) + "\n\n".join(map(_escape_text, items)) + after
    if was:
        bodies = [l[m.end():] if (m := _ITEM.match(l)) else l for l in lines]
        firsts = [bool(_ITEM.match(l)) for l in lines]
    else:
        bodies = restyle(ancien, "texte").split("\n")
        bodies[0] = _TYPED.sub("", bodies[0])
        firsts = [k == 0 for k in range(len(bodies))]
    pad, prev = was[1] if was else "", None
    for l in reversed(before[:-1]):  # l'élément du même niveau juste au-dessus
        if (m := _ITEM.match(l)) and m[1] == pad:
            prev = l[len(pad):].split(" ", 1)[0]
            break
        if l.strip() and not l.startswith(pad + " "):
            break
    num = re.fullmatch(r"(\d+)([.)])", prev or "")
    n, sign = (int(num[1]), num[2]) if num else (0, ".")
    bullet = prev if prev and not num else "-"
    out, width = [], 2
    for body, first in zip(bodies, firsts):
        if first:
            n += 1
            tag = (bullet if style == "puces" else f"{n}{sign}") + " "
            width = len(tag)
        out.append(pad + (tag if first else " " * width) + (body if first else body.lstrip()))
    return "\n".join(before) + "\n".join(out) + after


def set_levels(pub, niveau: int, titres: list) -> None:
    """Donne le même niveau (1 = le plus haut) à plusieurs titres `[{bloc, ancien}]`, en une seule modification annulable. Du dernier au premier :
    un titre sur plusieurs lignes ramené sur une ligne ne décale alors pas les identifiants (fichier:ligne) des suivants."""
    if not titres:
        raise ValueError("Cochez au moins un titre.")
    if str(niveau) not in "123456" or len(str(niveau)) != 1:
        raise ValueError("Niveau de titre inconnu.")
    _retitle(pub, titres, lambda t: restyle(t, f"niveau:{niveau}"),
             f"{len(titres)} titres mis au niveau {niveau}" if len(titres) > 1 else f"Titre mis au niveau {niveau}")


def _is_table(block: str) -> bool:
    return block.startswith("|") or bool(TABLE_HEAD.match(block))


def set_style(pub, bloc: str, ancien: str, style: str) -> None:
    """Menu « style » d'un paragraphe : texte, citation, titre (niveau:N), liste (« puces », « numeros »), ou « titre-tableau » (titre du tableau voisin)."""
    f, md, start = _locate(pub, bloc, ancien)
    tag = TABLE_TITLE + "\n"
    if style in LISTES or style == "texte" and _ITEM.match(ancien):
        if md[max(0, start - len(tag)):start] == tag:
            raise ValueError("C'est le titre d'un tableau : mettez-le d'abord en « Texte ».")
        return _commit(Path(pub), f, md, _relist(md, start, ancien, style), quoi=LISTES.get(style, "Liste remise en texte"))
    if md[max(0, start - len(tag)):start] == tag:  # déjà titre de tableau : un autre style le remet d'abord en paragraphe
        if style == "titre-tableau":
            return
        md = md[:start - len(tag)] + md[start:]
        start -= len(tag)
        if style == "texte":
            return _commit(Path(pub), f, f.read_text(encoding="utf-8"), md, quoi="Titre de tableau remis en texte")
    if style != "titre-tableau":
        new = md[:start] + restyle(ancien, style) + md[start + len(ancien):]
        return _commit(Path(pub), f, f.read_text(encoding="utf-8"), new,
                       quoi={"texte": "Mis en texte courant", "citation": "Mis en citation"}.get(style, "Changé en titre"))
    if _PLAIN.match(ancien):
        raise ValueError("Seul un paragraphe de texte peut devenir le titre d'un tableau.")
    # sur plusieurs lignes : réunies en une ; « Groupements dans l'industrie : » -> sans deux-points
    title, end = re.sub(r"\s*:\s*$", "", " ".join(ancien.split())), start + len(ancien)
    if md[end:].startswith("\n\n" + tag):  # le tableau a déjà un titre juste en dessous : ce paragraphe en devient le début (titre sur 2 lignes)
        new = md[:start] + tag + title + " " + md[end + 2 + len(tag):]
        return _commit(Path(pub), f, md, new, quoi="Ajouté au titre du tableau")
    if _is_table(md[end:].lstrip("\n")):  # le tableau suit
        new = md[:start] + tag + title + md[end:]
    else:  # le tableau précède : le titre passe au-dessus de lui
        before = md[:start].rstrip("\n")
        k = before.rfind("\n\n") + 2 if "\n\n" in before else 0
        if not _is_table(before[k:]):
            raise ValueError("Seul le paragraphe juste avant ou juste après un tableau peut devenir son titre.")
        new = before[:k] + tag + title + "\n\n" + before[k:] + "\n\n" + md[end:].lstrip("\n")
    _commit(Path(pub), f, md, new, quoi="Changé en titre de tableau")


def list_level(pub, bloc: str, ancien: str, delta: int) -> None:
    """Descend (`delta` = 1 : liste dans la liste, sous l'élément de même niveau qui le précède) ou remonte (-1 : au niveau de la liste qui
    le contient) un élément de liste. En Markdown, le niveau est le décalage des lignes : aucune ligne n'est ajoutée ni retirée, les
    identifiants (fichier:ligne) ne bougent pas. Ses sous-éléments ne suivent pas : les choisir avec lui."""
    f, md, start = _locate(pub, bloc, ancien)
    lines, first = md.split("\n"), md[:start].count("\n")  # 1re ligne du texte (l'identifiant vise l'indication qui le précède, s'il y en a)
    top = first
    while top and lines[top - 1].lstrip().startswith("<!--"):  # indication « liste: 1) » juste au-dessus : décalée avec sa liste
        top -= 1
    block, ln = range(top, first + ancien.count("\n") + 1), top + 1
    m = _ITEM.match(lines[first])
    if not m:
        raise ValueError("Ce paragraphe n'est pas un élément de liste. Une numérotation tapée à la main (« 1) », « a) ») devient une liste "
                         "à l'étape « Listes » ; un paragraphe, avec le menu « Style ».")
    cur, above = len(m[1]), []
    for line in reversed(lines[:ln - 1]):  # les éléments au-dessus, jusqu'au texte courant qui ferme la liste
        if (x := _ITEM.match(line)):
            above.append((len(x[1]), len(x[0])))
        elif line.strip() and not line.startswith(" ") and not line.lstrip().startswith("<!--"):
            break
    if delta > 0:
        parent = next((w for d, w in above if d == cur), None)
        if parent is None:
            raise ValueError("Pour rentrer d'un niveau, il faut juste au-dessus un élément de liste du même niveau.")
        new = parent
    else:
        if cur == 0:
            raise ValueError("Cet élément est déjà au premier niveau de la liste.")
        new = next((d for d, w in above if d < cur), 0)
    shift = new - cur
    for i in block:
        if lines[i].strip():
            lines[i] = " " * shift + lines[i] if shift > 0 else lines[i][min(-shift, len(lines[i]) - len(lines[i].lstrip(" "))):]
    _commit(Path(pub), f, md, "\n".join(lines), quoi="Liste : un niveau plus bas" if delta > 0 else "Liste : un niveau plus haut")


_MANY = {"supprimer": (lambda pub, b, a, **k: delete_block(pub, b, a), "{n} paragraphes supprimés"),
         "niveau-plus": (lambda pub, b, a, **k: list_level(pub, b, a, 1), "Liste : {n} élément(s) un niveau plus bas"),
         "niveau-moins": (lambda pub, b, a, **k: list_level(pub, b, a, -1), "Liste : {n} élément(s) un niveau plus haut"),
         "fusionner": (lambda pub, b, a, **k: merge_block(pub, b, a), "{n} paragraphes joints en un"),
         "style": (lambda pub, b, a, style="": set_style(pub, b, a, style), "Style de {n} paragraphes changé")}


def apply_many(pub, action: str, blocs: list, **kw) -> None:
    """Barre d'outils, plusieurs paragraphes choisis `[{bloc, ancien}]` : supprimer, fusionner (chacun avec le suivant : la liste ne contient
    pas le dernier de la série) ou changer de style, en UNE modification (un seul Ctrl+Z). Du dernier au premier : une modification ne
    décale pas les identifiants (fichier:ligne) des paragraphes encore à traiter ; une liste se fait du premier au dernier (chaque numéro suit le
    précédent, aucune ligne n'est ajoutée). Un refus en chemin annule ce qui a déjà été fait."""
    if action not in _MANY:
        raise ValueError(f"Action inconnue : {action}")
    if not blocs:
        raise ValueError("Choisissez au moins un paragraphe.")
    if action == "style" and kw.get("style") == "titre-tableau" and len(blocs) > 1:
        raise ValueError("Un seul paragraphe à la fois peut devenir le titre d'un tableau.")
    import uuid
    fn, quoi = _MANY[action]
    _GROUP.lot, _GROUP.quoi = uuid.uuid4().hex[:8], quoi.format(n=len(blocs) + (action == "fusionner"))
    done, redo = len(_state(pub).get("modifications", [])), _state(pub).get("annulees", [])
    try:
        for t in sorted(blocs, key=lambda t: (t["bloc"].rsplit(":", 1)[0], int(t["bloc"].rsplit(":", 1)[1])), reverse=kw.get("style") not in LISTES):
            fn(pub, str(t["bloc"]), str(t["ancien"]), **kw)
    except ValueError:
        if len(_state(pub).get("modifications", [])) > done:  # une partie a été écrite : on la défait (un seul lot)
            _GROUP.lot = _GROUP.quoi = None
            undo_edit(pub)
            revision.save(pub, {"annulees": redo})  # rien à rétablir de cette tentative ; la pile d'avant revient
        raise
    finally:
        _GROUP.lot = _GROUP.quoi = None


def insert_title(pub, bloc: str, ancien: str, texte: str) -> None:
    """Ajoute un titre avant un paragraphe (« Introduction » absent du texte), au niveau du titre qui précède (1 au début) ;
    le menu de style change ensuite son niveau."""
    texte = " ".join(texte.split())
    if not texte:
        raise ValueError("Écrivez d'abord le titre.")
    f, md, _ = _locate(pub, bloc, ancien)
    lines = md.split("\n")
    ln = int(bloc.rsplit(":", 1)[1])  # 1re ligne du bloc, indications comprises
    level = next((len(h[1]) for l in reversed(lines[:ln - 1]) if (h := re.match(r"(#{1,6}) ", l))), 1)
    lines[ln - 1:ln - 1] = ["#" * level + " " + texte, ""]
    _commit(Path(pub), f, md, "\n".join(lines), quoi="Titre ajouté")


_KEEP = re.compile(r"\[\^[^\]]*\]|<!--.*?-->|\\.")  # appels de note, repères et caractères échappés : jamais changés de casse
_NUMBER = re.compile(r"#{1,6} \s*((?:[IVXLCDM]+|\d+|[A-Z])\s*[.)—–-]\s+)?", re.I)  # dièses, puis « IV. », « 2) », « a — » : gardés tels quels


def recase(text: str, casse: str) -> str:
    """Titre `# …` en « phrase » (tout en minuscules sauf la première lettre, après une éventuelle numérotation) ou en « majuscules ».
    En « phrase », un titre qui a déjà des minuscules garde ses majuscules (« Lénine », « URSS ») : seule sa première lettre est mise en majuscule."""
    cut = _NUMBER.match(text).end() if casse == "phrase" else text.index(" ") + 1
    head, body = text[:cut], text[cut:]
    change = str.upper if casse == "majuscules" else str.lower
    if casse == "phrase" and any(c.islower() for c in _KEEP.sub("", body)):  # titre déjà en minuscules : ses majuscules (noms propres, sigles)
        change = str                                                          # sont voulues, seule la première lettre change
    body = "".join(p + k for p, k in itertools.zip_longest(map(change, _KEEP.split(body)), _KEEP.findall(body), fillvalue=""))
    m = re.search(r"[^\W\d_]", _KEEP.sub(lambda k: "\0" * len(k[0]), body))  # première lettre hors appel de note
    if casse == "phrase" and m:
        body = body[:m.start()] + body[m.start()].upper() + body[m.end():]
    return head + body


def set_case(pub, casse: str, titres: list) -> None:
    """Met plusieurs titres `[{bloc, ancien}]` en « phrase » ou en « majuscules », en une seule modification annulable."""
    if casse not in ("phrase", "majuscules"):
        raise ValueError("Casse inconnue.")
    _retitle(pub, titres, lambda t: recase(t, casse), ("Titres" if len(titres) > 1 else "Titre")
             + (" en majuscules" if casse == "majuscules" else " en minuscules (sauf la première lettre)"))


def _retitle(pub, titres: list, change, quoi: str) -> None:
    """Applique `change` au Markdown de chaque titre, du dernier au premier : un titre sur plusieurs lignes ramené sur une ligne ne décale
    alors pas les identifiants (fichier:ligne) des suivants. Un seul lot : un seul Ctrl+Z."""
    if not titres:
        raise ValueError("Cochez au moins un titre.")
    import uuid
    lot = uuid.uuid4().hex[:8]
    for t in sorted(titres, key=lambda t: (t["bloc"].rsplit(":", 1)[0], int(t["bloc"].rsplit(":", 1)[1])), reverse=True):
        f, md, start = _locate(pub, str(t["bloc"]), str(t["ancien"]))
        if not re.match(r"#{1,6} ", t["ancien"]):
            raise ValueError("Seuls des titres peuvent être changés ici.")
        new = change(t["ancien"])
        if new != t["ancien"]:  # déjà dans la bonne casse : rien à écrire ni à annuler
            _commit(Path(pub), f, md, md[:start] + new + md[start + len(t["ancien"]):], lot, quoi)


def _swap(text: str, cherche: str, remplace: str) -> tuple[str, int]:
    """Remplace `cherche` hors des appels de note, des indications `<!-- … -->` et des caractères échappés ; renvoie aussi le nombre."""
    parts, keep = _KEEP.split(text), _KEEP.findall(text)
    return "".join(p.replace(cherche, remplace) + k for p, k in itertools.zip_longest(parts, keep, fillvalue="")), sum(p.count(cherche) for p in parts)


def replace_text(pub, cherche: str, remplace: str, blocs: list | None = None) -> int:
    """Rechercher / remplacer : un texte exact (majuscules comprises), dans tout le livre (notes comprises) ou dans les paragraphes
    `blocs` [{bloc, ancien}]. Une seule modification annulable. Renvoie le nombre de remplacements."""
    if not cherche or "\n" in cherche + remplace:
        raise ValueError("Écrivez le texte à chercher (sur une ligne).")
    import uuid
    pub = Path(pub)
    files = [(f, f.read_text(encoding="utf-8")) for f in sorted((pub / "source").glob("*.md"))] if blocs is None else []
    total = sum(_swap(md, cherche, remplace)[1] for _, md in files) + sum(_swap(str(t["ancien"]), cherche, remplace)[1] for t in blocs or [])
    if not total:
        raise ValueError(f"« {cherche} » n'est pas dans le texte.")
    lot, quoi = uuid.uuid4().hex[:8], f"« {_short(cherche, 30)} » remplacé par « {_short(remplace, 30)} » ({total} fois)"
    recs = []
    for f, md in files:
        new = _swap(md, cherche, remplace)[0]
        if new != md:
            write(f, new)
            recs += [{"fichier": f"source/{f.name}", **z, "quoi": quoi, "lot": lot} for z in _regions(md, new)]
    if recs:
        revision.save(pub, {"modifications": _state(pub).get("modifications", []) + recs, "annulees": []})
    # paragraphes : du dernier au premier, comme `_retitle` (une ligne n'en devient pas plusieurs : les identifiants restent justes)
    for t in sorted(blocs or [], key=lambda t: (t["bloc"].rsplit(":", 1)[0], int(t["bloc"].rsplit(":", 1)[1])), reverse=True):
        f, md, start = _locate(pub, str(t["bloc"]), str(t["ancien"]))
        _commit(pub, f, md, md[:start] + _swap(t["ancien"], cherche, remplace)[0] + md[start + len(t["ancien"]):], lot, quoi)
    return total


def undo_edit(pub, rang: int | None = None) -> None:
    """Annule une modification de paragraphe (par défaut la dernière) avec le reste de son lot. Une modification plus ancienne s'annule si son
    passage n'a pas été retouché depuis ; sinon l'erreur dit où corriger à la main."""
    pub = Path(pub)
    mods = _state(pub).get("modifications", [])
    if not mods:
        raise ValueError("Aucune modification à annuler.")
    rang = len(mods) - 1 if rang is None else int(rang)
    if not 0 <= rang < len(mods):
        raise ValueError("Cette modification n'existe plus : rechargez la page.")
    lot = mods[rang].get("lot")
    group = [j for j, r in enumerate(mods) if lot and r.get("lot") == lot] or [rang]
    done = [mods[j] for j in group]
    _revert(pub, done[::-1])
    change = {"modifications": [r for j, r in enumerate(mods) if j not in set(group)]}
    if group[-1] == len(mods) - 1:  # seule la dernière se rétablit (Ctrl+Y) : une plus ancienne, annulée depuis l'historique, n'a pas de place sûre dans la pile
        change["annulees"] = _state(pub).get("annulees", []) + [done]
    revision.save(pub, change)


def redo_edit(pub) -> None:
    """Rétablit la dernière modification annulée (avec son lot), comme Ctrl+Y dans un traitement de texte."""
    pub = Path(pub)
    stack = _state(pub).get("annulees", [])
    if not stack:
        raise ValueError("Rien à rétablir.")
    _revert(pub, [{**rec, "avant": rec["apres"], "apres": rec["avant"]} for rec in stack[-1]])
    revision.save(pub, {"modifications": _state(pub).get("modifications", []) + stack[-1], "annulees": stack[:-1]})


def _revert(pub: Path, recs: list) -> None:
    """Remet, dans l'ordre donné, la zone `apres` de chaque modification dans son état `avant`. Tout ou rien : si un passage ne se retrouve
    pas, aucun fichier n'est écrit."""
    texts = {}
    for rec in recs:
        f = pub / rec["fichier"]
        text = texts[f] if f in texts else f.read_text(encoding="utf-8")
        at = _find(text, rec)
        if at is None:
            raise ValueError("Ce passage a été modifié depuis : impossible d'annuler automatiquement. Corrigez-le à la main (✎ Modifier).")
        at += len(rec["contexte"])
        texts[f] = text[:at] + rec["avant"] + text[at + len(rec["apres"]):]
    for f, text in texts.items():
        write(f, text)


def _summary(r: dict) -> dict:
    """Une modification en clair : fichier, ligne, l'action (`quoi`) et, si elle ne touche que quelques mots, `detail` (« avant » → « après »,
    en mots entiers et sans marques Markdown)."""
    plain = lambda t: " ".join(re.sub(r"\[\^\w+\]|<!--.*?-->|[#*_>\\]", "", t).split())
    lead, trail = re.search(r"\S*$", r["contexte"]).group(), re.match(r"\S*", r["suite"]).group()  # le mot entamé, des deux côtés
    avant, apres = plain(lead + r["avant"] + trail), plain(lead + r["apres"] + trail)
    detail = ("" if max(len(avant), len(apres)) > 40 or avant == apres else f"« {apres} » ajouté" if not avant
              else f"« {avant} » supprimé" if not apres else f"« {avant} » → « {apres} »")
    return {"fichier": Path(r["fichier"]).name, "ligne": r["ligne"], "quoi": r.get("quoi", "Texte modifié"), "detail": detail}


def history(pub) -> list:
    """Les modifications du texte, la plus récente d'abord, une ligne par lot : rang (de la dernière du lot) et le résumé de `_summary`."""
    out, seen = [], set()
    for rang, r in reversed(list(enumerate(_state(pub).get("modifications", [])))):
        if r.get("lot") and r["lot"] in seen:
            continue
        seen.add(r.get("lot"))
        out.append({"rang": rang, **_summary(r)})
    return out


def set_read(pub, section: str, read: bool) -> None:
    """Coche ou décoche « J'ai relu » pour une section (gardé dans config/revision.yaml, sous `relu:`)."""
    relu = [s for s in _state(pub).get("relu", []) if s != section] + ([section] if read else [])
    revision.save(pub, {"relu": relu})


def set_signal(pub, key: str, on: bool) -> None:
    """Signale un titre comme différent de la table des matières (il devient un point à régler), ou retire le signalement."""
    signals = [s for s in _state(pub).get("signales", []) if s != key] + ([key] if on else [])
    revision.save(pub, {"signales": signals})


def _table(pub, sections) -> dict:
    """Lignes de la comparaison table des matières / titres du texte (sans table fournie : les titres seuls, à valider)."""
    from .importers import TOC_FILE, odt
    f = Path(pub) / "source" / TOC_FILE
    toc = odt.read_toc_file(f) if f.is_file() else None
    wanted = {revision._slug(x, 200): x for x in toc or []}
    norm = lambda s: revision._slug(re.sub(r"\s*(\[\^[^\]]+\]|\d{1,4})$", "", s.strip()), 200)
    signals, seen, rows = _state(pub).get("signales", []), {}, []
    for s in sections:
        for b in s["blocs"]:
            if b["niveau"]:
                key = revision._once(seen, revision._slug(b["brut"]))
                rows.append({"titre": b["texte"], "toc": wanted.pop(norm(b["brut"]), None) if toc is not None else None,
                             "bloc": b["id"], "cle": key, "signale": key in signals})
    rows += [{"titre": None, "toc": x, "bloc": None, "cle": None, "signale": False} for x in wanted.values()]
    return {"avec_table": toc is not None, "lignes": rows}


@functools.lru_cache(maxsize=50_000)
def _render(text: str, block_chars: int, italic: bool) -> str:
    """HTML d'un paragraphe, citations comme dans le livre. En mémoire : le livre entier se recharge après chaque action, un seul
    paragraphe a changé (mémoire de 560 paragraphes : 0,34 s -> 0,01 s)."""
    shown = citations(text, block_chars, italic)
    return _MD.render(_NOTE_REF.sub(r'<sup class="note" data-n="\1" tabindex="0">\1</sup>', shown))


def _pdf_pages(pub: Path) -> int | None:
    """Nombre de pages du dernier PDF du livre entier ; None s'il n'a jamais été fait."""
    f = pub / "output" / "couverture.yaml"
    return (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("pages") if f.is_file() else None


def book(pub) -> dict:
    """Le livre tel que l'interface l'affiche : sections (découpées aux titres de partie et de chapitre), blocs en HTML, points de relecture."""
    pub = Path(pub)
    cfg = load_config(pub)
    cut = 2 if cfg.get("top_level") == "part" else 1  # niveaux de titre qui commencent une nouvelle section affichée
    sections, kinds, notes, texts = [], {}, {}, {}  # kinds : retrait -> numérotation (« a », « I »…) de la liste en cours à ce niveau
    for src in sorted((pub / "source").glob("*.md")):
        md = texts[src.name] = src.read_text(encoding="utf-8")
        notes.update({m[1]: m[2] for m in re.finditer(r"^\[\^([^\]]+)\]: (.+)$", md, re.M)})
        for line, text in _blocks(md):
            if text.startswith("[^"):  # définitions de notes : montrées au clic sur l'appel
                continue
            h = re.match(r"^(#{1,6}) ", text)
            if h and len(h.group(1)) <= cut or not sections:
                sections.append({"nom": text.lstrip("# ").replace("\\", "") if h else src.stem, "blocs": []})
            head = TABLE_HEAD.match(text)
            if head:
                text = text[head.end():].lstrip("\n")
            caption = text.startswith(TABLE_TITLE + "\n")
            if caption:
                text = text[len(TABLE_TITLE) + 1:]
            d = _DIRECTIVE.match(text)
            if d:
                text = text[d.end():].lstrip("\n")
            indent = len(text) - len(text.lstrip(" "))
            item = re.match(r"\s*\d+[.)] ", text)
            kinds = {k: v for k, v in kinds.items() if k < indent or item and k == indent and not d}  # une liste moins en retrait ferme les intérieures
            if d:
                kinds[indent] = d.group(1)
            html = _render(re.sub(rf"(?m)^ {{{indent}}}", "", text) if item else text, cfg["quotes"]["block_lines"] * LINE_CHARS, cfg["quotes"]["inline_italic"])
            html = html.replace(EM_OPEN, "<em>").replace(EM_CLOSE, "</em>").replace(NOINDENT, "")
            if "<img" in html:  # images de source/ servies par /original/ ; seule dans son paragraphe : figure et sa légende, comme dans le livre
                html = re.sub(r'<img src="(?![a-z]+:|/)', '<img src="/original/', html)
                where = cfg["images"]["caption"]
                html = re.sub(r'<p>(<img [^>]*?alt="([^"]*)"[^>]*>)</p>', lambda m: "<figure>"
                              + (f'<figcaption class="titre-figure">{m[2]}</figcaption>' if m[2] and where == "above" else "") + m[1]
                              + (f"<figcaption>{m[2]}</figcaption>" if m[2] and where == "below" else "") + "</figure>", html)
            if item:  # chaque élément est affiché à part : sa numérotation et son retrait sont remis ici
                kind = kinds.get(indent, "1")
                html = html.replace("<ol", "<ol" + (f' type="{kind}"' if kind != "1" else "") + (f' style="margin-left:{indent * 0.6:.1f}em"' if indent else ""), 1)
            if text.startswith("|"):
                rows, original, _ = table_head(head)
                html = _table_html(html, rows, cfg["tables"]["header"] == "harmonized" and not original)
            if caption:
                html = html.replace("<p>", '<p class="titre-tableau">', 1)
            sections[-1]["blocs"].append({"id": f"{src.name}:{line}", "niveau": len(h.group(1)) if h else 0, "md": text, "brut": text[h.end():] if h else "",
                                          "texte": _NOTE_REF.sub("", text[h.end():]).replace("\\", "").strip() if h else "", "html": html,
                                          "titre_tableau": caption, **({"entete": table_head(head)[0]} if text.startswith("|") else {})})
    flat = [b for s in sections for b in s["blocs"]]
    for a, b in zip(flat, flat[1:]):  # paragraphe juste avant ou après un tableau (ou juste avant son titre) : peut devenir son titre
        a["tableau_voisin"] = a.get("tableau_voisin") or b["md"].startswith("|") or b["titre_tableau"]
        b["tableau_voisin"] = a["md"].startswith("|")
    starts = {}
    for s in sections:
        for b in s["blocs"]:
            name, ln = b["id"].rsplit(":", 1)
            starts.setdefault(name, []).append(int(ln))

    def block_of(name, ln):  # le bloc qui contient cette ligne
        found = [x for x in starts.get(name, []) if x <= ln]
        return f"{name}:{max(found)}" if found else None

    state, done = _state(pub), revision.accepted(pub)
    decisions, points = state.get("decisions", {}), []
    for i in revision.collect(pub):
        path, ln = _line(pub, i.where)
        rec = decisions.get(i.id)
        points.append({"id": i.id, "etape": _STEP_OF[i.stage], "niveau": i.level, **(rec["point"] if rec else describe(pub, i, cfg, texts)),
                       "bloc": block_of(path.name, ln) if path else None, "choisi": rec["choix"] if rec else ("accepter" if i.id in done else None),
                       "valeur": rec["valeur"] if rec else ""})
    shown = {p["id"] for p in points}
    for k, rec in decisions.items():  # décision qui a fait disparaître son point (ex. phrase devenue titre) : la montrer quand même
        if k in shown:
            continue
        name = Path(rec["fichier"]).name
        where = None
        if name in texts:
            i = _find(texts[name], rec)
            where = block_of(name, texts[name].count("\n", 0, i + len(rec["contexte"])) + 1 if i is not None else rec["ligne"])
        points.append({"id": k, **rec["point"], "bloc": where, "choisi": rec["choix"], "valeur": rec["valeur"]})
    for p in points:  # réponse enregistrée quand « Titres à confirmer » était une étape à part
        p["etape"] = "titres" if p["etape"] == "phrases" else p["etape"]
    table = _table(pub, sections)
    if any(r["titre"] for r in table["lignes"]):
        same = sum(1 for r in table["lignes"] if r["titre"] and (r["toc"] or not table["avec_table"]) and not r["signale"])
        points.append({"id": LOT, "etape": "titres", "niveau": "doute", "question": "Les titres du livre",
                       "detail": f"{same} titres identiques à la table des matières, à valider d'un coup." if table["avec_table"]
                       else f"{same} titres trouvés, sans table des matières pour comparer : relisez la liste.",
                       "choix": [{"cle": "comparer", "libelle": "Voir la liste"}], "champ": None, "bloc": None,
                       "choisi": "accepter" if state.get("titres_valides") else None, "valeur": ""})
    propose = state.get("propose") or {}
    return {"chargement": state.get("chargement") or 0, "import": state.get("import") or [], "propose": {
                "titre": cfg.get("title") or propose.get("titre") or "", "auteur": cfg.get("author") or propose.get("auteur") or ""},
            "titre": cfg.get("title") or pub.name, "auteur": cfg.get("author") or "", "etapes": STEPS, "palette": PALETTE, "pdf": _pdf_pages(pub), "sections": sections,
            "points": points, "niveaux": _levels(cfg), "prochaine_note": next_note(pub), "modifications": len(state.get("modifications", [])), "historique": history(pub), "manque": re.sub(r"\((?!\?)", "(?:", MISSING_RE.pattern), "retablir": [_summary(g[0]) for g in state.get("annulees", [])[-1:]], "notes": notes, "relu": state.get("relu", []), "table": table}


def section_md(pub, index: int) -> str:
    """Le texte (Markdown) d'une section affichée, avec les définitions des notes qu'elle appelle. Les blocs sont repris du fichier, avec
    leurs indications (`<!-- tableau: 2 lignes d'en-tête -->`, titre du tableau, type de liste), que le bloc affiché n'a plus :
    sans elles, l'aperçu composait autrement que le livre (en-têtes fusionnés pris pour des lignes : tableau plus large que la page)."""
    b, files = book(pub), {}
    def source(bid):
        name, ln = bid.rsplit(":", 1)
        if name not in files:
            files[name] = dict(_blocks((Path(pub) / "source" / name).read_text(encoding="utf-8")))
        return files[name][int(ln)]
    md = "\n\n".join(source(x["id"]) for x in b["sections"][index]["blocs"])
    return md + "\n\n" + "\n".join(f"[^{n}]: {t}" for n, t in b["notes"].items() if f"[^{n}]" in md) + "\n"


BACKUPS = "_sauvegardes"  # dans le dossier du livre : copies datées du texte et des réglages


def backup(pub, force: bool = False, every: int = 1800, keep: int = 30) -> Path | None:
    """Copie datée des fichiers de source/ (pas ses sous-dossiers : images) et de config/ dans <livre>/_sauvegardes/<date heure>/ : avant
    une modification, au plus une toutes les `every` secondes (sauf `force` : « Tout remplacer », retour à une sauvegarde). Garde les
    `keep` plus récentes. Rien n'est jamais écrasé : une fausse manipulation lourde se rattrape en revenant à une sauvegarde."""
    import shutil
    from .importers import FORMATS, TOC_FILE
    pub = Path(pub)
    root = pub / BACKUPS
    old = sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
    if old and not force and time.time() - old[-1].stat().st_mtime < every:
        return None
    dest = root / time.strftime("%Y-%m-%d %Hh%M-%S")
    n = 1
    while dest.exists():  # deux sauvegardes dans la même seconde (retour à une sauvegarde juste faite) : ne jamais écraser
        n += 1
        dest = dest.with_name(time.strftime("%Y-%m-%d %Hh%M-%S") + f"-{n}")
    for sub in ("source", "config"):
        (dest / sub).mkdir(parents=True, exist_ok=True)
        for f in (pub / sub).glob("*"):
            if f.is_file() and (f.name == TOC_FILE or f.suffix.lower() not in FORMATS):  # le fichier importé (souvent lourd) ne change jamais
                shutil.copy2(f, dest / sub / f.name)
    for d in old[:max(0, len(old) + 1 - keep)]:
        shutil.rmtree(d, ignore_errors=True)
    return dest


def backups(pub) -> list[str]:
    """Noms des sauvegardes du livre, la plus récente d'abord."""
    root = Path(pub) / BACKUPS
    return sorted((p.name for p in root.iterdir() if p.is_dir()), reverse=True) if root.is_dir() else []


def restore(pub, name: str) -> None:
    """Revient à une sauvegarde : l'état actuel est d'abord sauvegardé lui aussi (on peut revenir en arrière), puis les fichiers de source/
    et de config/ sont remplacés par ceux de la sauvegarde (un texte .md absent de la sauvegarde est retiré)."""
    import shutil
    pub = Path(pub)
    src = pub / BACKUPS / Path(name).name
    if not name or not (src / "config").is_dir():
        raise ValueError("Cette sauvegarde n'existe plus.")
    backup(pub, force=True)
    for f in (pub / "source").glob("*.md"):
        if not (src / "source" / f.name).is_file():
            f.unlink()
    if not (src / "config" / "revision.yaml").is_file():  # sauvegarde d'avant la première réponse : réponses et historique d'un autre texte
        (pub / "config" / "revision.yaml").unlink(missing_ok=True)
    for sub in ("source", "config"):
        for f in (src / sub).glob("*"):
            shutil.copy2(f, pub / sub / f.name)


ERRORS = collections.deque(maxlen=15)  # erreurs imprévues et compositions échouées, pour le rapport d'erreur
REPO = "https://github.com/srcchi/Editorium"


def error_report(pub=None) -> str:
    """Rapport à joindre à un signalement : version, système, LuaLaTeX, charte et format du livre ouvert, dernières erreurs (avec leur
    détail), erreurs LuaLaTeX de la dernière composition. Chemins rendus anonymes (dossier personnel -> ~) ; pas de texte du livre."""
    import os
    import platform
    import shutil
    import subprocess
    from . import __version__
    tex = shutil.which("lualatex")
    try:
        texv = subprocess.run([tex, "--version"], capture_output=True, text=True, timeout=20).stdout.split("\n")[0] if tex else "absent"
    except (OSError, subprocess.SubprocessError):
        texv = "ne répond pas"
    lines = [f"Editorium {__version__}", f"Système : {platform.platform()}", f"Python : {platform.python_version()}", f"LuaLaTeX : {texv}"]
    if pub is not None:
        try:
            cfg = load_config(Path(pub))
            lines.append(f"Livre ouvert : charte {cfg['style']}, densité {cfg['density']}, format {cfg['page']['width_mm']} x {cfg['page']['height_mm']} mm, "
                         f"reliure {cfg['printing']['binding']}")
        except (SystemExit, Exception) as e:  # une configuration illisible est justement à signaler
            lines.append(f"Livre ouvert : configuration illisible ({e})")
        log = Path(pub) / "output" / "interieur.log"
        if log.is_file():
            errs = [l for l in log.read_text(encoding="utf-8", errors="replace").split("\n") if l.startswith("!")][:10]
            lines += ["", "Erreurs LuaLaTeX de la dernière composition :"] + (errs or ["aucune"])
    lines += ["", f"Dernières erreurs ({len(ERRORS)}) :"] + ([f"--- {when}\n{what}" for when, what in ERRORS] or ["aucune"])
    text = "\n".join(lines)
    for private in {str(Path.home()), os.environ.get("USERNAME", ""), os.environ.get("USER", "")} - {""}:
        text = text.replace(private, "~" if os.sep in private or "/" in private else "<utilisateur>")
    return text


def guide_page() -> bytes:
    """docs/GUIDE.md mis en page pour le navigateur (lien « Lire le guide complet » de l'Aide)."""
    f = ROOT / "docs" / "GUIDE.md"
    body = _MD.render(f.read_text(encoding="utf-8")) if f.is_file() else "<p>Guide absent de cette installation.</p>"
    return ("<!DOCTYPE html><html lang=\"fr\"><head><meta charset=\"utf-8\"><title>Guide d'Editorium</title><style>"
            "body{font:17px/1.55 Georgia,serif;max-width:46em;margin:2em auto;padding:0 1em;color:#222}"
            "h1,h2,h3{font-family:sans-serif}h2{margin-top:2em;border-bottom:1px solid #ccc}code{background:#f2f2f2;padding:0 .2em}"
            "</style></head><body>" + body + "</body></html>").encode("utf-8")


class Job:
    """Un travail long à la fois (LuaLaTeX prend de quelques secondes à quelques minutes), fait en arrière-plan : la page en lit l'état.
    `fn()` renvoie les précisions à ajouter à l'état (ex. nombre de pages) ; `self.result` garde ce qui ne doit pas sortir en JSON."""

    def __init__(self):
        self.lock, self.state, self.result, self.thread = threading.Lock(), {"etat": "aucun", "numero": 0}, None, None

    def start(self, fn, **info) -> None:
        with self.lock:
            if self.state["etat"] == "en cours":
                raise ValueError("Une composition est déjà en cours : attendez qu'elle finisse.")
            self.state, self.t0 = {"etat": "en cours", "numero": self.state["numero"] + 1, **info}, time.monotonic()
        t = threading.Thread(target=self._run, args=(fn,), daemon=True)
        t.start()
        self.thread = t.ident

    def cancel(self) -> bool:
        """Arrête le travail en cours (LuaLaTeX tué) ; son état redevient « aucun ». Faux s'il n'y en avait pas."""
        from .build import cancel
        with self.lock:
            if self.state["etat"] != "en cours" or self.thread is None:
                return False
            cancel(self.thread)
            self.state = {"etat": "aucun", "numero": self.state["numero"]}
            return True

    def avance(self, f: float) -> None:
        """Avancement (0 à 1) et temps restant estimé d'après le temps déjà passé ; la barre ne recule jamais."""
        f = max(f, self.state.get("avance", 0))
        spent = time.monotonic() - self.t0
        self.state = {**self.state, "avance": round(f, 3), "reste": round(spent * (1 - f) / f) if f >= 0.05 else None}

    def _run(self, fn) -> None:
        from .build import CANCELLED, uncancel
        n = self.state["numero"]
        try:
            self.result, more = fn()
            if self.state["numero"] == n and self.state["etat"] == "en cours":  # pas annulé entre-temps
                self.state = {**self.state, "etat": "pret", **more}
        except (SystemExit, Exception) as e:  # LuaLaTeX absent, erreur de composition…
            if str(e) == CANCELLED or self.state["numero"] != n or self.state["etat"] != "en cours":
                return  # annulé : ni erreur à montrer ni à signaler
            import traceback
            ERRORS.append((time.strftime("%Y-%m-%d %H:%M:%S"), f"{self.state.get('tache') or 'composition'} : " + traceback.format_exc()[-3000:]))
            self.state = {**self.state, "etat": "erreur", "message": str(e).strip()[:400]}
        finally:
            uncancel(threading.get_ident())


_BUILD = threading.Lock()  # deux compositions du livre entier n'écrivent jamais en même temps dans output/


def _whole_book(pub, progress=None):
    import pymupdf
    from .build import build
    with _BUILD:
        pdf = build(pub, progress=progress)  # la vraie chaîne : marge intérieure calculée, pages blanches de l'imprimeur
    ctl, cov = Path(pub) / "output" / "controle.yaml", Path(pub) / "output" / "couverture.yaml"
    c = (yaml.safe_load(cov.read_text(encoding="utf-8")) or {}) if cov.is_file() else {}
    with pymupdf.open(pdf) as doc:
        return pdf, {"pages": len(doc), "problemes": len(yaml.safe_load(ctl.read_text(encoding="utf-8")) or []) if ctl.is_file() else 0,
                     "suggestion": c.get("suggestion"), "raison": c.get("suggestion_reason")}


def _page_of(pdf, md: str):
    """Page (à partir de 1) où commence le premier des 5 premiers paragraphes de `md` retrouvé dans le PDF ; None sinon (coupure, ligature…)."""
    import pymupdf
    paras = [re.sub(r"[*_\\]|\[\^\w+\]", "", p).strip() for p in md.split("\n\n")]
    with pymupdf.open(pdf) as doc:
        for t in [t for t in paras if len(t) >= 25 and t[0] not in "#>[|-"][:5]:
            page = next((i + 1 for i, pg in enumerate(doc) if pg.search_for(t[:25])), None)
            if page:
                return page
    return None


_PDFS = collections.OrderedDict()  # derniers aperçus : {(genre, livre, section, empreinte): (PDF, précisions, date du fichier)}


def _inputs(pub) -> str:
    """Empreinte de tout ce dont dépend une composition : texte, images, réglages du livre, chartes et profils."""
    import hashlib
    h, pub = hashlib.sha256(), Path(pub)
    for f in [pub / "config" / "publication.yaml", *(f for d in (pub / "source", ROOT / "styles", ROOT / "profiles", _build.USER_STYLES)
                                                     for f in sorted(d.rglob("*")) if f.is_file())]:
        st = f.stat()
        h.update(f"{f}\0".encode() + (f.read_bytes() if f.suffix in (".md", ".yaml") else f"{st.st_size} {st.st_mtime_ns}".encode()) + b"\0")
    return h.hexdigest()


def _cached(genre: str, pub, index, compose):
    """Le dernier PDF de `compose()` si rien n'a changé depuis : rouvrir un aperçu ne le recompose pas.
    Un chapitre est gardé en mémoire (le suivant écrase son fichier) ; le livre reste dans output/, valable tant que le fichier n'a pas bougé."""
    key = (genre, str(pub), index, _inputs(pub))
    if (hit := _PDFS.get(key)) and (hit[2] is None or hit[0].is_file() and hit[0].stat().st_mtime_ns == hit[2]):
        _PDFS.move_to_end(key)
        return hit[:2]
    pdf, more = compose()
    hit = (pdf, more, pdf.stat().st_mtime_ns) if genre == "livre" else (pdf.read_bytes(), more, None)
    if _inputs(pub) == key[3]:  # modifié pendant la composition : on ne sait pas quelle version a été composée
        _PDFS[key] = hit
        while len(_PDFS) > 10:
            _PDFS.popitem(last=False)
    return hit[:2]


def _book_at(pub, index, progress=None):
    pdf, more = _cached("livre", pub, None, lambda: _whole_book(pub, progress))
    return pdf, {**more, "page": _page_of(pdf, section_md(pub, index))}


def _chapter(pub, index, progress=None):
    from .build import preview

    def compose():
        pdf, pages = preview(pub, section_md(pub, index), progress)
        return pdf, {"pages": pages, "page": _page_of(pdf, section_md(pub, index))}
    return _cached("chapitre", pub, index, compose)


def import_upload(pub, nom: str, donnees: str, remplacer: bool = False) -> dict:
    """Dépose un fichier (.odt, .docx, .rtf, .txt, .epub, .pdf ; contenu en base64) dans source/ et l'importe en Markdown. Un livre qui a déjà
    un texte demande `remplacer` : l'ancien texte, son fichier, ses images d'origine et ses réponses de relecture (config/revision.yaml) sont
    rangés ensemble dans source/_anciens/<date heure>/ et la relecture repart de zéro ; rien n'est détruit. Si le nouveau fichier ne s'importe
    pas, tout est remis en place."""
    import base64
    import binascii
    import shutil
    from .importers import FORMATS, TOC_FILE, import_text, summary
    from .importers.oeuvre import guess
    nom = Path(nom).name
    if Path(nom).suffix.lower() not in FORMATS:
        raise ValueError(f"Format non pris en charge ({Path(nom).suffix or nom}). Formats acceptés : {', '.join(FORMATS)}.")
    try:
        data = base64.b64decode(donnees, validate=True)  # lu avant de toucher au livre
    except binascii.Error:
        raise ValueError("Fichier mal transmis : recommencez.") from None
    pub = Path(pub)
    src = pub / "source"
    src.mkdir(exist_ok=True)
    old = [p for p in src.iterdir() if p.is_file() and (p.suffix.lower() == ".md" or p.suffix.lower() in FORMATS and p.name != TOC_FILE)]
    if old and not remplacer:
        raise ValueError("Ce livre a déjà un texte : le remplacer ? (l'ancien est rangé dans source/_anciens/)")
    moved = []  # (d'où, où) : pour tout remettre si l'import échoue
    if old:
        stamp = time.strftime("%Y-%m-%d %H-%M-%S")
        archive, n = src / "_anciens" / stamp, 1
        while archive.exists():
            n += 1
            archive = src / "_anciens" / f"{stamp} ({n})"
        archive.mkdir(parents=True)
        for p in old + [x for x in (src / "originaux", pub / "config" / "revision.yaml") if x.exists()]:
            shutil.move(str(p), archive / p.name)
            moved.append((p, archive / p.name))
    (src / nom).write_bytes(data)
    try:
        source, out, stats, warn = import_text(pub)
    except BaseException as e:
        (src / nom).unlink(missing_ok=True)
        shutil.rmtree(src / "originaux", ignore_errors=True)  # images d'un import à moitié fait
        for p, q in reversed(moved):
            shutil.move(str(q), p)
        if moved:
            moved[0][1].parent.rmdir()
        if isinstance(e, (SystemExit, ValueError, KeyboardInterrupt)):
            raise
        raise ValueError(f"« {nom} » n'a pas pu être lu : fichier abîmé, ou d'un autre format que ne le dit son extension. "
                         "Le texte du livre n'a pas changé.") from e
    resume = summary(stats, warn)
    titre, auteur = guess(source, out.read_text(encoding="utf-8"), warn)
    # chargement en cours (étape 2 : titre et auteur) : gardé avec le livre, pour reprendre là où on l'a laissé
    revision.save(pub, {"chargement": 2, "import": resume, "propose": {"titre": titre, "auteur": auteur}})
    return {"rapport": [f"{source.name} -> {out.name} : {stats}", *warn], "resume": resume}


def set_work(pub, titre: str, auteur: str) -> None:
    """Titre et auteur confirmés au chargement ; un auteur laissé vide reste une question de la relecture."""
    if not titre.strip():
        raise ValueError("Écrivez le titre du livre.")
    f = Path(pub) / "config" / "publication.yaml"
    text = f.read_text(encoding="utf-8")
    for key, v in (("title", titre), ("author", auteur)):
        text = reglages.set_yaml_value(text, [key], " ".join(v.split()))
    write(f, text)


def _compare_styles(pub, chartes: list, progress=None):
    """Compose le livre avec chaque charte demandée (planche) : nombre de pages et problèmes de chacune ; `output/planche/planche.pdf` les met côte à côte.
    L'épreuve à imprimer est à part (fascicule d'essai) : elle n'a pas besoin du livre entier."""
    from .planche import planche
    out, results = planche(pub, chartes, progress=progress)
    return out, {"resultats": [{"charte": x["style"], "ok": x["ok"], "pages": x["pages"], "problemes": x["issues"]} for x in results]}


def _fascicule(pub, chartes: list, index: int, progress=None):
    """Fascicule d'essai : la section affichée et les suivantes (de quoi remplir 8 pages) composées avec chaque charte, mises en cahier."""
    from .planche import fascicule
    n = len(book(pub)["sections"])
    md, i = "", index
    while i < n and len(md) < 30_000:  # shortcut: ~30 000 signes pour 8 pages A5 ; un extrait plus court laisse des pages blanches
        md += section_md(pub, i) + "\n\n"
        i += 1
    return fascicule(pub, md, [str(c) for c in chartes], progress), {"chartes": len(chartes)}


def _new_book(pub: Path) -> None:
    (pub / "config").mkdir(parents=True), (pub / "source").mkdir()
    (pub / "config" / "publication.yaml").write_text("# Réglages du livre (voir docs/UTILISATION.md)\n", encoding="utf-8")


def _own(f: Path) -> dict:
    """Les réglages d'un livre ; ValueError, avec la ligne fautive, si le fichier est illisible (corrigé à la main avec une faute)."""
    try:
        own = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        if isinstance(own, dict):
            return own
        why = "« clé: valeur » attendu"
    except (yaml.YAMLError, UnicodeDecodeError) as e:
        mark = getattr(e, "problem_mark", None)
        why = f"erreur vers la ligne {mark.line + 1}" if mark else "caractères illisibles"
    raise ValueError(f"Réglages du livre illisibles ({f} : {why}).")


def list_books(library: Path) -> list[dict]:
    """Les livres de la bibliothèque (ou de sa corbeille) : les dossiers qui ont un config/publication.yaml. Un livre aux réglages
    illisibles est listé avec son `erreur`, sans empêcher d'ouvrir les autres."""
    out = []
    for d in sorted(Path(library).iterdir(), key=lambda p: p.name.lower()) if Path(library).is_dir() else []:
        f = d / "config" / "publication.yaml"
        if f.is_file() and not d.name.startswith("_"):
            try:
                own, wrong = _own(f), {}
            except ValueError as e:
                own, wrong = {}, {"erreur": str(e)}
            out.append({**wrong, "nom": d.name, "titre": own.get("title") or d.name, "auteur": own.get("author") or "", "texte": any((d / "source").glob("*.md"))})
    return out


EXAMPLE = "Livre d'exemple"  # « Essayer avec un livre d'exemple » de l'accueil vide
ATELIER = "_atelier"  # dossier de l'atelier des chartes dans la bibliothèque (« _ » : hors de la liste des livres)


def delete_style(library: Path | None, nom: str) -> None:
    """Retire une charte de l'utilisateur (rangée dans Chartes/_corbeille, pas détruite). Refusé si un livre, même retiré de la liste, l'utilise : il ne
    s'ouvrirait plus. L'atelier, lui, repasse sur la charte de départ."""
    import os
    f = _build.USER_STYLES / f"{nom}.yaml"
    if nom not in {p.stem for p in _build.USER_STYLES.glob("*.yaml")}:
        raise ValueError("Cette charte n'est pas une des vôtres.")
    libs = [Path(library), Path(library) / "_corbeille"] if library else []
    styled = lambda pub: (_own(pub / "config" / "publication.yaml") or {}).get("style") == nom
    used = [b["titre"] for lib in libs for b in list_books(lib) if not b.get("erreur") and styled(lib / b["nom"])]
    if used:
        raise ValueError(f"Charte utilisée par « {' », « '.join(used)} » : donnez d'abord une autre charte à ce livre (livres retirés compris).")
    shop = Path(library) / ATELIER if library else None
    if shop and (shop / "config" / "publication.yaml").is_file() and styled(shop):
        reglages.set_setting(shop, "style", "defaut")
    bin_dir = f.parent / "_corbeille"
    bin_dir.mkdir(exist_ok=True)
    os.replace(f, bin_dir / f.name)


def open_workshop(library: Path) -> Path:
    """Atelier des chartes : le texte d'essai (examples/texte-essai) ouvert comme un livre ; copié la première fois, gardé ensuite
    (charte choisie et ajustements restent d'une séance à l'autre)."""
    import shutil
    pub = Path(library) / ATELIER
    if not (pub / "config" / "publication.yaml").is_file():
        shutil.copytree(ROOT / "examples" / "texte-essai", pub, ignore=shutil.ignore_patterns("output"), dirs_exist_ok=True)
    own = yaml.safe_load((pub / "config" / "publication.yaml").read_text(encoding="utf-8")) or {}
    if "typed" not in (own.get("numbers") or {}):  # atelier créé avant ce réglage : « 2. I. Bourgeois… » sinon (aucune question n'y est posée)
        reglages.set_champ(pub, "numbers.typed", "hide")
    return pub


def trash_book(library: Path, nom: str) -> None:
    """Retire un livre de la liste : son dossier est RANGÉ dans `_corbeille/` de la bibliothèque (rien n'est détruit ; `restore_book` le remet)."""
    import shutil
    book_dir = _library_book(library, nom, create=False)
    bin_dir = Path(library) / "_corbeille"
    bin_dir.mkdir(exist_ok=True)
    target, n = bin_dir / book_dir.name, 1
    while target.exists():
        n += 1
        target = bin_dir / f"{book_dir.name} ({n})"
    shutil.move(str(book_dir), target)


def restore_book(library: Path, nom: str) -> None:
    """Remet dans la liste un livre retiré ; si un livre porte déjà son nom, il prend « nom (2) »."""
    import shutil
    bin_dir = Path(library) / "_corbeille"
    if nom not in [b["nom"] for b in list_books(bin_dir)]:
        raise ValueError("Ce livre n'est plus dans la corbeille.")
    target, n = Path(library) / nom, 1
    while target.exists():
        n += 1
        target = Path(library) / f"{nom} ({n})"
    shutil.move(str(bin_dir / nom), target)


def empty_trash(library: Path) -> None:
    """Efface POUR DE BON les livres de la corbeille : seulement ceux que l'accueil montre, rien d'autre de ce que le dossier contiendrait."""
    import shutil
    bin_dir = Path(library) / "_corbeille"
    for b in list_books(bin_dir):
        shutil.rmtree(bin_dir / b["nom"])


def _library_book(library: Path, nom: str, create: bool) -> Path:
    nom = re.sub(r'[\\/:*?"<>|]', "", nom).strip(" .").lstrip("_ ")  # « _ » : dossiers d'Editorium (_corbeille, _atelier), hors de la liste
    if not nom:
        raise ValueError("Donnez un nom au livre.")
    pub = Path(library) / nom
    if create:
        if pub.exists():
            raise ValueError("Un livre porte déjà ce nom.")
        _new_book(pub)
    elif not (pub / "config" / "publication.yaml").is_file():
        raise ValueError("Ce livre n'existe plus.")
    return pub


def _handler(pub: Path | None, port_holder: list, library: Path | None = None):
    page = (ROOT / "templates" / "interface.html").read_bytes()

    def changer():  # un travail de fond appartient à son livre : quitter le livre l'annule ; l'état du précédent est oublié
        apercu.cancel(), calcul.cancel()
        apercu.state, calcul.state = {"etat": "aucun", "numero": apercu.state["numero"]}, {"etat": "aucun", "numero": calcul.state["numero"]}

    def open_book(q):
        nonlocal pub
        livre = _library_book(library, str(q["nom"]), create=False)
        _own(livre / "config" / "publication.yaml")  # réglages illisibles : refusé ici, avec la ligne à corriger
        changer()
        pub = livre

    def new_book(q):
        nonlocal pub
        changer()
        if q.get("exemple") and library is not None:  # accueil vide : le texte d'essai comme un vrai livre (copié une fois, gardé ensuite)
            import shutil
            pub = Path(library) / EXAMPLE
            if not (pub / "config" / "publication.yaml").is_file():
                shutil.copytree(ROOT / "examples" / "texte-essai", pub, ignore=shutil.ignore_patterns("output"), dirs_exist_ok=True)
            return
        pub = _library_book(library, str(q["nom"]), create=True)

    def new_book_from_file(q):  # « Nouveau livre » : le livre naît du fichier ; import refusé, rien n'est créé
        nonlocal pub
        import shutil
        if library is None:
            raise ValueError("Aucune liste de livres ouverte.")
        nom = base = Path(str(q["fichier"])).stem
        n = 1
        while (Path(library) / nom).exists():
            n += 1
            nom = f"{base} ({n})"
        livre = _library_book(library, nom, create=True)
        try:
            import_upload(livre, str(q["fichier"]), str(q["donnees"]))
        except BaseException:
            shutil.rmtree(livre, ignore_errors=True)
            raise
        changer()
        pub = livre

    def work(q):  # titre et auteur confirmés ; pendant le chargement, le dossier (nommé d'après le fichier) prend le titre du livre
        nonlocal pub
        set_work(pub, str(q["titre"]), str(q.get("auteur", "")))
        nom = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", str(q["titre"])).strip()[:80].strip(" .").lstrip("_ ")
        if library is not None and _state(pub).get("chargement") and nom and not (pub.parent / nom).exists():
            changer()
            try:
                pub = pub.rename(pub.parent / nom)
            except OSError:  # dossier ouvert dans un autre programme, nom réservé par Windows : il garde son nom, le livre a son titre
                pass
        if _state(pub).get("chargement"):
            revision.save(pub, {"chargement": 3})

    def workshop(q):
        nonlocal pub
        if library is None:
            raise ValueError("Aucune liste de livres ouverte.")
        changer()
        if q.get("neuf"):  # « Créer une nouvelle charte » : les réglages laissés dans l'atelier sont oubliés (la page a demandé)
            (Path(library) / ATELIER / "config" / "publication.yaml").unlink(missing_ok=True)
        pub = open_workshop(library)
        if q.get("charte"):  # « Essayer dans l'atelier » depuis la liste des chartes
            reglages.set_setting(pub, "style", str(q["charte"]))

    def home(q):
        nonlocal pub
        changer()
        pub = None
    def delete_book(q):
        if library is None:
            raise ValueError("Aucune liste de livres ouverte.")
        trash_book(library, str(q["nom"]))

    def import_into(q):  # depuis la liste des livres : remplacer le texte d'un livre sans l'ouvrir d'abord
        if library is None:
            raise ValueError("Aucune liste de livres ouverte.")
        return import_upload(_library_book(library, str(q["nom"]), create=False), str(q["fichier"]), str(q["donnees"]), True)
    actions_import = {"/api/supprimer-charte": lambda q: delete_style(library, str(q["nom"])), "/api/supprimer-livre": delete_book, "/api/remettre-livre": lambda q: restore_book(library, str(q["nom"])), "/api/vider-corbeille": lambda q: empty_trash(library), "/api/importer-livre": import_into, "/api/niveaux": lambda q: set_levels(pub, int(q["niveau"]), q["titres"]),
                      "/api/casse": lambda q: set_case(pub, str(q["casse"]), q["titres"]),
                      "/api/importer": lambda q: import_upload(pub, str(q["nom"]), str(q["donnees"]), bool(q.get("remplacer")))}
    apercu, calcul = Job(), Job()  # aperçu PDF ; comparaison des chartes ou calcul de la couverture (jamais en même temps)

    action_lock = threading.Lock()

    def lance(job, fn, **info):  # le travail garde le livre ouvert AU CLIC (`pub` peut changer ensuite)
        livre = pub
        job.start(lambda: fn(livre, job.avance), **info)
    def regle(fn):  # un réglage change : le nombre de pages calculé avant n'est plus valable
        fn()
        with calcul.lock:
            if calcul.state.get("tache") == "pages" and calcul.state["etat"] != "en cours":
                calcul.state = {"etat": "aucun", "numero": calcul.state["numero"]}
    actions = {"/api/nouveau-livre": new_book_from_file, "/api/oeuvre": work,
               "/api/chargement": lambda q: revision.save(pub, {"chargement": int(q["etape"])}),
               "/api/ouvrir": open_book, "/api/nouveau": new_book, "/api/atelier": workshop, "/api/accueil": home, **actions_import, "/api/apercu": lambda q: lance(apercu, (lambda p, g, i=int(q.get("section", 0)): _book_at(p, i, g)) if q.get("livre") else (lambda p, g, i=int(q.get("section", 0)): _chapter(p, i, g)),
                                              livre=bool(q.get("livre"))),
               "/api/reglage": lambda q: regle(lambda: reglages.set_setting(pub, str(q["cle"]), q["valeur"])),
               "/api/preparer": lambda q: regle(lambda: reglages.prepare(pub, q)),
               "/api/charte": lambda q: regle(lambda: reglages.set_champ(pub, str(q["chemin"]), q.get("valeur"))),
               "/api/nouvelle-charte": lambda q: regle(lambda: reglages.save_style(pub, str(q.get("nom", "")), bool(q.get("remplacer")))),
               "/api/pages": lambda q: lance(calcul, _whole_book, tache="pages"),
               "/api/comparer-chartes": lambda q: lance(calcul, lambda p, g, c=[str(x) for x in q["chartes"]]: _compare_styles(p, c, g), tache="chartes"),
               "/api/fascicule": lambda q: lance(calcul, lambda p, g, c=list(q["chartes"]), i=int(q.get("section", 0)): _fascicule(p, c, i, g), tache="fascicule"),
               "/api/couverture": lambda q: lance(calcul, _whole_book, tache="couverture"),
               "/api/supprimer": lambda q: delete_block(pub, str(q["bloc"]), str(q["ancien"])),
               "/api/fusionner": lambda q: merge_block(pub, str(q["bloc"]), str(q["ancien"])),
               "/api/modifier": lambda q: edit_block(pub, str(q["bloc"]), str(q["ancien"]), str(q["nouveau"]), q.get("notes")),
               "/api/note": lambda q: edit_note(pub, str(q["label"]), str(q["texte"])),
               "/api/supprimer-note": lambda q: delete_note(pub, str(q["label"])),
               "/api/style": lambda q: set_style(pub, str(q["bloc"]), str(q["ancien"]), str(q["style"])),
               "/api/plusieurs": lambda q: apply_many(pub, str(q["action"]), q["blocs"], **({"style": str(q["style"])} if q.get("style") else {})),
               "/api/remplacer": lambda q: {"n": replace_text(pub, str(q["cherche"]), str(q["remplace"]), q.get("blocs"))},
               "/api/inserer-titre":lambda q: insert_title(pub, str(q["bloc"]), str(q["ancien"]), str(q["texte"])),
               "/api/annuler-modification": lambda q: undo_edit(pub, q.get("rang")),
               "/api/retablir-modification": lambda q: redo_edit(pub),
               "/api/decider": lambda q: decide(pub, q["id"], q["choix"], str(q.get("valeur", ""))),
               "/api/defaire": lambda q: revision.save(pub, {"titres_valides": False}) if q["id"] == LOT else undo(pub, q["id"]),
               "/api/titres": lambda q: revision.save(pub, {"titres_valides": True}),
               "/api/signaler": lambda q: set_signal(pub, str(q["cle"]), bool(q["oui"])),
               "/api/relu": lambda q: set_read(pub, str(q["section"]), bool(q["relu"])),
               "/api/restaurer": lambda q: restore(pub, str(q["nom"])),
               "/api/annuler-travail": lambda q: {"annule": (apercu if q.get("travail") == "apercu" else calcul).cancel()}}
    # actions qui ne changent ni le texte ni les réglages du livre ouvert : pas de sauvegarde avant elles
    reading = {"/api/nouveau-livre", "/api/chargement", "/api/ouvrir", "/api/nouveau", "/api/atelier", "/api/accueil", "/api/apercu", "/api/pages", "/api/comparer-chartes",
               "/api/fascicule", "/api/couverture", "/api/supprimer-charte", "/api/supprimer-livre", "/api/remettre-livre", "/api/vider-corbeille", "/api/importer-livre", "/api/restaurer", "/api/annuler-travail"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # pas de journal dans le terminal à chaque clic
            pass

        def _send(self, code, body: bytes, kind="application/json; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _local(self) -> bool:
            # contre une page web qui viserait ce serveur (DNS rebinding) : seul l'hôte local est accepté
            return self.headers.get("Host") in (f"127.0.0.1:{port_holder[0]}", f"localhost:{port_holder[0]}")

        def _unexpected(self, e: Exception):  # erreur imprévue : un message à la page (sinon elle reste figée), le détail dans le terminal
            import traceback
            traceback.print_exc()
            ERRORS.append((time.strftime("%Y-%m-%d %H:%M:%S"), f"{self.command} {self.path} : " + traceback.format_exc()[-3000:]))
            self._send(500, json.dumps({"erreur": f"Erreur inattendue ({type(e).__name__} : {e}). Pour la signaler : « ? » (Aide), "
                                                  "puis « Signaler un problème »."}, ensure_ascii=False).encode("utf-8"))

        def do_GET(self):
            try:
                self._get()
            except ConnectionError:  # page rechargée ou quittée avant la réponse : rien à signaler
                pass
            except Exception as e:
                self._unexpected(e)

        def _get(self):
            if not self._local():
                return self._send(403, b"{}")
            if self.path == "/":
                return self._send(200, page, "text/html; charset=utf-8")
            if self.path == "/api/rapport":  # possible sans livre ouvert
                return self._send(200, json.dumps({"texte": error_report(pub), "adresse": REPO + "/issues/new"}, ensure_ascii=False).encode("utf-8"))
            if self.path == "/guide":
                return self._send(200, guide_page(), "text/html; charset=utf-8")
            if pub is None:  # bibliothèque : aucun livre ouvert, seule la liste des livres existe
                own = set(reglages.styles()) - {p.stem for p in (ROOT / "styles").glob("*.yaml")}
                body = {"accueil": True, "atelier_commence": (library / ATELIER / "config" / "publication.yaml").is_file(), "livres": list_books(library), "corbeille": list_books(library / "_corbeille"),
                        "chartes": [{"nom": n, "description": d, "perso": n in own, "base": n in BASE_STYLES} for n, d in reglages.styles().items()]}
                return self._send(409 if self.path.startswith("/api/") else 404, json.dumps(body, ensure_ascii=False).encode("utf-8"))
            if self.path == "/api/apercu":
                return self._send(200, json.dumps(apercu.state, ensure_ascii=False).encode("utf-8"))
            if self.path.split("?")[0] == "/apercu.pdf" and apercu.state["etat"] == "pret" and (pdf := apercu.result) and (isinstance(pdf, bytes) or pdf.is_file()):
                return self._send(200, pdf if isinstance(pdf, bytes) else pdf.read_bytes(), "application/pdf")
            if self.path == "/api/reglages":
                return self._send(200, json.dumps({**reglages.read(pub), "champs": reglages.champs(pub), "travail": calcul.state, "sauvegardes": backups(pub)},
                                                  ensure_ascii=False).encode("utf-8"))
            files = {"/planche.pdf": ("planche/planche.pdf", "application/pdf"), "/epreuve.pdf": ("planche/epreuve.pdf", "application/pdf"), "/fascicule.pdf": ("fascicule/fascicule.pdf", "application/pdf"), "/couverture.pdf": ("couverture.pdf", "application/pdf"),
                     "/couverture.svg": ("couverture.svg", "image/svg+xml")}
            if self.path.split("?")[0] in files and (pub / "output" / files[self.path.split("?")[0]][0]).is_file():
                name, kind = files[self.path.split("?")[0]]
                return self._send(200, (pub / "output" / name).read_bytes(), kind)
            if self.path == "/api/livre":
                return self._send(200, json.dumps({**book(pub), "bibliotheque": library is not None, "atelier": pub.name == ATELIER}, ensure_ascii=False).encode("utf-8"))
            # image du livre ou d'une formule perdue : un fichier image de source/ (sous-dossiers permis, jamais au-dessus)
            original = re.fullmatch(r"/original/((?:[\w-]+/)*[\w.-]+\.(png|jpe?g|gif|svg))", unquote(self.path.split("?")[0]))
            image = (pub / "source" / original[1]).resolve() if original and ".." not in original[1] else None
            if image and image.is_file() and (pub / "source").resolve() in image.parents:
                kind = {"png": "image/png", "gif": "image/gif", "svg": "image/svg+xml"}.get(original[2].lower(), "image/jpeg")
                return self._send(200, image.read_bytes(), kind)
            self._send(404, b"{}")

        def do_POST(self):
            body = self.rfile.read(min(int(self.headers.get("Content-Length", 0) or 0), 80 << 20))  # lu même si refusé : sinon Windows coupe la connexion
            # JSON exigé : un formulaire d'un autre site ne peut pas en envoyer sans autorisation du navigateur
            if not self._local() or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self._send(403, b"{}")
            if self.path not in actions:
                return self._send(404, b"{}")
            if pub is None and self.path not in ("/api/nouveau-livre", "/api/ouvrir", "/api/nouveau", "/api/atelier", "/api/supprimer-charte", "/api/supprimer-livre", "/api/remettre-livre", "/api/vider-corbeille", "/api/importer-livre"):
                return self._send(409, b"{}")
            try:
                with action_lock:  # une action à la fois : chacune lit puis réécrit les mêmes fichiers
                    q = json.loads(body or b"{}")
                    if pub is not None and self.path not in reading:  # sauvegarde avant de modifier ; toujours avant « Tout remplacer »
                        backup(pub, force=self.path == "/api/remplacer" and not q.get("blocs"))
                    answer = actions[self.path](q)
            except (KeyError, ValueError, SystemExit, OSError, TypeError, AttributeError) as e:  # OSError : fichier verrouillé par un autre programme
                return self._send(400, json.dumps({"erreur": str(e).strip("'")}, ensure_ascii=False).encode("utf-8"))
            except Exception as e:
                return self._unexpected(e)
            self._send(200, json.dumps(answer or {}, ensure_ascii=False).encode("utf-8"))

    return Handler


def serve(pub=None, open_browser: bool = True, port: int = 0, library=None) -> ThreadingHTTPServer:
    """Crée le serveur (port libre choisi par le système si 0) ; l'appelant lance `serve_forever()`.
    Sans `pub`, la page s'ouvre sur la liste des livres de `library` (par défaut Documents/Editorium)."""
    if pub is None:
        library = Path(library) if library else Path.home() / "Documents" / "Editorium"
        library.mkdir(parents=True, exist_ok=True)
    else:
        pub = Path(pub)
        if not (pub / "config" / "publication.yaml").is_file():
            if pub.exists() and any(pub.iterdir()):  # un dossier vide (ou à créer) devient un nouveau livre ; un autre dossier n'est pas touché
                raise SystemExit(f"Pas de livre ici : {pub / 'config' / 'publication.yaml'} introuvable.")
            _new_book(pub)
        library = Path(library) if library else None
    holder = [port]
    server = ThreadingHTTPServer(("127.0.0.1", port), _handler(pub, holder, library))
    holder[0] = server.server_address[1]
    if open_browser:
        webbrowser.open(f"http://127.0.0.1:{holder[0]}/")
    return server
