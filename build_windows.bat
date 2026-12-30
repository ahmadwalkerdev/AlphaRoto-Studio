@echo off
setlocal
cd /d "%~dp0"
echo === AlphaRoto Studio - Build Windows onedir + installer NSIS ===
echo.
rem --- Preflight: aplikasi yang masih berjalan mengunci payload onedir ---
:cek_app_berjalan
tasklist /FI "IMAGENAME eq AlphaRotoStudio.exe" 2>nul | find /I "AlphaRotoStudio.exe" >nul
if not errorlevel 1 (
  echo AlphaRotoStudio.exe masih berjalan dan mengunci dist\AlphaRotoStudio\.
  echo Tutup jendela AlphaRoto Studio, lalu tekan tombol apa saja untuk cek lagi.
  pause >nul
  goto :cek_app_berjalan
)
:cek_player_berjalan
tasklist /FI "IMAGENAME eq AlphaMovPlayer.exe" 2>nul | find /I "AlphaMovPlayer.exe" >nul
if not errorlevel 1 (
  echo AlphaMovPlayer.exe masih berjalan dan mengunci dist\AlphaRotoStudio\.
  echo Tutup jendela Alpha MOV Player, lalu tekan tombol apa saja untuk cek lagi.
  pause >nul
  goto :cek_player_berjalan
)
call :siapkan_payload || goto :gagal

echo Pilih varian:
echo   [1] CPU saja (onnxruntime)
echo   [2] NVIDIA CUDA (onnxruntime-gpu, untuk RTX)
set /p PILIH="Pilihan [1/2]: "

if "%PILIH%"=="2" (
  set REQ=requirements-gpu.txt
  set VENV=.venv-gpu
) else (
  set REQ=requirements.txt
  set VENV=.venv
)

where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)

if not exist "%VENV%\Scripts\python.exe" (
  echo Membuat venv %VENV% ...
  %PY% -m venv "%VENV%" || goto :gagal
)
echo Menginstal dependensi dari %REQ% ...
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip || goto :gagal
"%VENV%\Scripts\python.exe" -m pip install -r "%REQ%" "pyinstaller>=6,<7" || goto :gagal

echo Membangun payload onedir dist\AlphaRotoStudio\ ...
echo   AlphaRotoStudio.exe + AlphaMovPlayer.exe berbagi folder _internal.
"%VENV%\Scripts\python.exe" -m PyInstaller --clean --noconfirm AlphaRotoStudio.spec || goto :gagal

if not exist "dist\AlphaRotoStudio\AlphaRotoStudio.exe" (
  echo Payload tidak lengkap: dist\AlphaRotoStudio\AlphaRotoStudio.exe tidak ada.
  goto :gagal
)
if not exist "dist\AlphaRotoStudio\AlphaMovPlayer.exe" (
  echo Payload tidak lengkap: dist\AlphaRotoStudio\AlphaMovPlayer.exe tidak ada.
  goto :gagal
)
if not exist "dist\AlphaRotoStudio\_internal" (
  echo Payload tidak lengkap: folder dist\AlphaRotoStudio\_internal tidak ada.
  goto :gagal
)

echo.
echo Membangun installer NSIS...
call build_installer.bat %VENV%
if errorlevel 2 (
  echo PERINGATAN: installer dilewati; payload onedir di dist\AlphaRotoStudio\ tetap jadi.
) else if errorlevel 1 (
  goto :gagal
)
echo.
echo === SELESAI ===
echo Payload onedir : %CD%\dist\AlphaRotoStudio\
echo Exe utama      : %CD%\dist\AlphaRotoStudio\AlphaRotoStudio.exe
echo Exe player     : %CD%\dist\AlphaRotoStudio\AlphaMovPlayer.exe
echo Installer NSIS : %CD%\dist-installer\AlphaRotoStudio-Setup-*.exe
echo Manifest update: %CD%\dist-installer\update.json
echo Sekali instal Setup.exe langsung terpasang per-user, bukan portable.
echo Model RVM diunduh dari dalam aplikasi (panel Model AI), tidak ikut payload.
pause
exit /b 0

:gagal
echo.
echo BUILD GAGAL. Baca pesan error di atas; jangan abaikan.
pause
exit /b 1

:siapkan_payload
rem Hapus payload lama lebih dulu dengan retry: Windows Defender/antivirus
rem kadang masih memindai exe/DLL hasil build sebelumnya (WinError 5).
if not exist "dist\AlphaRotoStudio" exit /b 0
for /L %%I in (1,1,5) do (
  rmdir /S /Q "dist\AlphaRotoStudio" >nul 2>nul
  if not exist "dist\AlphaRotoStudio" exit /b 0
  echo Menunggu dist\AlphaRotoStudio dilepas Windows/antivirus... percobaan %%I dari 5
  timeout /T 2 /NOBREAK >nul
)
echo.
echo GAGAL menghapus dist\AlphaRotoStudio ^(file terkunci^).
echo Tutup AlphaRoto Studio / Alpha MOV Player, tunggu pemindaian antivirus
echo selesai, lalu jalankan build_windows.bat lagi. Folder .venv-gpu aman,
echo tidak perlu dihapus.
exit /b 1
