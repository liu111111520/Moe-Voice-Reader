@echo off
setlocal
set "READER_HOME=%~dp0"
if exist "%READER_HOME%dist\FishVoiceReader\FishVoiceReader.exe" (
  start "" "%READER_HOME%dist\FishVoiceReader\FishVoiceReader.exe" --home "%READER_HOME%."
  exit /b 0
)
if exist "%READER_HOME%.venv-desktop\Scripts\pythonw.exe" (
  start "" "%READER_HOME%.venv-desktop\Scripts\pythonw.exe" -X utf8 "%READER_HOME%desktop_main.py" --home "%READER_HOME%."
  exit /b 0
)
echo Missing application files. Please use the complete project directory.
pause
exit /b 1
