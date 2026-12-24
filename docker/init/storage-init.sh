#!/bin/bash
# Creates the bucket (versioned, so an overwritten or deleted object can be
# recovered for 30 days) and an application key limited to that bucket.
# Safe to run on every start; also applies a changed key.
# With `backup` or `restore` it copies objects to or from /backup instead.
set -euo pipefail
export MC_CONFIG_DIR=/tmp/mc
mc -q alias set hq "$ZIONHQ_S3_ENDPOINT_URL" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null

case "${1:-}" in
    backup)  mc -q mirror --overwrite "hq/$ZIONHQ_S3_BUCKET" /backup >/dev/null; exit ;;
    restore) mc -q mirror --overwrite /backup "hq/$ZIONHQ_S3_BUCKET" >/dev/null; exit ;;
esac

mc -q mb --ignore-existing "hq/$ZIONHQ_S3_BUCKET"
mc -q anonymous set none "hq/$ZIONHQ_S3_BUCKET"
mc -q version enable "hq/$ZIONHQ_S3_BUCKET"
mc -q ilm rule import "hq/$ZIONHQ_S3_BUCKET" <<'JSON'
{"Rules": [{
  "ID": "expire-old-versions",
  "Status": "Enabled",
  "Expiration": {"ExpiredObjectDeleteMarker": true},
  "NoncurrentVersionExpiration": {"NoncurrentDays": 30}
}]}
JSON

cat > /tmp/policy.json <<JSON
{"Version": "2012-10-17", "Statement": [
  {"Effect": "Allow", "Action": ["s3:ListBucket", "s3:GetBucketLocation"],
   "Resource": ["arn:aws:s3:::$ZIONHQ_S3_BUCKET"]},
  {"Effect": "Allow",
   "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject",
              "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"],
   "Resource": ["arn:aws:s3:::$ZIONHQ_S3_BUCKET/*"]}
]}
JSON
mc -q admin policy create hq bucket-read-write /tmp/policy.json
# Read from stdin, so the secret is not on a command line.
printf '%s\n%s\n' "$ZIONHQ_S3_ACCESS_KEY" "$ZIONHQ_S3_SECRET_KEY" | mc -q admin user add hq >/dev/null
if ! mc admin user info hq "$ZIONHQ_S3_ACCESS_KEY" | grep -q "PolicyName:.*bucket-read-write"; then
    mc -q admin policy attach hq bucket-read-write --user "$ZIONHQ_S3_ACCESS_KEY"
fi
echo "object storage ready"
