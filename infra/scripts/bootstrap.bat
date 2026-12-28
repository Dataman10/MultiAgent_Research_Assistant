@echo off
setlocal

if "%REGION%"=="" set REGION=ap-south-1
set BUCKET=research-agent-tfstate-aps1
set TABLE=research-agent-tf-locks

set LOCATION=
if not "%REGION%"=="us-east-1" set LOCATION=--create-bucket-configuration LocationConstraint=%REGION%

aws s3api head-bucket --bucket %BUCKET% >nul 2>&1
if not errorlevel 1 (
    echo Bucket already exists, continuing.
) else (
    echo Creating S3 bucket: %BUCKET% in region: %REGION%
    aws s3api create-bucket --bucket %BUCKET% --region %REGION% %LOCATION% || goto :fail
)

echo Enabling versioning...
aws s3api put-bucket-versioning --bucket %BUCKET% --versioning-configuration Status=Enabled || goto :fail

echo Blocking public access...
aws s3api put-public-access-block --bucket %BUCKET% --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true || goto :fail

echo Enabling server-side encryption...
aws s3api put-bucket-encryption --bucket %BUCKET% --server-side-encryption-configuration "{\"Rules\":[{\"ApplyServerSideEncryptionByDefault\":{\"SSEAlgorithm\":\"AES256\"}}]}" || goto :fail

aws dynamodb describe-table --table-name %TABLE% --region %REGION% >nul 2>&1
if not errorlevel 1 (
    echo DynamoDB table already exists, continuing.
) else (
    echo Creating DynamoDB table for state locking: %TABLE%
    aws dynamodb create-table --table-name %TABLE% --attribute-definitions AttributeName=LockID,AttributeType=S --key-schema AttributeName=LockID,KeyType=HASH --billing-mode PAY_PER_REQUEST --region %REGION% || goto :fail
    aws dynamodb wait table-exists --table-name %TABLE% --region %REGION% || goto :fail
)

echo.
echo Bootstrap complete.
echo   S3 bucket  : %BUCKET% (versioned, encrypted, private)
echo   DynamoDB   : %TABLE% (state locking)
echo.
echo Next step: cd infra\terraform  then  terraform init  then  terraform apply

endlocal
exit /b 0

:fail
echo Bootstrap FAILED. See the AWS error above.
exit /b 1
