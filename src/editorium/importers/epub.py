"""EPUB -> paragraphes (même convention que rtf.parse : « \x01<niveau> texte » pour un titre h1..h6), sans dépendance.

Ordre de lecture = spine du fichier OPF ; le document de navigation est ignoré. Niveaux relatifs (le plus haut titre trouvé = 1).
Perdus (comme pour .odt) : italique/gras, notes de bas de page (les <aside> sont ignorées) ; tableaux gardés (paragraphe « \x04 », cf. odt.table_para) ; une image devient un repère
« image ou équation absente » avec son original (si `images` est fourni).
"""
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from .odt import MISSING, is_table, keep_image

BLOCKS = {"p", "div", "li", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "section", "dd", "dt", "pre", "caption"}
TABLE = {"table", "tr", "td", "th"}
SKIP = {"head", "script", "style", "aside", "nav"}


class _Text(HTMLParser):
    def __init__(self, picture=None):
        super().__init__(convert_charrefs=True)
        self.paras, self.buf, self.level, self.skip, self.picture = [], [], None, 0, picture
        # tableau en cours : lignes, ligne, rang du 1er paragraphe de la case ; tables = profondeur (un tableau dans une case reste du texte)
        self.rows, self.row, self.start, self.tables = [], [], 0, 0

    def _table_tag(self, tag, attrs, end):
        """<table>, <tr>, <td>/<th> : les paragraphes d'une case sont repris dans le paragraphe « \\x04 » du tableau (cf. odt.table_para)."""
        outer = self.tables == 1
        if not end and tag == "table":
            self.tables += 1
            if self.tables == 1:
                self.rows = []
        elif end and tag == "table" and self.tables:
            self.tables -= 1
            if outer:  # un cadre d'une seule case (mise en page) : ses alinéas restent du texte
                self.paras += (["\x04" + "\x05".join("\x06".join(r) for r in self.rows)] if is_table(self.rows)
                               else [q for r in self.rows for c in r if c != "\x0e" for q in c.split("\x07") if q])
        elif outer and tag == "tr":
            if end:
                self.rows.append(self.row)
            self.row = []
        elif outer and tag in ("td", "th"):
            if not end:
                self.start, span = len(self.paras), dict(attrs).get("colspan") or "1"
                self.span = int(span) if span.isdigit() else 1
            else:
                self.row.append("\x07".join(re.sub(r"^\x01\d ", "", p) for p in self.paras[self.start:]))
                del self.paras[self.start:]
                self.row += ["\x0e"] * (self.span - 1)

    def _flush(self):
        text = re.sub(r"[ \t\r\n]+", " ", "".join(self.buf).replace("\xa0", "\x00")).replace("\x00", "\xa0").strip()
        if text:
            self.paras.append(f"\x01{self.level} {text}" if self.level else text)
        self.buf, self.level = [], None

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
        elif tag in TABLE and not self.skip:
            self._flush()
            self._table_tag(tag, attrs, False)
        elif tag in BLOCKS:
            self._flush()
            if re.fullmatch(r"h[1-6]", tag):
                self.level = int(tag[1])
        elif tag == "br":
            self.buf.append(" ")
        elif tag in ("img", "image") and self.picture and not self.skip:  # <image> : image dans un <svg> (couverture)
            src = dict(attrs).get("src") or dict(attrs).get("xlink:href") or dict(attrs).get("href")
            self.buf.append(" " + self.picture(src) + " ")

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in TABLE and not self.skip:
            self._flush()
            self._table_tag(tag, [], True)
        elif tag in BLOCKS:
            self._flush()

    def handle_data(self, data):
        if not self.skip:
            self.buf.append(data)


def parse(path, images=None):
    """(paragraphes, titres natifs trouvés ?) ; `images` (dictionnaire, facultatif) reçoit les originaux des images."""
    z = zipfile.ZipFile(path)
    root = ET.fromstring(z.read("META-INF/container.xml"))
    opf_path = next(e.get("full-path") for e in root.iter() if e.tag.endswith("rootfile"))
    opf = ET.fromstring(z.read(opf_path))
    manifest = {e.get("id"): e for e in opf.iter() if e.tag.endswith("}item") or e.tag == "item"}
    base = posixpath.dirname(opf_path)
    paras = []
    for ref in (e for e in opf.iter() if e.tag.endswith("itemref")):
        item = manifest.get(ref.get("idref"))
        if item is None or "nav" in (item.get("properties") or "") or "html" not in (item.get("media-type") or ""):
            continue
        page = posixpath.normpath(posixpath.join(base, item.get("href")))

        def picture(src, page=page):
            name = posixpath.normpath(posixpath.join(posixpath.dirname(page), unquote(src.split("#")[0]))) if src else ""
            return keep_image(images, name, z.read(name)) if name in z.namelist() else MISSING
        p = _Text(picture)
        p.feed(z.read(page).decode("utf-8", "replace"))
        p._flush()
        paras += p.paras
    levels = [int(q[1]) for q in paras if q.startswith("\x01") for q in [q.split(" ", 1)[0]]]
    if levels:  # niveaux relatifs : le plus haut trouvé devient 1
        shift = min(levels) - 1
        paras = [f"\x01{int(q[1:].split(' ', 1)[0]) - shift} {q.split(' ', 1)[1]}" if q.startswith("\x01") else q for q in paras]
    return paras, bool(levels)
