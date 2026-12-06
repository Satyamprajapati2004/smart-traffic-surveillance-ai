@echo off
call venv\Scripts\activate
echo === Framework-independent core tests (AI pipeline) ===
python -m unittest discover -s tests_core -t . || exit /b 1
echo === Django tests ===
python manage.py test traffic || exit /b 1
