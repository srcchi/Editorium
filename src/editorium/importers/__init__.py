"""Importation d'un texte brut (.odt, .docx, .rtf) en Markdown dans `source/`, avant relecture (`revision`)."""
import itertools
import re
import zipfile
from pathlib import Path

from . import docx, epub, odt, pdf, rtf

FORMATS = (".odt", ".docx", ".rtf", ".txt", ".epub", ".pdf")
TOC_FILE = "table_des_matieres.txt"  # table des matières fournie à côté du texte : jamais importée comme texte


TIP = ("conseil : un fichier pré-traité (titres en styles de titre « Titre 1, 2… », citations en style « Citation », "
       "sans mise en forme à la main) est bien mieux détecté par le moteur")


def _from_paras(paras, path: Path):
    """Titres devinés pour un texte sans styles : table des matières (fichier voisin ou intégrée) sinon heuristique."""
    warn = []
    toc_file = path.with_name(TOC_FILE)
    toc = odt.read_toc_file(toc_file) if toc_file.is_file() else odt.toc_titles(paras)
    if toc:  # la table des matières est la référence : seuls ses titres sont promus
        md, stats = odt.convert_with_toc(paras, toc)
        lost = stats.pop("introuvables")
        guessed = sum(v for k, v in stats.items() if k.startswith("h")) - (len(toc) - len(lost))
        warn = [f"{len(toc) - len(lost)} titres confirmés par la table des matières ({len(toc)} lignes), {guessed} autres devinés hors table (à relire)"]
        if lost:
            warn.append(f"{len(lost)} lignes de la table introuvables dans le texte : {lost[:5]}")
    else:  # shortcut: heuristiques de odt.convert, peu fiables ; à relire avec `revision`
        md, stats = odt.convert(paras)
        warn = ["aucun titre natif ni table des matières : titres devinés par heuristique (peu fiable), à relire avec `revision`", TIP]
    return md, stats, warn


def _odt(path: Path, images=None):
    has_titles = bool(re.search(r"<text:h\b[^>]*outline-level", zipfile.ZipFile(path).read("content.xml").decode("utf8")))
    notes, warn, hidden = [], [], []
    if has_titles:
        paras = list(odt.paragraphs(path, notes, native=True, images=images, hidden=hidden))
        md, stats = odt.convert_native(paras)
        if lead := list(itertools.takewhile(lambda p: not p.startswith("\x01"), paras)):
            warn = [f"page de titre non importée ({len(lead)} lignes avant le premier titre) : " + " / ".join(p[:60] for p in lead[:8])]
    else:
        md, stats, warn = _from_paras(list(odt.paragraphs(path, notes, images=images, hidden=hidden)), path)
    warn += [f"tableau écarté : une autre version le recouvre dans le document (seule celle du dessus est gardée) : "
             f"{t[1:].split(chr(5))[0].split(chr(24))[-1].replace(chr(6), ' | ')[:80]}" for t in hidden]
    if notes:
        md += "\n" + "\n".join(f"[^{i}]: {odt.md_escape(t)}" for i, t in enumerate(notes, 1)) + "\n"
        stats["notes"] = len(notes)
    return md, stats, warn


def _rtf(path: Path, images=None):
    paras, notes = rtf.parse(path.read_text(encoding="latin-1"), images)
    warn = []
    if any(p.startswith("\x01") for p in paras):
        md, stats = odt.convert_native(paras)
    else:
        stats, warn = {}, ["aucun style de titre dans le RTF : aucun titre détecté", TIP]
        md = "\n\n".join(odt.table_para(p, stats) if p.startswith("\x04") else odt.md_escape(p) for p in paras) + "\n"
    if notes:
        md += "\n" + "\n".join(f"[^{i}]: {odt.md_escape(t)}" for i, t in enumerate(notes, 1)) + "\n"
        stats["notes"] = len(notes)
    return md, stats, warn


def _txt(path: Path):
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    lines = [l.strip() for l in text.splitlines()]
    blank = sum(not l for l in lines)
    if blank >= 0.2 * len(lines):  # paragraphes séparés par des lignes vides : les lignes d'un bloc sont recollées (texte à largeur fixe)
        paras = [" ".join(b.split()) for b in re.split(r"\n\s*\n", "\n".join(lines)) if b.strip()]
    else:  # un paragraphe par ligne
        paras = [" ".join(l.split()) for l in lines if l]
    return _from_paras(paras, path)


def _epub(path: Path, images=None):
    paras, native = epub.parse(path, images)
    if native:
        md, stats = odt.convert_native(paras)
        return md, stats, ["EPUB : italiques et notes de bas de page perdus"]
    md, stats, warn = _from_paras(paras, path)
    return md, stats, warn + ["EPUB : italiques et notes de bas de page perdus"]


def _pdf(path: Path, images=None):
    paras, notes, warn = pdf.parse(path, images)
    if any(p.startswith("") for p in paras):
        md, stats = odt.convert_native(paras)
    else:
        md, stats, more = _from_paras(paras, path)
        warn = warn + more
    if notes:
        md += "\n" + "\n".join(f"[^{i}]: {odt.md_escape(t)}" for i, t in enumerate(notes, 1)) + "\n"
        stats["notes"] = len(notes)
    return md, stats, warn


def _docx(path: Path, images=None):
    md, stats, guesses = docx.convert(path, images=images)
    warn = ["page de titre non importée (page de garde de Word)"] if stats.pop("page_de_garde", 0) else []
    return md, stats, warn + ([f"titres devinés (centré + gras, sans style) : {', '.join(guesses)}", TIP] if guesses else [])


def convert(path, images=None) -> tuple[str, dict, list[str]]:
    """Markdown, statistiques, avertissements d'un fichier .odt / .docx / .rtf / .txt / .epub / .pdf. Si `images` (dictionnaire)
    est fourni, les images d'origine des formules et images perdues y sont ajoutées ({"originaux/<nom>": octets} ; tous les formats sauf .txt)."""
    path = Path(path)
    fn = {".odt": _odt, ".docx": _docx, ".rtf": _rtf, ".txt": _txt, ".epub": _epub, ".pdf": _pdf}.get(path.suffix.lower())
    if fn is None:
        raise SystemExit(f"Format non pris en charge : {path.suffix!r} (pris en charge : {', '.join(FORMATS)})")
    return fn(path) if fn is _txt else fn(path, images)


def import_text(pub, force: bool = False) -> tuple[Path, Path, dict, list[str]]:
    """Convertit `source/*.odt|docx|rtf|…` en `source/<nom>.md` ; refuse d'écraser un .md existant sans `force`
    (le moteur lit TOUS les .md de source/ : un second texte doublerait le livre). Retourne (fichier, markdown, statistiques, avertissements)."""
    src = Path(pub) / "source"
    files = sorted(p for p in src.iterdir() if p.suffix.lower() in FORMATS and p.name != TOC_FILE) if src.is_dir() else []
    if not files:
        raise SystemExit(f"Aucun fichier {'/'.join(FORMATS)} dans {src}")
    if len(files) > 1:
        raise SystemExit(f"{len(files)} fichiers à importer dans {src} ; en garder un seul par publication.")
    if (existing := sorted(src.glob("*.md"))) and not force:
        raise SystemExit(f"{existing[0].name} existe déjà dans {src} : --force pour le remplacer (il serait écrasé si même nom, sinon le livre serait doublé).")
    images = {}
    md, stats, warn = convert(files[0], images)
    for old in existing:
        old.unlink()
    for old in (src / "originaux").glob("*") if (src / "originaux").is_dir() else []:  # images de l'import précédent
        old.unlink()
    # une image de la page de titre (non importée) n'est plus citée : ni repère ni image Markdown
    cited = {m[1] for m in odt.MISSING_RE.finditer(md)} | set(re.findall(r"!\[[^\]]*\]\((originaux/[\w.-]+)", md))
    for name, data in images.items():  # images d'origine des formules perdues, montrées par l'interface
        if name not in cited:
            continue
        (src / name).parent.mkdir(exist_ok=True)
        (src / name).write_bytes(data)
    out = src / (files[0].stem + ".md")
    out.write_text(md, encoding="utf-8")
    return files[0], out, stats, warn


def import_source(pub, force: bool = False) -> list[str]:
    """Comme `import_text`, en lignes de rapport pour la ligne de commande."""
    source, out, stats, warn = import_text(pub, force)
    return [f"{source.name} -> {out.name} : {stats}", *(f"  ATTENTION : {w}" for w in warn), "Étape suivante : python main.py revision <dossier>"]


def summary(stats: dict, warn: list[str]) -> list[str]:
    """Le résultat d'un import en phrases courtes pour l'interface : ce qui a été trouvé, puis ce qu'il faut savoir."""
    titles = sum(v for k, v in stats.items() if re.fullmatch(r"h\d", k))
    found = [f"{n} {word if n == 1 else plural}" for n, word, plural in ((titles, "titre", "titres"), (stats.get("citations", 0), "citation", "citations"),
             (stats.get("notes", 0), "note de bas de page", "notes de bas de page"), (stats.get("tableaux", 0), "tableau", "tableaux")) if n]
    found = ", ".join(found[:-1]) + " et " + found[-1] if len(found) > 1 else "".join(found)
    out = [f"Votre texte est importé. Trouvé : {found}." if found else "Votre texte est importé, sans titre ni citation reconnus."]
    num = lambda w, k=0: re.findall(r"\d+", w)[k]
    titres = "à vérifier à l'étape « Titres »"
    # chaque avertissement de l'import (écrit pour la ligne de commande) en clair, avec l'étape de relecture où il se règle
    for w in warn:
        if w.startswith("page de titre et table des matières"):
            out.append("La page de titre et la table des matières du PDF n'ont pas été reprises : Editorium refait la table des matières, "
                       "et la page de titre s'ajoute dans ⚙ Réglages > Pages de début.")
        elif w.startswith("page de titre"):
            out.append("La page de titre du fichier n'a pas été reprise : Editorium compose la sienne dans ⚙ Réglages > Pages de début.")
        elif w == TIP:
            out.append("Conseil : dans le fichier d'origine, des styles de titre (« Titre 1 », « Titre 2 »…) et le style « Citation » améliorent la détection.")
        elif w.startswith(("aucun titre natif", "titres devinés")):
            out.append(f"Le fichier n'a pas de styles de titre : les titres ont été devinés, {titres}.")
        elif re.match(r"\d+ titres confirmés", w):
            out.append(f"{num(w)} titres retrouvés grâce à la table des matières du fichier, {num(w, 2)} autres devinés : {titres}.")
        elif w.startswith("titres : "):
            out.append(f"{num(w)} titres sur {num(w, 1)} retrouvés grâce à la table des matières du PDF, {num(w, 2)} autres devinés : {titres}.")
        elif re.match(r"\d+ (lignes de la table|entrées de la table des matières) introuvables", w):
            out.append(f"{num(w)} titres de la table des matières ne sont pas dans le texte : {titres}.")
        elif w.startswith("PDF sans table des matières"):
            out.append(f"Le PDF n'a pas de table des matières : les titres ont été devinés d'après la taille des caractères, {titres}.")
        elif re.match(r"\d+ notes de bas de page sans appel", w):
            out.append(f"{num(w)} notes de bas de page n'ont pas été reprises : leur appel est introuvable dans le texte.")
        elif w.startswith("tableaux non repris"):
            pages = w.rsplit(": ", 1)[1]
            out.append(f"Un PDF ne garde pas la forme des tableaux : ceux {'de la page' if ',' not in pages else 'des pages'} {pages} du PDF sont devenus des lignes de texte. "
                       "Si vous avez le fichier d'origine (.odt, .docx), importez-le plutôt : ses tableaux seront repris.")
        elif re.match(r"\d+ formules", w):
            out.append(f"{num(w)} formules n'ont pas pu être lues : elles sont à réécrire à l'étape « Tableaux et formules »"
                       + (", avec leur image d'origine sous les yeux." if "image d'origine" in w else "."))
        else:
            out.append(w[0].upper() + w[1:] + ("" if w.endswith(".") else "."))
    return out
