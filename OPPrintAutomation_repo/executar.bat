@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  echo Preparando o ambiente pela primeira vez. Aguarde...
  py -m venv .venv || (echo Python nao encontrado. Instale o Python 3.11 ou superior. & pause & exit /b 1)
  .venv\Scripts\python.exe -m pip install -r requirements.txt || (echo Falha ao instalar as dependencias. & pause & exit /b 1)
)
rem pythonw abre o app sem a janela preta do CMD
start "" ".venv\Scripts\pythonw.exe" app.py
