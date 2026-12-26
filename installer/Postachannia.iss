; Інсталятор «Постачання»: один файл Postachannia-Setup-<версія>.exe замість кількох zip.
; Ставить програму для поточного користувача (права адміністратора не потрібні) у
; %LOCALAPPDATA%\Programs\Postachannia, ярлики на робочому столі й у меню «Пуск».
; Оновлення: той самий інсталятор нової версії ставиться поверх — налаштування (%APPDATA%\Obratky) не чіпає.
; Збірка: ISCC.exe /DAppVersion=0.5.0 /DSourceDir=..\dist\Postachannia installer\Postachannia.iss

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\Postachannia"
#endif

[Setup]
AppId={{6F1E4C2A-3B7D-4E59-9A1C-5D2B8F0A7C31}
AppName=Постачання
AppVersion={#AppVersion}
AppVerName=Постачання {#AppVersion}
AppPublisher=Aneta
DefaultDirName={localappdata}\Programs\Postachannia
DefaultGroupName=Постачання
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
OutputDir=..\release
OutputBaseFilename=Postachannia-Setup-{#AppVersion}
SetupIconFile=..\obratky\data\icon.ico
UninstallDisplayIcon={app}\Postachannia.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "uk"; MessagesFile: "compiler:Languages\Ukrainian.isl"

[Tasks]
Name: "desktopicon"; Description: "Ярлик на робочому столі"; GroupDescription: "Ярлики:"

[InstallDelete]
; стара версія: прибрати файли бібліотек, яких у новій може не бути
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Постачання"; Filename: "{app}\Postachannia.exe"
Name: "{userdesktop}\Постачання"; Filename: "{app}\Postachannia.exe"; Tasks: desktopicon

[Run]
; звичайне встановлення — галочка «Запустити»; тихе оновлення з програми — запустити одразу
Filename: "{app}\Postachannia.exe"; Description: "Запустити «Постачання»"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Postachannia.exe"; Flags: nowait; Check: WizardSilent
