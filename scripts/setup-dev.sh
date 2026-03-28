#!/bin/bash
# Local development setup script

set -e

echo "🚀 IDD System — Local Development Setup"
echo ""

# Check prerequisites
echo "📋 Checking prerequisites..."

if ! command -v docker &> /dev/null; then
    echo "❌ Docker not found. Install from: https://www.docker.com/products/docker-desktop"
    exit 1
fi

if ! command -v git &> /dev/null; then
    echo "❌ Git not found. Install from: https://git-scm.com/"
    exit 1
fi

echo "✅ Prerequisites OK"
echo ""

# Setup backend
echo "🔧 Setting up backend..."
if [ ! -f "idd-backend/.env" ]; then
    cp idd-backend/.env.example idd-backend/.env
    echo "⚠️  Created idd-backend/.env"
    echo "   → Edit with your Azure OpenAI credentials"
else
    echo "✅ idd-backend/.env exists"
fi

# Setup frontend
echo ""
echo "🔧 Setting up frontend..."
if [ ! -f "idd-frontend/.env" ]; then
    cp idd-frontend/.env.example idd-frontend/.env
    echo "✅ Created idd-frontend/.env"
else
    echo "✅ idd-frontend/.env exists"
fi

# Docker Compose
echo ""
echo "🐳 Starting Docker Compose..."
docker-compose up -d

echo ""
echo "⏳ Waiting for services to start..."
sleep 10

# Check services
echo ""
echo "🔍 Checking services..."

if curl -s http://localhost:8000/health > /dev/null; then
    echo "✅ Backend is running on http://localhost:8000"
else
    echo "⚠️  Backend not ready yet. Check: docker-compose logs backend"
fi

if curl -s http://localhost:5173 > /dev/null 2>&1; then
    echo "✅ Frontend is running on http://localhost:5173"
else
    echo "⚠️  Frontend not ready yet. Check: docker-compose logs frontend"
fi

echo ""
echo "✨ Setup complete!"
echo ""
echo "📚 Next steps:"
echo "1. Edit idd-backend/.env with Azure OpenAI credentials"
echo "2. Open http://localhost:5173 in your browser"
echo "3. Upload documents and generate IDD"
echo ""
echo "🛑 To stop: docker-compose down"
echo "📊 To view logs: docker-compose logs -f"
echo ""
