"""
Tests for Stage B: streaming multipart upload pipeline in MMGillyDataManager.

These tests mock the underlying s3_client to verify multipart API usage:
- create_multipart_upload
- upload_part (one or more calls)
- complete_multipart_upload on success
- abort_multipart_upload on failure

The tests enable the config gate: uploader.streaming_multipart_enabled = True.
They also derive part size and concurrency from s3_adapter settings when present.
Additionally, tests verify that the method argument `streaming_multipart_enabled` takes precedence over the config knob.
"""
from pathlib import Path
from unittest.mock import MagicMock
import io
import json
import tarfile
import zstandard as zstd
import pytest

from alpha_storage_manager.mmgilly_data_manager import MMGillyDataManager


class MockUploaderCfg:
    def __init__(self, streaming_multipart_enabled=True, compression_level=3, compression_threads=0):
        self.streaming_multipart_enabled = streaming_multipart_enabled
        self.compression_level = compression_level
        self.compression_threads = compression_threads


class MockS3Cfg:
    def __init__(self, multipart_chunksize_mb=5, transfer_max_concurrency=2):
        self.multipart_chunksize_mb = multipart_chunksize_mb
        self.transfer_max_concurrency = transfer_max_concurrency


class DummyConfig:
    def __init__(self, uploader=None, s3_adapter=None):
        self.uploader = uploader
        self.s3_adapter = s3_adapter
        # Provide a minimal logging settings object compatible with setup_package_logging
        class _L:
            level = 'WARNING'
            format = '%(levelname)s: %(message)s'
        self.logging = _L()


class MockStorageAdapter:
    def __init__(self):
        self.bucket_name = 'dummy-bucket'
        self.s3_path_prefix = ''
        # minimal s3_client with MagicMock endpoints
        self.s3_client = MagicMock()
        # record uploads done via upload_data (e.g., sidecar metadata)
        self.uploaded = {}

    def upload_data(self, symbol, tag, date, object_name, data_bytes):
        self.uploaded[(symbol, tag, date, object_name)] = data_bytes


@pytest.fixture
def mgr(tmp_path):
    adapter = MockStorageAdapter()
    uploader_cfg = MockUploaderCfg(streaming_multipart_enabled=True)
    s3_cfg = MockS3Cfg(multipart_chunksize_mb=5, transfer_max_concurrency=2)
    cfg = DummyConfig(uploader=uploader_cfg, s3_adapter=s3_cfg)
    return MMGillyDataManager(adapter, cfg), adapter


def _prepare_local_files(base: Path):
    symbol = 'SYM'
    tag = 'TAG'
    date = '2025-07-24'
    target = base / symbol / tag / date
    target.mkdir(parents=True)
    (target / 'a.feather').write_bytes(b'A' * 1024)  # small files; may compress to < part size
    (target / 'b.feather').write_bytes(b'B' * 1024)
    return symbol, tag, date, base


def test_streaming_multipart_success(mgr, tmp_path):
    mm, adapter = mgr
    symbol, tag, date, base = _prepare_local_files(tmp_path)

    # Configure s3_client behaviors
    adapter.s3_client.create_multipart_upload.return_value = {'UploadId': 'upload-123'}

    # Return an ETag per part
    def _upload_part_side_effect(**kwargs):
        # emulate S3's returned ETag per part
        return {'ETag': f"etag-{kwargs['PartNumber']}"}

    adapter.s3_client.upload_part.side_effect = _upload_part_side_effect
    adapter.s3_client.complete_multipart_upload.return_value = {}

    out = mm.upload_files(symbol, tag, date, base, archive_small_files=True)

    # Should include archive + sidecar metadata
    assert any(name.endswith('bundle.tar.zst') for name in out)
    assert any(name.endswith('metadata.json') for name in out)

    # Multipart API calls were invoked
    adapter.s3_client.create_multipart_upload.assert_called_once()
    assert adapter.s3_client.upload_part.call_count >= 1
    adapter.s3_client.complete_multipart_upload.assert_called_once()


def test_streaming_multipart_failure_aborts(mgr, tmp_path):
    mm, adapter = mgr
    symbol, tag, date, base = _prepare_local_files(tmp_path)

    adapter.s3_client.create_multipart_upload.return_value = {'UploadId': 'upload-xyz'}

    # Force failure on first upload_part
    def _upload_part_fail(**kwargs):
        raise RuntimeError('network-error')

    adapter.s3_client.upload_part.side_effect = _upload_part_fail

    with pytest.raises(RuntimeError):
        _ = mm.upload_files(symbol, tag, date, base, archive_small_files=True)

    adapter.s3_client.abort_multipart_upload.assert_called_once()


def test_method_arg_overrides_config_enable(tmp_path):
    """Config disabled, method arg True should force multipart path."""
    adapter = MockStorageAdapter()
    uploader_cfg = MockUploaderCfg(streaming_multipart_enabled=False)  # config says False
    s3_cfg = MockS3Cfg(multipart_chunksize_mb=5, transfer_max_concurrency=2)
    cfg = DummyConfig(uploader=uploader_cfg, s3_adapter=s3_cfg)
    mm = MMGillyDataManager(adapter, cfg)

    symbol, tag, date, base = _prepare_local_files(tmp_path)
    adapter.s3_client.create_multipart_upload.return_value = {'UploadId': 'upload-abc'}

    def _upload_part_side_effect(**kwargs):
        return {'ETag': f"etag-{kwargs['PartNumber']}"}

    adapter.s3_client.upload_part.side_effect = _upload_part_side_effect
    adapter.s3_client.complete_multipart_upload.return_value = {}

    _ = mm.upload_files(symbol, tag, date, base, archive_small_files=True, streaming_multipart_enabled=True)

    adapter.s3_client.create_multipart_upload.assert_called_once()
    assert adapter.s3_client.upload_part.call_count >= 1
    adapter.s3_client.complete_multipart_upload.assert_called_once()


def test_method_arg_overrides_config_disable(tmp_path):
    """Config enabled, method arg False should disable multipart and use Stage A upload-bytes path."""
    adapter = MockStorageAdapter()
    uploader_cfg = MockUploaderCfg(streaming_multipart_enabled=True)  # config says True
    s3_cfg = MockS3Cfg(multipart_chunksize_mb=5, transfer_max_concurrency=2)
    cfg = DummyConfig(uploader=uploader_cfg, s3_adapter=s3_cfg)
    mm = MMGillyDataManager(adapter, cfg)

    symbol, tag, date, base = _prepare_local_files(tmp_path)

    # Stage A path should not call multipart APIs
    out = mm.upload_files(symbol, tag, date, base, archive_small_files=True, streaming_multipart_enabled=False)

    # Validate outputs include archive and sidecar
    assert any(name.endswith('bundle.tar.zst') for name in out)
    assert any(name.endswith('metadata.json') for name in out)

    adapter.s3_client.create_multipart_upload.assert_not_called()
    adapter.s3_client.upload_part.assert_not_called()
    adapter.s3_client.complete_multipart_upload.assert_not_called()
