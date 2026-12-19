#!/bin/bash

# Blanket Run - Quick Deployment Script
# This script builds and deploys the backend to AWS

set -e

echo "🚀 Blanket Run - Backend Deployment"
echo "===================================="
echo ""

# Check if AWS CLI is installed
if ! command -v aws &> /dev/null; then
    echo "❌ AWS CLI not found. Please install it first:"
    echo "   https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html"
    exit 1
fi

# Check if SAM CLI is installed
if ! command -v sam &> /dev/null; then
    echo "❌ AWS SAM CLI not found. Please install it first:"
    echo "   https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html"
    exit 1
fi

# Check AWS credentials
echo "🔍 Checking AWS credentials..."
if ! aws sts get-caller-identity &> /dev/null; then
    echo "❌ AWS credentials not configured. Run: aws configure"
    exit 1
fi

ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
REGION=$(aws configure get region || echo "ap-south-1")

echo "✅ AWS Account: $ACCOUNT_ID"
echo "✅ Region: $REGION"
echo ""

# Build
echo "🔨 Building SAM application..."
sam build

if [ $? -ne 0 ]; then
    echo "❌ Build failed!"
    exit 1
fi

echo "✅ Build successful!"
echo ""

# Check if samconfig.toml exists (first deployment or not)
if [ -f "samconfig.toml" ]; then
    echo "📦 Deploying to AWS (using saved config)..."
    sam deploy
else
    echo "📦 First deployment - running guided setup..."
    echo ""
    echo "When prompted:"
    echo "  - Stack Name: blanket-run-dev"
    echo "  - AWS Region: $REGION"
    echo "  - Confirm changes: Y"
    echo "  - Allow IAM role creation: Y"
    echo "  - Save arguments: Y"
    echo ""
    sam deploy --guided
fi

if [ $? -ne 0 ]; then
    echo "❌ Deployment failed!"
    exit 1
fi

echo ""
echo "✅ Deployment successful!"
echo ""

# Get the API endpoint
echo "🔍 Fetching API endpoint..."
API_ENDPOINT=$(aws cloudformation describe-stacks \
    --stack-name blanket-run-dev \
    --query 'Stacks[0].Outputs[?OutputKey==`ApiEndpoint`].OutputValue' \
    --output text 2>/dev/null || echo "")

if [ -z "$API_ENDPOINT" ]; then
    echo "⚠️  Could not automatically fetch API endpoint."
    echo "   Check CloudFormation console for 'ApiEndpoint' output."
else
    echo "✅ API Endpoint: $API_ENDPOINT"
    echo ""
    echo "📝 Save this endpoint for frontend configuration!"
    echo ""
    
    # Ask if user wants to seed data
    read -p "🌱 Seed database with demo data? (y/n): " -n 1 -r
    echo ""
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        echo "🌱 Seeding database..."
        SEED_RESPONSE=$(curl -s -X POST "${API_ENDPOINT}seed-data")
        echo "Response: $SEED_RESPONSE"
        echo ""
        
        echo "✅ Testing API..."
        echo ""
        echo "Collection Points:"
        curl -s "${API_ENDPOINT}collection-points" | python3 -m json.tool
        echo ""
    fi
fi

echo ""
echo "🎉 Phase 1 Complete!"
echo ""
echo "Next steps:"
echo "  1. Test the API endpoints"
echo "  2. Verify data in DynamoDB console"
echo "  3. Move to Phase 2: Allocation Algorithm"
echo ""
