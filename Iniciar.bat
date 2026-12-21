@echo off
cd /d "%~dp0"
if not exist .venv\listo (
    echo Preparando Overlay Apps. Esto pasa solo la primera vez...
    python -m venv .venv && .venv\Scripts\python.exe -m pip install --disable-pip-version-check -q -r requirements.txt && echo ok> .venv\listo
    if not exist .venv\listo (
        echo No se pudo preparar. Revisa que Python este instalado y que haya internet.
        pause
        exit /b 1
    )
)
start "" .venv\Scripts\pythonw.exe main.py
