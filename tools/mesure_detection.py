"""Mesure de la détection sur le corpus : chaque texte relu (`corpus/<livre>/source/texte.md`) est réduit à du texte brut, sans
aucun style (ni titres, ni citations en retrait), puis repasse par l'importeur et la relecture. On compare ce qui est retrouvé
à la référence : les titres du texte relu, et les citations en retrait du fichier d'origine (style « Citation » d'un .odt, `>` du
texte relu). Lancer depuis la racine du dépôt : `python tools/mesure_detection.py` (aucun fichier modifié).
"""
import html
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from editorium.importers import TOC_FILE, odt  # noqa: E402
from editorium.mdtex import LINE_CHARS, citations, french_quotes  # noqa: E402
from editorium.revision import isolated_lines  # noqa: E402

NOTE = re.compile(r"\[\^[^\]]+\]")


def norm(s: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", NOTE.sub("", s).replace("\\", "").lower()).split())


def plain(md: str) -> tuple[list[str], list[str], list[str]]:
    """(paragraphes bruts, titres de référence, citations `>` de référence) d'un texte relu."""
    paras, titles, quotes = [], {}, []
    for block in re.split(r"\n\s*\n", md):
        b = re.sub(r"<!--.*?-->", "", block, flags=re.S).strip()
        if not b or b.startswith("[^") or b.startswith("|"):  # notes et tableaux : hors mesure
            continue
        if (h := re.match(r"^#{1,6} (.+)", b)):
            titles[norm(h.group(1))] = len(re.match(r"#+", b)[0])
            b = h.group(1)
        elif b.startswith(">"):
            b = re.sub(r"^> ?", "", b, flags=re.M)
            quotes.append(b)
        paras.append(" ".join(NOTE.sub("", b).replace("\\", "").replace("*", "").split()))
    return [p for p in paras if p], titles, quotes


def odt_quotes(path: Path) -> list[str]:
    """Paragraphes au style « Citation » (ou qui en dérive) d'un .odt, notes de bas de page retirées."""
    x = zipfile.ZipFile(path).read("content.xml").decode("utf8")
    names = {"Citation", "Quotations"} | set(re.findall(r'<style:style style:name="([^"]+)"[^>]*style:parent-style-name="(?:Citation|Quotations)"', x))
    x = re.sub(r"<text:note\b.*?</text:note>", "", x, flags=re.S)
    out = []
    for m in re.finditer(r'<text:p text:style-name="([^"]+)"[^>]*>(.*?)</text:p>', x, re.S):
        if m.group(1) in names and (t := html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()):
            out.append(t)
    return out


def found(ref: str, pool: list[str]) -> bool:
    k = norm(french_quotes(ref))[:60]
    return any(k and k in p for p in pool)


def native_md(path: Path) -> str:
    """Markdown tiré des vrais styles d'un .odt (titres natifs, citations, notes) : la référence des sources sans dossier de livre."""
    notes = []
    md, _ = odt.convert_native(list(odt.paragraphs(path, notes, native=True)))
    return md + chr(10) + chr(10).join(f"[^{i}]: {t}" for i, t in enumerate(notes, 1)) + chr(10)


def measure(book: Path) -> list[str]:
    md = (book / "source" / "texte.md").read_text(encoding="utf-8")
    orig = book / "source" / "original.odt"
    return _measure(book.name, md, odt_quotes(orig) if orig.is_file() else [], book / "source" / TOC_FILE)


def _measure(name: str, md: str, odt_refs: list[str], toc_file: Path | None) -> list[str]:
    paras, titles, quotes = plain(md)
    ref_quotes = odt_refs or quotes
    rows = []
    for toc in [None] + ([odt.read_toc_file(toc_file)] if toc_file and toc_file.is_file() else []):
        out, _ = odt.convert(paras, 0, toc)
        levels = {norm(t): len(h) for h, t in re.findall(r"^(#{1,6}) (.+)$", out, re.M)}
        heads = list(levels)
        cand = {norm(t): p for _, t, p in isolated_lines(out)}
        ref = set(titles)
        imported = sum(t in heads for t in ref)
        good = sum(levels.get(t) == titles[t] for t in ref)
        probable = sum(t not in heads and cand.get(t) is True for t in ref)
        unlikely = sum(t not in heads and cand.get(t) is False for t in ref)
        wrong_h = sum(h not in ref for h in heads)
        wrong_p = sum(p and t not in ref for t, p in cand.items())
        rows.append(f"| {name}{' (avec table)' if toc else ''} | {len(ref)} | {imported} ({good} au bon niveau) | {probable} | {unlikely} | "
                    f"{len(ref) - imported - probable - unlikely} | {wrong_h} | {wrong_p} |")
    blocks = [norm(b[2:]) for b in citations("\n\n".join(paras), 3 * LINE_CHARS, False).split("\n") if b.startswith("> ")]
    hit = sum(found(q, blocks) for q in ref_quotes)
    long_ref = [q for q in ref_quotes if len(q) >= 3 * LINE_CHARS]
    rows.append(f"| {name} | {len(ref_quotes)} (dont {len(long_ref)} de plus de 3 lignes) | {hit} | "
                f"{sum(found(q, blocks) for q in long_ref)} | {len(blocks)} |")
    return rows


if __name__ == "__main__":
    books = [b for b in sorted(Path("corpus").iterdir()) if (b / "source" / "texte.md").is_file()]
    res = {b: measure(b) for b in books}
    loose = [p for p in sorted(Path("corpus").glob("*.odt")) if re.search(r"<text:h\b[^>]*outline-level", zipfile.ZipFile(p).read("content.xml").decode("utf8"))]
    loose += [Path("corpus/materialisme/source/materialisme.odt")]  # sources à titres natifs sans dossier de livre
    loose = [p for p in loose if p.name not in ("Engels Anti Dühring.odt",)]
    res |= {p: _measure(p.stem + (" (odt)" if p.parent.name == "source" else ""), native_md(p), odt_quotes(p), None) for p in loose}
    print("Titres, texte brut sans table des matières (et avec, si le livre en fournit une)\n")
    print("| Livre | Titres de référence | Retrouvés à l'import | Proposés (probables) | Proposés (moins probables) | Oubliés | "
          "Faux titres importés | Fausses propositions probables |\n|---|---|---|---|---|---|---|---|")
    print("\n".join(r for rows in res.values() for r in rows[:-1]))
    print("\nCitations en retrait (référence : style « Citation » du .odt d'origine, sinon `>` du texte relu)\n")
    print("| Livre | Citations de référence | Retrouvées en bloc | dont longues | Blocs produits |\n|---|---|---|---|---|")
    print("\n".join(rows[-1] for b, rows in res.items() if not rows[-1].split("|")[2].strip().startswith("0 ")))
