; BK-LabStock — instalador para Windows (Inno Setup 6).
; Compilar: iscc /DAppVersion=1.5.0 /DSourceDir=..\..\dist /DOutputName=BK-LabStock-Setup-v1.5.0-Windows-x64 setup.iss
; 1.5.0: componente opcional «BK-LabStock Manager — Server Tray» (tray\BK-LabStock-Manager.exe).
; Copia BK-LabStock Manager y el programa; el asistente gráfico (Manager --wizard) hace el resto:
; detección, WSL2/Docker Desktop (con aceptación de licencia), configuración, verificación.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist"
#endif
#ifndef OutputName
  #define OutputName "BK-LabStock-Setup"
#endif

[Setup]
AppId={{6F2C8F0B-6E8B-4B7A-9C55-0B4C2A1E7D11}
AppName=BK-LabStock
AppVersion={#AppVersion}
AppVerName=BK-LabStock {#AppVersion}
AppPublisher=BKLAB
AppPublisherURL=https://github.com/jpincheira/bk-labstock
DefaultDirName=C:\BKLab\BK-LabStock
DisableDirPage=no
DefaultGroupName=BK-LabStock
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19045
OutputDir=..\..\dist
OutputBaseFilename={#OutputName}
SetupIconFile=bk-labstock.ico
UninstallDisplayIcon={app}\manager\bk-labstock-manager.exe
UninstallDisplayName=BK-LabStock Manager
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=no
CloseApplications=yes

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Types]
Name: "full"; Description: "Instalación completa (recomendada)"
Name: "custom"; Description: "Personalizada"; Flags: iscustom

[Components]
Name: "manager"; Description: "BK-LabStock Manager (instalación y mantenimiento)"; Types: full custom; Flags: fixed
Name: "tray"; Description: "BK-LabStock Manager — Server Tray (estado del servidor en la bandeja de Windows)"; Types: full custom

[Tasks]
Name: "desktopicon"; Description: "Crear acceso directo a BK-LabStock Manager en el escritorio"; GroupDescription: "Accesos directos:"
Name: "trayautostart"; Description: "Iniciar la aplicación de bandeja al iniciar sesión en Windows"; GroupDescription: "Bandeja del sistema:"; Components: tray

[Files]
Source: "{#SourceDir}\manager\*"; DestDir: "{app}\manager"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceDir}\payload\*"; DestDir: "{app}\payload"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceDir}\tray\*"; DestDir: "{app}\tray"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: tray

[Icons]
Name: "{autoprograms}\BK-LabStock\BK-LabStock Manager"; Filename: "{app}\manager\bk-labstock-manager.exe"
Name: "{autodesktop}\BK-LabStock Manager"; Filename: "{app}\manager\bk-labstock-manager.exe"; Tasks: desktopicon
Name: "{autoprograms}\BK-LabStock\BK-LabStock Server Tray"; Filename: "{app}\tray\BK-LabStock-Manager.exe"; Components: tray

[Registry]
; Inicio de la bandeja con la sesión del usuario que instala (sin administrador). Se quita al desinstalar.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "BK-LabStock Server Tray"; ValueData: """{app}\tray\BK-LabStock-Manager.exe"" --minimized"; Flags: uninsdeletevalue; Tasks: trayautostart

[Run]
; Abre el asistente gráfico de instalación (o el menú de mantenimiento si ya existe una instalación).
Filename: "{app}\manager\bk-labstock-manager.exe"; Description: "Abrir el asistente de instalación de BK-LabStock"; Flags: postinstall nowait skipifsilent shellexec
Filename: "{app}\tray\BK-LabStock-Manager.exe"; Parameters: "--minimized"; Description: "Iniciar la aplicación de bandeja"; Flags: postinstall nowait skipifsilent runasoriginaluser unchecked; Components: tray

[UninstallRun]
; Cierra la bandeja antes de desinstalar (no afecta a los servicios de BK-LabStock).
Filename: "{sys}\taskkill.exe"; Parameters: "/IM BK-LabStock-Manager.exe /F"; Flags: runhidden; RunOnceId: "CloseTray"

[Code]
function InitializeUninstall(): Boolean;
begin
  // En modo silencioso (/VERYSILENT) no se puede preguntar: se continúa (los datos nunca se eliminan aquí).
  if UninstallSilent then
  begin
    Result := True;
    exit;
  end;
  Result := MsgBox('Se quitará BK-LabStock Manager de este equipo.' + #13#10#13#10 +
    'Las instancias de BK-LabStock, sus datos y respaldos NO se eliminan. Si desea quitarlas, ' +
    'cancele y use primero «Desinstalar» dentro de BK-LabStock Manager.' + #13#10#13#10 +
    '¿Continuar?', mbConfirmation, MB_YESNO) = IDYES;
end;
