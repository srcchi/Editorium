"""Gabarit technique de couverture (SVG, unités = mm) à partir des dimensions calculées par cover.py.

Le logiciel ne dessine pas la couverture : il fournit les repères pour la composer à la main
(4e de couverture | tranche | 1re de couverture), un calque par type de repère.
"""

SLUG = 10      # mm de marge autour du fond perdu, pour les traits de coupe
MARK = 5       # mm, longueur d'un trait de coupe
FONT = 3.2     # mm, taille des annotations


def _line(x1, y1, x2, y2):
    return f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}"/>'


def template_svg(c: dict) -> str:
    bleed, safe, spine = c["bleed_mm"], c["safety_margin_mm"], c["spine_mm"]
    W, H = c["cover_width_mm"], c["cover_height_mm"]
    tw, th = (W - spine - 2 * bleed) / 2, H - 2 * bleed          # format fermé
    x0, y0 = SLUG + bleed, SLUG + bleed                           # coin haut gauche du format fermé
    xs, xf = x0 + tw, x0 + tw + spine                             # plis : début et fin de tranche
    x1, y1 = xf + tw, y0 + th                                     # coin bas droit du format fermé
    cw, ch = W + 2 * SLUG, H + 2 * SLUG
    s = min(safe, spine / 4)                                      # sécurité horizontale de la tranche (étroite)
    estimated = c["caliper_source"] == "estimated"

    marks = [  # traits de coupe : à l'extérieur du fond perdu, dans le prolongement des bords du format fermé
        *[_line(x, SLUG - MARK, x, SLUG) for x in (x0, x1)], *[_line(x, ch - SLUG, x, ch - SLUG + MARK) for x in (x0, x1)],
        *[_line(SLUG - MARK, y, SLUG, y) for y in (y0, y1)], *[_line(cw - SLUG, y, cw - SLUG + MARK, y) for y in (y0, y1)],
    ]
    folds = [_line(x, SLUG - MARK, x, ch - SLUG + MARK) for x in (xs, xf)]
    def label(size=FONT, fill="#333"):
        return f'font-family="sans-serif" font-size="{size:g}" fill="{fill}" text-anchor="middle"'

    notes = [
        f'<text x="{x0 + tw / 2:g}" y="{y0 + th / 2:g}" {label()}>4e de couverture</text>',
        f'<text x="{xf + tw / 2:g}" y="{y0 + th / 2:g}" {label()}>1re de couverture</text>',
        # texte de tranche : réduit pour tenir dans la tranche, omis si elle est trop fine pour être lisible
        *([f'<text transform="translate({xs + spine / 2 + min(FONT, spine * .7) / 3:g} {y0 + th / 2:g}) rotate(-90)" '
           f'{label(min(FONT, spine * .7))}>Tranche {spine:g} mm</text>'] if spine >= 1.5 else []),
        f'<text x="{cw / 2:g}" y="{ch - 2:g}" {label()}>Format fermé {tw:g} x {th:g} mm — fond perdu {bleed:g} mm '
        f'— marge de sécurité {safe:g} mm — déployé {W:g} x {H:g} mm</text>',
    ]
    if estimated:
        notes.append(f'<text x="{cw / 2:g}" y="{SLUG - MARK - 1.5:g}" {label(fill="#c00")}>'
                     f'TRANCHE ESTIMÉE (non garantie) : à confirmer auprès de l\'imprimeur</text>')
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{cw:g}mm" height="{ch:g}mm" viewBox="0 0 {cw:g} {ch:g}">
<g id="fond-perdu"><rect id="fond-perdu-zone" x="{SLUG:g}" y="{SLUG:g}" width="{W:g}" height="{H:g}" fill="#ffe3e3" stroke="#e00" stroke-width="0.2"/></g>
<g id="format-ferme"><rect id="coupe" x="{x0:g}" y="{y0:g}" width="{2 * tw + spine:g}" height="{th:g}" fill="#fff" stroke="#000" stroke-width="0.25"/></g>
<g id="tranche"><rect id="tranche-zone" x="{xs:g}" y="{y0:g}" width="{spine:g}" height="{th:g}" fill="#f0f0f0"/></g>
<g id="securite" fill="none" stroke="#06c" stroke-width="0.2" stroke-dasharray="1.5 1">
<rect id="securite-4e" x="{x0 + safe:g}" y="{y0 + safe:g}" width="{tw - 2 * safe:g}" height="{th - 2 * safe:g}"/>
<rect id="securite-tranche" x="{xs + s:g}" y="{y0 + safe:g}" width="{spine - 2 * s:g}" height="{th - 2 * safe:g}"/>
<rect id="securite-1re" x="{xf + safe:g}" y="{y0 + safe:g}" width="{tw - 2 * safe:g}" height="{th - 2 * safe:g}"/>
</g>
<g id="plis" stroke="#c0c" stroke-width="0.2" stroke-dasharray="3 1.5">
{chr(10).join(folds)}
</g>
<g id="traits-de-coupe" stroke="#000" stroke-width="0.2">
{chr(10).join(marks)}
</g>
<g id="annotations">
{chr(10).join(notes)}
</g>
</svg>
'''
