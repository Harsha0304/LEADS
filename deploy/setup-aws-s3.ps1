# Creates a private, encrypted, versioned S3 bucket + a least-privilege IAM user for call recordings.
# Run it yourself, with YOUR admin AWS credentials (aws configure). Nothing here is sent anywhere else.
#   powershell -ExecutionPolicy Bypass -File deploy\setup-aws-s3.ps1 -Bucket cs-promoters-recordings -Region ap-south-1
param(
  [Parameter(Mandatory)][string]$Bucket,
  [string]$Region = "ap-south-1",
  [string]$User = "cs-leads-recordings"
)
$ErrorActionPreference = "Stop"
aws sts get-caller-identity | Out-Null

if ($Region -eq "us-east-1") { aws s3api create-bucket --bucket $Bucket --region $Region }
else { aws s3api create-bucket --bucket $Bucket --region $Region --create-bucket-configuration LocationConstraint=$Region }

aws s3api put-public-access-block --bucket $Bucket --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-versioning --bucket $Bucket --versioning-configuration Status=Enabled
aws s3api put-bucket-encryption --bucket $Bucket --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws s3api put-bucket-ownership-controls --bucket $Bucket --ownership-controls 'Rules=[{ObjectOwnership=BucketOwnerEnforced}]'

# Only HTTPS
$tls = @{Version="2012-10-17";Statement=@(@{Sid="TLSOnly";Effect="Deny";Principal="*";Action="s3:*";Resource=@("arn:aws:s3:::$Bucket","arn:aws:s3:::$Bucket/*");Condition=@{Bool=@{"aws:SecureTransport"="false"}}})} | ConvertTo-Json -Depth 8 -Compress
$f = New-TemporaryFile; Set-Content $f $tls; aws s3api put-bucket-policy --bucket $Bucket --policy "file://$f"

# Browser/app uploads use presigned POST straight to S3, so allow it from anywhere (the signature is the control)
# Recordings move to cheaper storage after 90 days
$lc = '{"Rules":[{"ID":"archive","Status":"Enabled","Filter":{"Prefix":"recordings/"},"Transitions":[{"Days":90,"StorageClass":"GLACIER_IR"}],"NoncurrentVersionExpiration":{"NoncurrentDays":365}}]}'
$f2 = New-TemporaryFile; Set-Content $f2 $lc; aws s3api put-bucket-lifecycle-configuration --bucket $Bucket --lifecycle-configuration "file://$f2"

# Least-privilege user: add/read recordings and list (for the Test connection button). No delete.
aws iam create-user --user-name $User | Out-Null
$pol = @{Version="2012-10-17";Statement=@(
  @{Effect="Allow";Action=@("s3:PutObject","s3:GetObject");Resource="arn:aws:s3:::$Bucket/recordings/*"},
  @{Effect="Allow";Action="s3:ListBucket";Resource="arn:aws:s3:::$Bucket"})} | ConvertTo-Json -Depth 6 -Compress
$f3 = New-TemporaryFile; Set-Content $f3 $pol
aws iam put-user-policy --user-name $User --policy-name recordings-only --policy-document "file://$f3"
$key = aws iam create-access-key --user-name $User | ConvertFrom-Json

Write-Host "`nDONE. Paste these into the website: Integrations > Amazon S3" -ForegroundColor Green
Write-Host "Bucket name      : $Bucket"
Write-Host "Region           : $Region"
Write-Host "Access key ID    : $($key.AccessKey.AccessKeyId)"
Write-Host "Secret access key: $($key.AccessKey.SecretAccessKey)   (shown once - do not share it in chat)"
