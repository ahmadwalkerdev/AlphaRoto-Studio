@echo off
setlocal
cd /d "%~dp0"
rem Argumen 1 (opsional): folder venv, mis. .venv-gpu
rem Environment opsional: ALPHAROTO_UPDATE_BASE_URL untuk update.json
rem Installer utama sejak v1.3.0 adalah NSIS (pola Sky).
set "VENV=%~1"
if "%VENV%"=="" (
  if exist ".venv-gpu\Scripts\python.exe" (set "VENV=.venv-gpu") else (set "VENV=.venv")
)
if not exist "%VENV%\Scripts\python.exe" (
  echo Python venv tidak ditemukan: %VENV%
  echo Jalankan build_windows.bat dulu.
  exit /b 1
)
if not exist "dist\AlphaRotoStudio\AlphaRotoStudio.exe" (
  echo Payload onedir belum ada: dist\AlphaRotoStudio\AlphaRotoStudio.exe
  echo Jalankan build_windows.bat dulu.
  exit /b 1
)
if not exist "dist\AlphaRotoStudio\AlphaMovPlayer.exe" (
  echo Payload onedir tidak lengkap: AlphaMovPlayer.exe tidak ada.
  echo Jalankan build_windows.bat lagi.
  exit /b 1
)
if not exist "dist\AlphaRotoStudio\_internal" (
  echo Payload onedir tidak lengkap: folder _internal tidak ada.
  echo Jalankan build_windows.bat lagi.
  exit /b 1
)

for /f "delims=" %%V in ('"%VENV%\Scripts\python.exe" -c "from alpha_roto import __version__; print(__version__)"') do set "APP_VERSION=%%V"
echo === AlphaRoto Studio %APP_VERSION% - Build Installer NSIS ===

call :cari_makensis
if defined MAKENSIS goto :compile

echo NSIS belum terpasang; makensis yang membungkus payload onedir menjadi Setup.exe.
where winget >nul 2>nul
if errorlevel 1 (
  echo winget tidak tersedia. Pasang NSIS 3 dari https://nsis.sourceforge.io/Download
  echo lalu jalankan build_installer.bat lagi. Payload onedir tetap jadi.
  exit /b 2
)
set /p PASANG="Pasang NSIS sekarang lewat winget? [Y/N]: "
if /I not "%PASANG%"=="Y" (
  echo Installer dilewati. Payload onedir di dist\AlphaRotoStudio\ tetap jadi.
  exit /b 2
)
winget install --id NSIS.NSIS -e --accept-package-agreements --accept-source-agreements
call :cari_makensis
if not defined MAKENSIS (
  echo NSIS terpasang tetapi makensis.exe belum ditemukan.
  echo Tutup dan buka lagi jendela ini, lalu jalankan build_installer.bat.
  echo Payload onedir tetap jadi.
  exit /b 2
)

:compile
if not exist "dist-installer" mkdir "dist-installer"
for /f "delims=" %%K in ('"%VENV%\Scripts\python.exe" -c "from pathlib import Path; print(max(1, sum(p.stat().st_size for p in Path('dist/AlphaRotoStudio').rglob('*') if p.is_file()) // 1024))"') do set "ESTIMATED_SIZE_KB=%%K"
set "INSTALLER=dist-installer\AlphaRotoStudio-Setup-%APP_VERSION%.exe"
echo Mengompilasi installer NSIS dengan %MAKENSIS% ...
"%MAKENSIS%" /V2 "/DAPP_VERSION=%APP_VERSION%" "/DPAYLOAD_DIR=%CD%\dist\AlphaRotoStudio" "/DSOURCE_DIR=%CD%" "/DOUTPUT_FILE=%CD%\%INSTALLER%" "/DESTIMATED_SIZE_KB=%ESTIMATED_SIZE_KB%" "installer\AlphaRotoStudio.nsi" || exit /b 1

if not exist "%INSTALLER%" (
  echo Installer tidak ditemukan sesudah compile: %INSTALLER%
  exit /b 1
)
"%VENV%\Scripts\python.exe" tools\make_update_manifest.py --installer "%INSTALLER%" --version %APP_VERSION% --base-url "%ALPHAROTO_UPDATE_BASE_URL%" --notes "AlphaRoto Studio %APP_VERSION%" --output "dist-installer\update.json" || exit /b 1

echo.
echo === INSTALLER NSIS SELESAI ===
echo Installer : %CD%\%INSTALLER%
echo Manifest  : %CD%\dist-installer\update.json
echo Sekali instal langsung terpasang per-user tanpa admin ke
echo %%LOCALAPPDATA%%\Programs\AlphaRoto Studio - bukan portable.
exit /b 0

:cari_makensis
set "MAKENSIS="
if exist "%ProgramFiles(x86)%\NSIS\makensis.exe" set "MAKENSIS=%ProgramFiles(x86)%\NSIS\makensis.exe"
if not defined MAKENSIS if exist "%ProgramFiles%\NSIS\makensis.exe" set "MAKENSIS=%ProgramFiles%\NSIS\makensis.exe"
if not defined MAKENSIS if exist "%LOCALAPPDATA%\Programs\NSIS\makensis.exe" set "MAKENSIS=%LOCALAPPDATA%\Programs\NSIS\makensis.exe"
if not defined MAKENSIS (
  for /f "delims=" %%I in ('where makensis.exe 2^>nul') do if not defined MAKENSIS set "MAKENSIS=%%I"
)
exit /b 0
