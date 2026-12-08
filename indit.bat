@echo off
rem ytletolto inditasa Windowson: dupla kattintas erre a fajlra.
rem Sorrend: 1. "python" mappa a program mellett (hordozhato Python, nem kell telepites)
rem          2. a gepre telepitett Python (py indito vagy python a PATH-ban)
chcp 65001 >nul
rem A Python kimenete fajlba iranyitva is UTF-8 legyen (ekezetek a naplokban)
set PYTHONUTF8=1
cd /d "%~dp0"
title ytletolto
echo ytletolto indul...

if exist "python\python.exe" (
    echo Hordozhato Python a program mellett.
    "python\python.exe" ytletolto_v-004.py %*
    goto vege
)

py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 (
    echo Telepitett Python ^(py indito^).
    py -3 ytletolto_v-004.py %*
    goto vege
)

python -c "import sys" >nul 2>nul
if not errorlevel 1 (
    echo Telepitett Python.
    python ytletolto_v-004.py %*
    goto vege
)

echo.
echo HIBA: Nem talalok Pythont ezen a gepen.
echo.
echo Ket lehetoseg:
echo   1. Telepitsd a Pythont: https://www.python.org/downloads/
echo      ^(a telepitoben pipald be: "Add python.exe to PATH"^)
echo   2. Vagy tedd a hordozhato Pythont a program melle egy "python" nevu mappaba
echo      ^(reszletek: OLVASSEL.txt^).
echo.
pause
exit /b 1

:vege
if errorlevel 1 (
    echo.
    echo A program hibaval allt le. A fenti uzenet mondja meg, miert.
    echo Segitseg: OLVASSEL.txt, "Gyakori gondok".
    pause
)
