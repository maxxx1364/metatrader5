@echo off
rem Arena of Systems - edit these three lines, then double-click this file.
rem MetaTrader 5 must be closed before running.
set EXPERT=Solin_Pilot_Lean
set SYMBOL=XAUUSD
set PERIOD=H1

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_arena_tests.ps1" -Expert "%EXPERT%" -Symbol "%SYMBOL%" -Period "%PERIOD%"
pause
