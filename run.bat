@echo off
cd /d %~dp0
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
echo Запуск Text2Image Lab. Для работы требуется подключение к интернету.
start http://127.0.0.1:8000
python -m uvicorn app.main:app --reload
