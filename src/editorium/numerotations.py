"""Numérotations tapées à la main (« 1.  Quelle… », « a) Une lutte… », « II) … ») : détection et proposition de listes.

Un marqueur isolé ne prouve rien (« I. Kant », « Dr. X ») : un candidat n'est crédible que dans une SUITE cohérente qui
commence à 1 (1,2,3 ; a,b,c ; I,II,III) avec le même délimiteur. Une suite qui saute ou répète un numéro est une ERREUR
signalée en priorité et n'est jamais convertie. Les suites sans erreur sont proposées en listes Markdown
(directive `<!-- liste: a) -->` pour les types sans équivalent), dans un fichier à part : rien n'est modifié sans validation.
"""
import functools
import re
from dataclasses import dataclass, field

_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
_MARK = re.compile(r"^(?P<m>\d{1,3}|[A-Za-z]{1,6})\\?(?P<d>[.)])\s+(?=\S)")
_SKIP = re.compile(r"^(>|[-*+] |<!--|\[\^|```|~~~|    )")  # citation, puce, directive, note, code : pas des paragraphes
_REAL_LIST = re.compile(r"^\d+[.)] ")  # liste Markdown déjà valide (le « \\ » d'un numéro échappé ne la déclenche pas)
_GAP_MAX = 2  # paragraphes tolérés entre deux éléments d'une même suite


def _roman(s: str) -> int | None:
    """Valeur d'un chiffre romain valide (I, II, IV, IX, XII… jusqu'à 399), sinon None (refuse « IIII », « VX »)."""
    s = s.upper()
    if not s or any(c not in _ROMAN for c in s):
        return None
    value = sum(-_ROMAN[x] if _ROMAN[x] < _ROMAN[y] else _ROMAN[x] for x, y in zip(s, s[1:])) + _ROMAN[s[-1]]
    n, canonical = value, ""
    for v, sym in ((100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            canonical, n = canonical + sym, n - v
    return value if canonical == s else None


@dataclass
class Marker:
    family: str   # "1" chiffres, "a"/"A" lettres, "i"/"I" romains
    value: int
    delim: str    # "." ou ")"
    rest: str     # texte qui suit le marqueur


def markers(line: str) -> list[Marker]:
    """Lectures possibles du début de ligne comme marqueur (ex. « I) » : romain 1 ou lettre 9 ; la suite tranche)."""
    m = _MARK.match(line)
    if not m:
        return []
    text, d, rest = m.group("m"), m.group("d"), line[m.end():]
    if text.isdigit():
        return [Marker("1", int(text), d, rest)]
    out = []
    if len(text) == 1:
        out.append(Marker("a" if text.islower() else "A", ord(text.lower()) - 96, d, rest))
    r = _roman(text)
    if r:
        out.append(Marker("i" if text.islower() else "I", r, d, rest))
    return out


@dataclass
class Item:
    line: int          # numéro de ligne (1-based) du paragraphe
    marker: Marker
    gap: int = 0       # paragraphes sans marqueur entre cet élément et le précédent
    resumes: "Run | None" = field(default=None, repr=False, compare=False)  # suite intérieure qu'il vient refermer


@dataclass
class Run:
    kind: str                        # "liste" (paragraphes) ou "titres" (titres numérotés, signalés seulement)
    family: str
    delim: str
    level: int = 0                   # niveau de titre pour kind == "titres"
    items: list[Item] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    expected: int = 1
    nested: bool = False             # à l'intérieur de `parent` : celle-ci a repris juste après (II., A. à D., III.)
    parent: "Run | None" = field(default=None, repr=False, compare=False)
    parent_item: Item | None = field(default=None, repr=False, compare=False)
    gap: int = field(default=0, repr=False, compare=False)
    follows: bool = field(default=False, repr=False, compare=False)  # commence juste après le dernier élément de `parent`

    def label(self) -> str:
        sample = {"1": "1", "a": "a", "A": "A", "i": "i", "I": "I"}[self.family]
        return sample + self.delim


def _blocks(md: str):
    """[(ligne, genre, niveau, texte)] ; genre : p (paragraphe), h (titre), skip (liste, citation, code, directive…)."""
    blocks, fence, lines = [], False, md.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        if fence or not line.strip():
            i += 1
            continue
        h = re.match(r"^(#{1,6}) (.+)$", line)
        if h:
            blocks.append((i + 1, "h", len(h.group(1)), h.group(2)))
        elif _SKIP.match(line) or _REAL_LIST.match(line):
            blocks.append((i + 1, "skip", 0, line))
        else:
            blocks.append((i + 1, "p", 0, line))
        while i < len(lines) and lines[i].strip():  # le reste du bloc appartient au même paragraphe
            i += 1
    return blocks


_HEADING = "\x00"  # entrée « titre » : met fin à une suite de paragraphes


def _scan(entries, kind: str, level: int = 0) -> list[Run]:
    """Suites de marqueurs dans [(ligne, texte)] ; texte None = paragraphe sans marqueur (écart), _HEADING = titre.
    Une suite d'un autre type qui commence n'interrompt pas la suite en cours : si celle-ci reprend ensuite au numéro
    attendu, sans paragraphe ordinaire entre les deux, la suite du milieu est à l'intérieur (`nested`). De même pour une suite qui
    commence juste après le dernier élément d'une autre (« a) … b) … » puis « 1) 2) 3) » : le détail de b)) ; la question de la
    relecture laisse choisir « tout au même niveau »."""
    runs, stack = [], []  # stack : suites ouvertes, de l'extérieure à l'intérieure

    def close(k=0):
        for r in stack[k:]:
            r.nested = kind == "liste" and r.parent is not None and r.follows and not r.errors and len(r.items) >= 2 and len(r.parent.items) >= 2 and not any(i.gap for i in r.items[1:])
        runs.extend(r for r in stack[k:] if len(r.items) >= 2)
        del stack[k:]

    def add(r, c, line, resumes=None):
        r.items.append(Item(line, c, r.gap, resumes))
        r.gap = 0

    for line, text in entries:
        if text == _HEADING:
            close()
            continue
        cands = markers(text) if text else []
        k = next((k for k in range(len(stack) - 1, -1, -1)
                  if any((c.family, c.delim) == (stack[k].family, stack[k].delim) for c in cands)), None)
        if k is not None:
            cur = stack[k]
            c = next(c for c in cands if (c.family, c.delim) == (cur.family, cur.delim))
            if k < len(stack) - 1:  # retour à une suite extérieure : seulement sur le numéro attendu
                if c.value == cur.expected:
                    inner = stack[k + 1]
                    close(k + 1)
                    inner.nested = not cur.gap and len(inner.items) >= 2
                    add(cur, c, line, inner)
                    cur.expected += 1
                    continue
            elif c.value == cur.expected:
                add(cur, c, line)
                cur.expected += 1
                continue
            elif cur.expected < c.value <= cur.expected + 2:
                cur.errors.append(f"ligne {line} : numéro {c.value} au lieu de {cur.expected} (saut)")
                add(cur, c, line)
                cur.expected = c.value + 1
                continue
            elif c.value == cur.expected - 1:
                cur.errors.append(f"ligne {line} : numéro {c.value} répété")
                add(cur, c, line)
                continue
            else:
                close(k)
        start = [c for c in cands if c.value == 1]
        if start:
            c = start[0]
            if not stack or any((c.family, c.delim) == (r.family, r.delim) for r in stack):
                close()
            parent = stack[-1] if stack else None
            stack.append(Run(kind, c.family, c.delim, level, [Item(line, c)], expected=2,
                             parent=parent, parent_item=parent and parent.items[-1], follows=bool(parent) and not parent.gap))
        elif stack:
            for r in stack:
                r.gap += 1
            k = next((k for k, r in enumerate(stack) if r.gap > _GAP_MAX), None)
            if k is not None:
                close(k)
    close()
    return runs


@functools.lru_cache(maxsize=16)  # demandé une vingtaine de fois par clic de l'interface sur le même texte ; résultat partagé : lecture seule
def detect(md: str) -> list[Run]:
    """Suites de numérotations tapées : listes (paragraphes) et titres numérotés (par niveau de titre)."""
    blocks = _blocks(md)
    runs = _scan([(ln, text if kind == "p" else _HEADING) for ln, kind, _, text in blocks if kind != "skip"], "liste")
    for level in range(1, 7):
        heads = [(ln, text) for ln, kind, lv, text in blocks if kind == "h" and lv == level]
        runs += _scan(heads, "titres", level)
    # erreurs en premier, puis dans l'ordre du texte
    return sorted(runs, key=lambda r: (not r.errors, r.items[0].line))


def propose(md: str, runs: list[Run]) -> tuple[str, int]:
    """(Markdown proposé, nombre de suites converties) : les suites de paragraphes SANS erreur deviennent des listes Markdown."""
    lines = md.split("\n")
    todo = [r for r in runs if r.kind == "liste" and not r.errors]
    done = {id(r) for r in todo}
    head = lambda run, item: f"{item.marker.value}{item.marker.delim if run.family == '1' else '.'} "

    def indent(run):  # une liste intérieure se décale de la largeur du numéro de l'élément qui la contient
        if not (run.nested and id(run.parent) in done):
            return 0
        return indent(run.parent) + len(head(run.parent, run.parent_item))

    directives = {}
    for run in todo:
        pad = " " * indent(run)
        for k, item in enumerate(run.items):
            rest = re.sub(r"^([-*+])(?= )", r"\\\1", item.marker.rest)  # « 1. - Titre » : un tiret, pas une puce
            lines[item.line - 1] = pad + head(run, item) + rest
            inside = item.resumes and id(item.resumes) in done and indent(item.resumes)
            # une directive par liste ; un paragraphe intercalé, ou une liste du milieu restée en texte, la coupe
            if run.family != "1" and (k == 0 or item.gap or (item.resumes and not inside)):
                directives[item.line - 1] = pad + f"<!-- liste: {run.label()} -->"
    out = []
    for i, line in enumerate(lines):
        if i in directives:
            out.append(directives[i])
        out.append(line)
    return "\n".join(out), len(todo)


def report(pub, propose_files: bool = False) -> str:
    """Texte lu par l'utilisateur : suites détectées (erreurs d'abord) ; avec `propose_files`, écrit
    `output/<fichier>.propose.md` (listes converties) sans toucher aux sources."""
    from pathlib import Path
    pub = Path(pub)
    lines = []
    for src in sorted((pub / "source").glob("*.md")):
        md = src.read_text(encoding="utf-8")
        runs = detect(md)
        if not runs:
            lines.append(f"{src.name} : aucune numérotation tapée à la main détectée.")
            continue
        lines.append(f"{src.name} : {len(runs)} suite(s) de numérotations tapées à la main")
        for r in runs:
            span = f"lignes {r.items[0].line}-{r.items[-1].line} ({len(r.items)} éléments)"
            what = ("titres numérotés niveau %d, signalés seulement" % r.level) if r.kind == "titres" else (
                "ERREUR : non convertie" if r.errors else "proposée en liste")
            lines.append(f"  {'!' if r.errors else ' '} {r.label():<3} {span} : {what}")
            lines += [f"        {e}" for e in r.errors]
        if propose_files:
            new, n = propose(md, runs)
            out = pub / "output"
            out.mkdir(exist_ok=True)
            target = out / f"{src.stem}.propose.md"
            target.write_text(new, encoding="utf-8")
            lines.append(f"  -> {n} liste(s) converties dans {target.relative_to(pub)} ; relire la différence ci-dessous, "
                         f"puis remplacer source/{src.name} si elle convient.")
            import difflib  # seulement les lignes qui changent (le fichier proposé est une copie entière du texte)
            for d in difflib.unified_diff(md.splitlines(), new.splitlines(), n=0, lineterm="", fromfile="source", tofile="proposé"):
                if d.startswith("@@"):
                    lines.append("")
                elif not d.startswith(("---", "+++")):
                    lines.append("    " + (d if len(d) <= 110 else d[:107] + "..."))
    return "\n".join(lines)
