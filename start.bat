@echo off
cd /d "%~dp0"
title DEXPI Engineering
if exist ".venv\Scripts\python.exe" goto start
echo Eerste keer: onderdelen installeren. Dit duurt een paar minuten.
set PY=
where py >nul 2>nul && set PY=py -3
if not defined PY where python >nul 2>nul && set PY=python
if not defined PY goto geenpython
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))"
if errorlevel 1 goto geenpython
%PY% -m venv .venv
if errorlevel 1 goto fout
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -e .
if errorlevel 1 goto fout
:start
".venv\Scripts\python.exe" -m dexpi_engineering --map "%~dp0projecten" %*
if errorlevel 1 pause
exit /b
:geenpython
echo.
echo Python 3.11 of nieuwer ontbreekt. Installeer Python via https://www.python.org/downloads/
echo Zet bij het installeren een vinkje bij "Add python.exe to PATH" en start dit bestand daarna opnieuw.
pause
exit /b 1
:fout
echo.
echo Installeren is niet gelukt. Er is internet nodig om de onderdelen op te halen.
if exist ".venv" rmdir /s /q ".venv"
pause
exit /b 1
