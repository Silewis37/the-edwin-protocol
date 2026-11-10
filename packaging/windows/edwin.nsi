; The E.D.W.I.N. Protocol — Windows installer (NSIS). Built by packaging/build.sh (makensis runs on Linux too).
; Installs for the current user (no admin needed) into %LOCALAPPDATA%\Programs\The EDWIN Protocol, sets up Python
; and Edwin's libraries, and adds Start menu / desktop shortcuts and an uninstaller. Re-running it updates in place
; and keeps your data (settings, memories, passwords, voices).
Unicode true
!ifndef VERSION
  !define VERSION "0.0.0"
!endif
!define APPNAME "The E.D.W.I.N. Protocol"
!define APPKEY "TheEDWINProtocol"
!define PAYLOAD "payload"

Name "${APPNAME}"
OutFile "${OUTFILE}"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\The EDWIN Protocol"
InstallDirRegKey HKCU "Software\${APPKEY}" "InstallDir"
SetCompressor /SOLID lzma
BrandingText "${APPNAME} ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APPNAME}"
VIAddVersionKey "FileDescription" "${APPNAME} installer"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "CompanyName" "Silewis37"
VIAddVersionKey "LegalCopyright" "Silewis37"

!include "MUI2.nsh"
!include "LogicLib.nsh"
!define MUI_ICON "${PAYLOAD}\edwin\web\edwin.ico"
!define MUI_UNICON "${PAYLOAD}\edwin\web\edwin.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Install ${APPNAME}"
!define MUI_WELCOMEPAGE_TEXT "This installs Edwin, your personal AI assistant, on this PC.$\r$\n$\r$\nIt needs an internet connection for a few minutes: it sets up Python (if you don't have it) and Edwin's voice and AI libraries. A window shows the progress.$\r$\n$\r$\nAlready installed? This updates it and keeps your settings, memories and passwords."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Open ${APPNAME} now"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchApp
!define MUI_FINISHPAGE_SHOWREADME
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Start Edwin when I sign in to Windows"
!define MUI_FINISHPAGE_SHOWREADME_NOTCHECKED
!define MUI_FINISHPAGE_SHOWREADME_FUNCTION AutoStart

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function StopEdwin
  ; close a running Edwin from this folder so its files can be replaced (Edwin's own "stop" command)
  ${If} ${FileExists} "$INSTDIR\.venv\Scripts\python.exe"
    nsExec::Exec `"$INSTDIR\.venv\Scripts\python.exe" -m edwin stop`
  ${EndIf}
FunctionEnd

Section "Install"
  Call StopEdwin
  SetOutPath "$INSTDIR"
  File /r "${PAYLOAD}\*.*"
  DetailPrint "Setting up Python and Edwin's libraries (a few minutes the first time)..."
  ; a visible window shows the progress; RemoteSigned runs this local script without lowering any other protection
  ExecWait `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$INSTDIR\scripts\install.ps1" -Mode desktop -Quiet -NoShortcuts` $0
  ${If} $0 == 2
    MessageBox MB_ICONINFORMATION|MB_OK "Edwin needs Python 3.12, and this PC can't install it automatically.$\r$\n$\r$\nThe Microsoft Store has opened on Python 3.12: click Get, then run this installer again."
    Abort
  ${EndIf}
  ${If} $0 != 0
  ${OrIfNot} ${FileExists} "$INSTDIR\.venv\Scripts\pythonw.exe"
    MessageBox MB_ICONEXCLAMATION|MB_OK "Edwin's setup didn't finish (code $0). Check your internet connection and run this installer again.$\r$\n$\r$\nDetails: $INSTDIR\data\logs"
    Abort
  ${EndIf}
  SetOutPath "$INSTDIR"
  Delete "$DESKTOP\Edwin.lnk"
  Delete "$SMPROGRAMS\Edwin.lnk"
  CreateShortcut "$SMPROGRAMS\${APPNAME}.lnk" "$INSTDIR\.venv\Scripts\pythonw.exe" "-m edwin tray --open" "$INSTDIR\edwin\web\edwin.ico" 0 SW_SHOWNORMAL "" "Edwin, your personal AI assistant"
  CreateShortcut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\.venv\Scripts\pythonw.exe" "-m edwin tray --open" "$INSTDIR\edwin\web\edwin.ico" 0 SW_SHOWNORMAL "" "Edwin, your personal AI assistant"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\${APPKEY}" "InstallDir" "$INSTDIR"
  !define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPKEY}"
  WriteRegStr HKCU "${UNKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${UNKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNKEY}" "Publisher" "Silewis37"
  WriteRegStr HKCU "${UNKEY}" "DisplayIcon" "$INSTDIR\edwin\web\edwin.ico"
  WriteRegStr HKCU "${UNKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${UNKEY}" "URLInfoAbout" "https://github.com/Silewis37/the-edwin-protocol"
  WriteRegDWORD HKCU "${UNKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNKEY}" "NoRepair" 1
SectionEnd

Function LaunchApp
  Exec `"$INSTDIR\.venv\Scripts\pythonw.exe" -m edwin tray --open`
FunctionEnd

Function AutoStart
  nsExec::Exec `"$INSTDIR\.venv\Scripts\python.exe" -m edwin autostart on`
FunctionEnd

Section "Uninstall"
  ${If} ${FileExists} "$INSTDIR\.venv\Scripts\python.exe"
    nsExec::Exec `"$INSTDIR\.venv\Scripts\python.exe" -m edwin autostart off`
    nsExec::Exec `"$INSTDIR\.venv\Scripts\python.exe" -m edwin stop`
  ${EndIf}
  Delete "$DESKTOP\${APPNAME}.lnk"
  Delete "$SMPROGRAMS\${APPNAME}.lnk"
  Delete "$DESKTOP\Edwin.lnk"
  Delete "$SMPROGRAMS\Edwin.lnk"
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Also delete Edwin's data on this PC (settings, memories, contacts, passwords, voiceprints)?$\r$\n$\r$\nChoose No to keep it for a later reinstall." IDYES wipe
    ; keep data\ and remove everything else
    FindFirst $0 $1 "$INSTDIR\*.*"
    loop:
      StrCmp $1 "" done
      StrCmp $1 "." next
      StrCmp $1 ".." next
      StrCmp $1 "data" next
      IfFileExists "$INSTDIR\$1\*.*" 0 +3
        RMDir /r "$INSTDIR\$1"
        Goto next
      Delete "$INSTDIR\$1"
    next:
      FindNext $0 $1
      Goto loop
    done:
    FindClose $0
    Goto finish
  wipe:
    RMDir /r "$INSTDIR"
  finish:
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPKEY}"
  DeleteRegKey HKCU "Software\${APPKEY}"
SectionEnd
