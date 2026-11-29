@echo off
title JobNews India helper - keep this window open
cd /d "%~dp0"
where py >nul 2>nul && (py india_helper.py) || (python india_helper.py)
pause
