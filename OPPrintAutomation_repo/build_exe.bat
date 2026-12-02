@echo off
setlocal
cd /d "%~dp0"
echo === OP Print Automation: gerando o executavel ===

where py >nul 2>nul
if errorlevel 1 (
  echo Python nao encontrado. Instale o Python 3.11 ou superior em python.org e marque "Add python.exe to PATH".
  pause & exit /b 1
)

if not exist .venv (
  echo Criando ambiente virtual...
  py -m venv .venv || (echo Falha ao criar o ambiente. & pause & exit /b 1)
)
call .venv\Scripts\activate.bat

echo Instalando dependencias...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller || (echo Falha ao instalar as dependencias. & pause & exit /b 1)

echo Gerando o executavel...
python -m PyInstaller --noconfirm --clean --windowed --name OPPrintAutomation --icon logo.ico --add-data "logo.png;." ^
  --collect-all pypdfium2 --collect-all pypdfium2_raw --collect-all pdfplumber --collect-all pdfminer ^
  app.py || (echo Falha ao gerar o executavel. & pause & exit /b 1)

echo.
echo Pronto: dist\OPPrintAutomation\OPPrintAutomation.exe
echo (copie a pasta dist\OPPrintAutomation inteira para usar em outro computador)
pause
