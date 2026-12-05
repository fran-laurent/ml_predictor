# AlphaStorageManager Configuration (User-Defined YAML File)

This document explains how to configure the AlphaStorageManager library using a YAML configuration file. You must provide an explicit path to this file. This configuration file allows you to customize various aspects of the library's behavior, including S3 connection details, default uploader/downloader settings, and logging preferences.

## Purpose of the Configuration File

The YAML configuration file serves as a centralized place to define settings for the AlphaStorageManager. By externalizing configuration, you can:

*   Avoid hardcoding sensitive information (like AWS credentials, though these are best managed via other means) directly into your scripts.
*   Easily change behavior (e.g., target S3 bucket, logging levels) without modifying code.
*   Maintain different configurations for different environments (e.g., development, testing, production) by using separate YAML files.

## Creating and Structuring Your YAML Configuration File

AlphaStorageManager requires you to provide an explicit path to your YAML configuration file. You can name this file anything you like (e.g., `my_app_config.yaml`, `settings.yml`), but it **must** have a `.yaml` or `.yml` extension.

Below is an example structure of a typical configuration file, with explanations for each parameter:

```yaml
# Main application settings (can be expanded later)
# default_symbols: ["AAPL", "MSFT"] # Example, not currently used by core library

s3_adapter:
  bucket_name: "your-s3-bucket-name"       # Required. Name of the S3 bucket where alpha data is stored.
  region_name: "us-east-1"               # Optional. AWS region for the S3 bucket. boto3 often infers this from your AWS environment or profile.
  s3_path_prefix: "alpha_data/"          # Optional. A default prefix to be prepended to all S3 object keys. Defaults to an empty string ("") if not specified, meaning objects are stored at the root of the bucket or under version/symbol/date paths directly.
  endpoint_url: null                     # Optional. Use this for S3-compatible services like MinIO or LocalStack. Example: "http://localhost:9000" for LocalStack.
  aws_profile_name: null                 # Optional. Specifies the AWS profile name from your `~/.aws/credentials` or `~/.aws/config` file. If null, boto3 uses its default credential provider chain (e.g., environment variables, IAM roles, 'default' profile).

  # --- Fallback AWS Credentials (STRONGLY DISCOURAGED for production) ---
  # It's highly recommended to use IAM roles (for EC2, ECS, Lambda), environment variables,
  # or shared AWS credential/config files (`~/.aws/credentials`, `~/.aws/config`).
  # These fields are provided as a last resort and should be used with extreme caution.
  aws_access_key_id: null                # Optional. Your AWS Access Key ID.
  aws_secret_access_key: null            # Optional. Your AWS Secret Access Key.

  # --- Phase 3 performance knobs (all optional; defaults preserve current behavior) ---
  # HTTP connection pool size for the S3 client (botocore). Increase to allow more parallel sockets.
  max_pool_connections: 50
  # Switch to multipart transfers at/above this size (MB). Requires both threshold and chunk size.
  multipart_threshold_mb: 64
  # Per-part chunk size (MB) for multipart uploads/downloads. S3 requires parts >= 5 MB.
  multipart_chunksize_mb: 16
  # Parallelism for multipart transfers (upload/download). Higher uses more CPU/network.
  transfer_max_concurrency: 8
  # Retry/backoff mode for botocore: 'standard' (default) or 'adaptive'.
  retry_mode: standard
  # Max attempts per request (initial + retries). Increase for resiliency under transient errors.
  retries_max_attempts: 5
  # Socket timeouts (seconds). Tune based on network conditions and part sizes.
  connect_timeout_seconds: 20
  read_timeout_seconds: 120

downloader:
  default_download_path: "./downloaded_alphas" # Optional. Default local directory path where downloaded alpha files will be saved if no specific path is provided to the downloader.
  # Default alpha flavors to download if not specified in AlphaDownloader.download()
  default_alpha_flavors:
    - "RAW_ROOT_PARENT"
    # - "RESAMPLED_1H_MID_PRICE" # Example of another flavor

uploader:
  # **Optional** settings for the `AlphaUploader`. If this entire `uploader:` section is omitted from your YAML file, the `AppSettings.uploader` attribute will be `None` after loading. In this case, `AlphaUploader` instances initialized with such `AppSettings` might rely on internal defaults (if any) or may not have access to all configurable behaviors that depend on these settings.

  # Default alpha flavors to process from the source data and upload, 
  # if no specific flavors are provided to AlphaUploader.upload()
  default_alpha_flavors_to_process:
    - "RAW_ROOT_PARENT"
    # - "ANOTHER_FLAVOR_EXAMPLE"
  default_compression: "zstd"              # Optional. Default compression algorithm for feather files. Examples: "zstd", "lz4", or null/None for no compression. Defaults to "zstd".
  max_retries: 3                           # Optional. Maximum number of retries for an upload operation if it fails. Defaults to 3.
  retry_delay_seconds: 5                 # Optional. Delay in seconds between retries for upload operations. Defaults to 5.
  cleanup_local_files: false               # Optional. Whether to delete local processed (e.g., feather) files after a successful upload. Defaults to false.

  # --- Zstd compression tuning (Phase 3.4) ---
  # If omitted, MMGillyDataManager keeps current behavior: level=3, threads=0 (single-thread).
  # For speed: set level=1 and threads=-1 to use all cores (higher CPU usage).
  compression_level: 3                     # Optional. 1–19. Lower=faster, less compression; higher=slower, more compression.
  compression_threads: 0                   # Optional. 0=single-thread, -1=all cores, N>0 explicit threads.

  # --- Stage B (Upload pipelining) ---
  # Enable streaming compression pipelined into S3 multipart upload for archives.
  # When true, MMGillyDataManager overlaps compression and network upload using
  # low-level multipart APIs (create/upload_part/complete/abort). Part size and
  # concurrency derive from s3_adapter.multipart_chunksize_mb and
  # s3_adapter.transfer_max_concurrency when present; defaults are 8 MiB and 4.
  streaming_multipart_enabled: false

  # --- Bundling (Phase 2) ---
  # Control bundling of small files into a single archive per folder via YAML or per-call overrides.
  # These knobs are now supported in YAML and will be respected by MMGillyDataManager unless overridden by method arguments.
  #
  # Bundle many small files into a single archive per folder (default: True at the method level)
  archive_small_files: true
  # Minimum file count to trigger bundling (AND semantics with total size)
  archive_threshold_count: 100
  # Maximum total size (MB) to trigger bundling (AND semantics with file count)
  archive_threshold_total_mb: 200

  # Both thresholds must be satisfied for bundling to occur. If either is omitted, only the other is checked. If both are omitted, default behavior applies (bundle all small files). If thresholds fail, upload falls back to per-file uploads with Phase 1 pre-list optimization.


logging:
  level: "INFO"                            # Optional. Default logging level for the application. Valid levels: CRITICAL, ERROR, WARNING, INFO, DEBUG. Defaults to "INFO".
  format: "%(asctime)s - %(name)s - %(levelname)s - %(message)s" # Optional. The format string for log messages, as defined by Python's logging module. The default logging format string is `%(asctime)s - %(name)s - %(levelname)s - %(message)s`.

---

# **Note:** AlphaStorageManager does NOT automatically set up logging handlers or levels. You must configure logging explicitly in your main application or script, as described in [docs/alpha_storage_manager_logging_usage.md](alpha_storage_manager_logging_usage.md). This ensures you have full control over log output and formatting.

---

## Explanation of Configuration Parameters

### `s3_adapter`

Settings for the `S3StorageAdapter` which handles communication with AWS S3 or S3-compatible storage.

*   `bucket_name` (string, **required**): The name of the S3 bucket.
*   `region_name` (string, optional): The AWS region where your bucket is located (e.g., `us-west-2`, `eu-central-1`). If not provided, boto3 attempts to determine it from your environment (e.g., AWS_REGION environment variable, default region in AWS profile).
*   `s3_path_prefix` (string, optional): A prefix added to all S3 object keys. For example, if `s3_path_prefix` is `my_project/data/`, an object for `AAPL` on `2023-01-01` for version `v1` might be stored at `my_project/data/AAPL/2023-01-01/v1/alpha_data.feather`. If omitted or empty, objects are stored directly under the symbol/date/version structure at the bucket root.
*   `endpoint_url` (string, optional): The complete URL (including scheme, e.g., `http://` or `https://`) to an S3-compatible object storage service. Useful for local testing with MinIO or LocalStack.
*   `aws_profile_name` (string, optional): The name of an AWS profile configured in your local AWS CLI setup (typically in `~/.aws/credentials` and `~/.aws/config`). This profile's credentials and default region will be used.
*   `aws_access_key_id` (string, optional, **discouraged**): Your AWS access key ID. See AWS Credential Management below.
*   `aws_secret_access_key` (string, optional, **discouraged**): Your AWS secret access key. See AWS Credential Management below.
*   `max_pool_connections` (integer, optional): Botocore HTTP connection pool size for the S3 client. Increasing this allows more parallel sockets and can improve throughput when performing many concurrent requests. If omitted, botocore uses its default.
*   `multipart_threshold_mb` (integer, optional): Size threshold (in MB) at/above which the adapter switches to managed multipart transfers (via boto3’s `TransferConfig`). Files below this continue to use single-request operations. Typically set together with `multipart_chunksize_mb`.
*   `multipart_chunksize_mb` (integer, optional): Per-part chunk size (in MB) used for multipart transfers. S3 requires parts of at least 5 MB (except the last part). Choose based on network characteristics and desired parallelism.
*   `transfer_max_concurrency` (integer, optional): Maximum number of parallel threads/sockets used by the transfer manager during multipart uploads/downloads. Higher values can increase throughput but also increase CPU and network utilization. If omitted and a `TransferConfig` is constructed (because other multipart knobs are set), boto3's default (`10`) is used. If no multipart knobs are set at all, no `TransferConfig` is created and single-request operations are used (no multipart concurrency).
*   `retry_mode` (string, optional): Botocore retry strategy. Supported values: `standard`, `adaptive`, `legacy`. Controls how the client backs off under errors/throttling. If omitted, botocore defaults apply.
*   `retries_max_attempts` (integer, optional): Total attempts per request (initial + retries). Higher values improve resilience to transient failures but may increase tail latency when errors occur. If omitted, botocore defaults apply.
*   `connect_timeout_seconds` (integer, optional): Socket connect timeout in seconds. Bound connection setup time on unstable links. If omitted, botocore defaults apply.
*   `read_timeout_seconds` (integer, optional): Socket read timeout in seconds for S3 requests/parts. Prevents hanging reads; set high enough for your part sizes and bandwidth. If omitted, botocore defaults apply.

If any of the retry/timeouts knobs are omitted, the adapter does not override them and botocore’s built-in defaults are used. Existing behavior remains unchanged unless you explicitly set these fields.

#### Recommended starting values (retries/timeouts)

- `retry_mode`: `standard` (switch to `adaptive` if you observe throttling under high concurrency)
- `retries_max_attempts`: `5`
- `connect_timeout_seconds`: `10–20` (start with 20 on WAN/VPN)
- `read_timeout_seconds`: `120` (raise for very large parts or slow links)

#### When to choose adaptive retry mode

- Choose `adaptive` for high-concurrency workloads where you observe throttling (e.g., `SlowDown` 503s, `RequestLimitExceeded`) or large variance in request latencies. Adaptive mode paces requests based on server-side signals to reduce throttling errors.
- Prefer `standard` when concurrency is modest and you want consistent exponential backoff behavior. Standard is a solid default and slightly more aggressive when there is no throttling.
- If you switch to `adaptive` and see slower overall throughput without throttling errors in logs, consider switching back to `standard`.

#### Note on botocore Config structure

When the adapter constructs a botocore `Config`, some parameters are top-level while retry tuning is nested under `retries`:

- Top-level: `max_pool_connections`, `connect_timeout`, `read_timeout`
- Nested under `retries`: `mode`, `max_attempts`

Example (conceptual):

```
Config(
  max_pool_connections=75,
  connect_timeout=20,
  read_timeout=120,
  retries={
    'mode': 'adaptive',
    'max_attempts': 5,
  },
)
```

##### Compact YAML example

```yaml
s3_adapter:
  bucket_name: "your-s3-bucket-name"
  region_name: "us-east-1"

  # HTTP pool + retries/timeouts
  max_pool_connections: 75        # Omit: default 10 (botocore; env/profile may override)
  retry_mode: adaptive            # or standard; omit: default 'standard' (AWS_RETRY_MODE may override)
  retries_max_attempts: 5         # Omit: default 3 total attempts (AWS_MAX_ATTEMPTS may override)
  connect_timeout_seconds: 20     # Omit: default 60s (botocore)
  read_timeout_seconds: 120       # Omit: default 60s (botocore)

  # Multipart (TransferConfig)
  multipart_threshold_mb: 64      # Omit: if no other multipart knobs set => no TransferConfig; else default 8 MB
  multipart_chunksize_mb: 16      # Omit: if no other multipart knobs set => no TransferConfig; else default 8 MB
  # Omit to use boto3 default (10); set explicitly to override
  # transfer_max_concurrency: 8
```

##### Preset: Single large .tar.zst archive

Use this when you typically bundle many small files into one large `.tar.zst` and want strong throughput.

```yaml
s3_adapter:
  # Optimized for uploading/downloading a single large bundled archive (.tar.zst)
  max_pool_connections: 75
  retry_mode: standard           # switch to adaptive if you observe throttling (SlowDown/503)
  retries_max_attempts: 5
  connect_timeout_seconds: 20
  read_timeout_seconds: 120

  multipart_threshold_mb: 64     # large archives will use multipart
  multipart_chunksize_mb: 16     # good balance of part-count vs parallelism
  transfer_max_concurrency: 12   # 8–16 is a solid range; 12 is a good default
```

When to adjust
- Very large archives (> ~150 GB): raise `multipart_chunksize_mb` to 32 MB to keep total parts under 10,000.
- Same-region, fast instances: consider `transfer_max_concurrency: 16` and `max_pool_connections: 100`.
- High-latency/VPN links: consider `multipart_chunksize_mb: 32`, `transfer_max_concurrency: 8`, `read_timeout_seconds: 180`, and `retry_mode: adaptive` if you observe throttling.

#### How multipart (TransferConfig) settings are applied

When any of the multipart-related knobs are provided, the `S3StorageAdapter` constructs an internal `transfer_config` object using boto3’s `TransferConfig` with your values. The adapter then uses managed transfers:

* Uploads: `upload_fileobj(Fileobj=<in-memory-bytes>, Bucket=..., Key=..., Config=transfer_config)`
* Downloads: `download_fileobj(Bucket=..., Key=..., Fileobj=<in-memory-bytes>, Config=transfer_config)`

If none of the knobs are provided, the adapter uses the simpler single-request operations:

* Uploads: `put_object(Bucket=..., Key=..., Body=bytes)`
* Downloads: `get_object(Bucket=..., Key=...)` and then `response['Body'].read()`

Note: `transfer_config` is an internal adapter attribute derived from your YAML settings; you do not define `transfer_config` in YAML directly. Place all four knobs under the top-level `s3_adapter:` section in your configuration file.

#### Performance tuning tips

- Large archives (bundled `.tar.zst`):
  - Set `multipart_threshold_mb` to 64–128 MB.
  - Set `multipart_chunksize_mb` to 8–32 MB (16 MB is a good starting point).
  - Set `transfer_max_concurrency` to 8–16 depending on CPU and network.
  - Increase `max_pool_connections` to 50–100 when running with higher concurrency.
- Network and environment constraints:
  - On constrained networks or CPUs, reduce concurrency (e.g., 4–8) and use larger chunks.
  - On fast LANs/instances, higher concurrency and smaller chunks often improve throughput.
- Operational safeguards:
  - Configure a bucket lifecycle rule to abort incomplete multipart uploads.
  - Monitor CloudWatch S3 metrics (e.g., 5xx errors, FirstByte latency) while tuning.

### `downloader`

Settings for the `AlphaDownloader`.

*   `default_download_path` (string, optional): The default local file system path where alpha files will be downloaded if not specified at runtime. Defaults to `./downloaded_alphas`.
*   `default_alpha_flavors` (list of strings, optional): A list of alpha flavor names (e.g., `RAW_ROOT_PARENT`, `RESAMPLED_1H_VWAP`) to download if no specific flavors are requested in the `AlphaDownloader.download()` method call. If this field is omitted from your YAML file, it defaults to `["RAW_ROOT_PARENT"]`. To specify multiple flavors, list each as a YAML list item:
    ```yaml
    downloader:
      default_download_path: "/tmp/alphas"
      default_alpha_flavors:
        - "FLAVOR_ONE"
        - "FLAVOR_TWO"
    ```
*   `streaming_archive_enabled` (boolean, optional): Enable Stage B download streaming directly from the S3 response body for archives. Default `false`. When `true`, the manager streams network → zstd decompression → tar extraction without buffering the entire compressed archive. This significantly reduces peak memory for large archives. Note: the method argument `download_files(streaming_archive_enabled=...)` takes precedence when provided.

### `uploader`

**Optional** settings for the `AlphaUploader`. If this entire `uploader:` section is omitted from your YAML file, the `AppSettings.uploader` attribute will be `None` after loading. In this case, `AlphaUploader` instances initialized with such `AppSettings` might rely on internal defaults (if any) or may not have access to all configurable behaviors that depend on these settings.

*   `default_alpha_flavors_to_process` (list of strings, optional): A list of alpha flavor names that the `AlphaUploader.upload()` method will attempt to process from the source CSV data and upload, if no specific flavors are provided in the method call. If this field is omitted from your YAML file, it defaults to `["RAW_ROOT_PARENT"]`. To specify multiple flavors, list each as a YAML list item:
    ```yaml
    uploader:
      default_alpha_flavors_to_process:
        - "FLAVOR_A"
        - "FLAVOR_B"
    ```
*   `default_compression` (string, optional): The default compression algorithm to use when saving processed data to feather files before upload. Supported options include `"zstd"`, `"lz4"`. If set to `null` or an empty string, no compression is applied. Defaults to `"zstd"`.
*   `max_retries` (integer, optional): The maximum number of times the uploader will retry an upload operation for a specific file if it fails due to a transient issue. Must be a non-negative integer (e.g., 0 for no retries). Defaults to `3`.
*   `retry_delay_seconds` (integer, optional): The number of seconds to wait before attempting a retry after a failed upload operation. Must be a positive integer. Defaults to `5`.
*   `cleanup_local_files` (boolean, optional): If `true`, the uploader will attempt to delete the local temporary/processed files (e.g., the generated feather files) after they have been successfully uploaded. If `false`, local files are preserved. Defaults to `false`.

*   `compression_level` (integer, optional): Zstandard compression level for `MMGillyDataManager` uploads. Valid range `1–19`. If omitted, defaults to `3` (current behavior). For maximum speed, use `1`.
*   `compression_threads` (integer, optional): Zstandard compression threads per operation. `0` = single-thread (default), `-1` = use all CPU cores, `N > 0` = use exactly N threads. Note: multithreading helps most on large payloads (e.g., bundled archives).
*   `streaming_multipart_enabled` (boolean, optional): Enable Stage B upload pipelining for archive uploads. When `true`, MMGillyDataManager stream-compresses the tar and uploads it via S3 multipart concurrently using a producer–consumer pipeline. Part size comes from `s3_adapter.multipart_chunksize_mb` (min 5 MiB; default 8 MiB). Concurrency comes from `s3_adapter.transfer_max_concurrency` (default 4). Memory is bounded by roughly `part_size × queue_depth`. Note: the method argument `upload_files(streaming_multipart_enabled=...)` takes precedence over this config knob when provided.

### `logging`

Settings for configuring the application's logging behavior.

*   `level` (string, optional): The minimum logging level to output. Supported values are `CRITICAL`, `ERROR`, `WARNING`, `INFO`, `DEBUG` (case-insensitive). Defaults to `INFO`.
*   `format` (string, optional): The format string for log messages, as defined by Python's `logging` module. The default logging format string is `%(asctime)s - %(name)s - %(levelname)s - %(message)s`.

## AWS Credential Management

**Storing AWS credentials directly in your YAML file (`aws_access_key_id` and `aws_secret_access_key`) is strongly discouraged, especially in production environments, due to security risks.**

The recommended ways to provide AWS credentials to AlphaStorageManager (via boto3) are, in order of preference:

1.  **IAM Roles (for applications running on AWS services):** This is the **recommended method** when running on AWS. If your application runs on an AWS service like EC2, ECS, EKS, or Lambda, configure an IAM role with the necessary S3 permissions (e.g., `s3:GetObject`, `s3:PutObject`, `s3:ListBucket`, `s3:DeleteObject` for the target bucket and prefix) and assign it to the service. `Boto3` (used by `AlphaStorageManager`) will automatically discover and use these credentials. This means you typically **do not need to specify `aws_access_key_id`, `aws_secret_access_key`, or `aws_profile_name` in your YAML file** when an IAM role is correctly set up for your AWS service. For detailed instructions on creating and assigning IAM roles, please refer to the official AWS documentation (e.g., search for "IAM Roles for EC2" or similar topics for other services).
2.  **AWS Shared Credential File (`~/.aws/credentials`) and Config File (`~/.aws/config`):** Store your credentials in named profiles within these files. You can then specify the `aws_profile_name` in your YAML file or set the `AWS_PROFILE` environment variable.
3.  **Environment Variables:** Set `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and optionally `AWS_SESSION_TOKEN` and `AWS_DEFAULT_REGION` in your application's environment. Boto3 will pick these up.

By relying on these methods, you avoid exposing sensitive credentials in your configuration files or source code, enhancing security.

## Loading and Using Configuration

The recommended way to use configuration in your application is:

1.  **Load Configuration:** Use the `alpha_storage_manager.core.config.load_app_config()` utility function to load settings from your YAML file. You must provide the full path to this file. This function parses the YAML, validates it against the defined Pydantic models, and returns an `AppSettings` object.
    ```python
    from pathlib import Path
    from alpha_storage_manager.core.config import load_app_config, AppSettings, ConfigurationError

    # You must provide the explicit path to your configuration file.
    # The filename can be custom, but must end in .yaml or .yml.
    config_path = Path("/path/to/your/project_specific_config.yaml") 
    # Or relative to your script, e.g.:
    # config_path = Path("./conf/my_settings.yml")

    try:
        app_settings: AppSettings = load_app_config(config_path)
        print("Configuration loaded successfully.")
    except ConfigurationError as e:
        print(f"Error loading configuration from {config_path}: {e}")
        # Handle error appropriately, e.g., exit or use default settings
        raise
    ```

2.  **Pass Settings to Components:** Once you have the `app_settings` object, pass the relevant parts to the constructors of the AlphaStorageManager components:
    ```python
    from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter
    from alpha_storage_manager.uploader import AlphaUploader
    from alpha_storage_manager.downloader import AlphaDownloader

    # Assuming app_settings is loaded successfully from the try-except block above

    # Initialize S3Adapter
    my_s3_adapter = S3StorageAdapter(settings=app_settings.s3_adapter)
    
    # Initialize AlphaDownloader
    my_downloader = AlphaDownloader(
        app_settings=app_settings, # AlphaDownloader takes the whole AppSettings
        storage_adapter=my_s3_adapter
    )

    # Initialize AlphaUploader (conditionally if its config is optional)
    if app_settings.uploader: # The 'uploader' section in AppSettings is Optional
        my_uploader = AlphaUploader(
            app_settings=app_settings, # AlphaUploader takes the whole AppSettings
            storage_adapter=my_s3_adapter
        )
        print("AlphaUploader initialized with settings from config.")
    else:
        # Handle the case where uploader configuration is not provided in your YAML file.
        # Depending on AlphaUploader's design, it might still be usable with 
        # internal defaults or require these settings for full functionality.
        print("Uploader configuration not found in app_settings; AlphaUploader might have limited functionality or use defaults.")
    ```

This approach ensures that components are explicitly configured with validated settings and makes the flow of configuration clear. Remember that the `load_app_config()` function requires the `config_file_path` argument to be provided.
