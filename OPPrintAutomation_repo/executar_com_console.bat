@echo off
rem Use este atalho só para diagnosticar: mostra mensagens de erro na janela do CMD.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -m venv .venv
  .venv\Scripts\python.exe -m pip install -r requirements.txt
)
.venv\Scripts\python.exe app.py
pause
