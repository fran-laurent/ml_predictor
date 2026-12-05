import io
import pytest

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
    TEST_SYMBOL,
    TEST_TAG,
    TEST_DATE,
    ALPHA_FILENAME,
)


def make_app_settings_with_multipart(
    *,
    multipart_threshold_mb=None,
    multipart_chunksize_mb=None,
    transfer_max_concurrency=None,
):
    s3_settings = S3AdapterSettings(
        bucket_name=TEST_BUCKET,
        region_name=TEST_REGION,
        aws_profile_name=TEST_PROFILE,
        endpoint_url=TEST_ENDPOINT,
        s3_path_prefix="",
        multipart_threshold_mb=multipart_threshold_mb,
        multipart_chunksize_mb=multipart_chunksize_mb,
        transfer_max_concurrency=transfer_max_concurrency,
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


def test_transfer_config_created_with_threshold_and_chunk_defaults_max_concurrency(
    mock_boto3_session, mock_s3_client
):
    """Setting threshold+chunk creates a TransferConfig with defaults for max_concurrency (10)."""
    app_settings = make_app_settings_with_multipart(
        multipart_threshold_mb=64, multipart_chunksize_mb=16
    )
    adapter = S3StorageAdapter(config=app_settings)

    # TransferConfig should be created
    assert adapter.transfer_config is not None
    # Values should be converted to bytes internally
    assert adapter.transfer_config.multipart_threshold == 64 * 1024 * 1024
    assert adapter.transfer_config.multipart_chunksize == 16 * 1024 * 1024
    # When not set explicitly, boto3 default max_concurrency is 10
    assert adapter.transfer_config.max_concurrency == 10


def test_transfer_config_respects_explicit_max_concurrency(
    mock_boto3_session, mock_s3_client
):
    """Explicit transfer_max_concurrency should be honored in TransferConfig."""
    app_settings = make_app_settings_with_multipart(
        multipart_threshold_mb=64, multipart_chunksize_mb=8, transfer_max_concurrency=12
    )
    adapter = S3StorageAdapter(config=app_settings)

    assert adapter.transfer_config is not None
    assert adapter.transfer_config.max_concurrency == 12


def test_upload_uses_upload_fileobj_when_transfer_config_present(
    mock_boto3_session, mock_s3_client
):
    app_settings = make_app_settings_with_multipart(
        multipart_threshold_mb=64, multipart_chunksize_mb=16
    )
    adapter = S3StorageAdapter(config=app_settings)

    data = b"hello world"
    adapter.upload_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, ALPHA_FILENAME, data)

    # Should use upload_fileobj with Config (not put_object)
    assert mock_s3_client.upload_fileobj.called
    mock_s3_client.put_object.assert_not_called()


def test_download_uses_download_fileobj_when_transfer_config_present(
    mock_boto3_session, mock_s3_client
):
    app_settings = make_app_settings_with_multipart(
        multipart_threshold_mb=64, multipart_chunksize_mb=16
    )
    adapter = S3StorageAdapter(config=app_settings)

    adapter.download_data(TEST_SYMBOL, TEST_TAG, TEST_DATE, ALPHA_FILENAME)

    # Should use download_fileobj with Config (not get_object)
    assert mock_s3_client.download_fileobj.called
    mock_s3_client.get_object.assert_not_called()
