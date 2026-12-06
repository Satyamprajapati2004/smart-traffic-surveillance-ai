@echo off
REM Only needed when USE_CELERY=1 in .env and Redis/Memurai is running. Windows requires --pool=solo.
call venv\Scripts\activate
celery -A smarttraffic worker -l info --pool=solo
