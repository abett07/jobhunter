@echo off
echo ============================================
echo   JobHunter AI v3 - Setup
echo ============================================
echo.

python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python not found! Install from https://python.org
    pause
    exit /b 1
)

echo [1/6] Creating virtual environment...
if not exist venv python -m venv venv
call venv\Scripts\activate.bat

echo [2/6] Upgrading pip...
python -m pip install --upgrade pip --quiet

echo [3/6] Installing dependencies...
pip install -r requirements.txt --quiet

echo [4/6] Installing Playwright browser...
playwright install chromium

echo [5/6] Installing Scrapling browsers (for Indeed)...
scrapling install 2>nul || echo [NOTE] Scrapling browser install skipped (optional)

echo [6/6] Creating directories...
mkdir data 2>nul
mkdir data\screenshots 2>nul
mkdir data\resumes 2>nul
mkdir data\cover_letters 2>nul
mkdir data\company_research 2>nul
mkdir data\reports 2>nul
mkdir logs 2>nul

echo.
echo ============================================
echo   Setup Complete!
echo ============================================
echo.
echo Next steps:
echo   1. ollama serve
echo   2. ollama pull qwen3:4b
echo   3. Edit config\config.yaml (LinkedIn URL, Gmail App Password)
echo   4. python main.py run --dry-run
echo.
pause
