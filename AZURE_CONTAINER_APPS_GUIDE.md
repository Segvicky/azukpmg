# IDD System — Azure Container Apps Deployment Guide

**Platform**: Azure Container Apps Only  
**Status**: Production-Ready  
**Version**: 2.0.0  

---

## 📋 Overview

This guide covers deploying the IDD Agentic RAG system to **Azure Container Apps**, a managed container orchestration service perfect for microservices and containerized applications.

### Why Azure Container Apps?
✅ Fully managed Kubernetes without cluster management overhead  
✅ Built-in auto-scaling and load balancing  
✅ Integrated with Azure services (AI, database, storage)  
✅ Simple deployment and monitoring  
✅ Cost-effective for production workloads  

---

## 🚀 Quick Deploy (Automated)

The easiest way to deploy is using the automated script:

```bash
cd /Users/latej/Downloads/kpmgs
bash scripts/deploy-azure-container-apps.sh
```

This script handles:
1. ✅ Prerequisites validation
2. ✅ Azure resource setup
3. ✅ Backend deployment
4. ✅ Frontend deployment with backend URL
5. ✅ CORS configuration
6. ✅ Final URL generation

---

## 📋 Prerequisites

### Azure Account & CLI
```bash
# Install Azure CLI
# macOS: brew install azure-cli
# Windows: choco install azure-cli
# Linux: curl -sL https://aka.ms/InstallAzureCLIDeb | sudo bash

# Login
az login

# Set default subscription
az account set --subscription <subscription-id>
```

### Local Tools
- Docker Desktop (for building images)
- Azure CLI (for deployment)
- Git (for cloning)

### Azure Resources Required
- Azure Subscription (with enough quota)
- Azure Container Registry (or create during deployment)
- Azure OpenAI Service with deployments:
  - `text-embedding-3-large` (embeddings)
  - `gpt-4o` (generation)
- Azure PostgreSQL with pgvector extension

---

## 📊 Database Setup (PostgreSQL with pgvector)

### Quick Setup (5 commands)

```bash
# 1. Create resource group
az group create --name idd-rg --location eastus

# 2. Create PostgreSQL Flexible Server
az postgres flexible-server create \
  --resource-group idd-rg \
  --name idd-postgres \
  --location eastus \
  --admin-user postgres \
  --admin-password "<strong-password>" \
  --sku-name Standard_B2s \
  --tier Burstable \
  --storage-size 32 \
  --version 14 \
  --public-access "0.0.0.0"

# 3. Create database
az postgres flexible-server db create \
  --resource-group idd-rg \
  --server-name idd-postgres \
  --database-name idd_rag

# 4. Enable pgvector extension
PGPASSWORD="<your-password>" psql \
  -h idd-postgres.postgres.database.azure.com \
  -U postgres \
  -d idd_rag \
  -c "CREATE EXTENSION IF NOT EXISTS vector;"

# 5. Get connection string
export DATABASE_URL="postgresql://postgres:<password>@idd-postgres.postgres.database.azure.com:5432/idd_rag"
```

### Automated Setup Script

For complete automation with error handling:

```bash
bash scripts/setup-azure-database.sh
```

The script will:
- ✅ Validate prerequisites
- ✅ Create resource group (if needed)
- ✅ Create PostgreSQL Flexible Server
- ✅ Create database with pgvector extension
- ✅ Initialize schema (tables, indexes, functions)
- ✅ Generate and save connection string to `.env`

### Manual SQL Schema Initialization

If you already have a PostgreSQL server, initialize the schema:

```bash
PGPASSWORD="your-password" psql \
  -h your-server.postgres.database.azure.com \
  -U postgres \
  -d idd_rag \
  -f scripts/init-database.sql
```

The SQL script creates:
- ✅ pgvector extension
- ✅ Sessions table
- ✅ Documents table (tracks uploaded files)
- ✅ Chunks table (document chunks for processing)
- ✅ Embeddings table (vector store with pgvector)
- ✅ IDD configuration table
- ✅ IDD outputs table (generated documents)
- ✅ Generation progress tracking
- ✅ Vector search functions
- ✅ Indexes for performance
- ✅ Audit logging

---

## 🔑 Environment Variables

Create `.env` file in `idd-backend/`:

```bash
# Azure OpenAI
AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com/
AZURE_OPENAI_API_KEY=<your-api-key>
AZURE_OPENAI_API_VERSION=2024-02-01
AZURE_EMBED_DEPLOYMENT=text-embedding-3-large
AZURE_CHAT_DEPLOYMENT=gpt-4o

# Database (from setup above)
DATABASE_URL=postgresql://postgres:<password>@idd-postgres.postgres.database.azure.com:5432/idd_rag

# Server
HOST=0.0.0.0
PORT=8000
LOG_LEVEL=INFO
```

---

## 📦 Deployment Steps

### Step 1: Prepare Docker Images

Images are built during deployment, but ensure Dockerfiles are present:

```bash
# Check Dockerfiles exist
ls idd-backend/Dockerfile
ls idd-frontend/Dockerfile
```

### Step 2: Run Deployment Script

```bash
bash scripts/deploy-azure-container-apps.sh
```

The script will prompt for:
- Azure Subscription ID
- Resource Group name (creates if doesn't exist)
- Container Registry name (creates if doesn't exist)
- Container Environment name (creates if doesn't exist)

### Step 3: Verify Deployment

```bash
# Check container apps
az containerapp list --resource-group <rg-name>

# View logs
az containerapp logs show \
  --name idd-backend \
  --resource-group <rg-name>
```

---

## 🔄 Deployment Order (Automated)

The script follows this order automatically:

### 1️⃣ Backend Deployment
```bash
# Build backend image
docker build -f idd-backend/Dockerfile -t backend:latest .

# Push to registry
docker push <registry>/idd-backend:latest

# Deploy to Container Apps
az containerapp create \
  --name idd-backend \
  --image <registry>/idd-backend:latest \
  --target-port 8000 \
  --env-vars AZURE_OPENAI_ENDPOINT=... DATABASE_URL=...
```

**Output**: Backend URL (e.g., `https://idd-backend.region.azurecontainerapps.io`)

### 2️⃣ Frontend Build (with Backend URL)
```bash
# Build frontend with backend URL baked in
docker build \
  --build-arg VITE_API_URL="https://idd-backend.region.azurecontainerapps.io" \
  -f idd-frontend/Dockerfile \
  -t frontend:latest \
  idd-frontend/

# Push to registry
docker push <registry>/idd-frontend:latest
```

### 3️⃣ Frontend Deployment
```bash
# Deploy to Container Apps
az containerapp create \
  --name idd-frontend \
  --image <registry>/idd-frontend:latest \
  --target-port 5173 \
  --ingress external
```

**Output**: Frontend URL (e.g., `https://idd-frontend.region.azurecontainerapps.io`)

### 4️⃣ Backend CORS Update
```bash
# Update backend with frontend URL
az containerapp update \
  --name idd-backend \
  --set-env-vars CORS_ORIGINS="https://idd-frontend.region.azurecontainerapps.io"
```

### 5️⃣ Backend Redeploy
```bash
# Redeploy backend with updated CORS
az containerapp update \
  --name idd-backend \
  --image <registry>/idd-backend:latest
```

---

## 🌐 URLs After Deployment

After successful deployment, you'll have:

```
Frontend: https://idd-frontend.region.azurecontainerapps.io
Backend:  https://idd-backend.region.azurecontainerapps.io/health
```

---

## ⚙️ Configuration Management

### Container App Environment Variables

Backend environment variables are set during deployment:

```bash
az containerapp update \
  --name idd-backend \
  --set-env-vars \
    AZURE_OPENAI_ENDPOINT=$ENDPOINT \
    AZURE_OPENAI_API_KEY=$KEY \
    DATABASE_URL=$DB_URL \
    CORS_ORIGINS=$FRONTEND_URL
```

### Updating Secrets

For sensitive data, use Azure Key Vault:

```bash
# Create Key Vault reference
az containerapp secret set \
  --name idd-backend \
  --secrets \
    azure-key=keyvault --from-environment AZURE_OPENAI_API_KEY
```

---

## 📊 Scaling Configuration

### Backend Scaling
```bash
az containerapp update \
  --name idd-backend \
  --min-replicas 1 \
  --max-replicas 3 \
  --cpu 0.5 \
  --memory 1.0Gi
```

### Frontend Scaling
```bash
az containerapp update \
  --name idd-frontend \
  --min-replicas 1 \
  --max-replicas 2 \
  --cpu 0.25 \
  --memory 0.5Gi
```

---

## 📊 Monitoring & Logs

### View Container App Status
```bash
az containerapp show \
  --name idd-backend \
  --resource-group <rg-name> \
  --query "properties.runningStatus"
```

### Stream Logs
```bash
az containerapp logs show \
  --name idd-backend \
  --resource-group <rg-name> \
  --follow
```

### Health Check
```bash
# Backend health
curl https://idd-backend.region.azurecontainerapps.io/health

# Expected response:
# {"status":"ok","version":"2.0.0","timestamp":1234567890.123}
```

---

## 🔧 Manual Deployment (Step-by-Step)

If you prefer manual control:

### 1. Create Azure Resources

```bash
# Create resource group
az group create \
  --name idd-rg \
  --location eastus

# Create container registry
az acr create \
  --resource-group idd-rg \
  --name iddregistry \
  --sku Basic

# Create container environment
az containerapp env create \
  --name idd-env \
  --resource-group idd-rg \
  --location eastus
```

### 2. Build and Push Images

```bash
# Get registry URL
REGISTRY=$(az acr show \
  --name iddregistry \
  --resource-group idd-rg \
  --query loginServer -o tsv)

# Login to registry
az acr login --name iddregistry

# Build and push backend
docker build -f idd-backend/Dockerfile -t $REGISTRY/idd-backend:1.0 .
docker push $REGISTRY/idd-backend:1.0

# Build and push frontend (first deployment)
docker build -f idd-frontend/Dockerfile -t $REGISTRY/idd-frontend:1.0 idd-frontend/
docker push $REGISTRY/idd-frontend:1.0
```

### 3. Deploy Backend

```bash
az containerapp create \
  --name idd-backend \
  --resource-group idd-rg \
  --environment idd-env \
  --image $REGISTRY/idd-backend:1.0 \
  --target-port 8000 \
  --ingress external \
  --cpu 0.5 --memory 1.0Gi \
  --env-vars \
    AZURE_OPENAI_ENDPOINT="$AZURE_OPENAI_ENDPOINT" \
    AZURE_OPENAI_API_KEY="$AZURE_OPENAI_API_KEY" \
    DATABASE_URL="$DATABASE_URL"

# Get backend URL
BACKEND_URL=$(az containerapp show \
  --name idd-backend \
  --resource-group idd-rg \
  --query "properties.configuration.ingress.fqdn" -o tsv)
```

### 4. Rebuild Frontend with Backend URL

```bash
# Rebuild frontend with backend URL
docker build \
  --build-arg VITE_API_URL="https://$BACKEND_URL" \
  -f idd-frontend/Dockerfile \
  -t $REGISTRY/idd-frontend:1.0 \
  idd-frontend/

# Push updated image
docker push $REGISTRY/idd-frontend:1.0
```

### 5. Deploy Frontend

```bash
az containerapp create \
  --name idd-frontend \
  --resource-group idd-rg \
  --environment idd-env \
  --image $REGISTRY/idd-frontend:1.0 \
  --target-port 5173 \
  --ingress external \
  --cpu 0.25 --memory 0.5Gi

# Get frontend URL
FRONTEND_URL=$(az containerapp show \
  --name idd-frontend \
  --resource-group idd-rg \
  --query "properties.configuration.ingress.fqdn" -o tsv)
```

### 6. Update Backend CORS

```bash
# Update backend with frontend URL
az containerapp update \
  --name idd-backend \
  --resource-group idd-rg \
  --set-env-vars "CORS_ORIGINS=https://$FRONTEND_URL"

# Redeploy to apply changes
az containerapp update \
  --name idd-backend \
  --resource-group idd-rg \
  --image $REGISTRY/idd-backend:1.0
```

---

## 🔄 Updates & Redeployment

### Update Backend Code

```bash
# Rebuild image
docker build -f idd-backend/Dockerfile -t $REGISTRY/idd-backend:2.0 .
docker push $REGISTRY/idd-backend:2.0

# Update container app
az containerapp update \
  --name idd-backend \
  --resource-group idd-rg \
  --image $REGISTRY/idd-backend:2.0
```

### Update Frontend Code

```bash
# Rebuild image (with backend URL)
docker build \
  --build-arg VITE_API_URL="https://$BACKEND_URL" \
  -f idd-frontend/Dockerfile \
  -t $REGISTRY/idd-frontend:2.0 \
  idd-frontend/
docker push $REGISTRY/idd-frontend:2.0

# Update container app
az containerapp update \
  --name idd-frontend \
  --resource-group idd-rg \
  --image $REGISTRY/idd-frontend:2.0
```

---

## 🆘 Troubleshooting

### Backend Won't Start

```bash
# Check logs
az containerapp logs show --name idd-backend --resource-group idd-rg

# Common issues:
# 1. AZURE_OPENAI_API_KEY not set
# 2. DATABASE_URL unreachable
# 3. Port 8000 conflicts
```

### Frontend Can't Reach Backend

```bash
# Verify backend URL in frontend
# The VITE_API_URL must be set during docker build

# Rebuild frontend with correct URL
docker build \
  --build-arg VITE_API_URL="https://idd-backend.region.azurecontainerapps.io" \
  -f idd-frontend/Dockerfile \
  -t $REGISTRY/idd-frontend:latest \
  idd-frontend/
docker push $REGISTRY/idd-frontend:latest

# Redeploy
az containerapp update \
  --name idd-frontend \
  --resource-group idd-rg \
  --image $REGISTRY/idd-frontend:latest
```

### CORS Errors

```bash
# Verify CORS_ORIGINS is set correctly
az containerapp show \
  --name idd-backend \
  --resource-group idd-rg \
  --query "properties.template.containers[0].env"

# Update CORS and redeploy
az containerapp update \
  --name idd-backend \
  --resource-group idd-rg \
  --set-env-vars "CORS_ORIGINS=https://idd-frontend.region.azurecontainerapps.io"
```

---

## 📊 Performance Tuning

### Resource Allocation

**Backend** (data processing, AI calls):
```
CPU: 0.5-1.0 cores
Memory: 1.0-2.0 GB
Replicas: 2-3
```

**Frontend** (UI serving):
```
CPU: 0.25 cores
Memory: 0.5 GB
Replicas: 1-2
```

### Auto-scaling Rules

Container Apps automatically scales based on:
- CPU utilization (default: 70%)
- Memory usage (default: 80%)
- HTTP requests per second

---

## 💾 Backup & Recovery

### Database Backups

```bash
# Backup PostgreSQL database
pg_dump -h <host> -U <user> -d idd_rag > backup_$(date +%Y%m%d).sql

# Restore from backup
psql -h <host> -U <user> -d idd_rag < backup_20250227.sql
```

### Container App Revisions

Container Apps maintains revision history:

```bash
# List all revisions
az containerapp revision list \
  --name idd-backend \
  --resource-group idd-rg

# Rollback to previous revision
az containerapp revision set-active \
  --name idd-backend \
  --resource-group idd-rg \
  --revision <revision-name>
```

---

## 🔒 Security Best Practices

### Use Azure Key Vault for Secrets

```bash
# Store API key in Key Vault
az keyvault create --name idd-vault --resource-group idd-rg

az keyvault secret set \
  --vault-name idd-vault \
  --name azure-openai-key \
  --value $AZURE_OPENAI_API_KEY
```

### Enable HTTPS Only

```bash
# Already enabled by default in Container Apps
# All FQDN URLs are automatically HTTPS
```

### Network Security

```bash
# Container Apps support network isolation through VNets
# Configure when creating container environment
az containerapp env create \
  --name idd-env \
  --resource-group idd-rg \
  --location eastus \
  --infrastructure-resource-group idd-env-rg \
  --subnet $SUBNET_ID
```

---

## 📞 Support & Resources

- **Azure Container Apps Docs**: https://learn.microsoft.com/en-us/azure/container-apps/
- **Azure CLI Reference**: https://learn.microsoft.com/en-us/cli/azure/
- **FastAPI Docs**: https://fastapi.tiangolo.com
- **React Docs**: https://react.dev

---

**Status**: Production Ready ✅  
**Last Updated**: February 27, 2025  
**Version**: 2.0.0
