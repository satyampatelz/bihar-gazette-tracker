@echo off
title Bihar Gazette Tracker - Robot Chalao
cd /d %~dp0
echo GitHub se naya code le rahe hai (git pull)...
git config pull.rebase true
git pull
echo.
echo Do window khul rahi hai - dono ko KHULA chhodna, band mat karna.
echo Pehli window: naya Gazette wala (har 2 minute refresh)
echo Dusri window: purane Gazette wala (archive)
echo.
start "1 - Naya Gazette (refresh wala)" cmd /k "cd /d %~dp0robot && python robot_loop.py"
start "2 - Purane Gazette (archive wala)" cmd /k "cd /d %~dp0robot && python archive_loop.py"
echo.
echo Ho gaya. Ab is window ko band kar sakte ho.
pause
