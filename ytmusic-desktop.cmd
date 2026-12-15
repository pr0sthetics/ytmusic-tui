@echo off
REM Abre o app desktop sem deixar janela do cmd aberta. Duplo-clique neste arquivo.
REM Para ver os logs no terminal (depuracao), rode:  ytmusic-desktop.cmd --debug
setlocal
cd /d "%~dp0"

if not exist ".venv-win\Scripts\python.exe" (
    echo O ambiente .venv-win nao foi encontrado.
    echo.
    echo Crie-o com:
    echo     py -3.13 -m venv .venv-win
    echo     .venv-win\Scripts\python.exe -m pip install -e ".[desktop]"
    echo.
    pause
    exit /b 1
)

if /i "%~1"=="--debug" (
    shift
    ".venv-win\Scripts\python.exe" -m ytmusic_tui.desktop
    if errorlevel 1 pause
    exit /b
)

REM pythonw nao tem console; erros de inicializacao aparecem numa caixa de mensagem.
start "" ".venv-win\Scripts\pythonw.exe" -m ytmusic_tui.desktop %*
exit /b 0
