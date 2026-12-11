#!/usr/bin/env bash
# Deploy (or update) AURELIS on AWS. Run from the repository root in AWS CloudShell:
#   bash infra/aws/deploy.sh [alert-email]
# Re-run after code changes: it rebuilds the image and updates the running service.
set -euo pipefail
cd "$(dirname "$0")/../.."

STACK=${STACK:-aurelis}
REGION=${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}
EMAIL=${1:-${ALERT_EMAIL:-}}
export AWS_REGION=$REGION AWS_DEFAULT_REGION=$REGION
say() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }

say "Checking account and region ($REGION)"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
echo "Account: $ACCOUNT"
command -v docker >/dev/null || { echo "Docker is not available in this shell."; exit 1; }

say "Choosing the Bedrock model"
if [ -z "${BEDROCK_MODEL+x}" ]; then
  case "$REGION" in us-*) BEDROCK_MODEL=us.amazon.nova-lite-v1:0 ;; eu-*) BEDROCK_MODEL=eu.amazon.nova-lite-v1:0 ;;
                    ap-*) BEDROCK_MODEL=apac.amazon.nova-lite-v1:0 ;; *) BEDROCK_MODEL=amazon.nova-lite-v1:0 ;; esac
fi
if [ -n "$BEDROCK_MODEL" ]; then
  if aws bedrock-runtime converse --model-id "$BEDROCK_MODEL" \
       --messages '[{"role":"user","content":[{"text":"Reply with the word ready."}]}]' \
       --inference-config '{"maxTokens":10}' --query 'output.message.content[0].text' --output text 2>/tmp/bedrock.err; then
    echo "Bedrock model $BEDROCK_MODEL answered."
  else
    echo "WARNING: Bedrock model $BEDROCK_MODEL did not answer:"; cat /tmp/bedrock.err
    echo "The app will still deploy and use its built-in template engine until model access works."
  fi
fi

say "Finding the default VPC"
VPC=$(aws ec2 describe-vpcs --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)
[ "$VPC" != "None" ] || { echo "No default VPC in $REGION. Create one with: aws ec2 create-default-vpc"; exit 1; }
VPC_CIDR=$(aws ec2 describe-vpcs --vpc-ids "$VPC" --query 'Vpcs[0].CidrBlock' --output text)
SUBNETS=$(aws ec2 describe-subnets --filters Name=vpc-id,Values="$VPC" Name=default-for-az,Values=true \
  --query 'Subnets[].SubnetId' --output text | tr '\t' ',')
[ "$(echo "$SUBNETS" | tr ',' '\n' | grep -c .)" -ge 2 ] || { echo "Need default subnets in at least two Availability Zones."; exit 1; }
echo "VPC $VPC ($VPC_CIDR)  subnets $SUBNETS"

say "Building and pushing the container image"
REPO=$ACCOUNT.dkr.ecr.$REGION.amazonaws.com/$STACK
aws ecr describe-repositories --repository-names "$STACK" >/dev/null 2>&1 || \
  aws ecr create-repository --repository-name "$STACK" --image-scanning-configuration scanOnPush=true >/dev/null
aws ecr get-login-password | docker login --username AWS --password-stdin "$ACCOUNT.dkr.ecr.$REGION.amazonaws.com" >/dev/null
TAG=$(git rev-parse --short HEAD 2>/dev/null || date +%s)-$(date +%H%M%S)
docker build -t "$REPO:$TAG" .
docker push "$REPO:$TAG"
docker image rm "$REPO:$TAG" >/dev/null 2>&1 || true   # keep CloudShell's small disk free

say "Deploying the stack (first run takes about 15-20 minutes: the database and load balancer are created)"
aws cloudformation deploy --stack-name "$STACK" --template-file infra/aws/aurelis.yaml \
  --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset \
  --parameter-overrides ImageUri="$REPO:$TAG" VpcId="$VPC" VpcCidr="$VPC_CIDR" SubnetIds="$SUBNETS" \
    BedrockModelId="$BEDROCK_MODEL" AlertEmail="$EMAIL"

URL=$(aws cloudformation describe-stacks --stack-name "$STACK" --query "Stacks[0].Outputs[?OutputKey=='AppUrl'].OutputValue" --output text)
case "$URL" in http*) ;; *) URL="https://$URL" ;; esac
say "AURELIS is live: $URL"
curl -s "$URL/api/meta" | python3 -m json.tool | head -20 || true
echo
echo "Logs:      ECS console -> Clusters -> $STACK -> Services -> $STACK -> Logs   (CloudWatch)"
echo "Note: the very first load can take 1-2 minutes while the database is filled with starting data."
echo "Remove it: bash infra/aws/teardown.sh"
