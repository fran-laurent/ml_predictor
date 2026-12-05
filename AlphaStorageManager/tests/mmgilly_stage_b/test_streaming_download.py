"""
Tests for Stage B (download): stream archive directly from S3 response body and extract via zstd+tar readers.

Covers:
- Success path: method arg streaming_archive_enabled=True triggers get_object streaming path.
- Method-arg precedence over config: method=False forces non-streaming even if config enables; method=True enables even if config disables.
"""
from pathlib import Path
from unittest.mock import MagicMock
import io
import tarfile
import json
import zstandard as zstd
import pytest

from alpha_storage_manager.mmgilly_data_manager import MMGillyDataManager


class MockDownloaderCfg:
    def __init__(self, streaming_archive_enabled=None):
        self.streaming_archive_enabled = streaming_archive_enabled


class DummyConfig:
    def __init__(self, downloader=None):
        self.downloader = downloader
        class _L:
            level = 'WARNING'
            format = '%(levelname)s: %(message)s'
        self.logging = _L()
        class _S3:
            multipart_chunksize_mb = 8
            transfer_max_concurrency = 4
        self.s3_adapter = _S3()


class MockStorageAdapter:
    def __init__(self):
        self.bucket_name = 'dummy-bucket'
        self.s3_path_prefix = ''
        self.s3_client = MagicMock()
        self.download_data = MagicMock()


def _build_tar_zst_bytes():
    # Build an in-memory tar with files a.feather, b.feather, and metadata.json
    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode='w') as tar:
        for name, content in [
            ('a.feather', b'A' * 1024),
            ('b.feather', b'B' * 2048),
        ]:
            ti = tarfile.TarInfo(name=name)
            ti.size = len(content)
            tar.addfile(ti, io.BytesIO(content))
        meta = json.dumps({'files': [{'name': 'a.feather'}, {'name': 'b.feather'}]}).encode('utf-8')
        mi = tarfile.TarInfo(name='metadata.json')
        mi.size = len(meta)
        tar.addfile(mi, io.BytesIO(meta))
    tar_bytes = tar_buf.getvalue()
    cctx = zstd.ZstdCompressor()
    zst_bytes = cctx.compress(tar_bytes)
    return zst_bytes


def _setup_paginator_for_archive(adapter: MockStorageAdapter, s3_prefix: str):
    # Configure paginator to yield one page with a direct child archive under s3_prefix
    paginator = MagicMock()
    paginator.paginate.return_value = [
        {'Contents': [{'Key': f"{s3_prefix}bundle.tar.zst"}]}
    ]
    adapter.s3_client.get_paginator.return_value = paginator


def test_streaming_download_success(tmp_path):
    adapter = MockStorageAdapter()
    cfg = DummyConfig(downloader=MockDownloaderCfg(streaming_archive_enabled=False))
    mm = MMGillyDataManager(adapter, cfg)

    symbol, tag, date = 'SYM', 'TAG', '2025-07-24'

    # s3_prefix built as symbol/tag/date/
    s3_prefix = f"{symbol}/{tag}/{date}/"
    _setup_paginator_for_archive(adapter, s3_prefix)

    # Body returns compressed archive bytes
    zst_bytes = _build_tar_zst_bytes()
    adapter.s3_client.get_object.return_value = {'Body': io.BytesIO(zst_bytes)}

    out = mm.download_files(
        symbol=symbol,
        tag=tag,
        date=date,
        local_path=tmp_path,
        streaming_archive_enabled=True,  # method arg enables streaming
    )

    # Files should exist under local path
    target = tmp_path / symbol / tag / date
    assert (target / 'a.feather').exists()
    assert (target / 'b.feather').exists()

    # Multipart get_object path should have been used; adapter.download_data not used
    adapter.s3_client.get_object.assert_called_once()
    adapter.download_data.assert_not_called()


def test_streaming_download_method_arg_overrides_disable(tmp_path):
    adapter = MockStorageAdapter()
    # Config enables streaming, but method arg will disable
    cfg = DummyConfig(downloader=MockDownloaderCfg(streaming_archive_enabled=True))
    mm = MMGillyDataManager(adapter, cfg)

    symbol, tag, date = 'SYM', 'TAG', '2025-07-24'
    s3_prefix = f"{symbol}/{tag}/{date}/"
    _setup_paginator_for_archive(adapter, s3_prefix)

    # For non-streaming path, adapter.download_data returns the archive bytes
    zst_bytes = _build_tar_zst_bytes()
    adapter.download_data.return_value = zst_bytes

    out = mm.download_files(
        symbol=symbol,
        tag=tag,
        date=date,
        local_path=tmp_path,
        streaming_archive_enabled=False,  # method arg disables streaming
    )

    target = tmp_path / symbol / tag / date
    assert (target / 'a.feather').exists()
    assert (target / 'b.feather').exists()

    adapter.s3_client.get_object.assert_not_called()
    adapter.download_data.assert_called_once()
