// Gabarit du livre. Tous les réglages viennent de `reglages.json`, écrit par build.py à côté de ce fichier ; le texte (interieur.typ) n'appelle
// que les fonctions ci-dessous. Longueurs sans unité : points, sauf indication contraire.
#let c = json("reglages.json")
#let pt(x) = x * 1pt
#let corps = pt(c.font.size_pt)
// Hauteur d'une ligne = exactement 1 em (bords fixes) : l'interligne de la charte est alors respecté au point près.
#let entre = (c.font.leading - 1) * 1em
#let entre-corps = (c.font.leading - 1) * corps
#let ecart(x) = x + entre-corps // espace demandé entre deux blocs, en plus de l'interligne
#let recto-seul = c.printing.recto_only
#let droite(p) = recto-seul or calc.odd(p)
#let largeur-texte = (c.page.width_mm - c.margins_mm.inner - c.margins_mm.outer) * 1mm
#let hauteur-texte = (c.page.height_mm - c.margins_mm.top - c.margins_mm.bottom) * 1mm
#let alignement(a) = (left: left, center: center, right: right, justify: left).at(a)
#let police(f) = if f == "serif" { c.font.main } else if f == "sans" { c.font.sans } else { f }
#let puce = c.lists.bullet

// ------------------------------------------------------------------ pages
// Page sans numéro ni titre courant (titre, parties, pages de début).
#let nue = [#metadata(none)<nue>]
// Nouvelle page (`impair` : page de droite) ; les deux repères disent quelles pages blanches ont été sautées.
#let saut(impair) = {
  [#metadata(none)<avant>]
  pagebreak(weak: true, to: if impair and not recto-seul { "odd" })
  [#metadata(none)<apres>]
}
#let ouvre = saut.with(c.chapter_start == "right")

#let sur(page, repere) = query(repere).any(m => m.location().page() == page)
// Page blanche : sautée par `saut`, et sans la fin d'une longue note de la page d'avant.
#let muette(p) = sur(p, <nue>) or query(<avant>).zip(query(<apres>)).any(((a, b)) => {
  let suivante = b.location().page()
  a.location().page() < p and p < suivante and not query(<fin-note>).any(m => p <= m.location().page() and m.location().page() < suivante)
})

#let style-courant(t) = {
  set text(size: corps * c.running_heads.size_scale)
  if c.running_heads.style == "italic" { emph(t) } else if c.running_heads.style == "smallcaps" { smallcaps(t) } else { t }
}
#let place-courant = largeur-texte - if c.running_heads.folio == "head" { 4 * corps } else { 0pt }
#let courant(quoi, p, courants) = {
  if quoi == "none" { return }
  if quoi in ("title", "author") { return c.courant.at(quoi) }
  let titres = query(<titre>).filter(m => m.value.niveau in ("part", "chapter", "section") and m.location().page() <= p)
  if quoi == "chapter" { titres = titres.filter(m => m.value.niveau != "section") }
  if titres.len() == 0 { return }
  let ici = titres.filter(m => m.location().page() == p)
  let m = if quoi == "section" and ici.len() > 0 { ici.first() } else { titres.last() }
  if m.value.rang > 0 { courants.at(m.value.rang - 1) }
}
#let entete(courants) = context {
  let p = here().page()
  if muette(p) or sur(p, <ouverture>) { return }
  let folio = c.running_heads.folio == "head"
  let t = courant(if droite(p) { c.running_heads.right } else { c.running_heads.left }, p, courants)
  if folio { place(bottom + if droite(p) { right } else { left }, text(size: corps * c.running_heads.size_scale, str(p))) }
  // un titre courant trop large a été retiré par build.py (question « Titres courants » de la relecture)
  if t != none { place(bottom + center, style-courant(t)) }
}
// Notes de la marge, à la hauteur de leur appel, sans se chevaucher ni descendre sous le texte.
#let notes-en-marge = context {
  let p = here().page()
  let notes = query(<notemarge>).filter(m => m.location().page() == p)
  let large = (c.margins_mm.outer - 4 - c.quality.min_outer_mm) * 1mm
  let blocs = notes.map(m => block(width: large, {
    set text(size: corps * c.footnotes.size_scale, lang: c.lang)
    set par(justify: false, leading: .2em, first-line-indent: 0pt)
    super(str(counter(footnote).at(m.location()).first())) + m.value
  }))
  let hauteurs = blocs.map(b => measure(b).height)
  let bas = (c.page.height_mm - c.margins_mm.bottom) * 1mm
  let ys = ()
  for (i, m) in notes.enumerate() {
    let y = m.location().position().y - .7 * corps
    ys.push(if i == 0 { y } else { calc.max(y, ys.last() + hauteurs.at(i - 1) + 4pt) })
  }
  for i in range(ys.len()).rev() { // trop bas : remontées
    let limite = if i == ys.len() - 1 { bas } else { ys.at(i + 1) - 4pt }
    ys.at(i) = calc.min(ys.at(i), limite - hauteurs.at(i))
  }
  let x = if droite(p) { c.page.width_mm * 1mm - c.margins_mm.outer * 1mm + 4mm } else { c.quality.min_outer_mm * 1mm }
  for (y, b) in ys.zip(blocs) { place(top + left, dx: x, dy: y, b) }
}
#let pied = context {
  let p = here().page()
  if muette(p) or (c.running_heads.folio == "head" and not sur(p, <ouverture>)) { return }
  align(center, str(p))
}

// ------------------------------------------------------------------ titres
// Style d'un niveau de titre (réglages `headings.levels`) ; `taille` en points.
#let composer-titre(sp, taille, t) = {
  set text(font: police(sp.family), size: taille, weight: if sp.bold { "bold" } else { "regular" }, hyphenate: false,
    style: if sp.italic { "italic" } else { "normal" })
  set par(justify: sp.align == "justify", first-line-indent: 0pt, leading: .2em, spacing: .2em)
  align(alignement(sp.align), t)
}
#let reprise = 1.65 * corps // une ligne de titre, comptée en plus de `chapter_drop` (hauteur d'ouverture des chartes réglée ainsi)
#let espaces = (
  chapter: (c.headings.chapter_drop * corps, c.headings.chapter_after * corps),
  section: (1.05em, .55em), subsection: (.85em, .45em), subsubsection: (.65em, .35em), paragraph: (.65em, .35em),
)
#let marque(niveau, num, rang, t) = {
  heading(level: ("part", "chapter", "section", "subsection", "subsubsection", "paragraph").position(x => x == niveau) + if c.top_level == "part" { 1 } else { 0 }, t)
  [#metadata((niveau: niveau, num: num, rang: rang, texte: t))<titre>]
}
#let partie(num, t) = {
  ouvre()
  nue
  let sp = c.niveaux.part
  // centré au milieu exact de la page, dont les marges haute et basse sont inégales
  block(width: 100%, height: 100%, spacing: 0pt, {
    marque("part", num, 0, t)
    place(horizon + alignement(sp.align), dy: (c.margins_mm.bottom - c.margins_mm.top) / 2 * 1mm + .14 * corps * sp.scale, block(width: 100%, {
      if num != none { composer-titre(sp, corps * c.niveaux.chapter.scale, num); v(.65em, weak: true) }
      composer-titre(sp, corps * sp.scale, t)
    }))
  })
  if c.chapter_start == "right" { saut(true) } else { saut(false) } // verso blanc
}
#let titre(niveau, num: none, rang: 0, sans: none, t) = {
  let brut = if sans == none { t } else { sans }
  if niveau == "part" { return partie(num, t) }
  let chapitre = niveau == "chapter"
  if chapitre {
    ouvre()
    [#metadata(none)<ouverture>]
    counter(footnote).update(0)
  }
  let sp = c.niveaux.at(niveau, default: (family: "serif", bold: true, italic: niveau == "subsubsection", align: "left", scale: none))
  let taille = corps * if sp.scale == none { 1 } else { sp.scale }
  let (avant, apres) = espaces.at(niveau)
  let forme = c.numbers.at(niveau, default: (:))
  let ligne = forme.at("line", default: "inline")
  if chapitre { v(avant + reprise) }
  block(width: 100%, sticky: true, breakable: false, above: if chapitre { 0pt } else { ecart(avant) }, below: ecart(apres), {
    marque(niveau, num, rang, brut)
    let label = if num != none { forme.at("label", default: "{n}").replace("{n}", num) }
    if num != none and ligne == "margin" { // seul, grand, dans la marge extérieure, sur la ligne de base du titre
      context {
        let d = droite(here().page())
        place(top + if d { left } else { right }, dx: if d { 100% + 4mm } else { -100% - 4mm }, dy: .7 * (taille - 2.8 * corps),
          composer-titre(sp, 2.8 * corps, box(num)))
      }
      composer-titre(sp, taille, t)
    } else if num != none and ligne == "own" {
      composer-titre(sp, taille, label)
      v(.43em, weak: true)
      composer-titre(sp, taille, t)
    } else { composer-titre(sp, taille, if num != none { label + h(1em) + t } else { t }) }
  })
}
#let rubrique(t, avant, apres) = block(width: 100%, sticky: true, above: ecart(avant), below: ecart(apres),
  composer-titre(c.niveaux.rubric, corps * c.niveaux.rubric.scale, t))
#let rubriquepage(t) = { saut(false); rubrique(t, 0pt, .65em) }
#let rubriqueinline(t) = rubrique(t, 1.1em, .5em)

// ------------------------------------------------------------------ texte
#let note(t) = [\u{202f}#footnote(t)]
// Note courte dans la marge extérieure (`footnotes.place: margin`) : l'appel ici, le texte composé par `notes-en-marge`.
#let notemarge(t) = [\u{202f}#counter(footnote).step()#context super(str(counter(footnote).get().first()))#metadata(t)<notemarge>]
#let sansalinea(t) = { set par(first-line-indent: 0pt); par(t) }
#let solidaire(t) = block(sticky: true, above: ecart(0pt), below: ecart(0pt), t)
#let ouverture(a, b) = smallcaps(a + b)
// Grande initiale sur deux lignes : Typst n'habille pas un bloc, les mots qui tiennent à côté d'elle sont donc comptés, la suite repart dessous.
#let mots(t) = {
  if t.has("children") { t.children.map(mots).flatten() }
  else if t.has("text") and t.func() == text { t.text.split(" ").map(m => text(m)).intersperse([ ]) }
  else { (t,) }
}
#let lettrine(a, b, suite) = context {
  let initiale = text(size: corps * (c.font.leading + .66) / .66, top-edge: "cap-height", bottom-edge: "baseline", a)
  let retrait = measure(initiale).width + .12em.to-absolute()
  let liste = mots(suite)
  let debut(n) = { set par(first-line-indent: 0pt); par(smallcaps(b) + liste.slice(0, n).join()) }
  let deux-lignes(n) = measure(block(width: largeur-texte - retrait, debut(n))).height <= corps * (c.font.leading + 1.01)
  let (bas, haut) = (0, liste.len()) // dichotomie : le plus de mots possible en deux lignes
  while bas < haut {
    let m = calc.ceil((bas + haut) / 2)
    if deux-lignes(m) { bas = m } else { haut = m - 1 }
  }
  let reste = liste.slice(bas)
  block(breakable: false, width: 100%, above: 0pt, below: ecart(0pt), sticky: reste.len() > 0, {
    place(top + left, dy: .05em, initiale)
    pad(left: retrait, { set par(first-line-indent: 0pt); par(smallcaps(b) + liste.slice(0, bas).join() + if reste.len() > 0 { linebreak(justify: true) }) })
  })
  if reste.len() > 0 { sansalinea(reste.join()) }
}
#let separateur = block(width: 100%, above: ecart(12pt), below: ecart(12pt), sticky: false,
  if c.scene_break == "rule" { line(length: 100%, stroke: .4pt) } else if c.scene_break != "blank" { align(center, c.scene_break) })
#let citation(t) = block(width: 100%, inset: (x: c.quotes.indent_mm * 1mm), above: ecart(pt(c.quotes.space_pt)), below: ecart(pt(c.quotes.space_pt)), {
  set par(first-line-indent: 0pt, spacing: ecart(4pt))
  set text(style: if c.quotes.italic { "italic" } else { "normal" })
  t
})
#let liste(t) = block(width: 100%, above: ecart(pt(c.lists.space_pt)), below: ecart(pt(c.lists.space_pt)), {
  set par(first-line-indent: 0pt)
  t
})
#let element(etiquette, t) = {
  let (retrait, sep) = (c.lists.indent_mm * 1mm, c.lists.label_sep_mm * 1mm)
  block(width: 100%, inset: (left: retrait), above: ecart(pt(c.lists.item_gap_pt)), below: ecart(pt(c.lists.item_gap_pt)), {
    place(top + left, dx: -sep, place(top + right, dx: 0pt, box(etiquette)))
    t
  })
}
// Fraction à barre : trois quarts du corps courant ; une fraction dans une fraction rétrécit encore.
#let barre(a, b) = context {
  let (h, l) = (text(.75em, box(a)), text(.75em, box(b)))
  let w = calc.max(measure(h).width, measure(l).width) + .1em
  box(baseline: .62em, stack(dir: ttb, spacing: .08em, box(width: w, align(center, h)), line(length: w, stroke: .04em), box(width: w, align(center, l))))
}

// ------------------------------------------------------------------ tableaux
#let corps-tableau = corps * c.tables.size_scale
#let style-tableau(t) = {
  set text(size: corps-tableau, hyphenate: false)
  set par(justify: false, first-line-indent: 0pt, leading: .2em, spacing: .2em)
  t
}
#let titretableau(t) = block(width: 100%, sticky: true, above: ecart(0pt), below: ecart(0pt), align(center, style-tableau(strong(t))))
#let tableau(largeurs, cotes, reduit: false, repete: true, titre: none, entete, lignes) = {
  let n = largeurs.len()
  let filet = table.hline(stroke: .4pt)
  let gras(x) = { set text(size: corps-tableau * if reduit { c.tables.head_scale } else { 1 }, weight: "bold"); x }
  let tete = entete.map(x => if type(x) == content and x.func() == table.cell {
    table.cell(colspan: x.colspan, align: center, gras(x.body))
  } else { table.cell(align: center, gras(x)) })
  let haut = if titre != none { (table.cell(colspan: n, align: center, strong(titre)),) } else { () } + (filet,) + tete + if tete.len() > 0 { (filet,) } else { () }
  show table.cell: set text(number-width: "proportional")
  block(width: 100%, above: ecart(12pt), below: ecart(12pt), align(center, style-tableau({
    set table.cell(breakable: false)
    table(columns: largeurs, align: cotes, stroke: none, column-gutter: 0pt,
      inset: (x, y) => (left: if x == 0 { 0pt } else { 3pt }, right: if x == n - 1 { 0pt } else { 3pt }, y: .1em),
      table.header(repeat: repete, ..haut), ..lignes, filet)
  })))
}

// ------------------------------------------------------------------ images
#let imageabsente(nom) = box(stroke: .4pt, inset: 3pt, text(.8em, "image introuvable : " + nom))
#let signe(fichier, largeur) = context {
  let taille = measure(image(fichier, width: largeur))
  box(baseline: .15em, image(fichier, width: largeur * calc.min(1, 2em.to-absolute() / taille.height)))
}
#let illustration(fichier, largeur, t) = {
  let vide = t == [] or c.images.caption == "none"
  let dessin = context {
    let w = calc.min(largeur, largeur-texte)
    let taille = measure(image(fichier, width: w))
    image(fichier, width: w * calc.min(1, c.images.max_height * hauteur-texte / taille.height))
  }
  let bloc = block(width: 100%, breakable: false, above: ecart(6pt), below: ecart(6pt), {
    set align(center)
    set par(first-line-indent: 0pt, justify: false)
    if not vide and c.images.caption == "above" { style-tableau(strong(t)); v(3pt) }
    dessin
    if not vide and c.images.caption == "below" { v(3pt); text(.9em, emph(t)) }
  })
  if c.images.placement == "float" { place(top + center, float: true, bloc) } else { bloc }
}

// ------------------------------------------------------------------ table des matières, pages de début
#let table-des-matieres = context {
  let voulus = ("part", "chapter", "section", "subsection").slice(0, (chapter: 2, section: 3, subsection: 4).at(c.toc.depth))
  let entrees = query(<titre>).filter(m => m.value.niveau in voulus)
  if entrees.len() == 0 { return }
  ouvre()
  [#metadata(none)<ouverture>]
  let sp = c.niveaux.chapter
  v(c.headings.chapter_drop * corps + reprise)
  block(below: ecart(c.headings.chapter_after * corps), width: 100%, composer-titre(sp, corps * sp.scale, c.titre_toc))
  set par(justify: false, first-line-indent: 0pt)
  set text(hyphenate: false)
  let points = box(width: 1fr, align(right, repeat(gap: .45em, justify: false, [.])))
  let part = c.top_level == "part"
  for m in entrees {
    let (niveau, num, texte) = (m.value.niveau, m.value.num, m.value.texte)
    let p = str(m.location().page())
    let retrait = (part: 0em, chapter: if part { 1em } else { 0em }, section: if part { 2.5em } else { 1.5em }, subsection: if part { 4.5em } else { 3.5em }).at(niveau)
    let ligne = grid(columns: (if num == none or niveau == "part" { 0pt } else { calc.max(1.8em.to-absolute(), measure(num).width + .6em.to-absolute()) }, 1fr, 2.2em), align: (left, left, right + bottom),
      if niveau != "part" { num }, (if niveau == "part" and num != none { num + h(1em) }) + texte + [ ] + points, p)
    block(width: 100%, breakable: false, sticky: niveau == "part", inset: (left: retrait),
      above: ecart((part: 1.2em, chapter: .3em, section: 0em, subsection: 0em).at(niveau)), below: ecart(0pt), if niveau == "part" { strong(ligne) } else { ligne })
  }
}
#let ligne-titre(echelle, t, ..style) = block(width: 100%, spacing: .2em * echelle, {
  set par(leading: .2em, justify: false)
  text(size: corps * echelle, hyphenate: false, ..style, t)
})
#let page-nue(t) = { nue; t; pagebreak() }
#let page-vide = page-nue(hide[.])
#let debut = {
  let f = c.front
  set par(first-line-indent: 0pt, justify: false)
  let simple = not f.half_title and not f.title_page
  if f.half_title { page-nue({ v(1fr); align(center, ligne-titre(1.8, c.title)); v(1fr) }); page-vide }
  if simple {
    page-nue({ v(2fr); align(center, { ligne-titre(1.7, c.title); v(2.4em); ligne-titre(1.2, c.author) }); v(3fr) })
    if f.dedication != "" or f.epigraph != "" { page-vide }
  } else if f.title_page {
    page-nue(align(center, {
      v(.2 * hauteur-texte)
      ligne-titre(2.2, c.title, weight: "bold")
      if f.subtitle != "" { v(1em); ligne-titre(1.3, f.subtitle, style: "italic") }
      v(3em)
      ligne-titre(1.3, c.author)
      if f.translator != "" { v(1em); ligne-titre(1, "traduit par " + f.translator) }
      v(1fr)
      ligne-titre(1, f.publisher)
    }))
    let lignes = ((f.copyright, ""), (f.isbn, "ISBN : "), (f.legal_deposit, "Dépôt légal : "), (f.printer, "Imprimé par ")).filter(x => x.at(0) != "")
    if f.legal and lignes.len() > 0 {
      page-nue({ v(1fr); set text(size: corps * c.footnotes.size_scale); for (valeur, avant) in lignes { block(above: ecart(3pt), avant + valeur) } })
    } else { page-vide }
  }
  if f.dedication != "" { page-nue({ v(.25 * hauteur-texte); align(right, emph(f.dedication)) }); page-vide }
  if f.epigraph != "" {
    page-nue({
      v(.25 * hauteur-texte)
      align(right, block(width: 65%, align(left, { emph(f.epigraph); if f.epigraph_author != "" { align(right, "— " + f.epigraph_author) } })))
    })
    page-vide
  }
  if c.toc.position == "start" { table-des-matieres; saut(false) }
}
#let fin = if c.toc.position == "end" { table-des-matieres }

// Rangs des titres courants plus larges que la ligne (0 : celui du titre du livre, -1 : de l'auteur) ; lu par build.long_heads.
#let trop-longs(courants) = context [#metadata(
  (("title", 0), ("author", -1)).filter(((k, _)) => k in (c.running_heads.left, c.running_heads.right) and c.courant.at(k) != none and measure(style-courant(c.courant.at(k))).width > place-courant).map(x => x.at(1))
  + courants.enumerate().filter(((_, t)) => t != none and measure(style-courant(t)).width > place-courant).map(((i, _)) => i + 1))<trop-longs>]

// ------------------------------------------------------------------ livre
// `courants` : titre courant de chaque chapitre ou section, d'après son rang (none : rien en haut de ses pages).
#let livre(courants: (), t) = {
  set document(title: c.title, author: c.author, date: none)
  let marges = (top: c.margins_mm.top * 1mm, bottom: c.margins_mm.bottom * 1mm)
  let cotes = if recto-seul { (left: c.margins_mm.inner * 1mm, right: c.margins_mm.outer * 1mm) } else { (inside: c.margins_mm.inner * 1mm, outside: c.margins_mm.outer * 1mm) }
  set page(width: c.page.width_mm * 1mm, height: c.page.height_mm * 1mm, margin: marges + cotes, binding: left,
    header: entete(courants), header-ascent: c.running_heads.gap_mm * 1mm, footer: pied, foreground: if c.footnotes.place == "margin" { notes-en-marge }, footer-descent: 25pt - .7 * corps)
  // veuves et orphelines interdites ; la page est alors plus courte (Typst ne sait pas étirer les blancs d'une page)
  set text(font: c.font.main, size: corps, lang: c.lang, top-edge: .7em, bottom-edge: -.3em, costs: (widow: 10000%, orphan: 10000%))
  // l'approche des lettres varie d'un rien (comme microtype) : des blancs entre les mots plus réguliers
  set par(justify: c.justify, justification-limits: (tracking: (min: -.012em, max: .015em)), leading: entre, spacing: entre, first-line-indent: (amount: if c.paragraph.indent_mm == none { 15pt } else { c.paragraph.indent_mm * 1mm }, all: true))
  set smartquote(enabled: false)
  show raw.where(block: true): set block(above: ecart(6pt), below: ecart(6pt))
  show heading: none // pour les signets du PDF ; le titre visible est composé par `titre`
  set footnote.entry(separator: line(length: 40%, stroke: .4pt), gap: entre * c.footnotes.size_scale, clearance: .35em, indent: 0pt)
  show super: set text(weight: "regular", style: "normal")
  set super(typographic: false, size: .7em, baseline: -.42em)
  show footnote.entry: it => {
    set text(size: corps * c.footnotes.size_scale)
    set par(leading: entre, spacing: entre, first-line-indent: (amount: 1em, all: true))
    par[#counter(footnote).at(it.note.location()).first(). #it.note.body#metadata(none)<fin-note>]
  }
  t
}
