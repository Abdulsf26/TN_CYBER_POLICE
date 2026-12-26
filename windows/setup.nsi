; CYBER PATROL Setup.exe for Windows 10 and 11, 64 bit. Built by windows/build.py. Installs for the present user, no administrator needed.
Target amd64-unicode
ManifestDPIAware true
SetCompressor /SOLID lzma
!include MUI2.nsh
!include x64.nsh
!include WinVer.nsh
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\CyberPatrol"
Name "CYBER PATROL"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\CyberPatrol"
InstallDirRegKey HKCU "${KEY}" "InstallLocation"
RequestExecutionLevel user
BrandingText "CYBER PATROL"
VIProductVersion "${VERSION}.0"
VIAddVersionKey ProductName "CYBER PATROL"
VIAddVersionKey FileDescription "CYBER PATROL SETUP"
VIAddVersionKey FileVersion "${VERSION}"
VIAddVersionKey LegalCopyright "Tamil Nadu Police, Cyber Crime Wing"
!define MUI_ICON "${STAGE}\app\app\defaults\app.ico"
!define MUI_UNICON "${STAGE}\app\app\defaults\app.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "${STAGE}\side.bmp"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "CYBER PATROL"
!define MUI_WELCOMEPAGE_TEXT "Setup copies the app and its own Python.$\r$\n$\r$\nThen it downloads the browser and the text reader: keep the internet on and 3 GB free.$\r$\n$\r$\nPress Next."
!define MUI_FINISHPAGE_TITLE "FILES COPIED"
!define MUI_FINISHPAGE_TEXT "Next step: the parts from the internet. After that the control panel opens and shows the link of the app."
!define MUI_FINISHPAGE_RUN "$INSTDIR\python\pythonw.exe"
!define MUI_FINISHPAGE_RUN_PARAMETERS "$\"$INSTDIR\control.py$\" --start"
!define MUI_FINISHPAGE_RUN_TEXT "Continue"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "CYBER PATROL needs 64 bit Windows." /SD IDOK
    Abort
  ${EndIf}
  ${IfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "CYBER PATROL needs Windows 10 or 11." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Section
  SetOutPath "$INSTDIR"
  IfFileExists "$INSTDIR\python\python.exe" 0 fresh        ; update: stop the running app, keep data and downloaded parts
    IfFileExists "$INSTDIR\control.py" 0 fresh
      nsExec::Exec '"$INSTDIR\python\pythonw.exe" "$INSTDIR\control.py" --stop'
      Pop $0
      RMDir /r "$INSTDIR\app"
      RMDir /r "$INSTDIR\web"
  fresh:
  File /r "${STAGE}\app\*.*"
  SetOutPath "$INSTDIR\python"
  File /r "${STAGE}\python\*.*"
  SetOutPath "$INSTDIR"
  CreateDirectory "$SMPROGRAMS\CYBER PATROL"
  CreateShortcut "$SMPROGRAMS\CYBER PATROL\CYBER PATROL.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\control.py" --start' "$INSTDIR\app\defaults\app.ico"
  CreateShortcut "$SMPROGRAMS\CYBER PATROL\Remove CYBER PATROL.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\CYBER PATROL.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\control.py" --start' "$INSTDIR\app\defaults\app.ico"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${KEY}" "DisplayName" "CYBER PATROL"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\app\defaults\app.ico"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
SectionEnd

Section Uninstall
  nsExec::Exec '"$INSTDIR\python\pythonw.exe" "$INSTDIR\control.py" --stop'
  Pop $0
  SetOutPath "$TEMP"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\.venv"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\web"
  RMDir /r "$INSTDIR\demo"
  RMDir /r "$INSTDIR\windows"
  RMDir /r "$INSTDIR\__pycache__"
  Delete "$INSTDIR\*.py"
  Delete "$INSTDIR\*.bat"
  Delete "$INSTDIR\*.txt"
  Delete "$INSTDIR\*.md"
  Delete "$INSTDIR\Uninstall.exe"
  Delete "$DESKTOP\CYBER PATROL.lnk"
  RMDir /r "$SMPROGRAMS\CYBER PATROL"
  DeleteRegKey HKCU "${KEY}"
  ; cases and evidence stay unless a person says otherwise
  MessageBox MB_YESNO|MB_ICONEXCLAMATION|MB_DEFBUTTON2 "DELETE ALL CASES AND EVIDENCE TOO?$\r$\n$\r$\n$INSTDIR\data" /SD IDNO IDNO keep
    RMDir /r "$INSTDIR\data"
  keep:
  RMDir "$INSTDIR"
SectionEnd
