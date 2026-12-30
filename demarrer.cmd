@echo off
setlocal
title DataHub
cd /d "%~dp0"
set "PATH=%PATH%;%ProgramFiles%\nodejs;%ProgramFiles%\Git\cmd"
set "NG_CLI_ANALYTICS=false"

node --version >nul 2>nul
if errorlevel 1 (
    echo Node.js n'est pas installe. Telechargez "Windows Installer (.msi)" sur https://nodejs.org/en/download
    goto erreur
)

rem Un ancien DataHub encore ouvert repondrait a la place du nouveau.
netstat -ano | findstr /r /c:":8000 .*0\.0\.0\.0:0" /c:":4200 .*0\.0\.0\.0:0" /c:":4200 .*\[::\]:0" >nul
if not errorlevel 1 (
    echo DataHub est deja ouvert. Fermez les fenetres "DataHub - serveur" et "DataHub - interface", puis relancez demarrer.cmd.
    goto erreur
)

if not exist "backend\.venv\Scripts\python.exe" (
    echo [1/4] Preparation de Python...
    python -m venv "backend\.venv"
)
if not exist "backend\.venv\Scripts\python.exe" (
    echo Python 3.12 ou plus est introuvable. Installez-le depuis https://www.python.org en cochant "Add python.exe to PATH".
    goto erreur
)

echo [2/4] Installation du serveur, quelques minutes la premiere fois...
"backend\.venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r "backend\requirements.txt"
if errorlevel 1 goto erreur

if not exist "backend\data\boutique.db" (
    echo [3/4] Creation des donnees de demonstration...
    pushd backend
    .venv\Scripts\python.exe -m app.demo
    popd
)
if not exist "backend\.env" goto erreur

rem L'installation est refaite quand la liste des composants a change.
fc /b "package-lock.json" "node_modules\.datahub-lock.json" >nul 2>nul
if errorlevel 1 (
    echo [4/4] Installation de l'interface, quelques minutes...
    call npm install --no-audit --no-fund --prefer-offline
    if errorlevel 1 goto erreur
    copy /y "package-lock.json" "node_modules\.datahub-lock.json" >nul
)
if not exist "node_modules\.package-lock.json" goto erreur

echo Lancement de DataHub. Deux fenetres vont s'ouvrir : laissez-les ouvertes.
start "DataHub - serveur" /d "%~dp0backend" cmd /k .venv\Scripts\python.exe -m app
start "DataHub - interface" /d "%~dp0." cmd /k npm start -- --open
echo Le navigateur s'ouvrira tout seul sur http://localhost:4200
echo Pour arreter DataHub, fermez les deux fenetres.
timeout /t 15 >nul
exit /b 0

:erreur
echo.
echo DataHub n'a pas pu demarrer. Copiez le message ci-dessus.
pause
exit /b 1
