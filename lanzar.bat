@echo off
setlocal
REM Comprueba el intérprete antes de ejecutar la aplicación.
set "ISO2_NEEDS_TK="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if errorlevel 1 goto python
py -3 -c "import tkinter" >nul 2>nul
if not errorlevel 1 goto launch_py
set "ISO2_NEEDS_TK=1"

:python
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if errorlevel 1 goto venv
python -c "import tkinter" >nul 2>nul
if not errorlevel 1 goto launch_python
set "ISO2_NEEDS_TK=1"

:venv
set "ISO2_VENV=%~dp0.venv\Scripts\python.exe"
"%ISO2_VENV%" -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if errorlevel 1 goto help
"%ISO2_VENV%" -c "import tkinter" >nul 2>nul
if not errorlevel 1 goto launch_venv
set "ISO2_NEEDS_TK=1"

:help
if defined ISO2_NEEDS_TK (
    echo Falta tkinter. Instala Python con la opcion "tcl/tk and IDLE".
) else (
    echo Necesitas Python 3.10 o posterior.
)
echo Descarga Python en https://www.python.org/downloads/
if "%~1"=="" pause
exit /b 1

:launch_py
py -3 "%~dp0test_app.py" %*
exit /b %errorlevel%

:launch_python
python "%~dp0test_app.py" %*
exit /b %errorlevel%

:launch_venv
"%ISO2_VENV%" "%~dp0test_app.py" %*
exit /b %errorlevel%
