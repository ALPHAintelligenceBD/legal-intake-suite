@echo off
echo ==========================================
echo Starting Privacce Backend (D:\rag-v3\RAG V3)
echo ==========================================

REM Path to the virtual environment
SET "VENV_PATH=D:\rag (from other pc)\venv\Scripts\activate"

REM Start backend server in a new terminal window
start "Backend Server" cmd /k "cd /d "D:\rag (from other pc)\RAG V3" && call "%VENV_PATH%" && uvicorn SLSMAIN:app --host 0.0.0.0 --port 8000"

REM Wait for backend to start before launching the tunnel
timeout /t 6 /nobreak >nul

REM Start backend Cloudflare tunnel
REM If cloudflared is not on PATH, specify full path (example shown below)
SET CLOUD_PATH=cloudflared
REM Example if not on PATH: SET CLOUD_PATH=C:\Users\<you>\AppData\Local\Programs\cloudflared\cloudflared.exe

start "Backend Tunnel" cmd /k "cd /d "D:\rag (from other pc)\RAG V3" && %CLOUD_PATH% tunnel --config backend-tunnel.yml run"

echo.
echo ✅ Backend launched successfully!
echo Visit: https://api.privacce.com
pause