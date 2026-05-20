@echo off
cd /d "%~dp0"
echo Limpiando compilaciones anteriores...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist KeyPlus.spec del /q KeyPlus.spec
if exist joystick_gui.spec del /q joystick_gui.spec

echo Compilando KeyPlus.exe...
py -3 -m PyInstaller --clean --onefile --windowed --name KeyPlus --icon=micono.ico joystick_gui.py

echo.
echo Si todo salio bien, abre este archivo:
echo %cd%\dist\KeyPlus.exe
echo.
pause
