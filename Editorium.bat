@echo off
rem Double-clic : ouvre Editorium dans le navigateur (liste des livres du dossier Documents, sous-dossier Editorium).
rem Python et LuaLaTeX doivent etre installes (docs/SETUP.md).
cd /d "%~dp0"
echo Demarrage d'Editorium : le navigateur va s'ouvrir. La premiere fois, cela peut prendre une minute.
python main.py interface
pause
