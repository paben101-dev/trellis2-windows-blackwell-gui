@echo off
cd /d "%~dp0"
py -3 desktop.py
if errorlevel 1 (
  echo Studio could not start. Check the error above and install Python 3.11 with Tcl/Tk and the Python launcher.
  pause
)
