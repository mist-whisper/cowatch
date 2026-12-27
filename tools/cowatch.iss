; The Windows installer, built by tools\build_windows.ps1 (which passes the defines below).
; Installs for the current user only (no administrator), with a Start menu shortcut and an
; uninstaller. The settings stay in %APPDATA%\CoWatch: a new version installs over the old one
; without touching them, and removing the app leaves them too.

#ifndef AppVersion
  #error AppVersion comes from tools\build_windows.ps1, which reads it from server\version.py
#endif
#ifndef VersionInfoVersion
  ; The numeric four-part version Windows shows in the file properties. The build
  ; script maps 0.4.1-zh.11 to 0.4.1.11; without it this reads 0.0.0.0.
  #define VersionInfoVersion "0.0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\CoWatch"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif
#ifndef IconFile
  #define IconFile "..\build\cowatch.ico"
#endif

[Setup]
AppId={{6E0C2B1A-5C7D-4F0E-9A3B-2D8C4F1E7A90}
AppName=同映 CoWatch
AppVersion={#AppVersion}
VersionInfoVersion={#VersionInfoVersion}
AppPublisher=mist-whisper
AppPublisherURL=https://github.com/mist-whisper/cowatch
AppSupportURL=https://github.com/mist-whisper/cowatch/issues
DefaultDirName={localappdata}\Programs\CoWatch
DefaultGroupName=同映 CoWatch
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#OutputDir}
OutputBaseFilename=CoWatch-Setup-{#AppVersion}
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\CoWatch.exe
UninstallDisplayName=同映 CoWatch
Compression=lzma2/ultra64
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern

[Languages]
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[CustomMessages]
chinesesimplified.RunningTitle=同映正在运行
chinesesimplified.RunningText=同映还在运行，文件被占用时装不上新版本。请选择怎么处理：
chinesesimplified.RunningNormal=正常关闭并继续
chinesesimplified.RunningNormalHint=先从系统托盘退出同映，再点这个按钮。
chinesesimplified.RunningForce=强制结束进程并安装
chinesesimplified.RunningForceHint=放映会中断，正在观看的观众会掉线。
chinesesimplified.RunningCancel=取消安装
chinesesimplified.ExeLocked=同映的程序文件仍被占用，无法替换。请先从系统托盘退出同映，再重新运行安装程序。
chinesesimplified.StillRunning=同映还在运行。请先从系统托盘退出同映，再重试。
chinesesimplified.CleanupTitle=缓存与设置
chinesesimplified.CleanupText=默认什么都不清。勾选的会在安装完成后清理。
chinesesimplified.CleanupPlayback=清播放缓存（HLS 分段、缩略图、种子缓存）
chinesesimplified.CleanupSubs=清字幕缓存（本地字体文件夹保留）
chinesesimplified.CleanupReset=重置全部设置（设置、门禁、管理员、房间密钥全清，旧链接失效）
chinesesimplified.ResetConfirm=确定重置全部设置吗？旧的房间链接将全部失效，这一步不能撤销。
chinesesimplified.DataDirLabel=数据目录：%1
chinesesimplified.OpenDataDir=打开文件夹
chinesesimplified.VersionLabel=已装版本：%1　将装版本：%2
chinesesimplified.NotInstalled=未安装
chinesesimplified.UninstallCleanupTitle=卸载时清理
chinesesimplified.UninstallCleanupText=默认保留全部数据，重新安装后还能接着用。勾选的会在卸载时删除。
english.RunningTitle=Co-Watch is running
english.RunningText=Co-Watch is still running and its files cannot be replaced. Choose what to do:
english.RunningNormal=Close it normally and continue
english.RunningNormalHint=Quit Co-Watch from the system tray first, then click this button.
english.RunningForce=Force-close it and install
english.RunningForceHint=The screening will stop and viewers will be disconnected.
english.RunningCancel=Cancel the installation
english.ExeLocked=The Co-Watch program file is still in use and cannot be replaced. Quit Co-Watch from the system tray, then run the installer again.
english.StillRunning=Co-Watch is still running. Quit it from the system tray, then try again.
english.CleanupTitle=Cache and settings
english.CleanupText=Nothing is cleared by default. Ticked items are cleared after installing.
english.CleanupPlayback=Clear playback cache (HLS, thumbnails, torrents)
english.CleanupSubs=Clear subtitle cache (fonts folder stays)
english.CleanupReset=Reset all settings (old links stop working)
english.ResetConfirm=Reset all settings? Old room links will stop working. This cannot be undone.
english.DataDirLabel=Data folder: %1
english.OpenDataDir=Open folder
english.VersionLabel=Installed: %1   Installing: %2
english.NotInstalled=not installed
english.UninstallCleanupTitle=Clear while uninstalling
english.UninstallCleanupText=All data is kept by default, ready for a reinstall. Ticked items are deleted.
turkish.RunningTitle=Co-Watch çalışıyor
turkish.RunningText=Co-Watch hâlâ çalışıyor ve dosyaları değiştirilemiyor. Ne yapılacağını seçin:
turkish.RunningNormal=Normal kapatıp devam et
turkish.RunningNormalHint=Önce sistem tepsisinden Co-Watch'ı kapatın, sonra bu düğmeye tıklayın.
turkish.RunningForce=Zorla kapatıp kur
turkish.RunningForceHint=Gösterim durur ve izleyicilerin bağlantısı kesilir.
turkish.RunningCancel=Kurulumu iptal et
turkish.ExeLocked=Co-Watch program dosyası hâlâ kullanımda ve değiştirilemiyor. Sistem tepsisinden kapatıp kurulumu tekrar çalıştırın.
turkish.StillRunning=Co-Watch hâlâ çalışıyor. Sistem tepsisinden kapatıp tekrar deneyin.
turkish.CleanupTitle=Önbellek ve ayarlar
turkish.CleanupText=Varsayılan olarak hiçbir şey temizlenmez. İşaretlenenler kurulumdan sonra temizlenir.
turkish.CleanupPlayback=Oynatma önbelleğini temizle (HLS, küçük resimler)
turkish.CleanupSubs=Altyazı önbelleğini temizle (yazı tipleri klasörün kalır)
turkish.CleanupReset=Tüm ayarları sıfırla (eski linkler çalışmaz)
turkish.ResetConfirm=Tüm ayarlar sıfırlansın mı? Eski oda linkleri çalışmaz. Bu geri alınamaz.
turkish.DataDirLabel=Veri klasörü: %1
turkish.OpenDataDir=Klasörü aç
turkish.VersionLabel=Kurulu: %1   Kurulacak: %2
turkish.NotInstalled=kurulu değil
turkish.UninstallCleanupTitle=Kaldırırken temizle
turkish.UninstallCleanupText=Varsayılan olarak tüm veriler saklanır. İşaretlenenler silinir.
russian.RunningTitle=Co-Watch запущен
russian.RunningText=Co-Watch всё ещё работает, и его файлы нельзя заменить. Выберите действие:
russian.RunningNormal=Закрыть обычно и продолжить
russian.RunningNormalHint=Сначала выйдите из Co-Watch в системном трее, затем нажмите эту кнопку.
russian.RunningForce=Принудительно завершить и установить
russian.RunningForceHint=Показ остановится, зрители отключатся.
russian.RunningCancel=Отменить установку
russian.ExeLocked=Файл программы Co-Watch всё ещё занят и не может быть заменён. Выйдите из Co-Watch в трее и запустите установщик снова.
russian.StillRunning=Co-Watch всё ещё работает. Выйдите из него в системном трее и повторите.
russian.CleanupTitle=Кэш и настройки
russian.CleanupText=По умолчанию ничего не очищается. Отмеченное очистится после установки.
russian.CleanupPlayback=Очистить кэш воспроизведения (HLS, миниатюры)
russian.CleanupSubs=Очистить кэш субтитров (папка шрифтов останется)
russian.CleanupReset=Сбросить все настройки (старые ссылки умрут)
russian.ResetConfirm=Сбросить все настройки? Старые ссылки на комнату перестанут работать. Это нельзя отменить.
russian.DataDirLabel=Папка данных: %1
russian.OpenDataDir=Открыть папку
russian.VersionLabel=Установлено: %1   Устанавливается: %2
russian.NotInstalled=не установлено
russian.UninstallCleanupTitle=Очистить при удалении
russian.UninstallCleanupText=По умолчанию все данные сохраняются. Отмеченное будет удалено.

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[InstallDelete]
; files of an older version that this one no longer has
Type: filesandordirs; Name: "{app}\_internal"

; Recreated on every install, so an upgrade also refreshes a stale icon.
[Icons]
Name: "{autoprograms}\同映 CoWatch"; Filename: "{app}\CoWatch.exe"; IconFilename: "{app}\CoWatch.exe"
Name: "{autodesktop}\同映 CoWatch"; Filename: "{app}\CoWatch.exe"; IconFilename: "{app}\CoWatch.exe"

[Run]
Filename: "{app}\CoWatch.exe"; Description: "{cm:LaunchProgram,同映 CoWatch}"; Flags: nowait postinstall

[UninstallRun]
; with its children: the torrent helper, ffmpeg and the Tailscale link it started
Filename: "{sys}\taskkill.exe"; Parameters: "/IM CoWatch.exe /T /F"; Flags: runhidden; RunOnceId: "StopCoWatch"

[Code]
var
  CleanupPage: TWizardPage;
  CleanPlaybackBox, CleanSubsBox, CleanResetBox: TNewCheckBox;
  UnCleanPlayback, UnCleanSubs, UnCleanReset: Boolean;

function DataDir: String;
begin
  Result := ExpandConstant('{userappdata}\CoWatch');
end;

function AppRunning: Boolean;
begin
  Result := CheckForMutexes('Local\CoWatchTray');
end;

procedure KillApp;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM CoWatch.exe /T /F', '', SW_HIDE,
    ewWaitUntilTerminated, Code);
end;

{ Empty a folder but keep it; locked files are skipped, not fatal. }
procedure ClearDir(Dir: String);
var
  FindRec: TFindRec;
begin
  if FindFirst(Dir + '\*', FindRec) then
  begin
    try
      repeat
        if (FindRec.Name <> '.') and (FindRec.Name <> '..') then
        begin
          if FindRec.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0 then
            DelTree(Dir + '\' + FindRec.Name, True, True, True)
          else
            DeleteFile(Dir + '\' + FindRec.Name);
        end;
      until not FindNext(FindRec);
    finally
      FindClose(FindRec);
    end;
  end;
end;

{ The three clearing choices, same lists as server/cleanup.py. The fonts folder
  is never touched. }
procedure DoCleanup(Playback, Subs, Reset: Boolean);
var
  Dir: String;
begin
  Dir := DataDir;
  if Playback then
  begin
    ClearDir(Dir + '\hls');
    ClearDir(Dir + '\thumbs');
    ClearDir(Dir + '\torrents');
  end;
  if Subs then
    ClearDir(Dir + '\subs');
  if Reset then
  begin
    DeleteFile(Dir + '\settings.json');
    DeleteFile(Dir + '\gate.json');
    DeleteFile(Dir + '\access_key.txt');
    DeleteFile(Dir + '\addons.json');
    DeleteFile(Dir + '\positions.json');
    DeleteFile(Dir + '\setup.json');
  end;
end;

{ --- the running-app choice: close it normally, force it, or cancel --- }
var
  RunningForm: TSetupForm;
  RunningChoice: Integer;  { 1 normal, 2 force, 3 cancel }

procedure RunningNormalClick(Sender: TObject);
begin
  if AppRunning then
    MsgBox(CustomMessage('StillRunning'), mbInformation, MB_OK)
  else
  begin
    RunningChoice := 1;
    RunningForm.Close;
  end;
end;

procedure RunningForceClick(Sender: TObject);
begin
  RunningChoice := 2;
  RunningForm.Close;
end;

procedure RunningCancelClick(Sender: TObject);
begin
  RunningChoice := 3;
  RunningForm.Close;
end;

function AddRunningButton(Caption, Hint: String; Top: Integer;
  Handler: TNotifyEvent): Integer;
var
  Btn: TNewButton;
  Lab: TNewStaticText;
begin
  Btn := TNewButton.Create(RunningForm);
  Btn.Parent := RunningForm;
  Btn.Left := ScaleX(16); Btn.Top := Top;
  Btn.Width := ScaleX(428); Btn.Height := ScaleY(30);
  Btn.Caption := Caption;
  Btn.OnClick := Handler;
  Lab := TNewStaticText.Create(RunningForm);
  Lab.Parent := RunningForm;
  Lab.Left := ScaleX(16); Lab.Top := Top + ScaleY(34);
  Lab.Width := ScaleX(428); Lab.AutoSize := False; Lab.WordWrap := True;
  Lab.Height := ScaleY(18);
  Lab.Caption := Hint;
  Result := Top + ScaleY(62);
end;

function AskAboutRunningApp: Boolean;
var
  Text: TNewStaticText;
  Y: Integer;
begin
  RunningChoice := 3;
  RunningForm := CreateCustomForm(460, 300, False, True);
  try
    RunningForm.Caption := CustomMessage('RunningTitle');
    Text := TNewStaticText.Create(RunningForm);
    Text.Parent := RunningForm;
    Text.Left := ScaleX(16); Text.Top := ScaleY(16);
    Text.Width := ScaleX(428); Text.AutoSize := False; Text.WordWrap := True;
    Text.Height := ScaleY(36);
    Text.Caption := CustomMessage('RunningText');
    Y := ScaleY(60);
    Y := AddRunningButton(CustomMessage('RunningNormal'),
      CustomMessage('RunningNormalHint'), Y, @RunningNormalClick);
    Y := AddRunningButton(CustomMessage('RunningForce'),
      CustomMessage('RunningForceHint'), Y, @RunningForceClick);
    Y := AddRunningButton(CustomMessage('RunningCancel'), '', Y,
      @RunningCancelClick);
    RunningForm.ShowModal;
  finally
    RunningForm.Free;
  end;
  if RunningChoice = 2 then
    KillApp;
  Result := RunningChoice <> 3;
end;

function InitializeSetup: Boolean;
begin
  Result := True;
  if AppRunning and not WizardSilent then
    Result := AskAboutRunningApp;
end;

{ The exe itself must be replaceable before any file is touched: zh.14
  installed around a locked CoWatch.exe and left the old build in place.
  Renaming it aside and back proves it is writable; if that fails the
  install stops here instead of half-installing. }
function ExeWritable: Boolean;
var
  Exe, Tmp: String;
begin
  Exe := ExpandConstant('{app}\CoWatch.exe');
  Tmp := Exe + '.zh16tmp';
  Result := True;
  if FileExists(Exe) then
  begin
    DeleteFile(Tmp);
    Result := RenameFile(Exe, Tmp);
    if Result then
      Result := RenameFile(Tmp, Exe);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Tries: Integer;
begin
  Result := '';
  if AppRunning then
  begin
    if WizardSilent then
      KillApp
    else
      Result := CustomMessage('StillRunning');
  end;
  if Result = '' then
  begin
    Tries := 0;
    while (not ExeWritable) and (Tries < 10) do
    begin
      Sleep(500);
      Tries := Tries + 1;
    end;
    if not ExeWritable then
      Result := CustomMessage('ExeLocked');
  end;
end;

{ --- the cleanup page --- }
procedure OpenDataDirClick(Sender: TObject);
var
  Code: Integer;
begin
  ForceDirectories(DataDir);
  Exec(ExpandConstant('{win}\explorer.exe'), DataDir, '', SW_SHOWNORMAL,
    ewNoWait, Code);
end;

function InstalledVersion: String;
begin
  if not RegQueryStringValue(HKCU,
      'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6E0C2B1A-5C7D-4F0E-9A3B-2D8C4F1E7A90}_is1',
      'DisplayVersion', Result) then
    Result := CustomMessage('NotInstalled');
end;

procedure AddCleanupBox(var Box: TNewCheckBox; Caption: String; Top: Integer;
  Danger: Boolean);
begin
  Box := TNewCheckBox.Create(CleanupPage);
  Box.Parent := CleanupPage.Surface;
  Box.Left := 0; Box.Top := Top;
  Box.Width := CleanupPage.SurfaceWidth;
  Box.Height := ScaleY(36);
  Box.Caption := Caption;
  Box.Checked := False;
  if Danger then
    Box.Font.Color := $0000C8;  { red, BGR }
end;

procedure InitializeWizard;
var
  Lab: TNewStaticText;
  Btn: TNewButton;
  Y: Integer;
begin
  CleanupPage := CreateCustomPage(wpSelectTasks, CustomMessage('CleanupTitle'),
    CustomMessage('CleanupText'));
  Y := 0;
  Lab := TNewStaticText.Create(CleanupPage);
  Lab.Parent := CleanupPage.Surface;
  Lab.Left := 0; Lab.Top := Y;
  Lab.Width := CleanupPage.SurfaceWidth; Lab.AutoSize := False;
  Lab.Caption := FmtMessage(CustomMessage('VersionLabel'), [InstalledVersion, '{#AppVersion}']);
  Y := Y + ScaleY(24);
  Lab := TNewStaticText.Create(CleanupPage);
  Lab.Parent := CleanupPage.Surface;
  Lab.Left := 0; Lab.Top := Y;
  Lab.Width := CleanupPage.SurfaceWidth - ScaleX(110); Lab.AutoSize := False;
  Lab.WordWrap := True; Lab.Height := ScaleY(30);
  Lab.Caption := FmtMessage(CustomMessage('DataDirLabel'), [DataDir]);
  Btn := TNewButton.Create(CleanupPage);
  Btn.Parent := CleanupPage.Surface;
  Btn.Left := CleanupPage.SurfaceWidth - ScaleX(100); Btn.Top := Y;
  Btn.Width := ScaleX(100); Btn.Height := ScaleY(26);
  Btn.Caption := CustomMessage('OpenDataDir');
  Btn.OnClick := @OpenDataDirClick;
  Y := Y + ScaleY(44);
  AddCleanupBox(CleanPlaybackBox, CustomMessage('CleanupPlayback'), Y, False);
  Y := Y + ScaleY(42);
  AddCleanupBox(CleanSubsBox, CustomMessage('CleanupSubs'), Y, False);
  Y := Y + ScaleY(42);
  AddCleanupBox(CleanResetBox, CustomMessage('CleanupReset'), Y, True);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = CleanupPage.ID) and CleanResetBox.Checked then
    Result := MsgBox(CustomMessage('ResetConfirm'), mbConfirmation,
      MB_YESNO or MB_DEFBUTTON2) = IDYES;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    DoCleanup(CleanPlaybackBox.Checked, CleanSubsBox.Checked,
      CleanResetBox.Checked);
end;

{ --- uninstall: the same three choices, all unticked by default --- }
var
  UnForm: TSetupForm;
  UnPlaybackBox, UnSubsBox, UnResetBox: TNewCheckBox;
  UnOK: Boolean;

procedure UnOKClick(Sender: TObject);
begin
  if UnResetBox.Checked and (MsgBox(CustomMessage('ResetConfirm'),
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES) then
    Exit;
  UnCleanPlayback := UnPlaybackBox.Checked;
  UnCleanSubs := UnSubsBox.Checked;
  UnCleanReset := UnResetBox.Checked;
  UnOK := True;
  UnForm.Close;
end;

procedure UnCancelClick(Sender: TObject);
begin
  UnOK := False;
  UnForm.Close;
end;

function AddUnBox(Caption: String; Top: Integer; Danger: Boolean): TNewCheckBox;
begin
  Result := TNewCheckBox.Create(UnForm);
  Result.Parent := UnForm;
  Result.Left := ScaleX(16); Result.Top := Top;
  Result.Width := ScaleX(428); Result.Height := ScaleY(36);
  Result.Caption := Caption;
  Result.Checked := False;
  if Danger then
    Result.Font.Color := $0000C8;
end;

function InitializeUninstall: Boolean;
var
  Text: TNewStaticText;
  Btn: TNewButton;
  Y: Integer;
begin
  Result := True;
  UnCleanPlayback := False; UnCleanSubs := False; UnCleanReset := False;
  if UninstallSilent then
    Exit;
  UnOK := False;
  UnForm := CreateCustomForm(460, 300, False, True);
  try
    UnForm.Caption := CustomMessage('UninstallCleanupTitle');
    Text := TNewStaticText.Create(UnForm);
    Text.Parent := UnForm;
    Text.Left := ScaleX(16); Text.Top := ScaleY(16);
    Text.Width := ScaleX(428); Text.AutoSize := False; Text.WordWrap := True;
    Text.Height := ScaleY(36);
    Text.Caption := CustomMessage('UninstallCleanupText');
    Y := ScaleY(60);
    UnPlaybackBox := AddUnBox(CustomMessage('CleanupPlayback'), Y, False);
    Y := Y + ScaleY(42);
    UnSubsBox := AddUnBox(CustomMessage('CleanupSubs'), Y, False);
    Y := Y + ScaleY(42);
    UnResetBox := AddUnBox(CustomMessage('CleanupReset'), Y, True);
    Y := Y + ScaleY(50);
    Btn := TNewButton.Create(UnForm);
    Btn.Parent := UnForm;
    Btn.Left := ScaleX(236); Btn.Top := Y;
    Btn.Width := ScaleX(100); Btn.Height := ScaleY(28);
    Btn.Caption := SetupMessage(msgButtonNext);
    Btn.OnClick := @UnOKClick;
    Btn := TNewButton.Create(UnForm);
    Btn.Parent := UnForm;
    Btn.Left := ScaleX(344); Btn.Top := Y;
    Btn.Width := ScaleX(100); Btn.Height := ScaleY(28);
    Btn.Caption := SetupMessage(msgButtonCancel);
    Btn.OnClick := @UnCancelClick;
    UnForm.ShowModal;
  finally
    UnForm.Free;
  end;
  Result := UnOK;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    DoCleanup(UnCleanPlayback, UnCleanSubs, UnCleanReset);
end;
