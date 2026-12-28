#!/usr/bin/env bash
# One-time setup of the Terraform state bucket and lock table.
set -euo pipefail
REGION="${REGION:-ap-south-1}"
BUCKET=research-agent-tfstate-aps1
TABLE=research-agent-tf-locks

aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null || \
  aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" \
    --create-bucket-configuration "LocationConstraint=$REGION"
aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-encryption --bucket "$BUCKET" --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws dynamodb describe-table --table-name "$TABLE" --region "$REGION" >/dev/null 2>&1 || {
  aws dynamodb create-table --table-name "$TABLE" --region "$REGION" --billing-mode PAY_PER_REQUEST \
    --attribute-definitions AttributeName=LockID,AttributeType=S --key-schema AttributeName=LockID,KeyType=HASH
  aws dynamodb wait table-exists --table-name "$TABLE" --region "$REGION"
}
echo "Bootstrap complete. Next: cd infra/terraform && terraform init && terraform apply"
