@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Mise a jour de la veille...
py veille.py --open
timeout /t 3 >nul
