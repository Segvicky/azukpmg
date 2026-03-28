#!/bin/bash
################################################################################
# IDD Agentic RAG System — Azure Container Apps Deployment Script
# 
# Deploys both backend and frontend to Azure Container Apps with proper
# environment variable handling, CORS configuration, and URL routing.
#
# Deployment Order:
# 1. Deploy backend → get URL
# 2. Build frontend with backend URL baked in
# 3. Push frontend to registry
# 4. Deploy frontend → get URL
# 5. Update backend CORS with frontend URL
# 6. Redeploy backend
################################################################################

set -e

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# Azure settings
AZURE_SUBSCRIPTION="${AZURE_SUBSCRIPTION:-}"
AZURE_RESOURCE_GROUP="${AZURE_RESOURCE_GROUP:-}"
AZURE_CONTAINER_REGISTRY="${AZURE_CONTAINER_REGISTRY:-}"
AZURE_CONTAINER_ENV="${AZURE_CONTAINER_ENV:-idd-env}"
AZURE_REGION="${AZURE_REGION:-eastus}"

# Image names
BACKEND_IMAGE_NAME="idd-backend"
FRONTEND_IMAGE_NAME="idd-frontend"
VERSION="${VERSION:-latest}"

# Container app names
BACKEND_APP_NAME="idd-backend"
FRONTEND_APP_NAME="idd-frontend"

################################################################################
# UTILITY FUNCTIONS
################################################################################

log_info() {
    echo -e "${BLUE}ℹ ${1}${NC}"
}

log_success() {
    echo -e "${GREEN}✓ ${1}${NC}"
}

log_error() {
    echo -e "${RED}✗ ${1}${NC}"
}

log_warning() {
    echo -e "${YELLOW}⚠ ${1}${NC}"
}

print_header() {
    echo ""
    echo -e "${BLUE}═══════════════════════════════════════════════════════════════${NC}"
    echo -e "${BLUE}  ${1}${NC}"
    echo -e "${BLUE}═══════════════════════════════════════════════════════════════${NC}"
    echo ""
}

################################################################################
# VALIDATION & SETUP
################################################################################

validate_prerequisites() {
    print_header "Validating Prerequisites"
    
    # Check Azure CLI
    if ! command -v az &> /dev/null; then
        log_error "Azure CLI not found. Install from: https://docs.microsoft.com/cli/azure/install-azure-cli"
        exit 1
    fi
    log_success "Azure CLI installed"
    
    # Check Docker
    if ! command -v docker &> /dev/null; then
        log_error "Docker not found. Install from: https://www.docker.com/products/docker-desktop"
        exit 1
    fi
    log_success "Docker installed"
    
    # Check if logged in to Azure
    if ! az account show &> /dev/null; then
        log_error "Not logged into Azure. Run: az login"
        exit 1
    fi
    log_success "Azure CLI authenticated"
    
    # Check required files
    if [ ! -f "$PROJECT_ROOT/idd-backend/Dockerfile" ]; then
        log_error "Backend Dockerfile not found"
        exit 1
    fi
    if [ ! -f "$PROJECT_ROOT/idd-frontend/Dockerfile" ]; then
        log_error "Frontend Dockerfile not found"
        exit 1
    fi
    log_success "Dockerfiles found"
}

setup_azure_resources() {
    print_header "Azure Resource Configuration"
    
    # Get subscription if not set
    if [ -z "$AZURE_SUBSCRIPTION" ]; then
        log_info "Available subscriptions:"
        az account list --query "[].{Name:name, ID:id, IsDefault:isDefault}" -o table
        read -p "Enter subscription ID (or name): " AZURE_SUBSCRIPTION
    fi
    
    az account set --subscription "$AZURE_SUBSCRIPTION"
    log_success "Subscription set: $AZURE_SUBSCRIPTION"
    
    # Get resource group if not set
    if [ -z "$AZURE_RESOURCE_GROUP" ]; then
        log_info "Available resource groups:"
        az group list --query "[].name" -o table || log_warning "No resource groups found"
        read -p "Enter resource group name (or create new): " AZURE_RESOURCE_GROUP
        
        # Check if RG exists, create if not
        if ! az group exists --name "$AZURE_RESOURCE_GROUP" | grep -q true; then
            log_info "Creating resource group: $AZURE_RESOURCE_GROUP"
            az group create --name "$AZURE_RESOURCE_GROUP" --location "$AZURE_REGION"
            log_success "Resource group created"
        fi
    fi
    log_success "Resource group: $AZURE_RESOURCE_GROUP"
    
    # Get container registry if not set
    if [ -z "$AZURE_CONTAINER_REGISTRY" ]; then
        log_info "Available container registries:"
        az acr list --resource-group "$AZURE_RESOURCE_GROUP" --query "[].name" -o table || log_warning "No registries found"
        read -p "Enter container registry name (or create new): " AZURE_CONTAINER_REGISTRY
        
        # Check if registry exists, create if not
        if ! az acr show --name "$AZURE_CONTAINER_REGISTRY" --resource-group "$AZURE_RESOURCE_GROUP" &> /dev/null; then
            log_info "Creating container registry: $AZURE_CONTAINER_REGISTRY"
            az acr create \
                --resource-group "$AZURE_RESOURCE_GROUP" \
                --name "$AZURE_CONTAINER_REGISTRY" \
                --sku Basic \
                --admin-enabled true
            log_success "Container registry created"
        fi
    fi
    log_success "Container registry: $AZURE_CONTAINER_REGISTRY"
    
    # Get container environment if not set (or create)
    if [ -z "$AZURE_CONTAINER_ENV" ]; then
        read -p "Enter container environment name: " AZURE_CONTAINER_ENV
    fi
    
    # Check if container environment exists
    if ! az containerapp env show \
        --resource-group "$AZURE_RESOURCE_GROUP" \
        --name "$AZURE_CONTAINER_ENV" &> /dev/null; then
        log_info "Creating container environment: $AZURE_CONTAINER_ENV"
        az containerapp env create \
            --resource-group "$AZURE_RESOURCE_GROUP" \
            --name "$AZURE_CONTAINER_ENV" \
            --location "$AZURE_REGION"
        log_success "Container environment created"
    fi
    log_success "Container environment: $AZURE_CONTAINER_ENV"
}

################################################################################
# DOCKER BUILD & PUSH
################################################################################

build_and_push_backend() {
    print_header "Step 1: Building & Pushing Backend Image"
    
    REGISTRY_URL=$(az acr show --name "$AZURE_CONTAINER_REGISTRY" --resource-group "$AZURE_RESOURCE_GROUP" --query loginServer -o tsv)
    BACKEND_FULL_IMAGE="$REGISTRY_URL/$BACKEND_IMAGE_NAME:$VERSION"
    
    log_info "Building backend image: $BACKEND_FULL_IMAGE"
    docker build \
        -f "$PROJECT_ROOT/idd-backend/Dockerfile" \
        -t "$BACKEND_FULL_IMAGE" \
        "$PROJECT_ROOT"
    log_success "Backend image built"
    
    # Login to ACR
    log_info "Authenticating with Azure Container Registry..."
    az acr login --name "$AZURE_CONTAINER_REGISTRY"
    
    # Push image
    log_info "Pushing backend image to registry..."
    docker push "$BACKEND_FULL_IMAGE"
    log_success "Backend image pushed: $BACKEND_FULL_IMAGE"
    
    echo "$BACKEND_FULL_IMAGE"
}

deploy_backend() {
    print_header "Step 2: Deploying Backend Container App"
    
    REGISTRY_URL=$(az acr show --name "$AZURE_CONTAINER_REGISTRY" --resource-group "$AZURE_RESOURCE_GROUP" --query loginServer -o tsv)
    BACKEND_FULL_IMAGE="$REGISTRY_URL/$BACKEND_IMAGE_NAME:$VERSION"
    
    log_info "Deploying backend: $BACKEND_APP_NAME"
    
    # Get ACR credentials
    REGISTRY_USERNAME=$(az acr credential show --name "$AZURE_CONTAINER_REGISTRY" --resource-group "$AZURE_RESOURCE_GROUP" --query "username" -o tsv)
    REGISTRY_PASSWORD=$(az acr credential show --name "$AZURE_CONTAINER_REGISTRY" --resource-group "$AZURE_RESOURCE_GROUP" --query "passwords[0].value" -o tsv)
    
    # Deploy or update container app
    if az containerapp show \
        --resource-group "$AZURE_RESOURCE_GROUP" \
        --name "$BACKEND_APP_NAME" &> /dev/null; then
        log_info "Updating existing backend app..."
        az containerapp update \
            --resource-group "$AZURE_RESOURCE_GROUP" \
            --name "$BACKEND_APP_NAME" \
            --image "$BACKEND_FULL_IMAGE" \
            --registry-server "$REGISTRY_URL" \
            --registry-username "$REGISTRY_USERNAME" \
            --registry-password "$REGISTRY_PASSWORD"
    else
        log_info "Creating new backend app..."
        az containerapp create \
            --resource-group "$AZURE_RESOURCE_GROUP" \
            --name "$BACKEND_APP_NAME" \
            --environment "$AZURE_CONTAINER_ENV" \
            --image "$BACKEND_FULL_IMAGE" \
            --target-port 8000 \
            --ingress 'external' \
            --registry-server "$REGISTRY_URL" \
            --registry-username "$REGISTRY_USERNAME" \
            --registry-password "$REGISTRY_PASSWORD" \
            --cpu 0.5 \
            --memory 1.0Gi \
            --min-replicas 1 \
            --max-replicas 3 \
            --env-vars \
                "AZURE_OPENAI_ENDPOINT=${AZURE_OPENAI_ENDPOINT}" \
                "AZURE_OPENAI_API_KEY=${AZURE_OPENAI_API_KEY}" \
                "AZURE_OPENAI_API_VERSION=2024-02-01" \
                "AZURE_EMBED_DEPLOYMENT=text-embedding-3-large" \
                "AZURE_CHAT_DEPLOYMENT=gpt-4o" \
                "DATABASE_URL=${DATABASE_URL}" \
                "HOST=0.0.0.0" \
                "PORT=8000" \
                "LOG_LEVEL=INFO"
    fi
    
    log_success "Backend deployed"
    
    # Get backend URL
    BACKEND_URL=$(az containerapp show \
        --resource-group "$AZURE_RESOURCE_GROUP" \
        --name "$BACKEND_APP_NAME" \
        --query "properties.configuration.ingress.fqdn" -o tsv)
    
    if [ -z "$BACKEND_URL" ]; then
        log_error "Could not retrieve backend URL"
        exit 1
    fi
    
    BACKEND_URL="https://$BACKEND_URL"
    log_success "Backend URL: $BACKEND_URL"
    
    echo "$BACKEND_URL"
}

build_and_push_frontend() {
    print_header "Step 3: Building & Pushing Frontend Image (with Backend URL)"
    
    BACKEND_URL=$1
    REGISTRY_URL=$(az acr show --name "$AZURE_CONTAINER_REGISTRY" --resource-group "$AZURE_RESOURCE_GROUP" --query loginServer -o tsv)
    FRONTEND_FULL_IMAGE="$REGISTRY_URL/$FRONTEND_IMAGE_NAME:$VERSION"
    
    log_info "Building frontend image with backend URL: $BACKEND_URL"
    
    # Build frontend with backend URL as build arg
    docker build \
        -f "$PROJECT_ROOT/idd-frontend/Dockerfile" \
        --build-arg VITE_API_URL="$BACKEND_URL" \
        -t "$FRONTEND_FULL_IMAGE" \
        "$PROJECT_ROOT/idd-frontend"
    log_success "Frontend image built"
    
    # Push image
    log_info "Pushing frontend image to registry..."
    docker push "$FRONTEND_FULL_IMAGE"
    log_success "Frontend image pushed: $FRONTEND_FULL_IMAGE"
    
    echo "$FRONTEND_FULL_IMAGE"
}

deploy_frontend() {
    print_header "Step 4: Deploying Frontend Container App"
    
    REGISTRY_URL=$(az acr show --name "$AZURE_CONTAINER_REGISTRY" --resource-group "$AZURE_RESOURCE_GROUP" --query loginServer -o tsv)
    FRONTEND_FULL_IMAGE="$REGISTRY_URL/$FRONTEND_IMAGE_NAME:$VERSION"
    
    log_info "Deploying frontend: $FRONTEND_APP_NAME"
    
    # Get ACR credentials
    REGISTRY_USERNAME=$(az acr credential show --name "$AZURE_CONTAINER_REGISTRY" --resource-group "$AZURE_RESOURCE_GROUP" --query "username" -o tsv)
    REGISTRY_PASSWORD=$(az acr credential show --name "$AZURE_CONTAINER_REGISTRY" --resource-group "$AZURE_RESOURCE_GROUP" --query "passwords[0].value" -o tsv)
    
    # Deploy or update container app
    if az containerapp show \
        --resource-group "$AZURE_RESOURCE_GROUP" \
        --name "$FRONTEND_APP_NAME" &> /dev/null; then
        log_info "Updating existing frontend app..."
        az containerapp update \
            --resource-group "$AZURE_RESOURCE_GROUP" \
            --name "$FRONTEND_APP_NAME" \
            --image "$FRONTEND_FULL_IMAGE" \
            --registry-server "$REGISTRY_URL" \
            --registry-username "$REGISTRY_USERNAME" \
            --registry-password "$REGISTRY_PASSWORD"
    else
        log_info "Creating new frontend app..."
        az containerapp create \
            --resource-group "$AZURE_RESOURCE_GROUP" \
            --name "$FRONTEND_APP_NAME" \
            --environment "$AZURE_CONTAINER_ENV" \
            --image "$FRONTEND_FULL_IMAGE" \
            --target-port 5173 \
            --ingress 'external' \
            --registry-server "$REGISTRY_URL" \
            --registry-username "$REGISTRY_USERNAME" \
            --registry-password "$REGISTRY_PASSWORD" \
            --cpu 0.25 \
            --memory 0.5Gi \
            --min-replicas 1 \
            --max-replicas 2
    fi
    
    log_success "Frontend deployed"
    
    # Get frontend URL
    FRONTEND_URL=$(az containerapp show \
        --resource-group "$AZURE_RESOURCE_GROUP" \
        --name "$FRONTEND_APP_NAME" \
        --query "properties.configuration.ingress.fqdn" -o tsv)
    
    if [ -z "$FRONTEND_URL" ]; then
        log_error "Could not retrieve frontend URL"
        exit 1
    fi
    
    FRONTEND_URL="https://$FRONTEND_URL"
    log_success "Frontend URL: $FRONTEND_URL"
    
    echo "$FRONTEND_URL"
}

update_backend_cors() {
    print_header "Step 5: Updating Backend CORS Settings"
    
    FRONTEND_URL=$1
    
    log_info "Updating backend CORS with frontend URL: $FRONTEND_URL"
    
    # Update backend with new CORS settings
    az containerapp update \
        --resource-group "$AZURE_RESOURCE_GROUP" \
        --name "$BACKEND_APP_NAME" \
        --set-env-vars "CORS_ORIGINS=$FRONTEND_URL"
    
    log_success "Backend CORS updated"
}

redeploy_backend() {
    print_header "Step 6: Redeploying Backend with Updated CORS"
    
    REGISTRY_URL=$(az acr show --name "$AZURE_CONTAINER_REGISTRY" --resource-group "$AZURE_RESOURCE_GROUP" --query loginServer -o tsv)
    BACKEND_FULL_IMAGE="$REGISTRY_URL/$BACKEND_IMAGE_NAME:$VERSION"
    
    log_info "Redeploying backend..."
    
    # Get ACR credentials
    REGISTRY_USERNAME=$(az acr credential show --name "$AZURE_CONTAINER_REGISTRY" --resource-group "$AZURE_RESOURCE_GROUP" --query "username" -o tsv)
    REGISTRY_PASSWORD=$(az acr credential show --name "$AZURE_CONTAINER_REGISTRY" --resource-group "$AZURE_RESOURCE_GROUP" --query "passwords[0].value" -o tsv)
    
    az containerapp update \
        --resource-group "$AZURE_RESOURCE_GROUP" \
        --name "$BACKEND_APP_NAME" \
        --image "$BACKEND_FULL_IMAGE" \
        --registry-server "$REGISTRY_URL" \
        --registry-username "$REGISTRY_USERNAME" \
        --registry-password "$REGISTRY_PASSWORD"
    
    log_success "Backend redeployed with updated CORS"
}

################################################################################
# MAIN DEPLOYMENT FLOW
################################################################################

main() {
    print_header "IDD System — Azure Container Apps Deployment"
    
    # Step 0: Validation & Setup
    validate_prerequisites
    setup_azure_resources
    
    # Step 1: Build and push backend
    BACKEND_IMAGE=$(build_and_push_backend)
    
    # Step 2: Deploy backend and get URL
    BACKEND_URL=$(deploy_backend)
    
    # Step 3: Build and push frontend with backend URL
    FRONTEND_IMAGE=$(build_and_push_frontend "$BACKEND_URL")
    
    # Step 4: Deploy frontend and get URL
    FRONTEND_URL=$(deploy_frontend)
    
    # Step 5: Update backend CORS
    update_backend_cors "$FRONTEND_URL"
    
    # Step 6: Redeploy backend
    redeploy_backend
    
    # Final summary
    print_header "Deployment Complete ✓"
    
    echo -e "${GREEN}Deployment Summary:${NC}"
    echo ""
    echo "Backend URL:  $BACKEND_URL"
    echo "Frontend URL: $FRONTEND_URL"
    echo ""
    echo "Container Apps:"
    echo "  - Backend:  $BACKEND_APP_NAME"
    echo "  - Frontend: $FRONTEND_APP_NAME"
    echo ""
    echo "Resource Group: $AZURE_RESOURCE_GROUP"
    echo "Container Registry: $AZURE_CONTAINER_REGISTRY"
    echo "Container Environment: $AZURE_CONTAINER_ENV"
    echo ""
    echo -e "${GREEN}Your IDD system is now live!${NC}"
    echo ""
}

# Run main if script is executed directly
if [ "${BASH_SOURCE[0]}" == "${0}" ]; then
    main "$@"
fi
