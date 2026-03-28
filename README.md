# IDD Agentic RAG System

A production-ready **Integration Design Document (IDD)** generation system powered by Azure OpenAI and RAG (Retrieval-Augmented Generation), deployed on Azure Container Apps.

## ✨ Features

- **📄 Multi-Format Document Support**: Upload Word docs, Excel sheets, PowerPoint presentations, and text files
- **🧠 AI-Powered Generation**: Uses Azure GPT-4o to generate IDD sections based on your content
- **🔍 Semantic Search**: pgvector-based retrieval for accurate context matching
- **📊 Structured Data Extraction**: Automatically extracts field mappings, lookup tables, and requirements
- **📝 Professional Word Output**: Generates formatted KPMG-branded IDD documents
- **🎯 Real-Time Progress**: Live streaming updates during document generation
- **⚡ Production Ready**: Azure Container Apps deployment, health checks, comprehensive logging

## 🏗️ Architecture

```
Azure Container Apps (Frontend - React + Vite)
    ↓ HTTPS
Azure Container Apps (Backend - FastAPI + Uvicorn)
    ↓ SQL/Vector Ops
Azure PostgreSQL + pgvector (Vector Store)
    ↓ REST API
Azure OpenAI (GPT-4o, text-embedding-3-large)
```

## 🚀 Quick Start — Azure Container Apps (5 Minutes)

### Prerequisites
- **Azure Account** with subscription
- **Azure CLI** (`az` command)
- **Docker Desktop** for local image building
- **Azure OpenAI Service** with deployments:
  - `text-embedding-3-large` (embeddings)
  - `gpt-4o` (text generation)
- **Azure Database for PostgreSQL** with `pgvector` extension

### Automated Deployment

```bash
# 1. Clone repository
cd kpmgs

# 2. Set environment variables
export AZURE_OPENAI_ENDPOINT="https://<resource>.openai.azure.com/"
export AZURE_OPENAI_API_KEY="<your-api-key>"
export DATABASE_URL="postgresql://user:password@host:5432/idd_rag"

# 3. Run deployment script (handles all 6 steps)
bash scripts/deploy-azure-container-apps.sh
```

**The script will automatically:**
1. ✅ Deploy backend to Azure Container Apps → get URL
2. ✅ Build frontend image with backend URL baked in
3. ✅ Deploy frontend to Azure Container Apps → get URL
4. ✅ Configure CORS on backend with frontend URL
5. ✅ Redeploy backend with updated CORS settings
6. ✅ Output production URLs for both services

### Access Your Deployment
After deployment completes, open:
```
https://idd-frontend.<region>.azurecontainerapps.io
```

## 📋 How to Use

### Phase 1: Upload Documents
- Drag and drop your integration documents:
  - Transcripts (.docx, .txt)
  - Presentations (.pptx)
  - JIRA exports (.xlsx, .csv)
  - Legacy docs (.docx, .xlsx)
- Click **"Embed Files"** to process

### Phase 2: Configure IDD
- **Integration Name**: e.g., "HI-HR-2041 — Employee Demographic to Avature"
- **Target System**: e.g., "Avature", "Workday", "SAP"
- **Enable Sections**: Toggle which sections to generate
- Click **"Generate IDD"**

### Phase 3: Monitor Generation
- Watch real-time progress:
  - Documents extracted
  - Generating requirements...
  - Building field mapping...
  - Creating Word document...

### Phase 4: Download
- Click **"Download IDD"** to get your formatted Word document

## 🛠️ Development (Local)

### Local Setup

```bash
# Backend
cd idd-backend
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows
pip install -r requirements.txt
cp .env.example .env
# Configure .env with your Azure credentials
uvicorn main:app --reload

# Frontend (in another terminal)
cd idd-frontend
npm install
npm run dev
```

**Local URLs:**
- Frontend: http://localhost:5173
- Backend: http://localhost:8000
- Health check: http://localhost:8000/health

### Project Structure

```
kpmgs/
├── idd-backend/                          # FastAPI backend
│   ├── main.py                           # Application entry point
│   ├── requirements.txt                  # Python dependencies
│   ├── Dockerfile                        # Container config
│   ├── .env.example                      # Environment template
│   └── QUICKSTART.md                     # Backend guide
├── idd-frontend/                         # React frontend
│   ├── src/
│   │   ├── App.jsx                      # Main component
│   │   ├── main.jsx                     # Entry point
│   │   └── assets/
│   ├── package.json                      # Dependencies
│   ├── vite.config.js                    # Build config
│   ├── Dockerfile                       # Container config (multi-stage)
│   └── README.md                        # Frontend guide
├── scripts/
│   └── deploy-azure-container-apps.sh   # Automated Azure deployment
└── AZURE_CONTAINER_APPS_GUIDE.md        # Complete Azure deployment guide
```

## 📦 API Reference

### Upload Documents
```http
POST /upload?session_id=<uuid>
Content-Type: multipart/form-data

files: [document1.docx, document2.xlsx, ...]
```

### Generate IDD
```http
POST /generate
Content-Type: application/json

{
  "session_id": "uuid",
  "integration_name": "HI-HR-2041 — Employee Demographic to Avature",
  "target_system": "Avature",
  "enabled_sections": ["idd_table", "s1_overview", "s1_2", "s1_3", "s2", "s3", "s5", "s8_1"]
}
```

Response: Server-Sent Events stream
```
event: progress
data: {"step":"s1_overview","pct":30}

event: complete
data: {"doc_b64":"...","filename":"IDD_....docx"}
```

### Health Check
```http
GET /health
```

## � Deployment

### Azure Container Apps (Production)
Complete guide with step-by-step instructions and automated script:
→ **[AZURE_CONTAINER_APPS_GUIDE.md](AZURE_CONTAINER_APPS_GUIDE.md)**

**Quick deploy:**
```bash
bash scripts/deploy-azure-container-apps.sh
```

The script handles:
- Azure resource creation (registry, environment, resource group)
- Backend deployment and URL retrieval
- Frontend image build with backend URL
- Frontend deployment and URL retrieval
- CORS configuration
- Backend redeploy with frontend URL

## ⚙️ Configuration

### Azure Deployment Environment Variables

Set these before running the deployment script:

```bash
# Azure OpenAI Service
export AZURE_OPENAI_ENDPOINT="https://<resource>.openai.azure.com/"
export AZURE_OPENAI_API_KEY="<your-api-key>"
export AZURE_OPENAI_API_VERSION="2024-02-01"
export AZURE_EMBED_DEPLOYMENT="text-embedding-3-large"
export AZURE_CHAT_DEPLOYMENT="gpt-4o"

# Database
export DATABASE_URL="postgresql://user:password@host:5432/idd_rag"

# Azure
export AZURE_SUBSCRIPTION_ID="<subscription-id>"
export AZURE_RESOURCE_GROUP="idd-rg"
export AZURE_REGISTRY_NAME="iddregistry"
export AZURE_CONTAINER_ENV="idd-env"
export AZURE_LOCATION="eastus"
```

### Local Development Environment Variables

Edit `idd-backend/.env`:
```env
AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com/
AZURE_OPENAI_API_KEY=<your-api-key>
AZURE_OPENAI_API_VERSION=2024-02-01
AZURE_EMBED_DEPLOYMENT=text-embedding-3-large
AZURE_CHAT_DEPLOYMENT=gpt-4o
DATABASE_URL=postgresql://user:password@localhost:5432/idd_rag
HOST=0.0.0.0
PORT=8000
LOG_LEVEL=INFO
```

Edit `idd-frontend/.env`:
```env
VITE_API_URL=http://localhost:8000
```

## Configuration Reference

| Variable | Required | Description | Location |
|----------|----------|-------------|----------|
| `AZURE_OPENAI_ENDPOINT` | ✅ | Azure OpenAI service endpoint | Backend |
| `AZURE_OPENAI_API_KEY` | ✅ | Azure OpenAI API key | Backend |
| `AZURE_OPENAI_API_VERSION` | ❌ | API version (default: `2024-02-01`) | Backend |
| `AZURE_EMBED_DEPLOYMENT` | ❌ | Embedding model (default: `text-embedding-3-large`) | Backend |
| `AZURE_CHAT_DEPLOYMENT` | ❌ | Chat model (default: `gpt-4o`) | Backend |
| `DATABASE_URL` | ✅ | PostgreSQL connection string | Backend |
| `VITE_API_URL` | ✅ | Backend URL (set during Azure deployment) | Frontend |
| `CORS_ORIGINS` | ❌ | Frontend URL for CORS (set during Azure deployment) | Backend |

## 📊 Performance

- **Document Processing**: 100+ pages in <30 seconds
- **Section Generation**: 10-20 seconds per section
- **Word Document Build**: 5-10 seconds
- **Concurrent Sessions**: Support for multiple users
- **Vector Search**: Millisecond-scale semantic queries

## 🔒 Security

- Azure Key Vault integration ready
- CORS properly configured
- Environment secrets management
- Health checks & monitoring ready
- Audit logging support

## 🚨 Troubleshooting

### "Connection to database failed"
```bash
# Verify PostgreSQL is running and pgvector extension is installed
docker-compose logs postgres

# Check DATABASE_URL in .env
```

### "Azure OpenAI credentials invalid"
```bash
# Verify in Azure Portal:
# 1. Resource exists in correct region
# 2. Deployments: text-embedding-3-large, gpt-4o
# 3. API key hasn't expired
```

### "Frontend can't reach backend"
```bash
# Verify VITE_API_URL matches backend URL
# Check CORS configuration in main.py
# Ensure backend is running on port 8000
```

## 📚 Additional Resources

- [Azure Container Apps Deployment Guide](AZURE_CONTAINER_APPS_GUIDE.md) — Complete step-by-step guide
- [Deployment Script](scripts/deploy-azure-container-apps.sh) — Automated 6-step deployment
- [Backend Quickstart](idd-backend/QUICKSTART.md)
- [Frontend README](idd-frontend/README.md)
- [Azure Container Apps Documentation](https://learn.microsoft.com/en-us/azure/container-apps/)
- [Azure OpenAI Docs](https://learn.microsoft.com/azure/ai-services/openai/)
- [pgvector Documentation](https://github.com/pgvector/pgvector)

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request

## 📄 License

KPMG Internal Use Only

## 📞 Support

For deployment issues:
1. Check [Azure Container Apps Deployment Guide](AZURE_CONTAINER_APPS_GUIDE.md)
2. Review deployment script output: `bash scripts/deploy-azure-container-apps.sh`
3. Check Azure Container App logs in Azure Portal
4. Contact the development team

---

**Version**: 2.0.0 — Azure Container Apps Edition  
**Last Updated**: February 27, 2025  
**Deployment Method**: Azure Container Apps Only
