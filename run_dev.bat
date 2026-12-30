@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)
if not exist ".venv\Scripts\python.exe" (
  echo Membuat venv dan menginstal dependensi CPU...
  %PY% -m venv .venv || goto :gagal
  ".venv\Scripts\python.exe" -m pip install --upgrade pip || goto :gagal
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :gagal
)
".venv\Scripts\python.exe" run.py
exit /b %errorlevel%
:gagal
echo Gagal menyiapkan lingkungan. Baca error di atas.
pause
exit /b 1
