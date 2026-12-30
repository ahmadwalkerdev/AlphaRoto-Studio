; AlphaRoto Studio - installer Windows per-user (NSIS 3, MUI2)
;
; Pola yang sama dengan Kantor AI Desktop buatan Sky:
;   payload PyInstaller ONEDIR (dist\AlphaRotoStudio\) dibungkus NSIS menjadi
;   satu Setup.exe; sekali instal langsung terpasang, bukan portable.
;   Instal per-user tanpa admin ke %LOCALAPPDATA%\Programs\AlphaRoto Studio.
;   Data pengguna di %LOCALAPPDATA%\AlphaRotoStudio (preset, model AI,
;   update_config.json, unduhan update) TIDAK disentuh installer/uninstaller.
;
; Build lewat build_installer.bat, atau manual:
;   makensis /DAPP_VERSION=1.3.2 installer\AlphaRotoStudio.nsi
; Define opsional: PAYLOAD_DIR, SOURCE_DIR, OUTPUT_FILE, ESTIMATED_SIZE_KB.
; Update senyap dari aplikasi:  AlphaRotoStudio-Setup-<versi>.exe /S /RESTARTAPP=1

Unicode True
ManifestDPIAware True
ManifestSupportedOS Win10

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "Sections.nsh"
!include "FileFunc.nsh"
!include "WordFunc.nsh"

!ifndef APP_VERSION
  !define APP_VERSION "1.3.2"
!endif
!ifndef PAYLOAD_DIR
  !define PAYLOAD_DIR "..\dist\AlphaRotoStudio"
!endif
!ifndef SOURCE_DIR
  !define SOURCE_DIR ".."
!endif
!ifndef OUTPUT_FILE
  !define OUTPUT_FILE "..\dist-installer\AlphaRotoStudio-Setup-${APP_VERSION}.exe"
!endif

!define APP_NAME "AlphaRoto Studio"
!define APP_PUBLISHER "Ahmad Walker"
!define APP_EXE "AlphaRotoStudio.exe"
!define PLAYER_EXE "AlphaMovPlayer.exe"
!define REG_APP "Software\AlphaRotoStudio"
!define REG_UNINSTALL "Software\Microsoft\Windows\CurrentVersion\Uninstall\AlphaRotoStudio"

Name "${APP_NAME} ${APP_VERSION}"
Caption "${APP_NAME} ${APP_VERSION} Setup"
OutFile "${OUTPUT_FILE}"
InstallDir "$LOCALAPPDATA\Programs\${APP_NAME}"
InstallDirRegKey HKCU "${REG_APP}" "InstallLocation"
RequestExecutionLevel user
; Non-solid: payload CUDA >1,5 GB membuat makensis 32-bit gagal mmap
; datablock SOLID raksasa (Internal compiler error #12345). LZMA per-file
; tetap mengompresi tiap DLL tanpa satu datablock gabungan.
SetCompressor lzma
SetCompressorDictSize 32
ShowInstDetails show
ShowUnInstDetails show
BrandingText "${APP_NAME} ${APP_VERSION}"

VIProductVersion "${APP_VERSION}.0"
VIAddVersionKey "ProductName" "${APP_NAME}"
VIAddVersionKey "CompanyName" "${APP_PUBLISHER}"
VIAddVersionKey "FileDescription" "${APP_NAME} Setup"
VIAddVersionKey "FileVersion" "${APP_VERSION}.0"
VIAddVersionKey "ProductVersion" "${APP_VERSION}.0"
VIAddVersionKey "LegalCopyright" "${APP_PUBLISHER}"

Var RestartApp
Var InstalledVersion

!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\${APP_EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "$(RunAppText)"
!define MUI_LANGDLL_REGISTRY_ROOT "HKCU"
!define MUI_LANGDLL_REGISTRY_KEY "${REG_APP}"
!define MUI_LANGDLL_REGISTRY_VALUENAME "InstallerLanguage"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Indonesian"
!insertmacro MUI_LANGUAGE "English"

LangString RunAppText ${LANG_INDONESIAN} "Jalankan ${APP_NAME} sekarang"
LangString RunAppText ${LANG_ENGLISH} "Run ${APP_NAME} now"
LangString SecMainText ${LANG_INDONESIAN} "${APP_NAME} + Alpha MOV Player (wajib)"
LangString SecMainText ${LANG_ENGLISH} "${APP_NAME} + Alpha MOV Player (required)"
LangString SecDesktopText ${LANG_INDONESIAN} "Shortcut Desktop"
LangString SecDesktopText ${LANG_ENGLISH} "Desktop shortcuts"
LangString DescMainText ${LANG_INDONESIAN} "Memasang aplikasi utama dan Alpha MOV Player dari satu payload onedir yang sama, plus shortcut Start Menu dan uninstaller."
LangString DescMainText ${LANG_ENGLISH} "Installs the main application and Alpha MOV Player from one shared onedir payload, plus Start Menu shortcuts and the uninstaller."
LangString DescDesktopText ${LANG_INDONESIAN} "Membuat shortcut AlphaRoto Studio dan Alpha MOV Player di Desktop pengguna saat ini."
LangString DescDesktopText ${LANG_ENGLISH} "Creates AlphaRoto Studio and Alpha MOV Player shortcuts on the current user's Desktop."
LangString DowngradeSilentText ${LANG_INDONESIAN} "Downgrade senyap ditolak: versi terpasang $InstalledVersion lebih baru dari ${APP_VERSION}."
LangString DowngradeSilentText ${LANG_ENGLISH} "Silent downgrade refused: installed version $InstalledVersion is newer than ${APP_VERSION}."
LangString DowngradeAskText ${LANG_INDONESIAN} "Versi terpasang ($InstalledVersion) lebih baru dari installer ini (${APP_VERSION}). Tetap pasang versi lama?"
LangString DowngradeAskText ${LANG_ENGLISH} "The installed version ($InstalledVersion) is newer than this installer (${APP_VERSION}). Install the older version anyway?"
LangString CloseAppsText ${LANG_INDONESIAN} "AlphaRoto Studio / Alpha MOV Player masih berjalan dan mengunci file program. Tutup kedua aplikasi, lalu klik Retry."
LangString CloseAppsText ${LANG_ENGLISH} "AlphaRoto Studio / Alpha MOV Player is still running and locking program files. Close both applications, then click Retry."
LangString CloseAppsFailedText ${LANG_INDONESIAN} "Aplikasi lama tidak bisa ditutup otomatis. Tutup AlphaRoto Studio / Alpha MOV Player manual, lalu jalankan installer lagi."
LangString CloseAppsFailedText ${LANG_ENGLISH} "The running application could not be closed automatically. Close AlphaRoto Studio / Alpha MOV Player manually, then run the installer again."

; ---------------------------------------------------------------------------
; Cek proses berjalan lewat tasklist (plugin nsExec bawaan NSIS).
; $R0 = 1 bila salah satu exe aplikasi masih berjalan.
Function CheckAppsRunning
  StrCpy $R0 0
  nsExec::ExecToStack 'cmd /C tasklist /FI "IMAGENAME eq ${APP_EXE}" | find /I "${APP_EXE}"'
  Pop $R1
  Pop $R2
  ${If} $R1 == 0
    StrCpy $R0 1
  ${EndIf}
  nsExec::ExecToStack 'cmd /C tasklist /FI "IMAGENAME eq ${PLAYER_EXE}" | find /I "${PLAYER_EXE}"'
  Pop $R1
  Pop $R2
  ${If} $R1 == 0
    StrCpy $R0 1
  ${EndIf}
FunctionEnd

; Instal interaktif: minta pengguna menutup aplikasi.
; Instal senyap (update): tunggu aplikasi keluar sendiri sampai ~10 detik,
; baru paksa tutup proses lama agar file program bisa ditimpa.
Function EnsureAppsClosed
  StrCpy $R3 0
  loop:
    Call CheckAppsRunning
    ${If} $R0 == 0
      Return
    ${EndIf}
    ${If} ${Silent}
      IntOp $R3 $R3 + 1
      ${If} $R3 <= 20
        Sleep 500
        Goto loop
      ${EndIf}
      nsExec::ExecToLog 'taskkill /IM ${APP_EXE} /T /F'
      Pop $R1
      nsExec::ExecToLog 'taskkill /IM ${PLAYER_EXE} /T /F'
      Pop $R1
      Sleep 1000
      Call CheckAppsRunning
      ${If} $R0 != 0
        DetailPrint "$(CloseAppsFailedText)"
        SetErrorLevel 2
        Abort
      ${EndIf}
      Return
    ${Else}
      MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(CloseAppsText)" IDRETRY loop
      Abort
    ${EndIf}
FunctionEnd

Section "$(SecMainText)" SEC_MAIN
  SectionIn RO
  Call EnsureAppsClosed

  ; Bersihkan payload program lama (hanya folder program, bukan data
  ; pengguna) agar DLL usang dari versi sebelumnya tidak tertinggal.
  ${If} ${FileExists} "$INSTDIR\${APP_EXE}"
  ${AndIf} ${FileExists} "$INSTDIR\Uninstall.exe"
    RMDir /r "$INSTDIR\_internal"
    Delete "$INSTDIR\${APP_EXE}"
    Delete "$INSTDIR\${PLAYER_EXE}"
    Delete "$INSTDIR\README.md"
    Delete "$INSTDIR\NOTICE.md"
    Delete "$INSTDIR\Uninstall.exe"
  ${EndIf}

  SetOutPath "$INSTDIR"
  File /r "${PAYLOAD_DIR}\*.*"
  File "${SOURCE_DIR}\README.md"
  File "${SOURCE_DIR}\NOTICE.md"
  WriteUninstaller "$INSTDIR\Uninstall.exe"

  WriteRegStr HKCU "${REG_APP}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${REG_APP}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "${REG_UNINSTALL}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU "${REG_UNINSTALL}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "${REG_UNINSTALL}" "Publisher" "${APP_PUBLISHER}"
  WriteRegStr HKCU "${REG_UNINSTALL}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${REG_UNINSTALL}" "DisplayIcon" "$INSTDIR\${APP_EXE},0"
  WriteRegStr HKCU "${REG_UNINSTALL}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${REG_UNINSTALL}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${REG_UNINSTALL}" "NoModify" 1
  WriteRegDWORD HKCU "${REG_UNINSTALL}" "NoRepair" 1
  !ifdef ESTIMATED_SIZE_KB
    WriteRegDWORD HKCU "${REG_UNINSTALL}" "EstimatedSize" ${ESTIMATED_SIZE_KB}
  !endif

  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\Alpha MOV Player.lnk" "$INSTDIR\${PLAYER_EXE}" "" "$INSTDIR\${PLAYER_EXE}" 0
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\Uninstall ${APP_NAME}.lnk" "$INSTDIR\Uninstall.exe" "" "$INSTDIR\Uninstall.exe" 0
SectionEnd

Section "$(SecDesktopText)" SEC_DESKTOP
  CreateShortcut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0
  CreateShortcut "$DESKTOP\Alpha MOV Player.lnk" "$INSTDIR\${PLAYER_EXE}" "" "$INSTDIR\${PLAYER_EXE}" 0
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC_MAIN} "$(DescMainText)"
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC_DESKTOP} "$(DescDesktopText)"
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Function .onInit
  SetShellVarContext current
  StrCpy $RestartApp "0"
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/RESTARTAPP=" $R1
  ${IfNot} ${Errors}
    StrCpy $RestartApp $R1
  ${EndIf}

  ; Tolak downgrade pada instal senyap; interaktif tetap tanya dulu.
  ReadRegStr $InstalledVersion HKCU "${REG_UNINSTALL}" "DisplayVersion"
  ${If} $InstalledVersion != ""
    ${VersionCompare} $InstalledVersion "${APP_VERSION}" $R0
    ${If} $R0 == 1
      ${If} ${Silent}
        DetailPrint "$(DowngradeSilentText)"
        SetErrorLevel 3
        Abort
      ${Else}
        MessageBox MB_YESNO|MB_ICONEXCLAMATION "$(DowngradeAskText)" IDYES downgrade_ok
        Abort
        downgrade_ok:
      ${EndIf}
    ${EndIf}
    ; Shortcut Desktop selalu dipastikan ada pada instal dan update,
    ; termasuk update senyap dari dalam aplikasi.
  ${EndIf}

  ${IfNot} ${Silent}
    !insertmacro MUI_LANGDLL_DISPLAY
  ${EndIf}
FunctionEnd

Function .onInstSuccess
  ; Update dari dalam aplikasi: buka lagi sesudah instal senyap selesai.
  ${If} ${Silent}
  ${AndIf} $RestartApp == "1"
    Exec '"$INSTDIR\${APP_EXE}"'
  ${EndIf}
FunctionEnd


; ---------------------------------------------------------------------------
Function un.CheckAppsRunning
  StrCpy $R0 0
  nsExec::ExecToStack 'cmd /C tasklist /FI "IMAGENAME eq ${APP_EXE}" | find /I "${APP_EXE}"'
  Pop $R1
  Pop $R2
  ${If} $R1 == 0
    StrCpy $R0 1
  ${EndIf}
  nsExec::ExecToStack 'cmd /C tasklist /FI "IMAGENAME eq ${PLAYER_EXE}" | find /I "${PLAYER_EXE}"'
  Pop $R1
  Pop $R2
  ${If} $R1 == 0
    StrCpy $R0 1
  ${EndIf}
FunctionEnd

Function un.onInit
  SetShellVarContext current
  loop:
    Call un.CheckAppsRunning
    ${If} $R0 == 0
      Return
    ${EndIf}
    ${If} ${Silent}
      nsExec::ExecToLog 'taskkill /IM ${APP_EXE} /T /F'
      Pop $R1
      nsExec::ExecToLog 'taskkill /IM ${PLAYER_EXE} /T /F'
      Pop $R1
      Sleep 1000
      Call un.CheckAppsRunning
      ${If} $R0 != 0
        Abort
      ${EndIf}
      Return
    ${Else}
      MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(CloseAppsText)" IDRETRY loop
      Abort
    ${EndIf}
FunctionEnd

Section "Uninstall"
  ; Pengaman: hanya hapus rekursif folder yang terbukti folder program kita.
  ${IfNot} ${FileExists} "$INSTDIR\${APP_EXE}"
  ${OrIfNot} ${FileExists} "$INSTDIR\_internal\*.*"
    MessageBox MB_OK|MB_ICONSTOP "Folder instalasi tidak dikenali: $INSTDIR$\nUninstall dibatalkan agar tidak menghapus folder yang salah."
    Abort
  ${EndIf}

  Delete "$DESKTOP\${APP_NAME}.lnk"
  Delete "$DESKTOP\Alpha MOV Player.lnk"
  Delete "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk"
  Delete "$SMPROGRAMS\${APP_NAME}\Alpha MOV Player.lnk"
  Delete "$SMPROGRAMS\${APP_NAME}\Uninstall ${APP_NAME}.lnk"
  RMDir "$SMPROGRAMS\${APP_NAME}"

  ; Hanya folder program. Data di %LOCALAPPDATA%\AlphaRotoStudio
  ; (preset/model/update_config) sengaja dipertahankan.
  RMDir /r "$INSTDIR"
  DeleteRegKey HKCU "${REG_UNINSTALL}"
  DeleteRegKey HKCU "${REG_APP}"
SectionEnd
