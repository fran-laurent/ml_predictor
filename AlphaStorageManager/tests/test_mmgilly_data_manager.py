"""
Unit tests for MMGillyDataManager upload and download functionality.
Covers:
- Uploading files with configurable extension (default: .feather, but supports others)
- Downloading files with configurable extension
- Compression, decompression, overwrite, and extra_subfolders logic
- S3 key structure and local directory structure logic
- Edge cases: no files, overwrite False, extra_subfolders, etc.

Mocks S3 adapter and filesystem interactions for isolated testing.
"""
import pytest
from unittest.mock import MagicMock, patch, call
from pathlib import Path
import io
import json
import zstandard as zstd
import os
import tarfile

from alpha_storage_manager.mmgilly_data_manager import MMGillyDataManager

class DummyStorageAdapter:
    def __init__(self):
        self.uploaded = {}
        self.downloaded = {}
        self.s3_client = MagicMock()
        self.bucket_name = 'dummy-bucket'
        self.s3_path_prefix = ''
    def upload_data(self, symbol, tag, date, object_name, data_bytes):
        self.uploaded[(symbol, tag, date, object_name)] = data_bytes
    def download_data(self, symbol, tag, date, object_name):
        return self.downloaded.get((symbol, tag, date, object_name), b'')
    def version_exists(self, symbol, tag, date, object_name):
        return False
    def delete_data(self, symbol, tag, date, object_name):
        pass

class DummyConfig:
    pass

@pytest.fixture
def tmp_feather_files(tmp_path):
    # Create some dummy feather files
    f1 = tmp_path / 'a.feather'
    f2 = tmp_path / 'b.feather'
    f1.write_bytes(b'feather1')
    f2.write_bytes(b'feather2')
    return tmp_path, [f1, f2]

def test_upload_files_basic(tmp_feather_files, mmgilly_mgr, dummy_adapter, make_symbol_dir):
    tmp_path, _ = tmp_feather_files
    # Create symbol/tag/date subdirs for new API
    symbol_path = make_symbol_dir(symbol='SYM', tag='TAG', date='2025-07-24')
    (symbol_path / 'a.feather').write_bytes(b'feather1')
    (symbol_path / 'b.feather').write_bytes(b'feather2')
    result = mmgilly_mgr.upload_files('SYM', 'TAG', '2025-07-24', tmp_path, archive_small_files=False)
    assert len(result) == 2
    for fname in ['a.feather.zst', 'b.feather.zst']:
        key = ('SYM', 'TAG', '2025-07-24', fname)
        assert key in dummy_adapter.uploaded
        # Check zstd compression
        dctx = zstd.ZstdDecompressor()
        decompressed = dctx.decompress(dummy_adapter.uploaded[key])
        assert decompressed.startswith(b'feather')

def test_upload_files_archive_mode_basic(tmp_path):
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    # Prepare two files under symbol/tag/date
    symbol_path = tmp_path / 'SYM' / 'TAG' / '2025-07-24'
    symbol_path.mkdir(parents=True)
    (symbol_path / 'a.feather').write_bytes(b'feather1')
    (symbol_path / 'b.feather').write_bytes(b'feather2')
    # Enable archive mode directly via method arg
    result = mgr.upload_files('SYM', 'TAG', '2025-07-24', tmp_path, archive_small_files=True)
    # Should upload an archive and a sidecar metadata.json
    assert len(result) == 2
    uploaded_keys = list(adapter.uploaded.keys())
    uploaded_names = [k[3] for k in uploaded_keys]
    assert any(name.endswith('bundle.tar.zst') for name in uploaded_names)
    assert any(name.endswith('metadata.json') for name in uploaded_names)
    # Validate archive content
    archive_key = next(k for k in uploaded_keys if k[3].endswith('bundle.tar.zst'))
    comp = adapter.uploaded[archive_key]
    dctx = zstd.ZstdDecompressor()
    tar_bytes = dctx.decompress(comp)
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode='r:') as tar:
        names = set(m.name for m in tar.getmembers() if m.isfile())
        # Both files plus metadata.json should be present
        assert 'a.feather' in names
        assert 'b.feather' in names
        assert 'metadata.json' in names

def test_upload_files_no_compress(tmp_feather_files):
    tmp_path, files = tmp_feather_files
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    symbol_path = tmp_path / 'SYM' / 'TAG' / '2025-07-24'
    symbol_path.mkdir(parents=True)
    (symbol_path / 'a.feather').write_bytes(b'feather1')
    (symbol_path / 'b.feather').write_bytes(b'feather2')
    result = mgr.upload_files('SYM', 'TAG', '2025-07-24', tmp_path, compress=False, archive_small_files=False)
    assert len(result) == 2
    for fname in ['a.feather', 'b.feather']:
        key = ('SYM', 'TAG', '2025-07-24', fname)
        assert key in adapter.uploaded
        assert adapter.uploaded[key].startswith(b'feather')

def test_upload_files_extra_subfolders(tmp_feather_files, mmgilly_mgr, dummy_adapter, make_symbol_dir):
    tmp_path, _ = tmp_feather_files
    # Place files in symbol/tag/date/foo/bar/ for extra_subfolders logic
    subfolder_path = make_symbol_dir(symbol='SYM', tag='TAG', date='2025-07-24', extras=['foo', 'bar'])
    (subfolder_path / 'a.feather').write_bytes(b'feather1')
    (subfolder_path / 'b.feather').write_bytes(b'feather2')
    _ = mmgilly_mgr.upload_files('SYM', 'TAG', '2025-07-24', tmp_path, extra_subfolders=['foo', 'bar'], archive_small_files=False)
    assert all('foo/bar/' in k[3] for k in dummy_adapter.uploaded)

def test_upload_files_with_custom_extension(tmp_path):
    # Create dummy .csv files
    symbol_path = tmp_path / 'SYM' / 'TAG' / '2025-07-24'
    symbol_path.mkdir(parents=True)
    f1 = symbol_path / 'a.csv'
    f2 = symbol_path / 'b.csv'
    f1.write_bytes(b'csv1')
    f2.write_bytes(b'csv2')
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    # Upload .csv files (should compress and append .zst)
    result = mgr.upload_files('SYM', 'TAG', '2025-07-24', tmp_path, file_extension='.csv', archive_small_files=False)
    assert len(result) == 2
    for fname in ['a.csv.zst', 'b.csv.zst']:
        key = ('SYM', 'TAG', '2025-07-24', fname)
        assert key in adapter.uploaded
        dctx = zstd.ZstdDecompressor()
        decompressed = dctx.decompress(adapter.uploaded[key])
        assert decompressed.startswith(b'csv')

def test_download_files_basic(tmp_path, mmgilly_mgr, dummy_adapter):
    # Simulate S3 files
    compressed = zstd.ZstdCompressor().compress(b'abcde')
    dummy_adapter.downloaded[('SYM', 'TAG', '2025-07-24', 'a.feather.zst')] = compressed
    dummy_adapter.downloaded[('SYM', 'TAG', '2025-07-24', 'b.feather')] = b'plainfeather'
    dummy_adapter.s3_client.get_paginator.return_value.paginate.return_value = [
        {'Contents': [
            {'Key': 'SYM/TAG/2025-07-24/a.feather.zst'},
            {'Key': 'SYM/TAG/2025-07-24/b.feather'}
        ]}
    ]
    # Should decompress .zst and save both files
    out = mmgilly_mgr.download_files('SYM', 'TAG', '2025-07-24', tmp_path, file_extension='.feather')
    out_files = [Path(f) for f in out]
    assert (tmp_path / 'SYM' / 'TAG' / '2025-07-24' / 'a.feather').read_bytes() == b'abcde'
    assert (tmp_path / 'SYM' / 'TAG' / '2025-07-24' / 'b.feather').read_bytes() == b'plainfeather'
    assert len(out_files) == 2

def test_download_files_archive_mode_basic(tmp_path):
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    # Build a small tar with two files and a metadata.json
    tar_buffer = io.BytesIO()
    with tarfile.open(fileobj=tar_buffer, mode='w') as tar:
        for name, data in [('a.feather', b'dataA'), ('b.feather', b'dataB')]:
            ti = tarfile.TarInfo(name=name)
            ti.size = len(data)
            tar.addfile(ti, io.BytesIO(data))
        metadata_bytes = b'{"files": ["a.feather", "b.feather"]}'
        mi = tarfile.TarInfo(name='metadata.json')
        mi.size = len(metadata_bytes)
        tar.addfile(mi, io.BytesIO(metadata_bytes))
    tar_buffer.seek(0)
    cctx = zstd.ZstdCompressor()
    archive_bytes = cctx.compress(tar_buffer.read())
    # Make S3 list show the archive
    with patch.object(adapter, 's3_client', create=True):
        adapter.s3_client.get_paginator.return_value.paginate.return_value = [
            {'Contents': [
                {'Key': 'SYM/TAG/2025-07-24/bundle.tar.zst'},
            ]}
        ]
        adapter.downloaded[('SYM', 'TAG', '2025-07-24', 'bundle.tar.zst')] = archive_bytes
        out = mgr.download_files('SYM', 'TAG', '2025-07-24', tmp_path, use_archive=True)
        # Validate files extracted
        assert (tmp_path / 'SYM' / 'TAG' / '2025-07-24' / 'a.feather').read_bytes() == b'dataA'
        assert (tmp_path / 'SYM' / 'TAG' / '2025-07-24' / 'b.feather').read_bytes() == b'dataB'
        assert len(out) == 2

def test_upload_files_archive_thresholds_no_archive(tmp_path):
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    symbol_path = tmp_path / 'SYM' / 'TAG' / '2025-07-24'
    symbol_path.mkdir(parents=True)
    (symbol_path / 'a.feather').write_bytes(b'feather1')
    (symbol_path / 'b.feather').write_bytes(b'feather2')
    # Set threshold_count high to avoid archiving; expect individual uploads
    result = mgr.upload_files('SYM', 'TAG', '2025-07-24', tmp_path, archive_small_files=True, archive_threshold_count=1000)
    assert len(result) == 2
    uploaded_names = [k[3] for k in adapter.uploaded.keys()]
    assert 'a.feather.zst' in uploaded_names
    assert 'b.feather.zst' in uploaded_names

def test_download_files_with_custom_extension(tmp_path):
    adapter = DummyStorageAdapter()
    compressed = zstd.ZstdCompressor().compress(b'csvdata')
    adapter.downloaded[('SYM', 'TAG', '2025-07-24', 'a.csv.zst')] = compressed
    adapter.downloaded[('SYM', 'TAG', '2025-07-24', 'b.csv')] = b'csvplain'
    mgr = MMGillyDataManager(adapter, DummyConfig())
    with patch.object(adapter, 's3_client', create=True):
        adapter.s3_client.get_paginator.return_value.paginate.return_value = [
            {'Contents': [
                {'Key': 'SYM/TAG/2025-07-24/a.csv.zst'},
                {'Key': 'SYM/TAG/2025-07-24/b.csv'}
            ]}
        ]
        out = mgr.download_files('SYM', 'TAG', '2025-07-24', tmp_path, file_extension='.csv')
        out_files = [Path(f) for f in out]
        assert (tmp_path / 'SYM' / 'TAG' / '2025-07-24' / 'a.csv').read_bytes() == b'csvdata'
        assert (tmp_path / 'SYM' / 'TAG' / '2025-07-24' / 'b.csv').read_bytes() == b'csvplain'
        assert len(out_files) == 2

def test_download_files_extra_subfolders(tmp_path, mmgilly_mgr, dummy_adapter):
    compressed = zstd.ZstdCompressor().compress(b'data')
    dummy_adapter.downloaded[('SYM', 'TAG', '2025-07-24', 'foo/bar/a.feather.zst')] = compressed
    dummy_adapter.s3_client.get_paginator.return_value.paginate.return_value = [
        {'Contents': [
            {'Key': 'SYM/TAG/2025-07-24/foo/bar/a.feather.zst'}
        ]}
    ]
    out = mmgilly_mgr.download_files('SYM', 'TAG', '2025-07-24', tmp_path, extra_subfolders=['foo', 'bar'])
    assert (tmp_path / 'SYM' / 'TAG' / '2025-07-24' / 'foo' / 'bar' / 'a.feather').read_bytes() == b'data'
    assert len(out) == 1

def test_download_files_overwrite(tmp_path):
    adapter = DummyStorageAdapter()
    compressed = zstd.ZstdCompressor().compress(b'newdata')
    adapter.downloaded[('SYM', 'TAG', '2025-07-24', 'a.feather.zst')] = compressed
    mgr = MMGillyDataManager(adapter, DummyConfig())
    with patch.object(adapter, 's3_client', create=True):
        adapter.s3_client.get_paginator.return_value.paginate.return_value = [
            {'Contents': [
                {'Key': 'SYM/TAG/2025-07-24/a.feather.zst'}
            ]}
        ]
        # Create file first
        out_path = tmp_path / 'SYM' / 'TAG' / '2025-07-24' / 'a.feather'
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b'old')
        # Should skip if overwrite=False
        out = mgr.download_files('SYM', 'TAG', '2025-07-24', tmp_path, overwrite=False)
        assert out_path.read_bytes() == b'old'
        # Should overwrite if overwrite=True
        out = mgr.download_files('SYM', 'TAG', '2025-07-24', tmp_path, overwrite=True)
        assert out_path.read_bytes() == b'newdata'

def test_upload_files_s3_empty_symbol_tag_date(tmp_path):
    """
    Test uploading files to S3 with empty symbol, tag, or date (should work for S3, but not for local path logic).
    Only object_name must be non-empty for S3 adapter.
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    # Case 1: all empty
    file1 = tmp_path / 'a.feather'
    file2 = tmp_path / 'b.feather'
    file1.write_bytes(b'abc')
    file2.write_bytes(b'def')
    result = mgr.upload_files('', '', '', tmp_path, compress=False, archive_small_files=False)
    assert len(result) == 2
    for fname in ['a.feather', 'b.feather']:
        key = ('', '', '', fname)
        assert key in adapter.uploaded
    # Case 2: symbol non-empty
    symbol_path = tmp_path / 'SYM'
    symbol_path.mkdir(parents=True, exist_ok=True)
    (symbol_path / 'a.feather').write_bytes(b'abc')
    (symbol_path / 'b.feather').write_bytes(b'def')
    result = mgr.upload_files('SYM', '', '', tmp_path, compress=False, archive_small_files=False)
    assert len(result) == 2
    for fname in ['a.feather', 'b.feather']:
        key = ('SYM', '', '', fname)
        assert key in adapter.uploaded
    # Case 3: tag non-empty, date non-empty
    dated_path = tmp_path / 'TAG' / '2025-07-24'
    dated_path.mkdir(parents=True, exist_ok=True)
    (dated_path / 'a.feather').write_bytes(b'abc')
    (dated_path / 'b.feather').write_bytes(b'def')
    result = mgr.upload_files('', 'TAG', '2025-07-24', tmp_path, compress=False, archive_small_files=False)
    assert len(result) == 2
    for fname in ['a.feather', 'b.feather']:
        key = ('', 'TAG', '2025-07-24', fname)
        assert key in adapter.uploaded

def test_download_files_s3_empty_symbol_tag_date(tmp_path):
    """
    Test downloading files from S3 with empty symbol, tag, or date (should work for S3, but not for local path logic).
    Only object_name must be non-empty for S3 adapter.
    """
    adapter = DummyStorageAdapter()
    compressed = zstd.ZstdCompressor().compress(b'abcde')
    # For each combination, set up adapter.downloaded and patch paginator
    combos = [('', '', '', ''), ('SYM', '', '', ''), ('', 'TAG', '2025-07-24', '')]
    for symbol, tag, date, _ in combos:
        adapter.downloaded[(symbol, tag, date, 'a.feather.zst')] = compressed
        adapter.downloaded[(symbol, tag, date, 'b.feather')] = b'plainfeather'
        mgr = MMGillyDataManager(adapter, DummyConfig())
        with patch.object(adapter, 's3_client', create=True):
            # Compose S3 prefix as in mmgilly_data_manager
            s3_prefix = f"{symbol}/{tag}/{date}/"
            adapter.s3_client.get_paginator.return_value.paginate.return_value = [
                {'Contents': [
                    {'Key': f'{symbol}/{tag}/{date}/a.feather.zst'},
                    {'Key': f'{symbol}/{tag}/{date}/b.feather'}
                ]}
            ]
            out = mgr.download_files(symbol, tag, date, tmp_path, file_extension='.feather')
            expected_dir = tmp_path
            if symbol:
                expected_dir = expected_dir / symbol
            if tag:
                expected_dir = expected_dir / tag
            if date:
                expected_dir = expected_dir / date
            assert (expected_dir / 'a.feather').read_bytes() == b'abcde'
            assert (expected_dir / 'b.feather').read_bytes() == b'plainfeather'
            assert len(out) == 2

def test_list_s3_files_in_folder_basic():
    """
    List files in a folder, only direct children matching ext/compression, not subfolders.
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    # Patch s3_client paginator to return a mix of direct and subfolder keys
    with patch.object(adapter, 's3_client', create=True):
        adapter.s3_client.get_paginator.return_value.paginate.return_value = [
            {'Contents': [
                {'Key': 'SYM/TAG/2025-07-24/foo/bar/a.feather.zst'},
                {'Key': 'SYM/TAG/2025-07-24/foo/bar/b.feather.zst'},
                {'Key': 'SYM/TAG/2025-07-24/foo/bar/subfolder/c.feather.zst'},
                {'Key': 'SYM/TAG/2025-07-24/foo/bar/other.txt'},
            ]}
        ]
        out = mgr.list_s3_files_in_folder('SYM', 'TAG', '2025-07-24', ['foo', 'bar'], file_extension='.feather', is_compressed=True)
        assert set(out) == {
            'SYM/TAG/2025-07-24/foo/bar/a.feather.zst',
            'SYM/TAG/2025-07-24/foo/bar/b.feather.zst'
        }

def test_list_s3_files_in_folder_empty_segments():
    """
    List files when symbol/tag/date/subfolders are empty.
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    with patch.object(adapter, 's3_client', create=True):
        adapter.s3_client.get_paginator.return_value.paginate.return_value = [
            {'Contents': [
                {'Key': 'a.feather.zst'},
                {'Key': 'b.feather.zst'},
                {'Key': 'subfolder/c.feather.zst'},
            ]}
        ]
        out = mgr.list_s3_files_in_folder('', '', '', [], file_extension='.feather', is_compressed=True)
        assert set(out) == {'a.feather.zst', 'b.feather.zst'}

def test_delete_s3_files_in_folder_success_and_error():
    """
    Delete files in folder, handle errors and continue.
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    # Patch list method to return a mix of keys
    mgr.list_s3_files_in_folder = lambda *a, **kw: [
        'SYM/TAG/2025-07-24/foo/bar/a.feather.zst',
        'SYM/TAG/2025-07-24/foo/bar/b.feather.zst',
        'SYM/TAG/2025-07-24/foo/bar/c.feather.zst',
    ]
    # Patch delete_data to fail on one key
    def fake_delete(symbol, tag, date, object_name):
        if object_name.endswith('b.feather.zst'):
            raise Exception('delete failed')
    adapter.delete_data = fake_delete
    mgr.storage_adapter = adapter
    out = mgr.delete_s3_files_in_folder('SYM', 'TAG', '2025-07-24', ['foo', 'bar'], file_extension='.feather', is_compressed=True)
    assert set(out) == {
        'SYM/TAG/2025-07-24/foo/bar/a.feather.zst',
        'SYM/TAG/2025-07-24/foo/bar/c.feather.zst'
    }

def test_list_s3_files_in_folder_return_file_names():
    """
    Test return_file_names param for list_s3_files_in_folder (True: only file names, False: full keys).
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    with patch.object(adapter, 's3_client', create=True):
        adapter.s3_client.get_paginator.return_value.paginate.return_value = [
            {'Contents': [
                {'Key': 'SYM/TAG/2025-07-24/foo/bar/a.feather.zst'},
                {'Key': 'SYM/TAG/2025-07-24/foo/bar/b.feather.zst'},
                {'Key': 'SYM/TAG/2025-07-24/foo/bar/subfolder/c.feather.zst'},
                {'Key': 'SYM/TAG/2025-07-24/foo/bar/other.txt'},
            ]}
        ]
        # Default (False): returns full keys
        out_keys = mgr.list_s3_files_in_folder('SYM', 'TAG', '2025-07-24', ['foo', 'bar'], file_extension='.feather', is_compressed=True)
        assert set(out_keys) == {
            'SYM/TAG/2025-07-24/foo/bar/a.feather.zst',
            'SYM/TAG/2025-07-24/foo/bar/b.feather.zst'
        }
        # True: returns only file names
        out_files = mgr.list_s3_files_in_folder('SYM', 'TAG', '2025-07-24', ['foo', 'bar'], file_extension='.feather', is_compressed=True, return_file_names=True)
        assert set(out_files) == {'a.feather.zst', 'b.feather.zst'}

def test_download_files_non_recursive(tmp_path):
    """
    Ensure download_files only downloads files directly under the specified S3 folder (non-recursive),
    and skips files in subfolders.
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    # Patch s3_client paginator to return a mix of direct and subfolder keys
    with patch.object(adapter, 's3_client', create=True):
        adapter.s3_client.get_paginator.return_value.paginate.return_value = [
            {'Contents': [
                {'Key': 'SYM/TAG/2025-07-24/foo/bar/a.feather'},
                {'Key': 'SYM/TAG/2025-07-24/foo/bar/b.feather'},
                {'Key': 'SYM/TAG/2025-07-24/foo/bar/sub_1/m.feather'},
                {'Key': 'SYM/TAG/2025-07-24/foo/bar/sub_1/n.feather'},
                {'Key': 'SYM/TAG/2025-07-24/foo/bar/sub_1/o.feather'},
            ]}
        ]
        # Populate DummyStorageAdapter with dummy file bytes for direct children only
        adapter.downloaded = {
            ('SYM', 'TAG', '2025-07-24', 'foo/bar/a.feather'): b'data_a',
            ('SYM', 'TAG', '2025-07-24', 'foo/bar/b.feather'): b'data_b',
        }
        out = mgr.download_files('SYM', 'TAG', '2025-07-24', tmp_path, extra_subfolders=['foo', 'bar'], decompress=False, overwrite=True, file_extension='.feather')
        # Only a.feather and b.feather should be downloaded
        downloaded_files = set(p.name for p in tmp_path.glob('**/*') if p.is_file())
        assert downloaded_files == {'a.feather', 'b.feather'}
        assert set(Path(p).name for p in out) == {'a.feather', 'b.feather'}

def test_upload_files_with_file_names_filter(tmp_path):
    """
    Only files whose base name is in file_names should be uploaded (handles multi-dot names and compression).
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    symbol_path = tmp_path / 'SYM' / 'TAG' / '2025-07-24'
    symbol_path.mkdir(parents=True)
    (symbol_path / 'foo.feather').write_bytes(b'data1')
    (symbol_path / 'bar.feather').write_bytes(b'data2')
    (symbol_path / 'foo.bar.feather').write_bytes(b'data3')
    # Only upload 'foo' and 'foo.bar'
    result = mgr.upload_files('SYM', 'TAG', '2025-07-24', tmp_path, file_names=['foo', 'foo.bar'], archive_small_files=False)
    uploaded_names = [k[3] for k in adapter.uploaded.keys()]
    assert 'foo.feather.zst' in uploaded_names or 'foo.feather' in uploaded_names
    assert 'foo.bar.feather.zst' in uploaded_names or 'foo.bar.feather' in uploaded_names
    assert 'bar.feather' not in uploaded_names
    assert 'bar.feather.zst' not in uploaded_names

def test_download_files_with_file_names_filter(tmp_path):
    """
    Only files whose base name is in file_names should be downloaded (handles multi-dot names and compression).
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    with patch.object(adapter, 's3_client', create=True):
        adapter.s3_client.get_paginator.return_value.paginate.return_value = [
            {'Contents': [
                {'Key': 'SYM/TAG/2025-07-24/foo.feather.zst'},
                {'Key': 'SYM/TAG/2025-07-24/bar.feather.zst'},
                {'Key': 'SYM/TAG/2025-07-24/foo.bar.feather.zst'},
            ]}
        ]
        # Populate DummyStorageAdapter with dummy bytes
        adapter.downloaded = {
            ('SYM', 'TAG', '2025-07-24', 'foo.feather.zst'): zstd.ZstdCompressor().compress(b'data1'),
            ('SYM', 'TAG', '2025-07-24', 'bar.feather.zst'): zstd.ZstdCompressor().compress(b'data2'),
            ('SYM', 'TAG', '2025-07-24', 'foo.bar.feather.zst'): zstd.ZstdCompressor().compress(b'data3'),
        }
        out = mgr.download_files('SYM', 'TAG', '2025-07-24', tmp_path, file_names=['foo', 'foo.bar'])
        downloaded = set(p.name for p in tmp_path.glob('**/*') if p.is_file())
        assert 'foo.feather' in downloaded
        assert 'foo.bar.feather' in downloaded
        assert 'bar.feather' not in downloaded

def test_upload_files_base_name_collision(tmp_path):
    """
    Only exact base name matches are accepted: file_names=['foo'] matches foo.feather, foo.feather.zst only.
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    symbol_path = tmp_path / 'SYM' / 'TAG' / '2025-07-24'
    symbol_path.mkdir(parents=True)
    (symbol_path / 'foo.feather').write_bytes(b'data1')
    (symbol_path / 'foo.feather.zst').write_bytes(b'data1z')
    (symbol_path / 'foo1.feather').write_bytes(b'data2')
    (symbol_path / 'foobar.feather').write_bytes(b'data3')
    (symbol_path / 'foo.bar.feather').write_bytes(b'data4')
    result = mgr.upload_files('SYM', 'TAG', '2025-07-24', tmp_path, file_names=['foo'], archive_small_files=False)
    uploaded_names = [k[3] for k in adapter.uploaded.keys()]
    assert 'foo.feather.zst' in uploaded_names or 'foo.feather' in uploaded_names
    assert 'foo.feather' in uploaded_names or 'foo.feather.zst' in uploaded_names
    assert 'foo1.feather' not in uploaded_names
    assert 'foobar.feather' not in uploaded_names
    assert 'foo.bar.feather' not in uploaded_names

def test_download_files_base_name_collision(tmp_path):
    """
    Only exact base name matches are accepted: file_names=['foo'] matches foo.feather, foo.feather.zst only.
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    with patch.object(adapter, 's3_client', create=True):
        adapter.s3_client.get_paginator.return_value.paginate.return_value = [
            {'Contents': [
                {'Key': 'SYM/TAG/2025-07-24/foo.feather'},
                {'Key': 'SYM/TAG/2025-07-24/foo.feather.zst'},
                {'Key': 'SYM/TAG/2025-07-24/foo1.feather'},
                {'Key': 'SYM/TAG/2025-07-24/foobar.feather'},
                {'Key': 'SYM/TAG/2025-07-24/foo.bar.feather'},
            ]}
        ]
        adapter.downloaded = {
            ('SYM', 'TAG', '2025-07-24', 'foo.feather'): b'data1',
            ('SYM', 'TAG', '2025-07-24', 'foo.feather.zst'): zstd.ZstdCompressor().compress(b'data1z'),
        }
        out = mgr.download_files('SYM', 'TAG', '2025-07-24', tmp_path, file_names=['foo'], decompress=False)
        downloaded = set(p.name for p in tmp_path.glob('**/*') if p.is_file())
        assert 'foo.feather' in downloaded or 'foo.feather.zst' in downloaded
        assert 'foo1.feather' not in downloaded
        assert 'foobar.feather' not in downloaded
        assert 'foo.bar.feather' not in downloaded

def test_upload_files_compression_and_extension_variants(tmp_path):
    """
    file_names=['foo.v1'] matches foo.v1.feather, foo.v1.feather.zst only.
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    symbol_path = tmp_path / 'SYM' / 'TAG' / '2025-07-24'
    symbol_path.mkdir(parents=True)
    (symbol_path / 'foo.v1.feather').write_bytes(b'data1')
    (symbol_path / 'foo.v1.feather.zst').write_bytes(b'data1z')
    (symbol_path / 'foo.feather').write_bytes(b'data2')
    (symbol_path / 'foo.feather.zst').write_bytes(b'data2z')
    result = mgr.upload_files('SYM', 'TAG', '2025-07-24', tmp_path, file_names=['foo.v1'], archive_small_files=False)
    uploaded_names = [k[3] for k in adapter.uploaded.keys()]
    assert 'foo.v1.feather.zst' in uploaded_names or 'foo.v1.feather' in uploaded_names
    assert 'foo.v1.feather' in uploaded_names or 'foo.v1.feather.zst' in uploaded_names
    assert 'foo.feather' not in uploaded_names
    assert 'foo.feather.zst' not in uploaded_names

def test_download_files_compression_and_extension_variants(tmp_path):
    """
    file_names=['foo.v1'] matches foo.v1.feather, foo.v1.feather.zst only.
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    with patch.object(adapter, 's3_client', create=True):
        adapter.s3_client.get_paginator.return_value.paginate.return_value = [
            {'Contents': [
                {'Key': 'SYM/TAG/2025-07-24/foo.v1.feather'},
                {'Key': 'SYM/TAG/2025-07-24/foo.v1.feather.zst'},
                {'Key': 'SYM/TAG/2025-07-24/foo.feather'},
                {'Key': 'SYM/TAG/2025-07-24/foo.feather.zst'},
            ]}
        ]
        adapter.downloaded = {
            ('SYM', 'TAG', '2025-07-24', 'foo.v1.feather'): b'data1',
            ('SYM', 'TAG', '2025-07-24', 'foo.v1.feather.zst'): zstd.ZstdCompressor().compress(b'data1z'),
        }
        out = mgr.download_files('SYM', 'TAG', '2025-07-24', tmp_path, file_names=['foo.v1'], decompress=False)
        downloaded = set(p.name for p in tmp_path.glob('**/*') if p.is_file())
        assert 'foo.v1.feather' in downloaded or 'foo.v1.feather.zst' in downloaded
        assert 'foo.feather' not in downloaded
        assert 'foo.feather.zst' not in downloaded

def test_upload_files_special_characters(tmp_path):
    """
    file_names supports spaces, dashes, underscores, and double dots.
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    symbol_path = tmp_path / 'SYM' / 'TAG' / '2025-07-24'
    symbol_path.mkdir(parents=True)
    (symbol_path / 'foo bar.feather').write_bytes(b'data1')
    (symbol_path / 'foo-bar.feather').write_bytes(b'data2')
    (symbol_path / 'foo_bar.feather').write_bytes(b'data3')
    (symbol_path / 'foo..feather').write_bytes(b'data4')
    (symbol_path / '.foo.feather').write_bytes(b'data5')
    result = mgr.upload_files('SYM', 'TAG', '2025-07-24', tmp_path, file_names=['foo bar', 'foo-bar', 'foo_bar', 'foo.', '.foo'], archive_small_files=False)
    uploaded_names = [k[3] for k in adapter.uploaded.keys()]
    assert 'foo bar.feather.zst' in uploaded_names
    assert 'foo-bar.feather.zst' in uploaded_names
    assert 'foo_bar.feather.zst' in uploaded_names
    assert 'foo..feather.zst' in uploaded_names
    assert '.foo.feather.zst' in uploaded_names

def test_download_files_special_characters(tmp_path):
    """
    file_names supports spaces, dashes, underscores, and double dots.
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    with patch.object(adapter, 's3_client', create=True):
        adapter.s3_client.get_paginator.return_value.paginate.return_value = [
            {'Contents': [
                {'Key': 'SYM/TAG/2025-07-24/foo bar.feather'},
                {'Key': 'SYM/TAG/2025-07-24/foo-bar.feather'},
                {'Key': 'SYM/TAG/2025-07-24/foo_bar.feather'},
                {'Key': 'SYM/TAG/2025-07-24/foo..feather'},
                {'Key': 'SYM/TAG/2025-07-24/.foo.feather'},
            ]}
        ]
        adapter.downloaded = {
            ('SYM', 'TAG', '2025-07-24', 'foo bar.feather'): b'data1',
            ('SYM', 'TAG', '2025-07-24', 'foo-bar.feather'): b'data2',
            ('SYM', 'TAG', '2025-07-24', 'foo_bar.feather'): b'data3',
            ('SYM', 'TAG', '2025-07-24', 'foo..feather'): b'data4',
            ('SYM', 'TAG', '2025-07-24', '.foo.feather'): b'data5',
        }
        out = mgr.download_files('SYM', 'TAG', '2025-07-24', tmp_path, file_names=['foo bar', 'foo-bar', 'foo_bar', 'foo.', '.foo'])
        downloaded = set(p.name for p in tmp_path.glob('**/*') if p.is_file())
        # print('Downloaded files:', downloaded)  # Debug print for edge case visibility
        assert 'foo bar.feather' in downloaded
        assert 'foo-bar.feather' in downloaded
        assert 'foo_bar.feather' in downloaded
        assert 'foo..feather' in downloaded
        assert '.foo.feather' in downloaded

def test_delete_s3_files_in_folder_with_file_names():
    """
    Only files whose base name is in file_names should be deleted (handles multi-dot names, compression, and special characters).
    """
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    # Patch list method to return a mix of keys
    mgr.list_s3_files_in_folder = lambda *a, **kw: [
        'SYM/TAG/2025-07-24/foo.feather.zst',
        'SYM/TAG/2025-07-24/bar.feather.zst',
        'SYM/TAG/2025-07-24/foo.bar.feather.zst',
        'SYM/TAG/2025-07-24/foo..feather.zst',
        'SYM/TAG/2025-07-24/.foo.feather.zst',
        'SYM/TAG/2025-07-24/foo-bar.feather.zst',
        'SYM/TAG/2025-07-24/foo_bar.feather.zst',
        'SYM/TAG/2025-07-24/foo bar.feather.zst',
    ]
    deleted = []
    def fake_delete(symbol, tag, date, object_name):
        deleted.append(object_name)
    adapter.delete_data = fake_delete
    mgr.storage_adapter = adapter
    out = mgr.delete_s3_files_in_folder(
        'SYM', 'TAG', '2025-07-24', [''], file_extension='.feather', is_compressed=True,
        file_names=['foo', 'foo.bar', 'foo.', '.foo', 'foo-bar', 'foo_bar', 'foo bar']
    )
    # Only files matching the base names should be deleted
    expected_deleted = {
        'SYM/TAG/2025-07-24/foo.feather.zst',
        'SYM/TAG/2025-07-24/foo.bar.feather.zst',
        'SYM/TAG/2025-07-24/foo..feather.zst',
        'SYM/TAG/2025-07-24/.foo.feather.zst',
        'SYM/TAG/2025-07-24/foo-bar.feather.zst',
        'SYM/TAG/2025-07-24/foo_bar.feather.zst',
        'SYM/TAG/2025-07-24/foo bar.feather.zst',
    }
    assert set(out) == expected_deleted
    # Also check that delete_data was called for each
    for key in expected_deleted:
        assert any(key.endswith(os.path.basename(d)) for d in deleted)


def test_upload_files_archive_uses_zstd_overrides_method_args(tmp_path):
    adapter = DummyStorageAdapter()
    # Config with no uploader; we'll use method args to override
    mgr = MMGillyDataManager(adapter, DummyConfig())
    # Prepare two files under symbol/tag/date
    symbol_path = tmp_path / 'SYM' / 'TAG' / '2025-07-24'
    symbol_path.mkdir(parents=True)
    (symbol_path / 'a.feather').write_bytes(b'feather1')
    (symbol_path / 'b.feather').write_bytes(b'feather2')
    # Patch ZstdCompressor and cpu_count to inspect args
    with patch('alpha_storage_manager.mmgilly_data_manager.os.cpu_count', return_value=12), \
         patch('alpha_storage_manager.mmgilly_data_manager.zstd.ZstdCompressor') as mock_comp:
        mgr.upload_files('SYM', 'TAG', '2025-07-24', tmp_path, archive_small_files=True, zstd_level=1, zstd_threads=-1)
        # Archive path should construct a compressor with level=1 and threads mapped to cpu_count (12)
        assert any((kwargs.get('level') == 1 and kwargs.get('threads') == 12)
                   for (args, kwargs) in mock_comp.call_args_list)


def test_upload_files_per_file_uses_zstd_from_config_when_no_method_args(tmp_path):
    # Build a minimal config object with uploader compression knobs
    class Cfg:
        pass
    class Upl:
        pass
    cfg = Cfg()
    cfg.uploader = Upl()
    cfg.uploader.compression_level = 2
    cfg.uploader.compression_threads = -1

    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, cfg)
    symbol_path = tmp_path / 'SYM' / 'TAG' / '2025-07-24'
    symbol_path.mkdir(parents=True)
    (symbol_path / 'a.feather').write_bytes(b'feather1')
    (symbol_path / 'b.feather').write_bytes(b'feather2')
    with patch('alpha_storage_manager.mmgilly_data_manager.os.cpu_count', return_value=8), \
         patch('alpha_storage_manager.mmgilly_data_manager.zstd.ZstdCompressor') as mock_comp:
        mgr.upload_files('SYM', 'TAG', '2025-07-24', tmp_path, archive_small_files=False)
        # Per-file path should construct compressor with level=2 and threads=8 (cpu_count)
        # Expect at least two calls (one per file)
        assert len(mock_comp.call_args_list) >= 2
        assert all(kwargs.get('level') == 2 and kwargs.get('threads') == 8
                   for (args, kwargs) in mock_comp.call_args_list)


def test_list_effective_dataset_files_prefers_sidecar(tmp_path):
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    # Make folder look like it has an archive
    mgr.list_s3_files_in_folder = lambda *a, **kw: ['bundle.tar.zst']
    # Provide sidecar metadata.json
    meta = {"files": [{"name": "a.feather"}, {"name": "b.feather"}]}
    adapter.downloaded[('SYM', 'TAG', '2025-07-24', 'metadata.json')] = json.dumps(meta).encode('utf-8')
    files, layout = mgr.list_effective_dataset_files('SYM', 'TAG', '2025-07-24')
    assert layout == 'bundle'
    assert set(files) == {'a.feather', 'b.feather'}


def test_list_effective_dataset_files_fallback_archive_without_sidecar(tmp_path):
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    # Make folder look like it has an archive
    mgr.list_s3_files_in_folder = lambda *a, **kw: ['bundle.tar.zst']
    # Build archive bytes without providing sidecar explicit download
    tar_buffer = io.BytesIO()
    with tarfile.open(fileobj=tar_buffer, mode='w') as tar:
        for name, data in [('a.feather', b'dataA'), ('b.feather', b'dataB')]:
            ti = tarfile.TarInfo(name=name)
            ti.size = len(data)
            tar.addfile(ti, io.BytesIO(data))
    tar_buffer.seek(0)
    cctx = zstd.ZstdCompressor()
    archive_bytes = cctx.compress(tar_buffer.read())
    adapter.downloaded[('SYM', 'TAG', '2025-07-24', 'bundle.tar.zst')] = archive_bytes
    files, layout = mgr.list_effective_dataset_files('SYM', 'TAG', '2025-07-24')
    assert layout == 'bundle'
    assert set(files) == {'a.feather', 'b.feather'}


def test_list_effective_dataset_files_separate_layout(tmp_path):
    adapter = DummyStorageAdapter()
    mgr = MMGillyDataManager(adapter, DummyConfig())
    # No archives, just per-file transport objects
    def fake_list(symbol, tag, date, extra_subfolders=None, file_extension='.feather', is_compressed=True, return_file_names=False):
        if file_extension == '.tar' and is_compressed:
            return []
        return ['a.feather.zst', 'b.feather.zst'] if return_file_names else []
    mgr.list_s3_files_in_folder = fake_list
    files, layout = mgr.list_effective_dataset_files('SYM', 'TAG', '2025-07-24')
    assert layout == 'separate'
    assert set(files) == {'a.feather.zst', 'b.feather.zst'}
