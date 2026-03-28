#!/bin/bash
# Production deployment script for IDD System

set -e

echo "🚀 Starting production deployment..."

# Configuration
REGISTRY="${DOCKER_REGISTRY:-your-registry.azurecr.io}"
VERSION="${VERSION:-1.0.0}"
ENVIRONMENT="${ENVIRONMENT:-production}"

echo "📦 Configuration:"
echo "  Registry: $REGISTRY"
echo "  Version: $VERSION"
echo "  Environment: $ENVIRONMENT"

# Build backend image
echo ""
echo "🔨 Building backend image..."
docker build \
  -f idd-backend/Dockerfile \
  -t "$REGISTRY/idd-backend:$VERSION" \
  -t "$REGISTRY/idd-backend:latest" \
  .

# Build frontend image
echo ""
echo "🔨 Building frontend image..."
docker build \
  -f idd-frontend/Dockerfile \
  -t "$REGISTRY/idd-frontend:$VERSION" \
  -t "$REGISTRY/idd-frontend:latest" \
  idd-frontend/

# Push images
echo ""
echo "📤 Pushing images to registry..."
docker push "$REGISTRY/idd-backend:$VERSION"
docker push "$REGISTRY/idd-backend:latest"
docker push "$REGISTRY/idd-frontend:$VERSION"
docker push "$REGISTRY/idd-frontend:latest"

echo ""
echo "✅ Build and push complete!"
echo ""
echo "Next steps:"
echo "1. Update Kubernetes manifests with new image tags"
echo "2. Deploy: kubectl apply -f k8s/"
echo "3. Monitor: kubectl get pods -l app=idd-backend"
echo ""
