@echo off
setlocal
cd /d "%~dp0"

echo ==========================================
echo   按键序列工具 - 打包为 exe
echo ==========================================
echo.

set "PYEXE="
for /f "delims=" %%I in ('py -3.12 -c "import sys;print(sys.executable)" 2^>nul') do set "PYEXE=%%I"
if not defined PYEXE for /f "delims=" %%I in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do set "PYEXE=%%I"
if not defined PYEXE for /f "delims=" %%I in ('python -c "import sys;print(sys.executable)" 2^>nul') do set "PYEXE=%%I"
if not defined PYEXE goto nopython

if exist ".build_venv\Scripts\python.exe" goto havesvenv
echo [1/3] 创建构建环境 .build_venv ...
"%PYEXE%" -m venv .build_venv
if errorlevel 1 goto novenv
goto checkpyi

:havesvenv
echo [1/3] 构建环境已就绪

:checkpyi
echo [2/3] 检查 PyInstaller ...
".build_venv\Scripts\python.exe" -c "import PyInstaller" >nul 2>&1
if not errorlevel 1 goto build

echo       未安装，正在从国内镜像安装（需要联网）...
".build_venv\Scripts\python.exe" -m pip install -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com pyinstaller
if errorlevel 1 goto noinst

:build
echo [3/3] 开始打包，请稍候（约 15-60 秒）...
".build_venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed ^
 --name "按键序列工具" --icon "%~dp0assets\icon.ico" ^
 --add-data "%~dp0assets\icon.ico;assets" ^
 --distpath . --workpath build --specpath build --paths . main.py
if errorlevel 1 goto buildfail

echo.
echo 打包完成： %~dp0按键序列工具.exe
for %%F in ("按键序列工具.exe") do echo 文件大小： %%~zF 字节
echo.
echo 说明：exe 与源码共用同一套 config / logs / exports，
echo       改完代码重新运行本脚本即可覆盖生成。
echo       .build_venv 与 build 仅用于打包，可随时删除。
echo.
pause
exit /b 0

:nopython
echo [错误] 没有找到可用的 Python 3，请先安装 Python 3.10 及以上版本。
pause
exit /b 1

:novenv
echo [错误] 创建构建环境失败。
pause
exit /b 1

:noinst
echo [错误] PyInstaller 安装失败，请检查网络后重试。
pause
exit /b 1

:buildfail
echo [错误] 打包失败，请查看上方日志。
pause
exit /b 1
