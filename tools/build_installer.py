"""Construit l'installateur Windows `dist/Editorium-Setup-<version>.exe` (Inno Setup 6) à partir du dossier portable.

Lancer depuis la racine du dépôt : `python tools/build_installer.py`. Refait d'abord le dossier portable
(`tools/build_portable.py`). Inno Setup 6 : dans `dist/_tools/innosetup`, dans Program Files ou dans le PATH (https://jrsoftware.org/isinfo.php).
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def iscc() -> str:
    candidates = [DIST / "_tools" / "innosetup" / "ISCC.exe", *(Path(p) / "Inno Setup 6" / "ISCC.exe" for p in (
        "C:/Program Files (x86)", "C:/Program Files"))]
    found = next((str(c) for c in candidates if c.is_file()), shutil.which("ISCC"))
    if not found:
        raise SystemExit("Inno Setup 6 introuvable (ISCC.exe) : l'installer depuis https://jrsoftware.org/isinfo.php")
    return found


def main() -> None:
    version = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)[1]
    # toujours refait : un dossier portable resté d'une version précédente donnerait l'ancien programme sous le nouveau numéro
    subprocess.run([sys.executable, str(ROOT / "tools" / "build_portable.py")], check=True)
    subprocess.run([iscc(), f"/DVersion={version}", f"/DPortable={DIST / 'Editorium-portable'}", f"/DOutputDir={DIST}",
                    str(ROOT / "tools" / "editorium.iss")], check=True)
    exe = DIST / f"Editorium-Setup-{version}.exe"
    print(f"{exe} : {exe.stat().st_size / 1e6:.0f} Mo")


if __name__ == "__main__":
    main()
