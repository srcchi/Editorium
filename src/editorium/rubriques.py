"""Rubriques récurrentes : titres répétés (« Lecture(s) », « Questions de contrôle »…) dont la mise en page est un CHOIX.

Le moteur les détecte, les signale (avertissement du contrôle qualité) et l'utilisateur répond dans `rubrics:` de
`publication.yaml` : { "Lecture": page, "Conclusion": section, ... }. Tant qu'il n'a pas répondu, ce sont des titres ordinaires.
Modes : `section` (titre ordinaire), `page` (bloc isolé sur sa page : saut de page avant ET après, petit titre centré),
`inline` (petit titre centré, sans saut de page).
"""
import re
from collections import Counter, defaultdict

MODES = ("section", "page", "inline")
_NUMBERED = re.compile(r"^(chapitre|partie|livre|\d|[ivxl]+\b)")  # titres numérotés : jamais des rubriques


def key(title: str) -> str:
    """Forme normalisée d'un titre : insensible à la casse, à la ponctuation et au pluriel (« Lectures. » = « Lecture »)."""
    t = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", title.lower().replace("’", "'"))).strip()
    return re.sub(r"s$", "", t)


def detect(md: str) -> list[dict]:
    """Titres répétés (>= 2 fois), du plus fréquent au moins fréquent :
    {key, title, count, levels: {niveau: n}, irregular: même titre à des niveaux différents}."""
    found = defaultdict(list)
    for m in re.finditer(r"^(#{1,6}) (.+)$", md, re.M):
        k = key(m.group(2))
        if k and not _NUMBERED.match(k):
            found[k].append((len(m.group(1)), m.group(2).strip().rstrip(".").strip()))
    out = []
    for k, items in found.items():
        if len(items) >= 2:
            levels = Counter(level for level, _ in items)
            out.append({"key": k, "title": Counter(t for _, t in items).most_common(1)[0][0], "count": len(items),
                        "levels": dict(sorted(levels.items())), "irregular": len(levels) > 1})
    return sorted(out, key=lambda c: (-c["count"], c["key"]))


def answers(rubrics: dict | None) -> dict:
    """{titre normalisé : mode} d'après la clé `rubrics:` de la configuration."""
    return {key(title): mode for title, mode in (rubrics or {}).items()}


def pending(md: str, rubrics: dict | None) -> list[dict]:
    """Rubriques détectées auxquelles l'utilisateur n'a pas encore répondu."""
    known = answers(rubrics)
    return [c for c in detect(md) if c["key"] not in known]


def _sources(pub) -> str:
    from pathlib import Path
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted((Path(pub) / "source").glob("*.md")))


def pages_for(pub, choices: dict[str, str]) -> int:
    """Nombre de pages du livre compilé avec ces réponses (`rubrics:` forcé), sur une copie : la publication n'est pas modifiée."""
    import shutil
    import tempfile
    from pathlib import Path

    import yaml

    from .build import build
    work = Path(tempfile.mkdtemp()) / "pub"
    shutil.copytree(pub, work, ignore=shutil.ignore_patterns("output", "reference", "_sauvegardes", "*.odt", "*.docx", "*.rtf", "*.pdf"))
    cfg_path = work / "config" / "publication.yaml"
    own = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    own["rubrics"] = choices
    cfg_path.write_text(yaml.safe_dump(own, allow_unicode=True), encoding="utf-8")
    build(work)
    cover = yaml.safe_load((work / "output" / "couverture.yaml").read_text(encoding="utf-8"))
    shutil.rmtree(work.parent, ignore_errors=True)
    return cover["pages"]


def report(pub, pages: bool = False, titles: list[str] | None = None) -> str:
    """Texte de la question posée à l'utilisateur : une entrée par rubrique détectée, avec sa réponse actuelle et,
    si `pages`, le nombre de pages du livre pour chaque réponse possible (les autres réponses restant fixées)."""
    import yaml
    from pathlib import Path
    md = _sources(pub)
    own = yaml.safe_load((Path(pub) / "config" / "publication.yaml").read_text(encoding="utf-8")) or {}
    current = own.get("rubrics") or {}
    known = answers(current)
    cands = [c for c in detect(md) if not titles or c["key"] in {key(t) for t in titles}]
    if not cands:
        return "Aucun titre récurrent détecté : rien à choisir."
    lines = []
    for c in cands:
        lv = ", ".join(f"niveau {l} x{n}" for l, n in c["levels"].items())
        lines.append(f"« {c['title']} » : {c['count']} fois ({lv})" + (" — niveaux différents, à vérifier" if c["irregular"] else ""))
        lines.append(f"   réponse actuelle : {known.get(c['key'], 'aucune (traité comme un titre ordinaire)')}")
        if pages:
            base = {k: v for k, v in current.items() if key(k) != c["key"]}
            cost = {m: pages_for(pub, {**base, c["title"]: m}) for m in MODES}
            lines.append("   pages si : " + " | ".join(f"{m} {n}" for m, n in cost.items()))
    todo = [c for c in cands if c["key"] not in known]
    if todo:
        lines += ["", "À compléter dans config/publication.yaml (section = titre ordinaire ; page = bloc isolé sur sa page, saut avant et après ;",
                  "inline = petit titre centré à la suite) :", "rubrics:"]
        lines += [f"  {c['title']}: section" for c in todo]
    return "\n".join(lines)
