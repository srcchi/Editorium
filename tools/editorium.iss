; Installateur Windows d'Editorium (Inno Setup 6). Construit par `python tools/build_installer.py` : ne pas lancer à la main.
; Installation PAR UTILISATEUR (sans droits d'administrateur) : le dossier doit rester modifiable.
; Les livres de l'utilisateur sont dans Documents\Editorium, hors de ce dossier : la désinstallation n'y touche pas.
#ifndef Version
  #define Version "0.0.0"
#endif
#ifndef Portable
  #error Portable (dossier portable) est obligatoire : /DPortable=...
#endif

[Setup]
AppId={{33549D02-4A24-4D97-99FA-632370C7AF0D}
AppName=Editorium
AppVersion={#Version}
AppPublisher=Editorium
DefaultDirName={autopf}\Editorium
DefaultGroupName=Editorium
PrivilegesRequired=lowest
OutputDir={#OutputDir}
OutputBaseFilename=Editorium-Setup-{#Version}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowed=x64compatible
UninstallDisplayName=Editorium

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "bureau"; Description: "Créer une icône sur le Bureau"; GroupDescription: "Icônes :"; Flags: unchecked

[InstallDelete]
; mise à jour depuis une version d'avant la 0.2.0 : LaTeX (près de 200 Mo) n'est plus utilisé
Type: filesandordirs; Name: "{app}\tex"

[Files]
Source: "{#Portable}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Editorium"; Filename: "{app}\Editorium.bat"; WorkingDir: "{app}"; Comment: "Ouvrir Editorium dans le navigateur"
Name: "{autodesktop}\Editorium"; Filename: "{app}\Editorium.bat"; WorkingDir: "{app}"; Tasks: bureau

[Run]
Filename: "{app}\Editorium.bat"; Description: "Lancer Editorium"; Flags: postinstall nowait skipifsilent shellexec

[UninstallDelete]
; fichiers créés après l'installation (cache des polices, bytecode Python) : le dossier part en entier
Type: filesandordirs; Name: "{app}"

[Code]
// Avant de supprimer les fichiers : fermer les programmes lancés DEPUIS ce dossier (Python de l'interface, Typst), sinon leurs
// fichiers verrouillés restent après la désinstallation. Aucun autre programme n'est touché. Le chemin est passé entre apostrophes
// PowerShell (une apostrophe du chemin doublée).
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Code: Integer;
  Dir: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    Dir := ExpandConstant('{app}') + '\';
    StringChangeEx(Dir, '''', '''''', True);
    Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith(''' + Dir + ''', [StringComparison]::OrdinalIgnoreCase) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }; Start-Sleep -Seconds 1"',
      '', SW_HIDE, ewWaitUntilTerminated, Code);
  end;
end;
