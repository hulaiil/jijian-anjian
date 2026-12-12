@echo off
setlocal
cd /d "%~dp0"

set "PYEXE="
set "PYW="

for /f "delims=" %%I in ('py -3.12 -c "import sys;print(sys.executable)" 2^>nul') do set "PYEXE=%%I"
if not defined PYEXE for /f "delims=" %%I in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do set "PYEXE=%%I"
if not defined PYEXE for /f "delims=" %%I in ('python -c "import sys;print(sys.executable)" 2^>nul') do set "PYEXE=%%I"

if not defined PYEXE goto nopython

"%PYEXE%" -c "import tkinter" >nul 2>&1
if errorlevel 1 goto nopython

if not exist "%~dp0main.py" goto nofile

set "PYW=%PYEXE:python.exe=pythonw.exe%"
if not exist "%PYW%" set "PYW=%PYEXE%"

start "" "%PYW%" "%~dp0main.py"
exit /b 0

:nofile
echo.
echo [错误] 同目录下找不到 main.py，请确认文件完整。
echo.
pause
exit /b 1

:nopython
echo.
echo [错误] 没有找到带 tkinter 的 Python 3 解释器。
echo        请安装 Python 3.10 或更高版本（安装时保留 tcl/tk 组件）。
echo.
pause
exit /b 1
