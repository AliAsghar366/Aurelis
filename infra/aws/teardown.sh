#!/usr/bin/env bash
# Delete everything deploy.sh created (stack, database without a final snapshot, container images).
#   bash infra/aws/teardown.sh
set -euo pipefail
STACK=${STACK:-aurelis}
REGION=${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}
export AWS_REGION=$REGION AWS_DEFAULT_REGION=$REGION
read -r -p "Delete AURELIS stack '$STACK' and ALL its data in $REGION? Type yes: " ok
[ "$ok" = "yes" ] || { echo "Cancelled."; exit 1; }
aws cloudformation delete-stack --stack-name "$STACK"
echo "Deleting stack (about 5-10 minutes)..."
aws cloudformation wait stack-delete-complete --stack-name "$STACK"
aws ecr delete-repository --repository-name "$STACK" --force >/dev/null 2>&1 || true
echo "Done. Nothing from AURELIS is left running in $REGION."
