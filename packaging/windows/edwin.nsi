; The E.D.W.I.N. Protocol — Windows installer (NSIS). Built by packaging/build.sh (makensis runs on Linux too).
; Installs for the current user (no admin needed) into %LOCALAPPDATA%\Programs\The EDWIN Protocol, sets up Python
; and Edwin's libraries, and adds Start menu / desktop shortcuts and an uninstaller. Re-running it updates in place
; and keeps your data (settings, memories, passwords, voices).
; Two kinds of install, chosen on the "How will this PC use Edwin?" page:
;   Main Edwin  — the full assistant runs on this PC (the default).
;   Node        — this PC (e.g. a laptop) links to your main Edwin, which can then switch its VPN, launch its apps
;                 and sense your phones near it. The node starts at sign-in as administrator (one Windows prompt),
;                 because WireGuard needs that; its shortcut opens the main Edwin in its own app window.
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
!include "nsDialogs.nsh"
!include "WinMessages.nsh"

Var Mode            ; desktop | node
Var NodeServer
Var NodeToken
Var NodeName
Var NodeBle         ; yes | no
Var PrevMode
Var hRadioDesktop
Var hRadioNode
Var hServer
Var hToken
Var hName
Var hBle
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
!define MUI_PAGE_CUSTOMFUNCTION_SHOW FinishShow

!insertmacro MUI_PAGE_WELCOME
Page custom ModePage ModePageLeave
Page custom NodePage NodePageLeave
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ; remember the last choice, so re-running Setup to update a laptop keeps it a node
  ReadRegStr $PrevMode HKCU "Software\${APPKEY}" "Mode"
  StrCpy $Mode $PrevMode
  ${If} $Mode != "node"
    StrCpy $Mode "desktop"
  ${EndIf}
  ReadRegStr $NodeServer HKCU "Software\${APPKEY}" "NodeServer"
  ReadRegStr $NodeName HKCU "Software\${APPKEY}" "NodeName"
  ReadRegStr $NodeBle HKCU "Software\${APPKEY}" "NodeBle"
  ${If} $NodeName == ""
    StrCpy $NodeName "laptop"
  ${EndIf}
  ${If} $NodeBle == ""
    StrCpy $NodeBle "yes"
  ${EndIf}
FunctionEnd

Function ModePage
  !insertmacro MUI_HEADER_TEXT "How will this PC use Edwin?" "Choose the main Edwin, or link this PC to the one you already have."
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateRadioButton} 0 0 100% 12u "This is my main Edwin (recommended for your main computer)"
  Pop $hRadioDesktop
  ${NSD_CreateLabel} 12u 13u -12u 20u "The full assistant runs here: voice, the HUD, phone calls, memories and everything else."
  Pop $0
  ${NSD_CreateRadioButton} 0 40u 100% 12u "Link this PC to my main Edwin (node, e.g. a laptop)"
  Pop $hRadioNode
  ${NSD_CreateLabel} 12u 53u -12u 40u "Your main Edwin (on your desktop or server) can then switch this PC's VPN, launch its apps and games, and sense your phones near it. You talk to Edwin from this PC in his own window. You'll need the main Edwin's address and access token (there: Settings → Computers & VPN → Add a computer)."
  Pop $0
  ${If} $Mode == "node"
    ${NSD_Check} $hRadioNode
  ${Else}
    ${NSD_Check} $hRadioDesktop
  ${EndIf}
  nsDialogs::Show
FunctionEnd

Function ModePageLeave
  ${NSD_GetState} $hRadioNode $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $Mode "node"
  ${Else}
    StrCpy $Mode "desktop"
  ${EndIf}
FunctionEnd

Function NodePage
  ${If} $Mode != "node"
    Abort        ; skip this page for a main Edwin
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "Link to your main Edwin" "Where this PC finds Edwin, and what to call this PC."
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 0 100% 10u "Main Edwin's address (e.g. https://desktop.your-tailnet.ts.net or http://192.168.1.20:8750):"
  Pop $0
  ${NSD_CreateText} 0 11u 100% 12u "$NodeServer"
  Pop $hServer
  ${If} ${FileExists} "$PROFILE\.edwin\node-run.json"
    ${NSD_CreateLabel} 0 30u 100% 10u "Access token (leave empty to keep the one this PC already has):"
  ${Else}
    ${NSD_CreateLabel} 0 30u 100% 10u "Access token (main Edwin: Settings → Computers & VPN → Add a computer):"
  ${EndIf}
  Pop $0
  ${NSD_CreatePassword} 0 41u 100% 12u ""
  Pop $hToken
  ${NSD_CreateLabel} 0 60u 100% 10u "Name for this PC (you'll say it to Edwin, e.g. 'launch Discord on the laptop'):"
  Pop $0
  ${NSD_CreateText} 0 71u 50% 12u "$NodeName"
  Pop $hName
  ${NSD_CreateCheckbox} 0 92u 100% 12u "Scan Bluetooth for your phones from this PC"
  Pop $hBle
  ${If} $NodeBle == "yes"
    ${NSD_Check} $hBle
  ${EndIf}
  ${NSD_CreateLabel} 0 110u 100% 30u "Windows will ask once for administrator rights at the end, so the node can switch WireGuard tunnels. List your VPN profiles afterwards in .edwin\node.json in your user folder."
  Pop $0
  nsDialogs::Show
FunctionEnd

Function NodePageLeave
  ${NSD_GetText} $hServer $NodeServer
  ${NSD_GetText} $hToken $NodeToken
  ${NSD_GetText} $hName $NodeName
  ${NSD_GetState} $hBle $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $NodeBle "yes"
  ${Else}
    StrCpy $NodeBle "no"
  ${EndIf}
  ${If} $NodeServer == ""
    MessageBox MB_ICONEXCLAMATION|MB_OK "Enter your main Edwin's address."
    Abort
  ${EndIf}
  ${If} $NodeToken == ""
  ${AndIfNot} ${FileExists} "$PROFILE\.edwin\node-run.json"
    MessageBox MB_ICONEXCLAMATION|MB_OK "Enter the access token from your main Edwin (Settings → Computers & VPN → Add a computer)."
    Abort
  ${EndIf}
  ${If} $NodeName == ""
    MessageBox MB_ICONEXCLAMATION|MB_OK "Enter a name for this PC, e.g. laptop."
    Abort
  ${EndIf}
FunctionEnd

Function FinishShow
  ${If} $Mode == "node"
    SendMessage $mui.FinishPage.Run ${WM_SETTEXT} 0 "STR:Open Edwin now"
    ShowWindow $mui.FinishPage.ShowReadme ${SW_HIDE}   ; the node already starts at sign-in
  ${EndIf}
FunctionEnd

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
  ${If} $Mode == "node"
    ; the token goes to the script through the environment, never on a command line other programs can read
    System::Call 'Kernel32::SetEnvironmentVariable(t "EDWIN_NODE_TOKEN", t "$NodeToken") i'
    StrCpy $R0 `-Mode node -Server "$NodeServer" -NodeName "$NodeName" -Ble $NodeBle`
  ${Else}
    StrCpy $R0 "-Mode desktop"
  ${EndIf}
  ExecWait `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$INSTDIR\scripts\install.ps1" $R0 -Quiet -NoShortcuts` $0
  System::Call 'Kernel32::SetEnvironmentVariable(t "EDWIN_NODE_TOKEN", t "") i'
  StrCpy $NodeToken ""
  ${If} $0 == 3
    MessageBox MB_ICONEXCLAMATION|MB_OK "Edwin was installed, but this PC couldn't be linked to your main Edwin. Check the address and token, then run this installer again."
    Abort
  ${EndIf}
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
  ${If} $Mode == "node"
    ; a node has no HUD of its own: its shortcuts open the main Edwin in its own app window, like the desktop app
    nsExec::Exec `"$INSTDIR\.venv\Scripts\python.exe" -m edwin autostart off`
    Delete "$SMPROGRAMS\${APPNAME}.url"
    Delete "$DESKTOP\${APPNAME}.url"
    CreateShortcut "$SMPROGRAMS\${APPNAME}.lnk" "$INSTDIR\.venv\Scripts\pythonw.exe" "-m edwin window" "$INSTDIR\edwin\web\edwin.ico" 0 SW_SHOWNORMAL "" "Edwin, your personal AI assistant (on your main computer)"
    CreateShortcut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\.venv\Scripts\pythonw.exe" "-m edwin window" "$INSTDIR\edwin\web\edwin.ico" 0 SW_SHOWNORMAL "" "Edwin, your personal AI assistant (on your main computer)"
    WriteRegStr HKCU "Software\${APPKEY}" "NodeServer" "$NodeServer"
    WriteRegStr HKCU "Software\${APPKEY}" "NodeName" "$NodeName"
    WriteRegStr HKCU "Software\${APPKEY}" "NodeBle" "$NodeBle"
  ${Else}
    ${If} $PrevMode == "node"
      ; this PC used to be a node: stop it and remove its sign-in task
      nsExec::Exec `"$INSTDIR\.venv\Scripts\python.exe" -m edwin node-task off`
    ${EndIf}
    Delete "$SMPROGRAMS\${APPNAME}.url"
    Delete "$DESKTOP\${APPNAME}.url"
    CreateShortcut "$SMPROGRAMS\${APPNAME}.lnk" "$INSTDIR\.venv\Scripts\pythonw.exe" "-m edwin tray --open" "$INSTDIR\edwin\web\edwin.ico" 0 SW_SHOWNORMAL "" "Edwin, your personal AI assistant"
    CreateShortcut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\.venv\Scripts\pythonw.exe" "-m edwin tray --open" "$INSTDIR\edwin\web\edwin.ico" 0 SW_SHOWNORMAL "" "Edwin, your personal AI assistant"
  ${EndIf}
  WriteRegStr HKCU "Software\${APPKEY}" "Mode" "$Mode"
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
  ${If} $Mode == "node"
    Exec `"$INSTDIR\.venv\Scripts\pythonw.exe" -m edwin window`
  ${Else}
    Exec `"$INSTDIR\.venv\Scripts\pythonw.exe" -m edwin tray --open`
  ${EndIf}
FunctionEnd

Function AutoStart
  nsExec::Exec `"$INSTDIR\.venv\Scripts\python.exe" -m edwin autostart on`
FunctionEnd

Section "Uninstall"
  ${If} ${FileExists} "$INSTDIR\.venv\Scripts\python.exe"
    nsExec::Exec `"$INSTDIR\.venv\Scripts\python.exe" -m edwin autostart off`
    nsExec::Exec `"$INSTDIR\.venv\Scripts\python.exe" -m edwin node-task off`
    nsExec::Exec `"$INSTDIR\.venv\Scripts\python.exe" -m edwin stop`
  ${EndIf}
  Delete "$DESKTOP\${APPNAME}.url"
  Delete "$SMPROGRAMS\${APPNAME}.url"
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
