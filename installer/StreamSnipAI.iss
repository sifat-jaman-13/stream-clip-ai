#ifndef MyAppVersion
  #error MyAppVersion must be supplied by the build script with /DMyAppVersion
#endif
#define MyAppName "StreamSnip AI"
#define MyAppPublisher "ScarZero"
#define MyShellExe "StreamSnipAI.exe"

[Setup]
AppId={{A6F21D5A-9C77-48A7-8B65-F33DE03D2C80}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\StreamSnip AI
DefaultGroupName=StreamSnip AI
OutputDir=..\dist\installer
OutputBaseFilename=StreamSnipAI-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\assets\app-icon.ico
UninstallDisplayIcon={app}\shell\{#MyShellExe}
DisableProgramGroupPage=yes

[InstallDelete]
; Replace the old WinUI payload without disturbing the shared user Library.
Type: filesandordirs; Name: "{app}\desktop"
Type: filesandordirs; Name: "{app}\source\dashboard"
Type: filesandordirs; Name: "{app}\source\facecam-inference"
Type: files; Name: "{app}\source\facecam_detect.py"
Type: files; Name: "{app}\source\facecam_gpu.py"
Type: files; Name: "{app}\source\facecam_gpu_worker.py"
Type: files; Name: "{app}\source\models\face_detection_yunet_2023mar.onnx"
Type: filesandordirs; Name: "{app}\facecam-runtime"
Type: files; Name: "{app}\facecam-gpu-status.json"
Type: files; Name: "{app}\facecam_gpu_runtime.ps1"
Type: files; Name: "{app}\licenses\third-party\YuNet-MIT.txt"
Type: files; Name: "{localappdata}\StreamSnip AI\native-engine.json"

[Files]
Source: "..\dist\StreamSnipAI\*"; DestDir: "{app}\shell"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\docs\assets\product\*.png"; DestDir: "{app}\docs\assets\product"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\licenses\third-party\*"; DestDir: "{app}\licenses\third-party"; Flags: ignoreversion recursesubdirs createallsubdirs

; The only backend is FastAPI, served by the local Python processing service.
Source: "..\autoclip.py"; DestDir: "{app}\source"; Flags: ignoreversion
Source: "..\api_server.py"; DestDir: "{app}\source"; Flags: ignoreversion
Source: "..\ai_highlights.py"; DestDir: "{app}\source"; Flags: ignoreversion
Source: "..\post_metadata.py"; DestDir: "{app}\source"; Flags: ignoreversion
Source: "..\zernio_poster.py"; DestDir: "{app}\source"; Flags: ignoreversion
Source: "..\zernio_connections.py"; DestDir: "{app}\source"; Flags: ignoreversion
Source: "..\url_security.py"; DestDir: "{app}\source"; Flags: ignoreversion
Source: "..\secret_store.py"; DestDir: "{app}\source"; Flags: ignoreversion
Source: "..\requirements.txt"; DestDir: "{app}\source"; Flags: ignoreversion
Source: "..\assets\*"; DestDir: "{app}\source\assets"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dashboard\dist\*"; DestDir: "{app}\source\dashboard\dist"; Flags: ignoreversion recursesubdirs createallsubdirs

; Setup uses a compatible existing Python first and keeps app-owned data under LOCALAPPDATA.
Source: "setup_windows.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "python315_support.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "uninstall_windows.ps1"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\StreamSnip AI"; Filename: "{app}\shell\{#MyShellExe}"; WorkingDir: "{app}\shell"
Name: "{autodesktop}\StreamSnip AI"; Filename: "{app}\shell\{#MyShellExe}"; WorkingDir: "{app}\shell"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional options:"; Flags: unchecked

[Run]
Filename: "{app}\shell\{#MyShellExe}"; WorkingDir: "{app}\shell"; Description: "Launch StreamSnip AI"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: files; Name: "{localappdata}\StreamSnip AI\desktop-shell.json"
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\runtime.previous"
Type: filesandordirs; Name: "{app}\python-base"
Type: filesandordirs; Name: "{app}\facecam-runtime"
Type: files; Name: "{app}\facecam-gpu-status.json"
Type: filesandordirs; Name: "{app}\source"
Type: filesandordirs; Name: "{app}\shell"
Type: filesandordirs; Name: "{app}\desktop"
Type: filesandordirs; Name: "{app}\source\dashboard"
Type: filesandordirs; Name: "{app}\source\facecam-inference"
Type: files; Name: "{localappdata}\StreamSnip AI\native-engine.json"
Type: filesandordirs; Name: "{app}\licenses"

[Code]
var
  KeepConfigOnUninstall: Boolean;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  PowerShellPath: string;
  Parameters: string;
  SetupLog: string;
  ShowCommand: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    PowerShellPath := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
    Parameters := '-NoProfile -ExecutionPolicy Bypass -File "' +
      ExpandConstant('{app}\setup_windows.ps1') +
      '" -AppDir "' + ExpandConstant('{app}') +
      '" -SkipLaunch -NoPause -DesktopShell';
    SetupLog := ExpandConstant('{localappdata}\StreamSnip AI\setup.log');
    ShowCommand := SW_SHOW;
    if WizardSilent then
    begin
      Parameters := Parameters + ' -NonInteractive';
      ShowCommand := SW_HIDE;
    end;

    if not Exec(PowerShellPath, Parameters, ExpandConstant('{app}'),
      ShowCommand, ewWaitUntilTerminated, ResultCode) then
      RaiseException('Could not start StreamSnip AI setup. Check that Windows PowerShell is available.');

    if ResultCode <> 0 then
      RaiseException('StreamSnip AI setup failed (exit code ' +
        IntToStr(ResultCode) + '). The app was not launched. Setup log: ' + SetupLog);
  end;
end;

function InitializeUninstall(): Boolean;
var
  Choice: Integer;
begin
  Result := True;
  KeepConfigOnUninstall := Pos('/KEEPCONFIG', Uppercase(GetCmdTail)) > 0;
  if not UninstallSilent then
  begin
    Choice := MsgBox(
      'Keep settings and configuration?' + #13#10 + #13#10 +
      'YES: Keep app settings, AI provider settings/API keys, publishing settings, custom words and desktop preferences.' + #13#10 +
      'NO: Remove all app data, clips, recordings, models, runtime and configuration.' + #13#10 +
      'Your personal files outside StreamSnip AI folders are not touched.',
      mbConfirmation, MB_YESNOCANCEL or MB_DEFBUTTON1);
    if Choice = IDYES then
      KeepConfigOnUninstall := True
    else if Choice = IDNO then
      KeepConfigOnUninstall := False
    else
      Result := False;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ResultCode: Integer;
  PowerShellPath: string;
  Parameters: string;
begin
  if CurUninstallStep = usUninstall then
  begin
    PowerShellPath := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
    Parameters := '-NoProfile -ExecutionPolicy Bypass -File "' +
      ExpandConstant('{app}\uninstall_windows.ps1') +
      '" -AppDir "' + ExpandConstant('{app}') + '" -RemoveAllData';
    if KeepConfigOnUninstall then
      Parameters := Parameters + ' -KeepConfig';
    if not Exec(PowerShellPath, Parameters, ExpandConstant('{app}'),
      SW_HIDE, ewWaitUntilTerminated, ResultCode) then
      Log('StreamSnip AI cleanup could not be started; continuing uninstallation.');
    if ResultCode <> 0 then
      Log('StreamSnip AI cleanup returned exit code ' + IntToStr(ResultCode) +
        '; continuing uninstallation. See StreamSnipAI-uninstall-*.log in TEMP.');
  end;
end;
