@echo off
title Sentinelle Deriv Basse-RAM (~18 Mo RAM, 0%% quota IA)
cd /d "%~dp0"
echo ============================================================================
echo  SENTINELLE DERIV 14 INDICES v2.3 - MODE BASSE RAM (0%% QUOTA NAVIGATEUR/IA)
echo  Surveille chaque cloture 5m et bippe des qu'un setup A+ ou B+ est pret.
echo  Appuyez sur Ctrl+C pour arreter proprement et liberer la RAM.
echo ============================================================================
python -u scripts\scan_14_deriv.py --watch --max-cycles 24
if %ERRORLEVEL% EQU 0 (
    powershell -NoProfile -Command "[console]::beep(1000,350); [console]::beep(1300,450)" 2>nul
)
echo.
pause
