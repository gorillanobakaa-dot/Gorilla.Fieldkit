@echo off
rem ===========================================================================
rem  Double-click this to find out how much of the last month this machine was
rem  really running, really asleep-but-on-the-network, and really switched off.
rem
rem  IT CHANGES NOTHING. It reads the event log and asks Windows which sleep
rem  states this hardware has.
rem
rem  Worth running before you believe any sentence that starts "nothing could
rem  have happened, it was switched off". On a laptop with Modern Standby -
rem  which Windows names "S0 Low Power Idle Network Connected" - a closed lid
rem  is not a stopped machine.
rem
rem  No administrator rights are requested.
rem ===========================================================================
setlocal
title Power state history
cd /d "%~dp0"

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Probe-PowerState.ps1"

echo.
echo   --------------------------------------------------------------------
echo   Nothing was changed.
echo.
echo   Press any key to close this window.
pause >nul
