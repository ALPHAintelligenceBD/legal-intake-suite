# V2 Deployment Guide

## 📦 **Package Contents**

```
V2-FINAL-PACKAGE/
├── README.md              # Full documentation with V2 issues
├── DEPLOYMENT.md          # This file
├── app.py                 # Main FastAPI application
├── csv_ingest.py          # CELEX-aware CSV ingestion
├── requirements.txt       # Python dependencies (pinned)
├── .env.example          # Environment config template
├── .gitignore            # Git ignore rules
└── TEST_RESULTS.md       # Complete test validation report
```

---

## 🚀 **Deployment Checklist**

### **Pre-Deployment**

- [ ] Python 3.11+ installed
- [ ] Ollama installed (https://ollama.com/download)
- [ ] Models pulled: `llama4-scout:latest`, `nomic-embed-text`
- [ ] 48GB+ RAM available (required for Llama 4 Scout)
- [ ] Port 8000 available (or change in uvicorn command)
- [ ] Write permissions for `./chroma` directory

---

### **Step 1: Environment Setup**

```powershell
# Navigate to deployment directory
cd V2-FINAL-PACKAGE

# Create virtual environment
py -3.11 -m venv .venv

# Activate
.\.venv\Scripts\activate

# Upgrade pip
python -m pip install --upgrade pip

# Install dependencies
pip install -r requirements.txt
```

**Expected output:**
```
Successfully installed fastapi-0.115.5 uvicorn-0.32.0 chromadb-0.5.11 ...
```

---

### **Step 2: Ollama Models**

```powershell
# Pull Llama 4 Scout (46GB - requires 48GB+ RAM)
ollama pull llama4-scout:latest

# Pull embedding model
ollama pull nomic-embed-text

# Verify
ollama list
```

**Expected output:**
```
NAME                    ID              SIZE    MODIFIED
llama4-scout:latest     ...             46 GB   ...
nomic-embed-text:latest ...             274 MB  ...
```

> ⚠️ **System Requirements:** Llama 4 Scout requires 48GB+ RAM. Ensure your system meets this before proceeding.

---

### **Step 3: Configuration**

```powershell
# Copy environment template
Copy-Item .env.example .env

# (Optional) Edit configuration
notepad .env
```

**Default config:**
```env
OLLAMA_BASE_URL=http://localhost:11434
CHROMA_PATH=./chroma
MAX_CHUNK_CHARS=1000
CHUNK_OVERLAP=150
```

> **Note:** Llama 4 Scout model and 900s timeout are hardcoded in `app.py` for optimal performance.

---

### **Step 4: Start Server**

```powershell
# Development mode (auto-reload)
uvicorn app:app --host 0.0.0.0 --port 8000 --reload

# Production mode (no reload)
uvicorn app:app --host 0.0.0.0 --port 8000 --workers 4
```

**Expected startup logs:**
```
INFO:     Uvicorn running on http://0.0.0.0:8000
============================================================
Llama 4 Scout RAG Engine Starting...
Ollama Base URL: http://localhost:11434
ChromaDB Path: ./chroma
LLM Model: llama4-scout:latest
Embedding Model: nomic-embed-text
✅ All required models are available!
📊 Current document chunks in ChromaDB: 0
============================================================
INFO:     Application startup complete.
```

---

### **Step 5: Health Check**

```powershell
# Test health endpoint
curl http://127.0.0.1:8000/health
```

**Expected response:**
```json
{
  "status": "ok",
  "models": {
    "llm": "llama4-scout:latest",
    "embed": "nomic-embed-text",
    "llm_available": true,
    "embed_available": true
  },
  "chunks_indexed": 0,
  "chroma_path": "./chroma"
}
```

---

### **Step 6: Data Ingestion**

```powershell
# Ingest your eurlex_clean.csv
curl -X POST http://127.0.0.1:8000/ingest -F "files=@D:/Data/eurlex_clean.csv"
```

**Expected response:**
```json
{
  "message": "Ingestion complete",
  "files_processed": 1,
  "results": [{
    "file": "eurlex_clean.csv",
    "rows_ok": 100,
    "rows_skipped": 0,
    "chunks_written": 1429
  }]
}
```

**Ingestion time:** ~25-30 seconds for 100 acts (1429 chunks)

---

### **Step 7: Test Query**

```powershell
# Test CELEX query (hybrid search)
curl -X POST http://127.0.0.1:8000/search \
  -H "Content-Type: application/json" \
  -d '{\"query\": \"Summarize CELEX 32011R0636\", \"k\": 5}'
```

**Expected response:**
```json
{
  "answer": "The main obligation in CELEX 32011R0636 is to enter the name 'Moules de bouchot de la Baie du Mont-Saint-Michel' (PDO) into the register...",
  "contexts": [
    {
      "id": "a3f2c1d8e4b5",
      "metadata": {"CELEX": "32011R0636", ...}
    }
  ],
  "usage": {"k": 5, "elapsed_ms": 3200}
}
```

---

## 🌐 **Website Integration**

### **Frontend Example (JavaScript)**

```html
<!DOCTYPE html>
<html>
<head>
  <title>EUR-Lex Search</title>
</head>
<body>
  <input id="query" type="text" placeholder="Enter query or CELEX...">
  <button onclick="search()">Search</button>
  <div id="result"></div>

  <script>
    async function search() {
      const query = document.getElementById('query').value;

      const response = await fetch('http://your-domain:8000/search', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({query: query, k: 5})
      });

      const data = await response.json();
      document.getElementById('result').innerHTML = `
        <h3>Answer:</h3>
        <p>${data.answer}</p>
        <h3>Sources:</h3>
        <ul>
          ${data.contexts.map(c => `<li>CELEX: ${c.metadata.CELEX}</li>`).join('')}
        </ul>
      `;
    }
  </script>
</body>
</html>
```

---

## 🔒 **Production Considerations**

### **1. CORS (for web frontend)**

Add to `app.py`:
```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://your-website.com"],
    allow_methods=["POST", "GET"],
    allow_headers=["*"],
)
```

---

### **2. API Key Authentication**

Add to `app.py`:
```python
from fastapi import Header, HTTPException

API_KEY = os.getenv("API_KEY", "your-secret-key")

async def verify_api_key(x_api_key: str = Header(...)):
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API Key")

@app.post("/search", dependencies=[Depends(verify_api_key)])
async def search(request: SearchRequest):
    ...
```

**Frontend usage:**
```javascript
fetch('http://your-domain:8000/search', {
  headers: {'X-API-Key': 'your-secret-key'}
})
```

---

### **3. Reverse Proxy (Nginx)**

**Why:** Hide port 8000, add SSL, rate limiting.

**nginx.conf:**
```nginx
server {
    listen 443 ssl;
    server_name your-domain.com;

    ssl_certificate /path/to/cert.pem;
    ssl_certificate_key /path/to/key.pem;

    location /api/search {
        proxy_pass http://127.0.0.1:8000/search;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

---

### **4. Process Manager (PM2 or Systemd)**

**Option A: PM2 (Node.js)**
```bash
npm install -g pm2
pm2 start "uvicorn app:app --host 0.0.0.0 --port 8000" --name rag-api
pm2 save
pm2 startup
```

**Option B: Systemd (Linux)**
```ini
# /etc/systemd/system/rag-api.service
[Unit]
Description=RAG API Service
After=network.target

[Service]
User=your-user
WorkingDirectory=/path/to/V2-FINAL-PACKAGE
ExecStart=/path/to/.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8000
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable rag-api
sudo systemctl start rag-api
```

---

### **5. Monitoring**

Add logging to `app.py`:
```python
import logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("rag_api.log"),
        logging.StreamHandler()
    ]
)
```

Monitor:
```bash
tail -f rag_api.log
```

---

## 🐛 **Troubleshooting**

### **Issue: Ollama Not Found**

**Error:** `Cannot connect to Ollama`

**Solution:**
1. Check Ollama is running: `ollama list`
2. Check port: `curl http://localhost:11434/api/tags`
3. Update `OLLAMA_BASE_URL` in `.env`

---

### **Issue: ChromaDB Permission Denied**

**Error:** `PermissionError: [Errno 13] Permission denied: './chroma'`

**Solution:**
```bash
# Linux/Mac
chmod -R 755 ./chroma

# Windows (run as admin)
icacls chroma /grant Users:F /T
```

---

### **Issue: Slow Query Performance**

**Symptom:** Queries take >10 seconds

**Solutions:**
1. Increase Ollama workers:
   ```bash
   # Set environment variable
   export OLLAMA_NUM_PARALLEL=4
   ```

2. Reduce `k` parameter (fewer chunks to process)

3. Use faster embedding model (trade-off: accuracy)

---

### **Issue: Out of Memory**

**Error:** `OOM: Out of memory`

**Solution:**
1. Reduce Ollama context window:
   ```python
   # In app.py, chat_llm()
   options={"num_ctx": 4096}  # Reduce from default 8192 if OOM
   ```

2. Ensure 48GB+ RAM is available for Llama 4 Scout (46GB model)

3. Close other applications to free RAM before starting

---

## 📊 **Performance Benchmarks**

**Test Environment:**
- CPU: Intel i7-10700K
- RAM: 48GB+ (required for Llama 4 Scout)
- GPU: NVIDIA RTX 4070 (for Qwen3-Reranker)

**Results with Llama 4 Scout:**
| Operation | Time | Notes |
|-----------|------|-------|
| Ingestion (100 acts) | ~25s | 1429 chunks embedded |
| CELEX Query | ~60-120s | With hybrid filter |
| Semantic Query | ~90-180s | Without filter |
| Embedding (single) | ~10ms | nomic-embed-text |
| Reranking (64 chunks) | ~20s | GPU-accelerated Qwen3 |
| LLM Generation | ~60-120s | Llama 4 Scout (46GB) |

**Note:** Llama 4 Scout is significantly slower than Llama 3.1 8B but provides much higher quality answers.

---

## ✅ **Deployment Validation**

Run these tests to confirm deployment:

```powershell
# 1. Health check
$health = curl http://127.0.0.1:8000/health | ConvertFrom-Json
if ($health.status -eq "ok") { Write-Host "✅ Health OK" } else { Write-Host "❌ Health FAIL" }

# 2. Ingest test
$ingest = curl -X POST http://127.0.0.1:8000/ingest -F "files=@eurlex_clean.csv" | ConvertFrom-Json
if ($ingest.files_processed -gt 0) { Write-Host "✅ Ingest OK" } else { Write-Host "❌ Ingest FAIL" }

# 3. CELEX query test
$search = curl -s -X POST http://127.0.0.1:8000/search -H "Content-Type: application/json" -d '{\"query\": \"CELEX 32011R0636\", \"k\": 5}' | ConvertFrom-Json
if ($search.contexts[0].metadata.CELEX -eq "32011R0636") { Write-Host "✅ Search OK" } else { Write-Host "❌ Search FAIL" }
```

**Expected output:**
```
✅ Health OK
✅ Ingest OK
✅ Search OK
```

---

## 📞 **Support**

For issues or questions:
1. Check `README.md` - Known Issues section
2. Review logs: `rag_api.log`
3. Test Ollama independently: `ollama run llama4-scout:latest "Hello"`
4. GitHub Issues: https://github.com/your-org/v2-semantic-search/issues

---

**Deployment prepared:** 2025-11-08
**Version:** 2.0
**Status:** Production Ready ✅
