@echo off
rem Builds TrackOrganize.exe on Windows (needs Python). Result: dist\TrackOrganize.exe
pip install pyinstaller
pyinstaller --onefile --windowed --name TrackOrganize track_organize.py
pause
