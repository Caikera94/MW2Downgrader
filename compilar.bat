@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo.
echo ==========================================================
echo   Compilando o MW2 Downgrader
echo ==========================================================
echo.

rem ── 1. Encontrar o Python (3.10 ou mais novo) ───────────────
rem Dá para escolher a versão passando o comando como argumento,
rem ex.: compilar.bat "py -3.12"
set "PY="
if not "%~1"=="" (
    %~1 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1 && set "PY=%~1"
    if not defined PY goto :sem_python
)
if not defined PY python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1 && set "PY=python"
if not defined PY py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1 && set "PY=py -3"
if not defined PY goto :sem_python
for /f "delims=" %%v in ('%PY% --version 2^>^&1') do echo [ OK ]  %%v encontrado.

rem ── 2. Instalar / atualizar o PyInstaller ────────────────────
echo [INFO]  Instalando o PyInstaller...
%PY% -m pip install --upgrade --quiet pyinstaller
if errorlevel 1 goto :erro_pyinstaller
echo [ OK ]  PyInstaller pronto.

rem ── 3. Baixar o DepotDownloader.exe (se ainda não existir) ───
if exist "DepotDownloader.exe" (
    echo [ OK ]  DepotDownloader.exe já existe, usando o atual.
    echo         Apague o arquivo se quiser baixar a versão mais nova.
    goto :compilar
)
echo [INFO]  Baixando a última versão do DepotDownloader (github.com/SteamRE)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol='Tls12'; $r=Invoke-RestMethod 'https://api.github.com/repos/SteamRE/DepotDownloader/releases/latest'; $a=$r.assets | Where-Object { $_.name -match 'windows.*x64' } | Select-Object -First 1; if(-not $a){ throw 'Arquivo windows-x64 nao encontrado na release.' }; Write-Host ('        ' + $a.name + ' (' + $r.tag_name + ')'); $t=Join-Path $env:TEMP 'mw2_dd_download'; Remove-Item $t -Recurse -Force -ErrorAction SilentlyContinue; New-Item -ItemType Directory $t | Out-Null; Invoke-WebRequest $a.browser_download_url -OutFile (Join-Path $t 'dd.zip') -UseBasicParsing; Expand-Archive (Join-Path $t 'dd.zip') (Join-Path $t 'x'); $e=Get-ChildItem (Join-Path $t 'x') -Filter 'DepotDownloader.exe' -Recurse | Select-Object -First 1; if(-not $e){ throw 'DepotDownloader.exe nao encontrado dentro do zip.' }; Copy-Item $e.FullName '.\DepotDownloader.exe'; Remove-Item $t -Recurse -Force"
if errorlevel 1 goto :erro_dd
if not exist "DepotDownloader.exe" goto :erro_dd
echo [ OK ]  DepotDownloader.exe baixado.

rem ── 4. Compilar ──────────────────────────────────────────────
:compilar
rem Usa o mw2.ico como ícone do .exe, se ele estiver na pasta
set "ICONE=--icon NONE"
if exist "mw2.ico" set "ICONE=--icon mw2.ico"
if exist "mw2.ico" (echo [ OK ]  Ícone: mw2.ico) else (echo [AVISO] mw2.ico não encontrado, o .exe vai sair sem ícone.)
rem Informações do .exe (autor, versão) em Propriedades > Detalhes
set "VERSAO="
if exist "version_info.txt" set "VERSAO=--version-file version_info.txt"
echo [INFO]  Compilando o mw2_downgrade.py (pode levar um minuto)...
%PY% -m PyInstaller --noconfirm --clean --onefile --console --name "MW2_Downgrader" %ICONE% %VERSAO% --add-binary "DepotDownloader.exe;." mw2_downgrade.py
if errorlevel 1 goto :erro_compilar
if not exist "dist\MW2_Downgrader.exe" goto :erro_compilar

rem Limpa os arquivos intermediários do PyInstaller
rmdir /s /q build >nul 2>&1
del /q MW2_Downgrader.spec >nul 2>&1

echo.
echo ==========================================================
echo   Pronto! O executável está em:
echo   %CD%\dist\MW2_Downgrader.exe
echo ==========================================================
echo.
pause
exit /b 0

rem ── Erros ────────────────────────────────────────────────────
:sem_python
echo [ERRO]  Python 3.10 ou mais novo não encontrado.
echo         Instale em https://www.python.org/downloads/ e marque
echo         "Add python.exe to PATH" durante a instalação.
goto :falhou

:erro_pyinstaller
echo [ERRO]  Não foi possível instalar o PyInstaller.
echo         Confira a sua conexão com a internet.
goto :falhou

:erro_dd
echo [ERRO]  Não foi possível baixar o DepotDownloader.exe.
echo         Baixe manualmente em https://github.com/SteamRE/DepotDownloader/releases
echo         (arquivo windows-x64), extraia e coloque o DepotDownloader.exe
echo         nesta pasta. Depois rode este .bat de novo.
goto :falhou

:erro_compilar
echo [ERRO]  A compilação falhou. Veja as mensagens acima.
echo         Se o erro falar da versão do Python, o PyInstaller pode ainda
echo         não suportar a sua versão. Nesse caso instale um Python mais
echo         antigo (ex.: 3.12) e rode:  compilar.bat "py -3.12"
goto :falhou

:falhou
echo.
pause
exit /b 1
