import argparse
import shutil
import sys

import yaml

from editorium.build import build


def doctor() -> int:
    ok = bool(shutil.which("lualatex"))
    print(f"python {sys.version.split()[0]} | lualatex : {'ok' if ok else 'INTROUVABLE'}")
    return 0 if ok else 1


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # console Windows en cp1252 sinon
    ap = argparse.ArgumentParser(prog="editorium")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", help="vérifie l'environnement")
    b = sub.add_parser("build", help="compile une publication")
    b.add_argument("dossier")
    b.add_argument("--profile", help="profil d'impression (profiles/<nom>.yaml) ; sinon `profile:` du YAML, sinon defaut")
    b.add_argument("--style", help="charte (styles/<nom>.yaml) ; sinon `style:` du YAML, sinon defaut")
    b.add_argument("--force", action="store_true", help="génère même si la relecture n'est pas terminée (python main.py revision)")
    pl = sub.add_parser("planche", help="compile avec plusieurs chartes et montre des pages-types côte à côte")
    pl.add_argument("dossier")
    pl.add_argument("--chartes", help="chartes à comparer, séparées par des virgules (styles/<nom>.yaml) ; défaut : toutes")
    pl.add_argument("--epreuve", action="store_true", help="écrit aussi epreuve.pdf : doubles pages à taille réelle à imprimer et plier")
    pl.add_argument("--types", help="avec --epreuve : types de page à garder, séparés par des virgules (ex. \"Corps de texte,Chapitre\")")
    rb = sub.add_parser("rubriques", help="titres récurrents (« Lecture »…) : liste, réponse actuelle, effet sur le nombre de pages")
    rb.add_argument("dossier")
    rb.add_argument("--pages", action="store_true", help="compile le livre pour chaque réponse possible et donne le nombre de pages")
    rb.add_argument("--titres", help="limiter à ces titres, séparés par des virgules")
    nb = sub.add_parser("numerotations", help="numérotations tapées à la main (1. a) I.) : détection et proposition de listes")
    nb.add_argument("dossier")
    nb.add_argument("--propose", action="store_true", help="écrit output/<fichier>.propose.md avec les suites converties en listes")
    rv = sub.add_parser("revision", help="relecture avant génération : erreurs et doutes détectés, acceptation explicite")
    rv.add_argument("dossier")
    rv.add_argument("--accepter", nargs="+", metavar="ID", help="accepte ces éléments (identifiants entre crochets dans le rapport)")
    rv.add_argument("--accepter-etape", metavar="ETAPE", help="accepte tous les éléments ouverts d'une étape")
    rv.add_argument("--motif", default="accepté", help="raison de l'acceptation (écrite dans config/revision.yaml)")
    im = sub.add_parser("importer", help="convertit source/*.odt|docx|rtf en source/<nom>.md (puis : revision)")
    im.add_argument("dossier")
    im.add_argument("--force", action="store_true", help="remplace le .md existant de source/")
    it = sub.add_parser("interface", help="ouvre la relecture du livre dans le navigateur (serveur local, sans internet)")
    it.add_argument("dossier", nargs="?", help="un livre ; sans dossier : la liste des livres de Documents/Editorium")
    a = ap.parse_args()
    if a.cmd == "interface":
        from editorium.interface import serve
        server = serve(a.dossier)
        print(f"Relecture ouverte : http://127.0.0.1:{server.server_address[1]}/  (Ctrl+C pour arrêter)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    if a.cmd == "importer":
        from editorium.importers import import_source
        print("\n".join(import_source(a.dossier, a.force)))
        return 0
    if a.cmd == "doctor":
        return doctor()
    if a.cmd == "revision":
        from editorium.revision import accept, report
        if a.accepter or a.accepter_etape:
            done = accept(a.dossier, a.accepter, a.accepter_etape, a.motif)
            print(f"{len(done)} élément(s) accepté(s) dans config/revision.yaml.")
        print(report(a.dossier))
        return 0
    if a.cmd == "numerotations":
        from editorium.numerotations import report
        print(report(a.dossier, a.propose))
        return 0
    if a.cmd == "rubriques":
        from editorium.rubriques import report
        print(report(a.dossier, a.pages, a.titres.split(",") if a.titres else None))
        return 0
    if a.cmd == "planche":
        from editorium.planche import planche
        pdf, results = planche(a.dossier, a.chartes.split(",") if a.chartes else None, with_epreuve=a.epreuve, types=a.types.split(",") if a.types else None)
        for r in results:
            print(f"{r['style']:<14} {r['pages']:>4} pages  contrôle : {r['issues']}" if r["ok"] else f"{r['style']:<14} ÉCHEC")
        print(pdf if pdf.exists() else "aucune charte n'a compilé")
        if a.epreuve and pdf.exists():
            print(pdf.parent / "epreuve.pdf", "(à imprimer en TAILLE RÉELLE, A4 paysage, sans mise à l'échelle ; plier au milieu)")
        return 0 if pdf.exists() else 1
    if not a.force:
        from editorium.revision import open_items
        opened = open_items(a.dossier)
        if opened:
            print(f"Relecture non terminée : {len(opened)} élément(s) ouvert(s) ({sum(i.level == 'erreur' for i in opened)} erreur(s)). "
                  "Voir : python main.py revision <dossier> ; ou générer quand même avec --force.")
            return 1
    pdf = build(a.dossier, a.style, a.profile)
    print(pdf)
    c = yaml.safe_load((pdf.parent / "couverture.yaml").read_text(encoding="utf-8"))
    if c["binding"] == "perfect":
        print(f"{c['pages']} pages, tranche {c['spine_mm']} mm ({c['caliper_source']}), "
              f"couverture déployée {c['cover_width_mm']} x {c['cover_height_mm']} mm (fonds perdus {c['bleed_mm']} mm)")
    else:  # agrafé, spirale, feuilles : pas de dos
        print(f"{c['pages']} pages, {c['sheets']} feuilles, épaisseur {c['thickness_mm']} mm ({c['caliper_source']}), reliure {c['binding']}")
    if "inner_margin_mm" in c:
        print(f"marge intérieure {c['inner_margin_mm']} mm : {c['inner_margin']}")
    for w in c["warnings"]:
        print("ATTENTION :", w)
    issues = yaml.safe_load((pdf.parent / "controle.yaml").read_text(encoding="utf-8")) or []
    for i in issues:
        print(f"CONTRÔLE [{i['level']}] {i['code']} : {i['message']}")
    print("Contrôle qualité :", "aucun problème" if not issues else f"{len(issues)} problème(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
