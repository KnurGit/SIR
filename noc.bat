@echo off
rem Nocny przebieg Lab 3 (wszyscy kandydaci). Dwukrotnie kliknij albo uruchom w PowerShellu: .\noc.bat
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0noc.ps1"
echo.
echo Gotowe. Wyniki w folderze wyniki_wszyscy. Log: wyniki_wszyscy\log_nocny.txt
pause
