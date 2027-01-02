; Fieldkit for Windows, opened with a double click (Inno Setup 6). Per user, no administrator password, no download.
; It brings its own Python and calls install.ps1 -Setup, the same steps as an install by hand: there is no second list.
; Build: ISCC /DAppVersion=0.12.1 /DKit=DIR /DPython=DIR /DOutDir=DIR fieldkit.iss
#ifndef AppVersion
  #error AppVersion is required (/DAppVersion=0.12.1)
#endif
#ifndef Kit
  #error Kit is required: the folder packaging/make-kit.sh filled
#endif
#ifndef Python
  #error Python is required: the folder of the Python that goes with it
#endif
#ifndef OutDir
  #define OutDir "."
#endif

[Setup]
AppId={{B6B0B8B1-3C2C-4D0B-9D53-7E2C5A6C1F42}
AppName=Fieldkit
AppVersion={#AppVersion}
AppPublisher=Gorilla.Fieldkit
DefaultDirName={localappdata}\Programs\Fieldkit
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutDir}
OutputBaseFilename=fieldkit-{#AppVersion}-windows-x86_64-setup
SetupIconFile=..\icons\fieldkit.ico
UninstallDisplayIcon={app}\fieldkit.ico
UninstallDisplayName=Fieldkit {#AppVersion}
Compression=lzma2/max
SolidCompression=yes
; an old laptop has little memory to unpack with
LZMADictionarySize=16384
ChangesEnvironment=yes
WizardStyle=modern
InfoAfterFile=last-page.txt

[Messages]
WelcomeLabel1=Fieldkit
WelcomeLabel2=A menu that finds the right tool for what you want to do.%n%nIt goes into its own folder, for you only. Nothing is downloaded.%n%nYou get an icon on the Desktop and in the Start menu, and the word fk in any terminal.%n%nRemove it at any time in Settings, Apps.

[Files]
; first, because setup takes it out before it copies anything
Source: "run-setup.ps1"; DestDir: "{app}\kit"; Flags: ignoreversion
Source: "{#Python}\*"; DestDir: "{app}\python"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Kit}\*"; DestDir: "{app}\kit"; Excludes: "*.sh"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\icons\fieldkit.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion

[InstallDelete]
; packages and Python files of the version before
Type: filesandordirs; Name: "{app}\kit"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\python.old*"

[Icons]
Name: "{userprograms}\Fieldkit"; Filename: "{app}\bin\fk.exe"; WorkingDir: "{%USERPROFILE}"; IconFilename: "{app}\fieldkit.ico"; Comment: "A menu that finds the right tool for what you want to do"
Name: "{userdesktop}\Fieldkit"; Filename: "{app}\bin\fk.exe"; WorkingDir: "{%USERPROFILE}"; IconFilename: "{app}\fieldkit.ico"; Comment: "A menu that finds the right tool for what you want to do"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\bin"
Type: filesandordirs; Name: "{app}\kit"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\python.old*"
Type: files; Name: "{app}\setup.log"
Type: dirifempty; Name: "{app}"

[Code]
var
  RulesPage: TInputOptionWizardPage;
  Failed: Boolean;
  Rested: string;

procedure InitializeWizard;
begin
  RulesPage := CreateInputOptionPage(wpWelcome, 'How much of Fieldkit?', 'One question, and you can change it later.',
    'Everything: small watchers that keep work going, the heat down and the Wi-Fi up, helpers in the right-click menu, and safety rules for the AI helpers you have. Your own text and settings stay, with a copy first.', True, False);
  RulesPage.Add('Everything (recommended)');
  RulesPage.Add('Only the menu, for now');
  { an install that nobody watches sets up only the menu, unless it is told to (/EVERYTHING=1) or this person has it already }
  if WizardSilent and (ExpandConstant('{param:EVERYTHING|0}') <> '1') and not FileExists(ExpandConstant('{%USERPROFILE}\.fieldkit\portable.json')) then
    RulesPage.SelectedValueIndex := 1
  else
    RulesPage.SelectedValueIndex := 0;
end;

function RunScript(Script, What: string): Integer;
var
  Code: Integer;
begin
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -ExecutionPolicy Bypass -File "' + Script + '" -App "' + ExpandConstant('{app}') + '" ' + What,
    ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code) then Code := 1;
  Result := Code;
end;

function RunKit(What: string): Integer;
begin
  Result := RunScript(ExpandConstant('{app}\kit\run-setup.ps1'), What);
end;

{ An update: the watchers use the Python that is replaced, so they end before the first file is copied. }
function PrepareToInstall(var NeedsRestart: Boolean): string;
begin
  Result := '';
  if not DirExists(ExpandConstant('{app}\python')) then exit;
  ExtractTemporaryFile('run-setup.ps1');
  if RunScript(ExpandConstant('{tmp}\run-setup.ps1'), '-Rest') = 0 then
    Rested := ExpandConstant('{app}\python')
  else
    Result := 'Fieldkit is still open. Close its window, then start this again.' + #13#10 + 'Nothing was changed.';
end;

{ A setup that ends before it copied the new Python puts the old one back. }
procedure DeinitializeSetup;
begin
  if (Rested <> '') and not DirExists(Rested) then RenameFile(Rested + '.old', Rested);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  What: string;
begin
  if CurStep <> ssPostInstall then exit;
  WizardForm.StatusLabel.Caption := 'Getting Fieldkit ready. One to five minutes.';
  WizardForm.ProgressGauge.Style := npbstMarquee;
  What := '-Version {#AppVersion}';
  if RulesPage.SelectedValueIndex = 0 then What := What + ' -Rules';
  Failed := RunKit(What) <> 0;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := Failed and (PageID = wpInfoAfter);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if Failed and (CurPageID = wpFinished) then
  begin
    WizardForm.FinishedHeadingLabel.Caption := 'Fieldkit is not ready';
    WizardForm.FinishedLabel.Caption := 'Your own files did not change. What happened is in' + #13#10 + ExpandConstant('{app}\setup.log');
  end;
end;

function GetCustomSetupExitCode: Integer;
begin
  if Failed then Result := 3 else Result := 0;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Kept: string;
begin
  if CurUninstallStep <> usUninstall then exit;
  RunKit('-Remove');
  Kept := ExpandConstant('{app}\Fieldkit');
  if DirExists(Kept) and not UninstallSilent then
    MsgBox('Fieldkit is removed. Your own files stay here:' + #13#10 + Kept, mbInformation, MB_OK);
end;
