import pytest
from unittest.mock import MagicMock

from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter
from alpha_storage_manager.core.config import (
    AppSettings,
    S3AdapterSettings,
    DownloaderSettings,
    UploaderSettings,
    LoggingSettings,
)

from .conftest import (
    TEST_BUCKET,
    TEST_REGION,
    TEST_PROFILE,
    TEST_ENDPOINT,
)


def make_app_settings_with_knobs(
    *,
    retry_mode=None,
    retries_max_attempts=None,
    connect_timeout_seconds=None,
    read_timeout_seconds=None,
    max_pool_connections=None,
):
    s3_settings = S3AdapterSettings(
        bucket_name=TEST_BUCKET,
        region_name=TEST_REGION,
        aws_profile_name=TEST_PROFILE,
        endpoint_url=TEST_ENDPOINT,
        s3_path_prefix="",
        retry_mode=retry_mode,
        retries_max_attempts=retries_max_attempts,
        connect_timeout_seconds=connect_timeout_seconds,
        read_timeout_seconds=read_timeout_seconds,
        max_pool_connections=max_pool_connections,
    )
    downloader_settings = DownloaderSettings(
        default_download_path="./dummy_path", default_alpha_flavors=["RAW_ROOT_PARENT"]
    )
    uploader_settings = UploaderSettings(
        default_alpha_flavors_to_process=["RAW_ROOT_PARENT"]
    )
    logging_settings = LoggingSettings(
        level="INFO", format="%(asctime)s - %(levelname)s - %(message)s"
    )
    return AppSettings(
        s3_adapter=s3_settings,
        downloader=downloader_settings,
        uploader=uploader_settings,
        logging=logging_settings,
    )


def test_s3_adapter_builds_botocore_config_with_retry_timeout_knobs(
    mock_boto3_session, mock_s3_client
):
    """When retry/timeout/pool knobs are set, an explicit Botocore Config is passed to the client."""
    mock_session_class, mock_session_instance = mock_boto3_session

    app_settings = make_app_settings_with_knobs(
        retry_mode="adaptive",
        retries_max_attempts=5,
        connect_timeout_seconds=20,
        read_timeout_seconds=120,
        max_pool_connections=75,
    )

    adapter = S3StorageAdapter(config=app_settings)
    # Ensure client was constructed with a Config object
    assert mock_session_instance.client.call_count == 1
    _args, kwargs = mock_session_instance.client.call_args
    assert kwargs.get("endpoint_url") == TEST_ENDPOINT
    assert kwargs.get("region_name") == TEST_REGION
    cfg = kwargs.get("config")
    assert cfg is not None, "Expected botocore Config to be passed when knobs are set"

    # Validate key attributes on the config object
    # Botocore Config exposes these attributes directly
    assert getattr(cfg, "max_pool_connections", None) == 75
    retries = getattr(cfg, "retries", {}) or {}
    assert retries.get("mode") == "adaptive"
    assert retries.get("max_attempts") == 5
    assert getattr(cfg, "connect_timeout", None) == 20
    assert getattr(cfg, "read_timeout", None) == 120

    # TransferConfig should not be constructed unless multipart knobs are set
    assert getattr(adapter, "transfer_config", None) is None


def test_s3_adapter_uses_botocore_defaults_when_no_retry_timeout_knobs(
    mock_boto3_session, mock_s3_client
):
    """If no retry/timeout/pool knobs are set, no Config is passed and botocore defaults apply."""
    mock_session_class, mock_session_instance = mock_boto3_session

    # Reuse helper without optional knobs
    app_settings = make_app_settings_with_knobs()

    S3StorageAdapter(config=app_settings)

    assert mock_session_instance.client.call_count == 1
    _args, kwargs = mock_session_instance.client.call_args
    # No 'config' kw expected
    assert "config" not in kwargs
    assert kwargs.get("endpoint_url") == TEST_ENDPOINT
    assert kwargs.get("region_name") == TEST_REGION


def test_s3_adapter_no_transfer_config_when_only_retry_timeout_knobs(
    mock_boto3_session, mock_s3_client
):
    """Setting retry/timeouts should not implicitly create a TransferConfig (multipart)."""
    app_settings = make_app_settings_with_knobs(
        retry_mode="standard",
        retries_max_attempts=4,
        connect_timeout_seconds=15,
        read_timeout_seconds=90,
    )

    adapter = S3StorageAdapter(config=app_settings)
    assert getattr(adapter, "transfer_config", None) is None
