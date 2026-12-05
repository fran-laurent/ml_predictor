import pytest
import logging
import re
from pathlib import Path
from unittest.mock import patch, MagicMock, mock_open, call
from typing import Optional
from alpha_storage_manager.uploader import AlphaUploader
from alpha_storage_manager.core.base_storage_interface import BaseStorageInterface
from alpha_storage_manager.core.exceptions import StorageError, InputValidationError
from alpha_storage_manager.core.config import AppSettings, UploaderSettings, S3AdapterSettings, DownloaderSettings, LoggingSettings

# Helper class for mocking storage interactions
class MockStorageInterface(BaseStorageInterface):
    def upload_data(self, symbol: str, tag: str, date: str, data_type: str, data: bytes) -> None:
        pass
    def download_data(self, symbol: str, tag: str, date: str, data_type: str) -> bytes:
        return b''
    def list_versions(self, symbol: str, tag: str, data_type: str) -> list:
        return []
    def delete_data(self, symbol: str, tag: str, date: str, data_type: str) -> None:
        pass
    def version_exists(self, symbol: str, tag: str, date: str, data_type: str) -> bool:
        return False
    def upload_file_bytes(self, file_bytes: bytes, symbol: str, tag: str, date: str, object_name: str, data_type: Optional[str] = None) -> None:
        pass
    # Add missing methods required by BaseStorageInterface
    def list_dates(self, symbol: str, tag: str, data_type: str) -> list:
        pass 
    def delete_version(self, symbol: str, tag: str, date: str) -> None:
        pass

@pytest.fixture(autouse=True)
def reset_loggers():
    """Automatically reset all alpha_storage_manager loggers' state before and after each test."""
    import logging
    loggers_to_reset = []
    logger_names = [name for name in logging.root.manager.loggerDict if name.startswith("alpha_storage_manager")] + ["alpha_storage_manager"]
    for name in logger_names:
        logger = logging.getLogger(name)
        loggers_to_reset.append((logger, list(logger.handlers), logger.level, logger.propagate))
    yield
    for logger, orig_handlers, orig_level, orig_propagate in loggers_to_reset:
        logger.handlers = orig_handlers
        logger.setLevel(orig_level)
        logger.propagate = orig_propagate

@pytest.fixture
def mock_storage_adapter_fixture():
    """Provides a mock storage adapter instance."""
    mock_adapter = MockStorageInterface()
    mock_adapter.upload_data = MagicMock() 
    mock_adapter.download_data = MagicMock(return_value=b'')
    mock_adapter.list_versions = MagicMock(return_value=[])
    mock_adapter.delete_data = MagicMock()
    mock_adapter.version_exists = MagicMock(return_value=False)
    mock_adapter.upload_file_bytes = MagicMock() 
    mock_adapter.list_dates = MagicMock(return_value=[])
    mock_adapter.delete_version = MagicMock()
    return mock_adapter

@pytest.fixture
def uploader_instance_fixture(mock_storage_adapter_fixture):
    """Provides an AlphaUploader instance initialized with a mock adapter and default AppSettings."""
    # Create a default AppSettings configuration for the uploader fixture
    default_uploader_settings = UploaderSettings()
    default_s3_settings = S3AdapterSettings(bucket_name="mock-bucket") # Required by AppSettings
    default_downloader_settings = DownloaderSettings() # Required by AppSettings
    default_logging_settings = LoggingSettings() # Required by AppSettings

    mock_app_config = AppSettings(
        s3_adapter=default_s3_settings,
        uploader=default_uploader_settings,
        downloader=default_downloader_settings,
        logging=default_logging_settings
    )
    return AlphaUploader(storage_adapter=mock_storage_adapter_fixture, config=mock_app_config)

@pytest.fixture
def app_settings_fixture():
    """Provides a default AppSettings instance for testing."""
    return AppSettings(
        s3_adapter=S3AdapterSettings(bucket_name="test-bucket"), 
        uploader=UploaderSettings(),                             
        downloader=DownloaderSettings(),                         
        logging=LoggingSettings()                                
    )

@pytest.fixture
def test_files_dir_fixture(tmp_path: Path) -> Path:
    """Creates a temporary directory for test files."""
    d = tmp_path / "test_alpha_uploader_files"
    d.mkdir()
    return d

@pytest.fixture
def valid_alpha_file_fixture(test_files_dir_fixture: Path) -> Path:
    """Creates a dummy valid alpha CSV file in the test directory."""
    file_path = test_files_dir_fixture / "alpha.csv"
    with open(file_path, "w") as f:
        f.write("Timestamp,Value\n1,100")
    return file_path

@pytest.fixture
def valid_config_file_fixture(test_files_dir_fixture: Path) -> Path:
    """Creates a dummy valid config JSON file in the test directory."""
    file_path = test_files_dir_fixture / "config.json"
    with open(file_path, "w") as f:
        f.write("{\"param\": \"value\"}")
    return file_path

@pytest.fixture
def test_dir_in_test_files_fixture(test_files_dir_fixture: Path) -> Path: 
    """Creates a subdirectory within the test files directory."""
    d = test_files_dir_fixture / "a_directory"
    d.mkdir(exist_ok=True)
    return d

# ------------------------------
# MMGillyDataManager shared fixtures
# ------------------------------
import io
import tarfile
import zstandard as zstd
from alpha_storage_manager.mmgilly_data_manager import MMGillyDataManager


class DM_DummyStorageAdapter:
    """Lightweight dummy adapter for MMGillyDataManager tests.

    Tracks uploaded/downloaded objects in dicts and exposes a minimal S3 client mock
    surface (get_paginator) and bucket_name/s3_path_prefix attributes.
    """
    def __init__(self):
        from unittest.mock import MagicMock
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


class DM_DummyConfig:
    """Minimal config holder for MMGillyDataManager tests."""
    pass


@pytest.fixture
def dummy_adapter():
    """Provide a fresh dummy storage adapter for MMGillyDataManager tests."""
    return DM_DummyStorageAdapter()


@pytest.fixture
def mmgilly_mgr(dummy_adapter):
    """Provide an MMGillyDataManager wired to the dummy adapter with a minimal config."""
    return MMGillyDataManager(dummy_adapter, DM_DummyConfig())


@pytest.fixture
def make_symbol_dir(tmp_path):
    """Create symbol[/tag]/date[/extras] directory structure under tmp_path and return the path."""
    def _make(symbol='SYM', tag='TAG', date='2025-07-24', extras=None):
        p = tmp_path
        if symbol:
            p = p / symbol
        if tag:
            p = p / tag
        if date:
            p = p / date
        if extras:
            for sub in extras:
                p = p / sub
        p.mkdir(parents=True, exist_ok=True)
        return p
    return _make


@pytest.fixture
def stub_s3_list(dummy_adapter):
    """Stub the adapter's paginator to list the provided keys under one page."""
    def _stub(keys):
        dummy_adapter.s3_client.get_paginator.return_value.paginate.return_value = [
            {'Contents': [{'Key': k} for k in keys]}
        ]
    return _stub


@pytest.fixture
def make_tar_zst():
    """Create a .tar.zst bytes object from a mapping of {name: bytes}, embedding metadata.json."""
    def _make(file_map, metadata_name='metadata.json'):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode='w') as tar:
            for name, data in file_map.items():
                ti = tarfile.TarInfo(name=name)
                ti.size = len(data)
                tar.addfile(ti, io.BytesIO(data))
            meta = b'{"files": [' + b', '.join([f'"{n}"'.encode() for n in file_map.keys()]) + b']}'
            mi = tarfile.TarInfo(name=metadata_name)
            mi.size = len(meta)
            tar.addfile(mi, io.BytesIO(meta))
        buf.seek(0)
        return zstd.ZstdCompressor().compress(buf.read())
    return _make
