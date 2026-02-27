@echo off
call venv\Scripts\activate.bat
echo.
echo ==========================================
echo   JobHunter AI - Quick Hunt (Dry Run)
echo ==========================================
echo.
echo Searching for jobs, scoring, and tracking...
echo (This is a DRY RUN - no actual applications will be submitted)
echo.
python main.py run --dry-run
echo.
echo Done! Check data\applications_tracker.xlsx for results.
pause
