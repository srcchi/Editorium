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


def _odt(path: Path):
    has_titles = bool(re.search(r"<text:h\b[^>]*outline-level", zipfile.ZipFile(path).read("content.xml").decode("utf8")))
    notes, warn = [], []
    if has_titles:
        paras = list(odt.paragraphs(path, notes, native=True))
        md, stats = odt.convert_native(paras)
        if lead := list(itertools.takewhile(lambda p: not p.startswith("\x01"), paras)):
            warn = [f"page de titre non importée ({len(lead)} lignes avant le premier titre) : " + " / ".join(p[:60] for p in lead[:8])]
    else:
        md, stats, warn = _from_paras(list(odt.paragraphs(path, notes)), path)
    if notes:
        md += "\n" + "\n".join(f"[^{i}]: {odt.md_escape(t)}" for i, t in enumerate(notes, 1)) + "\n"
        stats["notes"] = len(notes)
    return md, stats, warn


def _rtf(path: Path):
    paras, notes = rtf.parse(path.read_text(encoding="latin-1"))
    if not any(p.startswith("\x01") for p in paras):
        return "\n\n".join(odt.md_escape(p) for p in paras) + "\n", {}, ["aucun style de titre dans le RTF : aucun titre détecté", TIP]
    md, stats = odt.convert_native(paras)
    if notes:
        md += "\n" + "\n".join(f"[^{i}]: {odt.md_escape(t)}" for i, t in enumerate(notes, 1)) + "\n"
        stats["notes"] = len(notes)
    return md, stats, []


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


def _epub(path: Path):
    paras, native = epub.parse(path)
    if native:
        md, stats = odt.convert_native(paras)
        return md, stats, ["EPUB : italiques, notes de bas de page et images perdus"]
    md, stats, warn = _from_paras(paras, path)
    return md, stats, warn + ["EPUB : italiques, notes de bas de page et images perdus"]


def _pdf(path: Path):
    paras, warn = pdf.parse(path)
    if any(p.startswith("") for p in paras):
        md, stats = odt.convert_native(paras)
        return md, stats, warn + ["PDF : titres déduits de la taille des caractères, à relire avec `revision`"]
    md, stats, more = _from_paras(paras, path)
    return md, stats, warn + more


def _docx(path: Path):
    md, stats, guesses = docx.convert(path)
    return md, stats, [f"titres devinés (centré + gras, sans style) : {', '.join(guesses)}"] + [TIP] if guesses else []


def convert(path) -> tuple[str, dict, list[str]]:
    """Markdown, statistiques, avertissements d'un fichier .odt / .docx / .rtf."""
    path = Path(path)
    fn = {".odt": _odt, ".docx": _docx, ".rtf": _rtf, ".txt": _txt, ".epub": _epub, ".pdf": _pdf}.get(path.suffix.lower())
    if fn is None:
        raise SystemExit(f"Format non pris en charge : {path.suffix!r} (pris en charge : {', '.join(FORMATS)})")
    return fn(path)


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
    md, stats, warn = convert(files[0])
    for old in existing:
        old.unlink()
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
    found = [f"{n} {word}{'s' if n > 1 and not word.endswith('x') else ''}" for n, word in ((titles, "titre"), (stats.get("citations", 0), "citation"),
             (stats.get("notes", 0), "note"), (stats.get("tableaux", 0), "tableau")) if n]
    out = ["Texte importé : " + (", ".join(found) if found else "aucun titre ni citation trouvé") + "."]
    for w in warn:
        if w.startswith("page de titre non importée"):
            out.append("La page de titre (« " + w.split(" : ", 1)[-1] + " ») n'est pas dans le texte. Elle se refait dans Réglages du livre > Pages de début.")
        elif w == TIP:
            out.append("Astuce : un fichier avec de vrais styles de titre (Titre 1, Titre 2…) et le style « Citation » est mieux compris.")
        elif w.startswith(("aucun titre natif", "titres devinés")):
            out.append("Ce fichier n'a pas de styles de titre : les titres ont été devinés. Vérifiez-les à l'étape « Titres ».")
        else:
            out.append(w[0].upper() + w[1:] + ("" if w.endswith(".") else "."))
    return out
