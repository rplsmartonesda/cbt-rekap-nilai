; Inno Setup Script for CBT Rekap Nilai — SMK Antartika 1 Sidoarjo
; Supports non-admin install (PrivilegesRequired=lowest) and silent in-app auto-updates.

#ifndef MyAppVersion
  #define MyAppVersion "0.1.0"
#endif

#ifndef DistDir
  #define DistDir "..\dist\CBTRekapNilai"
#endif

#ifndef OutputDir
  #define OutputDir "..\release"
#endif

#define MyAppName "CBT Rekap Nilai"
#define MyAppPublisher "SMK Antartika 1 Sidoarjo"
#define MyAppExeName "CBTRekapNilai.exe"

[Setup]
AppId={{8C9E5A1B-6D23-4F8B-A104-9E71D4E3A21F}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=Setup-CBT-Rekap-Nilai-{#MyAppVersion}
SetupIconFile=app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; Clean handoff during silent in-app auto-update
AppMutex=Global\CBTRekapNilaiSingleInstanceMutex
CloseApplications=yes
RestartApplications=yes
DisableProgramGroupPage=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Buat shortcut di Desktop"; GroupDescription: "Ikon Tambahan:"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Jalankan {#MyAppName}"; Flags: nowait postinstall skipifsilent

; CATATAN KEAMANAN DATA:
; Tidak ada bagian [UninstallDelete] untuk {localappdata}\cbt-rekap-nilai
; sehingga database SQLite lokal pengguna tetap 100% aman saat upgrade maupun uninstall.
