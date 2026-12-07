"""EPUB -> paragraphes (même convention que rtf.parse : « \x01<niveau> texte » pour un titre h1..h6), sans dépendance.

Ordre de lecture = spine du fichier OPF ; le document de navigation est ignoré. Niveaux relatifs (le plus haut titre trouvé = 1).
Perdus (comme pour .odt) : italique/gras, notes de bas de page (les <aside> sont ignorées), images, tableaux.
"""
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

BLOCKS = {"p", "div", "li", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "section", "tr", "dd", "dt", "pre"}
SKIP = {"head", "script", "style", "aside", "nav"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paras, self.buf, self.level, self.skip = [], [], None, 0

    def _flush(self):
        text = re.sub(r"[ \t\r\n]+", " ", "".join(self.buf).replace("\xa0", "\x00")).replace("\x00", "\xa0").strip()
        if text:
            self.paras.append(f"\x01{self.level} {text}" if self.level else text)
        self.buf, self.level = [], None

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
        elif tag in BLOCKS:
            self._flush()
            if re.fullmatch(r"h[1-6]", tag):
                self.level = int(tag[1])
        elif tag == "br":
            self.buf.append(" ")

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in BLOCKS:
            self._flush()

    def handle_data(self, data):
        if not self.skip:
            self.buf.append(data)


def parse(path):
    """(paragraphes, titres natifs trouvés ?)"""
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
        p = _Text()
        p.feed(z.read(posixpath.normpath(posixpath.join(base, item.get("href")))).decode("utf-8", "replace"))
        p._flush()
        paras += p.paras
    levels = [int(q[1]) for q in paras if q.startswith("\x01") for q in [q.split(" ", 1)[0]]]
    if levels:  # niveaux relatifs : le plus haut trouvé devient 1
        shift = min(levels) - 1
        paras = [f"\x01{int(q[1:].split(' ', 1)[0]) - shift} {q.split(' ', 1)[1]}" if q.startswith("\x01") else q for q in paras]
    return paras, bool(levels)
