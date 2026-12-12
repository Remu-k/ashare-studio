@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

echo ============================================================
echo   ashare-studio · A 股量化研究工作站 (Windows 启动自检器)
echo ============================================================
echo.

set "PORT=%ASHARE_STUDIO_PORT%"
if "%PORT%"=="" set "PORT=8080"

REM 优先检测推荐的纯英文虚拟环境，避免 Windows 中文路径下的 OpenSSL DLL 加载异常
set "PY_EXE="
if exist "C:\venvs\ashare-studio\Scripts\python.exe" (
    set "PY_EXE=C:\venvs\ashare-studio\Scripts\python.exe"
) else if exist "%~dp0.venv\Scripts\python.exe" (
    set "PY_EXE=%~dp0.venv\Scripts\python.exe"
) else (
    for /f "delims=" %%I in ('where python 2^>nul') do (
        if "!PY_EXE!"=="" set "PY_EXE=%%I"
    )
)

if "%PY_EXE%"=="" (
    echo [错误] 未检测到 Python 3.11+。请先安装 Python 或改用 Docker Compose 启动。
    pause
    exit /b 1
)

echo [1/3] 使用解释器: %PY_EXE%
"%PY_EXE%" -c "import ssl; print('[2/3] OpenSSL 检查通过:', ssl.OPENSSL_VERSION)"
if errorlevel 1 (
    echo [警告] 当前 Python 环境导入 ssl 失败！
    echo        常见原因：虚拟环境建在含中文字符的目录中。
    echo        解决方法：在纯英文目录重建虚拟环境，例如：
    echo          python -m venv C:\venvs\ashare-studio
    echo          C:\venvs\ashare-studio\Scripts\pip install -e .
    pause
    exit /b 1
)

echo [3/3] 正在启动本地 Web 工作站 http://127.0.0.1:%PORT% ...
echo       （免责声明：本软件仅供量化学习与方法研究，不构成投资建议，不附带行情数据）
echo.
"%PY_EXE%" -m ashare_studio.cli serve --host 127.0.0.1 --port %PORT% --open
pause
