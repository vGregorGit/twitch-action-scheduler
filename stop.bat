@echo off
cd /d "%~dp0"
if exist .venv\Scripts\python.exe .venv\Scripts\python.exe -c "from core import ROOT; ROOT.mkdir(parents=True,exist_ok=True); (ROOT/'stop.request').touch()"
