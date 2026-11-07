; Scan2CAD Studio v1.0 — NSIS Setup Script (§37)
Unicode True

!define PRODUCT_NAME "Scan2CAD Studio"
!define PRODUCT_VERSION "1.0.0"
!define PRODUCT_PUBLISHER "Scan2CAD Studio Team"
!define PRODUCT_WEB_SITE "https://github.com/scan2cad/studio"
!define PRODUCT_DIR_REGKEY "Software\Microsoft\Windows\CurrentVersion\App Paths\Scan2CAD_Studio.exe"
!define PRODUCT_UNINST_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${PRODUCT_NAME}"

SetCompressor /SOLID lzma
RequestExecutionLevel admin

InstallDir "$PROGRAMFILES64\Scan2CAD Studio"
InstallDirRegKey HKLM "${PRODUCT_DIR_REGKEY}" ""

Name "${PRODUCT_NAME} ${PRODUCT_VERSION}"
OutFile "..\..\src-tauri\target\release\bundle\nsis\Scan2CAD_Studio_Setup.exe"

Section "MainSection" SEC01
  SetOutPath "$INSTDIR"
  SetOverwrite ifnewer

  ; Program files and frozen runtime
  File /r "..\..\dist\windows\Scan2CAD_Studio\*.*"
  
  ; Web UI assets
  SetOutPath "$INSTDIR\web"
  File /r "..\..\web\*.*"

  ; Create shortcuts
  SetOutPath "$INSTDIR"
  CreateDirectory "$SMPROGRAMS\Scan2CAD Studio"
  CreateShortCut "$SMPROGRAMS\Scan2CAD Studio\Scan2CAD Studio.lnk" "$INSTDIR\Scan2CAD_Studio.exe"
  CreateShortCut "$SMPROGRAMS\Scan2CAD Studio\Uninstall.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortCut "$DESKTOP\Scan2CAD Studio.lnk" "$INSTDIR\Scan2CAD_Studio.exe"
SectionEnd

Section -Post
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "${PRODUCT_DIR_REGKEY}" "" "$INSTDIR\Scan2CAD_Studio.exe"
  WriteRegStr HKLM "${PRODUCT_UNINST_KEY}" "DisplayName" "$(^Name)"
  WriteRegStr HKLM "${PRODUCT_UNINST_KEY}" "UninstallString" "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "${PRODUCT_UNINST_KEY}" "DisplayIcon" "$INSTDIR\Scan2CAD_Studio.exe"
  WriteRegStr HKLM "${PRODUCT_UNINST_KEY}" "DisplayVersion" "${PRODUCT_VERSION}"
  WriteRegStr HKLM "${PRODUCT_UNINST_KEY}" "Publisher" "${PRODUCT_PUBLISHER}"
SectionEnd

Section Uninstall
  Delete "$DESKTOP\Scan2CAD Studio.lnk"
  Delete "$SMPROGRAMS\Scan2CAD Studio\Scan2CAD Studio.lnk"
  Delete "$SMPROGRAMS\Scan2CAD Studio\Uninstall.lnk"
  RMDir "$SMPROGRAMS\Scan2CAD Studio"

  RMDir /r "$INSTDIR\web"
  RMDir /r "$INSTDIR\_internal"
  Delete "$INSTDIR\*.*"
  RMDir "$INSTDIR"

  DeleteRegKey HKLM "${PRODUCT_UNINST_KEY}"
  DeleteRegKey HKLM "${PRODUCT_DIR_REGKEY}"
  SetAutoClose true
SectionEnd
