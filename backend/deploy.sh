#!/bin/bash

# Blanket Run - Quick Deployment Script
# This script builds and deploys the backend to AWS

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Load only the local, non-secret deployment settings if present. AWS
# authentication should come from the AWS CLI profile, never from this file.
if [ -f ".env" ]; then
    set -a
    # shellcheck disable=SC1091
    source ".env"
    set +a
fi

STACK_NAME="${BLANKET_RUN_STACK_NAME:-blanket-run-dev}"

# The CLI tools installed for this workspace live in the standard user-local
# directory, which may not be on PATH in a non-login shell.
if [ -d "$HOME/.local/bin" ]; then
    PATH="$HOME/.local/bin:$PATH"
    export PATH
fi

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

# Check that the active default/profile credential chain can reach AWS.
echo "🔍 Checking AWS identity..."
if ! aws sts get-caller-identity --query UserId --output text >/dev/null 2>&1; then
    echo "❌ No usable AWS identity was found for the active CLI profile."
    echo "   Sign in with 'aws login' or configure a profile with 'aws configure sso'."
    echo "   For a named profile, set AWS_PROFILE before running this script."
    exit 1
fi

REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-}}"
if [ -z "$REGION" ]; then
    REGION="$(aws configure get region 2>/dev/null || true)"
fi
if [ -z "$REGION" ]; then
    REGION="ap-south-1"
fi

echo "✅ AWS identity is available."
echo "✅ Region: $REGION"
echo "✅ Stack: $STACK_NAME"
echo ""

PUBLIC_IP=$(curl -4fsS https://checkip.amazonaws.com)
DEMO_CIDR=$(python3 -c 'import ipaddress,sys; print(str(ipaddress.IPv4Address(sys.argv[1])) + "/32")' "$PUBLIC_IP")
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
    sam deploy --stack-name "$STACK_NAME" --region "$REGION" --parameter-overrides "DemoCidr=$DEMO_CIDR"
else
    echo "📦 First deployment - running guided setup..."
    echo ""
    echo "When prompted:"
    echo "  - Stack Name: $STACK_NAME"
    echo "  - AWS Region: $REGION"
    echo "  - Confirm changes: Y"
    echo "  - Allow IAM role creation: Y"
    echo "  - Save arguments: Y"
    echo ""
    sam deploy --guided --stack-name "$STACK_NAME" --region "$REGION" --parameter-overrides "DemoCidr=$DEMO_CIDR"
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
    --stack-name "$STACK_NAME" --region "$REGION" \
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
        SEED_FUNCTION=$(aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$REGION" \
            --query "Stacks[0].Outputs[?OutputKey=='SeedFunctionName'].OutputValue | [0]" --output text)
        RESULT=$(mktemp)
        trap 'rm -f "$RESULT"' EXIT
        aws lambda invoke --region "$REGION" --function-name "$SEED_FUNCTION" "$RESULT"
        python3 -c 'import json, sys
response = json.load(sys.stdin)
if response.get("statusCode") != 200:
    sys.exit("Demo seed failed. Inspect the Lambda logs.")
print(response["body"])' < "$RESULT"
        echo ""
        
        echo "✅ Testing API..."
        echo ""
        echo "Collection Points:"
        curl -s "${API_ENDPOINT}collection-points" | python3 -m json.tool
        echo ""
    fi
fi

echo ""
echo "🎉 AWS backend deployment complete!"
echo ""
echo "Next steps:"
echo "  1. Set the deployed API endpoint in the dashboard with ?api=<endpoint>"
echo "  2. Confirm simulated records are visible in DynamoDB"
echo "  3. Verify approval, concurrent claims and request changes"
echo ""
