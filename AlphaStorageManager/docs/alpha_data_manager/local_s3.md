
##### Preset: MinIO/LocalStack (S3-compatible)

Use this for local testing with S3-compatible endpoints. Prefer credentials via env/profile; avoid hardcoding keys in YAML for anything beyond local dev.

```yaml
s3_adapter:
  bucket_name: "test-bucket"
  region_name: "us-east-1"
  endpoint_url: "http://localhost:4566"  # LocalStack (example). MinIO example: "http://localhost:9000"

  # Local-friendly tuning (moderate concurrency/timeouts)
  max_pool_connections: 25
  retry_mode: standard
  retries_max_attempts: 3
  connect_timeout_seconds: 10
  read_timeout_seconds: 60

  multipart_threshold_mb: 16
  multipart_chunksize_mb: 8
  transfer_max_concurrency: 4

  # Credentials:
  # Prefer env/profile. For LocalStack, many setups accept "test"/"test".
  # aws_profile_name: default
  # aws_access_key_id: test          # discouraged in production
  # aws_secret_access_key: test      # discouraged in production
```

Notes
- Some S3-compatible services require path-style addressing. If needed, set environment variable `AWS_S3_ADDRESSING_STYLE=path` or configure it in your AWS profile (s3 -> addressing_style = path).
- For self-signed TLS in local environments, either trust the certificate (system trust store) or use `http://` during development.