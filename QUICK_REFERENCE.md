# Azure Container Apps Deployment — Quick Reference

## 🚀 Deploy in 5 Steps

```bash
# 1. Navigate to project
cd /Users/latej/Downloads/kpmgs

# 2. Set environment variables
export AZURE_OPENAI_ENDPOINT="https://resource.openai.azure.com/"
export AZURE_OPENAI_API_KEY="your-key"
export DATABASE_URL="postgresql://user:pass@host:5432/idd_rag"

# 3. Run deployment script
bash scripts/deploy-azure-container-apps.sh

# 4. Answer prompts (or press Enter for defaults)
# 5. Wait for deployment to complete
```

## 🎯 Deployment Architecture

```
Backend Deployment → Get URL
        ↓
Frontend Build (with backend URL)
        ↓
Frontend Deployment → Get URL
        ↓
Backend CORS Config
        ↓
Backend Redeploy ✓
```

## 📍 Service URLs

After deployment:
```
Frontend:  https://idd-frontend.<REGION>.azurecontainerapps.io
Backend:   https://idd-backend.<REGION>.azurecontainerapps.io
```

## 🔑 Key Commands

### Deployment
```bash
# Deploy to Azure Container Apps
bash scripts/deploy-azure-container-apps.sh

# Update backend code
docker build -f idd-backend/Dockerfile -t backend:v2 .
docker push <registry>/idd-backend:v2
az containerapp update --name idd-backend --resource-group idd-rg --image <registry>/idd-backend:v2

# Update frontend code
docker build --build-arg VITE_API_URL="https://idd-backend.<region>.azurecontainerapps.io" \
  -f idd-frontend/Dockerfile -t frontend:v2 idd-frontend/
docker push <registry>/idd-frontend:v2
az containerapp update --name idd-frontend --resource-group idd-rg --image <registry>/idd-frontend:v2
```

### Monitoring
```bash
# Backend logs
az containerapp logs show --name idd-backend --resource-group idd-rg --follow

# Frontend logs
az containerapp logs show --name idd-frontend --resource-group idd-rg --follow

# Check status
az containerapp show --name idd-backend --resource-group idd-rg --query "properties.runningStatus"
```

### Local Development
```bash
# Frontend (local)
cd idd-frontend
npm install
npm run dev

# Backend (local)
cd idd-backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

## 📋 Environment Variables (Required)

```bash
# Export before deployment
export AZURE_OPENAI_ENDPOINT="https://resource.openai.azure.com/"
export AZURE_OPENAI_API_KEY="your-api-key"
export DATABASE_URL="postgresql://user:password@host:5432/idd_rag"
```

## 🔗 URLs After Deployment

| Service | URL |
|---------|-----|
| Frontend | https://idd-frontend.<region>.azurecontainerapps.io |
| Backend | https://idd-backend.<region>.azurecontainerapps.io |
| Backend Docs | https://idd-backend.<region>.azurecontainerapps.io/docs |
| Health Check | https://idd-backend.<region>.azurecontainerapps.io/health |

## 🆘 Common Issues & Fixes

| Problem | Fix |
|---------|-----|
| "Backend URL not found" | Wait 2-3 min (Container Apps initializes slowly) |
| "Frontend can't reach backend" | Check VITE_API_URL in build args |
| "CORS errors" | Backend redeploy with frontend URL happens automatically |
| "Docker command not found" | Install Docker Desktop |
| "Azure authentication failed" | Run `az login` and set subscription |
| "Script permission denied" | Run `chmod +x scripts/deploy-azure-container-apps.sh` |

## 📚 Complete Documentation

- **Azure Deployment Guide**: [AZURE_CONTAINER_APPS_GUIDE.md](AZURE_CONTAINER_APPS_GUIDE.md) ← START HERE
- **Deployment Summary**: [DEPLOYMENT_SUMMARY.md](DEPLOYMENT_SUMMARY.md)
- **Main README**: [README.md](README.md)
- **Backend**: [idd-backend/QUICKSTART.md](idd-backend/QUICKSTART.md)
- **Frontend**: [idd-frontend/README.md](idd-frontend/README.md)

## ✅ Pre-Deployment Checklist

- [ ] Azure subscription and account
- [ ] Azure CLI installed: `az --version`
- [ ] Docker Desktop installed: `docker --version`
- [ ] Azure OpenAI resource created
- [ ] PostgreSQL database ready
- [ ] Azure credentials exported (AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY, DATABASE_URL)
- [ ] Logged into Azure: `az login`
- [ ] Default subscription set: `az account set --subscription <id>`

## 🎯 Application Workflow

```
1. Open https://idd-frontend.region.azurecontainerapps.io
   ↓
2. Upload Documents (drag-drop)
   ↓
3. Configure IDD
   - Integration Name
   - Target System
   - Select Sections
   ↓
4. Generate IDD
   - Real-time progress shown
   - AI generates sections
   - Word document created
   ↓
5. Download
   - Download .docx file
```

## ⚡ Key Facts

✅ **Fully Automated**: Script handles all 6 deployment steps  
✅ **Zero Manual Configuration**: Environment variables only  
✅ **CORS Handled Automatically**: Backend redeployed with frontend URL  
✅ **Production Ready**: Health checks, logging, auto-scaling  
✅ **Cost Efficient**: Serverless billing, scales with demand  
✅ **Secure**: HTTPS by default, managed SSL/TLS

## 🚀 Deployment Path

```
Local Dev → Staging → Production
  ↓         ↓          ↓
Docker   Docker    Kubernetes
Compose  Image     Manifests
```

## 📞 Quick Links

- **FastAPI**: https://fastapi.tiangolo.com
- **React**: https://react.dev
- **Docker**: https://www.docker.com
- **Kubernetes**: https://kubernetes.io
- **Azure OpenAI**: https://azure.microsoft.com/en-us/products/ai-services/openai/

---

**Version**: 2.0.0  
**Last Updated**: February 27, 2025  
**Status**: Production Ready ✅
