@echo off
setlocal
set "CONEXIA_DEV=1"
if not defined FIREBASE_PROJECT_ID set "FIREBASE_PROJECT_ID=conexiabeta2"
if not defined GOOGLE_APPLICATION_CREDENTIALS set "GOOGLE_APPLICATION_CREDENTIALS=%USERPROFILE%\Downloads\conexiabeta2-firebase-adminsdk-fbsvc-38fbe3275a.json"
if not "%~1"=="" set "GOOGLE_APPLICATION_CREDENTIALS=%~1"
if not exist "%GOOGLE_APPLICATION_CREDENTIALS%" (
  echo Credencial Firebase nao encontrada. Informe o caminho do JSON como argumento.
  exit /b 1
)
set "CONEXIA_PYTHON=python"
if exist "%~dp0.venv-vision\Scripts\python.exe" set "CONEXIA_PYTHON=%~dp0.venv-vision\Scripts\python.exe"
if exist "%~dp0.venv\Scripts\python.exe" set "CONEXIA_PYTHON=%~dp0.venv\Scripts\python.exe"
"%CONEXIA_PYTHON%" -c "import firebase_admin, PIL, cryptography" >nul 2>&1
if errorlevel 1 (
  echo Dependencias da API ausentes no Python selecionado. Execute:
  echo "%CONEXIA_PYTHON%" -m pip install -r "%~dp0requirements.txt"
  exit /b 1
)
"%CONEXIA_PYTHON%" "%~dp0server.py"
exit /b %ERRORLEVEL%
