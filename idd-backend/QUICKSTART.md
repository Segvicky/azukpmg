# IDD RAG Agent — Quick Start Guide

You now have a **production-ready Agentic RAG system** that:
1. Ingests your documents (transcripts, PPTs, JIRA exports, legacy docs)
2. Chunks and embeds them into pgvector using Azure OpenAI `text-embedding-3-large`
3. Uses semantic search to retrieve relevant context per IDD section
4. Generates each section with GPT-4o using retrieved context
5. Builds a validated, KPMG-branded Word document

---

## 🚀 Get Running in 3 Steps

### Step 1: Azure Setup (5 minutes)

**Create deployments in [Azure AI Studio](https://oai.azure.com/):**

| Model | Deployment Name | Purpose |
|-------|----------------|---------|
| `text-embedding-3-large` | `text-embedding-3-large` | 3072-dim embeddings |
| `gpt-4o` | `gpt-4o` | IDD section generation |

**Get your credentials:**
- Endpoint: `https://<your-resource>.openai.azure.com/`
- API Key: From Azure Portal → Keys and Endpoint

### Step 2: Configure Environment

```bash
# Copy the template
cp backend/.env.example backend/.env

# Edit backend/.env with your credentials:
nano backend/.env
```

Fill in:
```env
AZURE_OPENAI_ENDPOINT=https://<your-resource>.openai.azure.com/
AZURE_OPENAI_API_KEY=<your-api-key>
AZURE_OPENAI_API_VERSION=2024-02-01
AZURE_EMBED_DEPLOYMENT=text-embedding-3-large
AZURE_CHAT_DEPLOYMENT=gpt-4o
DATABASE_URL=postgresql://postgres:password@postgres:5432/idd_rag
```

### Step 3: Launch

```bash
# Start everything (pgvector, backend, frontend)
docker-compose up --build

# Open in browser:
# http://localhost:5173
```

That's it! The system is running.

---

## 📋 How to Use

### 1. Upload Documents (Phase 1)
Drag and drop any combination of:
- **Meeting transcripts** (.docx, .txt)
- **Presentation slides** (.pptx)
- **JIRA exports** (.xlsx, .csv)
- **Legacy/current state docs** (.docx, .xlsx)

Click **"Embed Files →"** to chunk, embed, and store in pgvector.

### 2. Configure IDD (Phase 2)
- **Integration Name**: e.g., `HI-HR-2041 — Employee Demographic to Avature`
- **Target System**: e.g., `Avature`, `Workday`, `SAP`, `Salesforce`
- **Sections**: Toggle AI-generated sections on/off (required sections auto-enabled)

Click **"🤖 Generate IDD →"**

### 3. Watch Generation (Phase 3)
Real-time progress feed shows:
```
✓ Documents extracted
… Generating: Team roster
✓ Team & Change Log
… Generating: Integration details
✓ 1.2 Integration Details
… Generating: Field mapping
✓ 3. Field Mapping
… Building Word document
✓ Document ready!
```

### 4. Download (Phase 4)
Click **"⬇️ Download IDD_..."** to get your Word document.

---

## 🏗️ Architecture

```
┌──────────────────────────────────────────────────────┐
│  React Frontend (localhost:5173)                     │
│  • Drag-and-drop multi-file upload                   │
│  • Section configuration toggles                     │
│  • SSE real-time progress feed                       │
└─────────────────┬────────────────────────────────────┘
                  │  REST + Server-Sent Events
┌─────────────────▼────────────────────────────────────┐
│  FastAPI Backend (localhost:8000)                    │
│                                                       │
│  POST /upload                                         │
│  ├─ Parse: .docx/.xlsx/.pptx/.txt/.csv               │
│  ├─ Chunk: 800 words, 150 overlap                    │
│  ├─ Embed: Azure text-embedding-3-large (3072-dim)   │
│  └─ Store: asyncpg → pgvector                        │
│                                                       │
│  POST /generate (SSE stream)                          │
│  ├─ For each section:                                │
│  │  ├─ semantic_search() → top-8 chunks             │
│  │  ├─ generate_section() → GPT-4o with context     │
│  │  └─ emit SSE progress                             │
│  └─ build_word_document() → python-docx → .docx      │
└─────────────────┬────────────────────────────────────┘
                  │  asyncpg
┌─────────────────▼────────────────────────────────────┐
│  PostgreSQL 16 + pgvector (localhost:5432)           │
│  • document_chunks table                              │
│  • vector(3072) embeddings                            │
│  • IVFFlat cosine similarity index                    │
└───────────────────────────────────────────────────────┘
```

---

## 📂 Project Structure

```
idd-rag-agent/
├── backend/
│   ├── main.py              # FastAPI app (946 lines)
│   ├── requirements.txt     # Python dependencies
│   ├── Dockerfile
│   └── .env.example         # Azure config template
├── frontend/
│   ├── src/
│   │   ├── App.jsx          # React UI (34KB)
│   │   └── main.jsx
│   ├── package.json
│   ├── vite.config.js
│   └── index.html
├── docker-compose.yml       # Orchestrates all services
└── README.md                # Full documentation
```

---

## 🎯 What Gets Generated

The agent generates **all 14 IDD sections** following your template:

| Section | Source | Method |
|---------|--------|--------|
| **Title** | Config | Static |
| **Change Log & Team** | Documents | RAG → GPT-4o |
| **1.1 Document Description** | Documents | RAG → GPT-4o |
| **1.2 Integration Details** | Documents | RAG → GPT-4o |
| **1.3 Use Case** | Documents | RAG → GPT-4o |
| **2. Requirements / Objectives** | Documents | RAG → GPT-4o |
| **3. Field Mapping** | Documents | RAG → GPT-4o (14 columns) |
| **4. Sample File Layout** | — | User input stub |
| **5. Unit Test Cases** | Documents | RAG → GPT-4o |
| **6. Process Diagram** | — | User input stub |
| **7. Pattern Diagram** | — | User input stub |
| **8.1 Non-Functional Requirements** | Documents | RAG → GPT-4o (19 fields) |
| **8.2 Email Notification Detail** | — | Default template |
| **9. Error Notification Matrix** | — | Default 17-row table |
| **10-14. Migration/Exec/Issues** | — | User input stubs |
| **Abbreviations** | — | Standard glossary |

Everything marked as "User input stub" has a pre-formatted note indicating where the user should add their content.

---

## 🔧 RAG Configuration

Tune these in `main.py` (lines 52-55):

```python
CHUNK_SIZE    = 800   # words per chunk
CHUNK_OVERLAP = 150   # overlap between chunks
TOP_K         = 8     # chunks retrieved per section
EMBED_DIMENSIONS = 3072  # text-embedding-3-large
```

---

## 📊 Example Session

```
1. Upload 4 files:
   • meeting_transcript.docx (15 chunks)
   • slides.pptx (8 chunks)
   • jira_export.xlsx (12 chunks)
   • current_state.docx (23 chunks)
   
2. Configure:
   • Integration: "HI-HR-2041 — Employee to Avature"
   • Target: "Avature"
   • Sections: All 8 AI sections enabled
   
3. Generate (45 seconds):
   ✓ Extracted 58 chunks
   ✓ Generated 8 sections
   ✓ Built 349-paragraph document
   
4. Download:
   IDD_HI-HR-2041_Employee_to_Avature.docx (42 KB)
```

---

## 🐛 Troubleshooting

### "Module 'openai' has no attribute 'AzureOpenAI'"
→ Update openai: `pip install openai>=1.0.0`

### "No chunks retrieved for section X"
→ Your documents may not contain relevant info for that section. Agent falls back to `[TBD]` placeholders.

### "Connection refused to localhost:5432"
→ Ensure Docker Compose is running: `docker-compose ps`

### "Invalid Azure credentials"
→ Double-check `.env` endpoint and key from Azure Portal

### Generated content is generic
→ Upload more detailed documents. The agent only knows what's in your uploaded files.

---

## 🚢 Production Deployment

### Azure Container Apps (recommended)

```bash
# Backend
az containerapp create \
  --name idd-backend \
  --resource-group myRG \
  --environment myenv \
  --image <your-registry>/idd-backend:latest \
  --target-port 8000 \
  --env-vars \
    AZURE_OPENAI_ENDPOINT=<endpoint> \
    AZURE_OPENAI_API_KEY=<key> \
    DATABASE_URL=<azure-postgres-url>

# Frontend
az containerapp create \
  --name idd-frontend \
  --resource-group myRG \
  --environment myenv \
  --image <your-registry>/idd-frontend:latest \
  --target-port 80 \
  --env-vars \
    VITE_API_URL=https://<backend-url>
```

### Azure Database for PostgreSQL

```bash
az postgres flexible-server create \
  --resource-group myRG \
  --name idd-pgvector \
  --sku-name Standard_D2s_v3 \
  --admin-user pgadmin

# Enable pgvector extension
az postgres flexible-server parameter set \
  --resource-group myRG \
  --server-name idd-pgvector \
  --name azure.extensions \
  --value vector
```

---

## 📞 Support

- **Azure OpenAI Issues**: https://learn.microsoft.com/azure/ai-services/openai/
- **pgvector Setup**: https://github.com/pgvector/pgvector
- **FastAPI Docs**: https://fastapi.tiangolo.com/
- **React + Vite**: https://vitejs.dev/

---

## ✅ Validation Checklist

Before deploying:

- [ ] Azure OpenAI deployments created (`text-embedding-3-large` + `gpt-4o`)
- [ ] `.env` file configured with correct credentials
- [ ] Docker Compose running (`docker-compose ps` shows 3 services)
- [ ] Frontend accessible at http://localhost:5173
- [ ] Backend API responding at http://localhost:8000/health
- [ ] Test upload of 1-2 files and generate a sample IDD
- [ ] Downloaded .docx opens correctly in Microsoft Word
- [ ] All AI-generated sections have content (not just `[TBD]`)

---

## 🎓 Tips for Best Results

1. **Upload Diverse Documents**: Mix transcripts, slides, exports, and legacy docs for comprehensive context
2. **Name Documents Clearly**: Helps with debugging if retrieval isn't working
3. **Integration Name Matters**: Be specific — "HI-HR-2041 Employee Demographic to Avature" better than "Integration 1"
4. **Check Generated Content**: Review and fill in `[TBD]` placeholders manually
5. **User Input Sections**: Diagrams, scheduling, migration steps require manual input by design

---

**You're all set!** 🚀

Run `docker-compose up` and start generating IDDs.



# ═══════════════════════════════════════════════════════════════════════════
# IDD RAG Agent — Backend Dockerfile
# Python 3.12 with FastAPI, Azure OpenAI, asyncpg, python-docx
# ═══════════════════════════════════════════════════════════════════════════

FROM python:3.12-slim

# Set working directory
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev \
    gcc \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first (for better caching)
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY main.py .

# Create non-root user for security
RUN useradd -m -u 1000 appuser && \
    chown -R appuser:appuser /app

USER appuser

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
  CMD curl -f http://localhost:8000/health || exit 1

# Run application
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]


# Create Static Web App
az staticwebapp create \
  --name ${APP_NAME}-frontend \
  --resource-group $RESOURCE_GROUP \
  --location $LOCATION \
  --sku Standard \
  --source ./frontend

echo "✅ Static Web App created"

# Get deployment token
export SWA_DEPLOYMENT_TOKEN=$(az staticwebapp secrets list \
  --name ${APP_NAME}-frontend \
  --resource-group $RESOURCE_GROUP \
  --query "properties.apiKey" -o tsv)

# Install Azure Static Web Apps CLI
npm install -g @azure/static-web-apps-cli

echo "✅ SWA CLI installed"

# Deploy frontend
cd frontend
swa deploy ./dist \
  --deployment-token $SWA_DEPLOYMENT_TOKEN \
  --app-location ./dist \
  --output-location ./dist

echo "✅ Frontend deployed"

cd ..

# Get frontend URL
export FRONTEND_URL=$(az staticwebapp show \
  --name ${APP_NAME}-frontend \
  --resource-group $RESOURCE_GROUP \
  --query "defaultHostname" -o tsv)

echo "✅ Frontend URL: https://$FRONTEND_URL"
echo "Frontend URL: https://$FRONTEND_URL" >> ~/.idd-rag-credentials.txt


# Update backend to allow frontend domain
# We need to rebuild the image with updated CORS settings

# Edit backend/main.py CORS configuration
cd backend

# Create a temporary patch
cat > cors_patch.py << 'EOF'
import sys

# Read main.py
with open('main.py', 'r') as f:
    content = f.read()

# Get frontend URL from environment
frontend_url = sys.argv[1]

# Replace CORS allow_origins
old_cors = 'allow_origins=["*"]'
new_cors = f'allow_origins=["https://{frontend_url}", "http://localhost:5173"]'

content = content.replace(old_cors, new_cors)

# Write back
with open('main.py', 'w') as f:
    f.write(content)

print(f"✅ Updated CORS to allow: https://{frontend_url}")
EOF

# Run patch
python3 cors_patch.py $FRONTEND_URL

# Rebuild and push
docker build --platform linux/amd64 -t ${ACR_LOGIN_SERVER}/idd-backend:v1.0.1 .
docker push ${ACR_LOGIN_SERVER}/idd-backend:v1.0.1

echo "✅ Updated backend image pushed"

# Update Container App to use new image
az containerapp update \
  --name ${APP_NAME}-backend \
  --resource-group $RESOURCE_GROUP \
  --image ${ACR_LOGIN_SERVER}/idd-backend:v1.0.1

echo "✅ Backend updated with CORS configuration"

cd .. 