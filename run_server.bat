@echo off
REM --noreload keeps live camera workers alive (the auto-reloader would restart them on every file change)
call venv\Scripts\activate
python manage.py runserver --noreload 127.0.0.1:8000
