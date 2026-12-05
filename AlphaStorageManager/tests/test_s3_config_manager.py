"""
Unit tests for S3ConfigManager in alpha_storage_manager.s3_config_manager

Covers:
- Data availability check
- Config upload/download
- Config comparison
- Edge cases (missing keys, value mismatch, etc.)

Mocks S3 and file system interactions to avoid real S3/network IO.
"""
import pytest
import tempfile
import shutil
import yaml
import json
from pathlib import Path
from unittest.mock import patch, MagicMock

from alpha_storage_manager.s3_config_manager import S3ConfigManager

@pytest.fixture
def sample_manifest():
    return {
        'paths': {'path': '/some/path'},
        'algo_config': {'param1': 1, 'param2': 2},
        'version': 'v1',
        'jobparameters': {}
    }

@pytest.fixture
def config_file(tmp_path):
    config_path = tmp_path / "app_config.yaml"
    config_path.write_text(
        """
s3_adapter:
  bucket_name: "dummy-bucket"
downloader: {}
uploader: {}
logging:
  level: "INFO"
"""
    )
    return str(config_path)

@pytest.fixture
def manager(config_file):
    with patch('alpha_storage_manager.s3_config_manager.load_app_config') as mock_load_cfg, \
         patch('alpha_storage_manager.s3_config_manager.S3StorageAdapter') as mock_adapter, \
         patch('alpha_storage_manager.s3_config_manager.AlphaDataManager') as mock_dm:
        from alpha_storage_manager.core.config import LoggingSettings
        mock_config = MagicMock()
        mock_config.logging = LoggingSettings(level="INFO", format="%(asctime)s - %(levelname)s - %(message)s")
        mock_load_cfg.return_value = mock_config
        mock_adapter.return_value = MagicMock()
        mock_dm.return_value = MagicMock()
        yield S3ConfigManager(s3_adapter_setting_cfg_file_path=config_file)

def test_init_removes_keys(sample_manifest, config_file):
    cleaned = S3ConfigManager.remove_unnecessary_keys_from_dict(sample_manifest)
    assert 'log_dir' not in cleaned.get('algo_config', {})
    assert 'docker' not in cleaned.get('algo_config', {})
    assert 'paths' not in cleaned

def test_check_data_availability_in_s3(manager):
    manager.alpha_data_s3_adapter.list_dates.return_value = ['20230101', '20230102']
    manager._alpha_data_manager.list_effective_dataset_files.return_value = (
        ['file1.feather', 'file2.feather'], 'bundle'
    )
    assert manager.check_data_availability_in_s3(
        symbol='AAPL',
        tag='v1',
        dates_list=['20230101'],
        extra_subfolders=None,
        expected_file_list=['file1.feather', 'file2.feather']
    )

@pytest.mark.parametrize("file_ext,save_load,expected_content", [
    (".yaml", yaml.safe_load, lambda m: m),
    (".json", json.load, lambda m: m)
])
def test_create_and_upload_cfg_file_forward_knobs(manager, sample_manifest, tmp_path, file_ext, save_load, expected_content):
    file_name = f'test{file_ext}'
    symbol = 'AAPL'
    tag = 'v1'
    date = '20230101'
    local_path = tmp_path
    with patch.object(manager, '_alpha_data_manager') as mock_dm:
        manager.create_and_upload_cfg_file(
            manifest=sample_manifest,
            file_name=file_name,
            symbol=symbol,
            tag=tag,
            date=date,
            local_path=local_path,
            extra_subfolders=None
        )
        # File should exist locally
        path = local_path / symbol / tag / date / file_name
        assert path.exists()
        with open(path, 'r') as f:
            loaded = save_load(f)
        cleaned_manifest = S3ConfigManager.remove_unnecessary_keys_from_dict(sample_manifest)
        assert loaded == expected_content(cleaned_manifest)
        assert mock_dm.upload_files.called

@pytest.mark.parametrize("file_ext,save_load,content_dump", [
    (".yaml", yaml.safe_load, lambda d: yaml.dump(d)),
    (".json", json.load, lambda d: json.dumps(d))
])
def test_download_and_store_cfg_file(manager, tmp_path, file_ext, save_load, content_dump):
    file_name = f'test{file_ext}'
    symbol = 'AAPL'
    tag = 'v1'
    date = '20230101'
    local_path = tmp_path
    fake_path = tmp_path / symbol / date / file_name
    fake_path.parent.mkdir(parents=True)
    fake_path.write_text(content_dump({'foo': 'bar'}))
    with patch.object(manager, '_alpha_data_manager') as mock_dm:
        mock_dm.download_files.return_value = [str(fake_path)]
        success, loaded = manager.download_and_store_cfg_file(
            file_name=file_name,
            symbol=symbol,
            tag=tag,
            date=date,
            local_path=local_path,
            extra_subfolders=None
        )
        assert success
        assert loaded == {'foo': 'bar'}

@pytest.mark.parametrize("file_ext,content_dump", [
    (".yaml", lambda d: yaml.dump(d)),
    (".json", lambda d: json.dumps(d))
])
def test_compare_cfg_local_respects_tag_folder(manager, sample_manifest, tmp_path, file_ext, content_dump):
    """
    Instance-level comparison should look under symbol/tag/date when use_local_tag_folder=True (default).
    """
    file_name = f'test{file_ext}'
    symbol = 'AAPL'
    tag = 'v1'
    date = '20230101'
    local_path = tmp_path
    # Create file under symbol/tag/date
    path = local_path / symbol / tag / date
    path.mkdir(parents=True)
    (path / file_name).write_text(content_dump(sample_manifest))
    match, loaded_cfg = S3ConfigManager.compare_cfg_against_file(
        src_manifest=sample_manifest,
        file_name=file_name,
        symbol=symbol,
        date=date,
        local_path=local_path,
        extra_subfolders=None,
        key_list=None,
        tag=tag,
        use_local_tag_folder=True,
    )
    assert match
    assert isinstance(loaded_cfg, dict)

@pytest.mark.parametrize("file_ext,content_dump", [
    (".yaml", lambda d: yaml.dump(d)),
    (".json", lambda d: json.dumps(d))
])
def test_compare_cfg_exact(sample_manifest, tmp_path, file_ext, content_dump):
    file_name = f'test{file_ext}'
    symbol = 'AAPL'
    tag = 'v1'
    date = '20230101'
    local_path = tmp_path
    path = local_path / symbol / date
    path.mkdir(parents=True)
    (path / file_name).write_text(content_dump(sample_manifest))
    assert S3ConfigManager.compare_cfg_against_file(
        src_manifest=sample_manifest,
        file_name=file_name,
        symbol=symbol,
        tag=tag,
        date=date,
        local_path=local_path,
        extra_subfolders=None,
        key_list=None,
        use_local_tag_folder=False,
    )[0]

@pytest.mark.parametrize("file_ext,content_dump,save_load", [
    (".yaml", lambda d: yaml.dump(d), yaml.safe_load),
    (".json", lambda d: json.dumps(d), json.load)
])
def test_compare_cfg_missing_keys(sample_manifest, tmp_path, file_ext, content_dump, save_load):
    file_name = f'test{file_ext}'
    symbol = 'AAPL'
    tag = 'v1'
    date = '20230101'
    local_path = tmp_path
    path = local_path / symbol / date
    path.mkdir(parents=True)
    # Remove a key from the manifest for the file
    file_manifest = dict(sample_manifest)
    file_manifest.pop('version')
    (path / file_name).write_text(content_dump(file_manifest))
    assert not S3ConfigManager.compare_cfg_against_file(
        src_manifest=sample_manifest,
        file_name=file_name,
        symbol=symbol,
        tag=tag,
        date=date,
        local_path=local_path,
        extra_subfolders=None,
        key_list=None,
        use_local_tag_folder=False,
    )[0]

def test_remove_unnecessary_keys_nested():
    """
    Test that remove_unnecessary_keys_from_yaml removes nested keys as expected (seed, s3_log_path, deeply nested order_dates).
    """
    manifest = {
        "algo_config": {"log_dir": "/tmp/logs", "docker": {}, "keep": 1},
        "paths": {"should_remove": True},
        "jobparameters": {
            "TRAIN_GYM_RL": {
                "env_cfgs": {
                    "seed": 123,
                    "reward_cfgs": {
                        "marked_pnl_reward_init_params": {
                            "trading_cost_cfgs": {
                                "live_cost_ratio": {"order_dates": [1,2,3]},
                                "commission": 0.001
                            }
                        }
                    }
                },
                "s3_log_path": "/s3/path/to/logs",
                "other": 5
            }
        },
        "version": "v1"
    }
    cleaned = S3ConfigManager.remove_unnecessary_keys_from_dict(manifest)
    # Top-level
    assert "paths" not in cleaned
    assert "log_dir" not in cleaned["algo_config"]
    assert "docker" not in cleaned["algo_config"]
    # Nested
    assert "seed" not in cleaned["jobparameters"]["TRAIN_GYM_RL"]["env_cfgs"]
    assert "s3_log_path" not in cleaned["jobparameters"]["TRAIN_GYM_RL"]
    assert "order_dates" not in cleaned["jobparameters"]["TRAIN_GYM_RL"]["env_cfgs"]["reward_cfgs"]["marked_pnl_reward_init_params"]["trading_cost_cfgs"]["live_cost_ratio"]
    # Unrelated keys remain
    assert "commission" in cleaned["jobparameters"]["TRAIN_GYM_RL"]["env_cfgs"]["reward_cfgs"]["marked_pnl_reward_init_params"]["trading_cost_cfgs"]
    assert cleaned["algo_config"]["keep"] == 1

def test_remove_unnecessary_keys_does_not_mutate_input():
    """
    Test that remove_unnecessary_keys_from_yaml does not mutate the input manifest (defensive copy).
    """
    manifest = {"algo_config": {"log_dir": 1, "docker": 2}, "paths": 3, "version": 4}
    manifest_copy = dict(manifest)
    S3ConfigManager.remove_unnecessary_keys_from_dict(manifest)
    assert manifest == manifest_copy

def test_compare_cfg_static_methods():
    """
    Test compare_cfg static method for match, missing key, extra key, and value mismatch cases.
    """
    manifest = {"a": 1, "b": {"c": 2, "d": [1,2]}, "e": 3}
    # Exact match
    assert S3ConfigManager.compare_cfg(manifest, {"a": 1, "b": {"c": 2, "d": [1,2]}, "e": 3})
    # Missing key
    assert not S3ConfigManager.compare_cfg(manifest, {"a": 1, "b": {"c": 2, "d": [1,2]}})
    # Extra key
    assert not S3ConfigManager.compare_cfg(manifest, {"a": 1, "b": {"c": 2, "d": [1,2]}, "e": 3, "x": 99})
    # Value mismatch
    assert not S3ConfigManager.compare_cfg(manifest, {"a": 1, "b": {"c": 9, "d": [1,2]}, "e": 3})
    # List order-insensitive
    assert S3ConfigManager.compare_cfg({"lst": [1,2,3]}, {"lst": [3,2,1]})
    # List with dicts (order-insensitive)
    m = {"lst": [{"x": 1}, {"y": 2}]}
    c = {"lst": [{"y": 2}, {"x": 1}]}
    assert S3ConfigManager.compare_cfg(m, c)


def test_create_and_upload_cfg_file_forward_knobs(manager, sample_manifest, tmp_path):
    """
    Ensure create_and_upload_cfg_file forwards bundle and zstd knobs to AlphaDataManager.upload_files
    when provided by the caller.
    """
    file_name = 'test.yaml'
    symbol = 'AAPL'
    tag = 'v1'
    date = '20230101'
    local_path = tmp_path
    with patch.object(manager, '_alpha_data_manager') as mock_dm:
        manager.create_and_upload_cfg_file(
            manifest=sample_manifest,
            file_name=file_name,
            symbol=symbol,
            tag=tag,
            date=date,
            local_path=local_path,
            extra_subfolders=['foo', 'bar'],
            archive_small_files=True,
            bundle_name='cfg_bundle',
            metadata_name='custom_meta.json',
            archive_threshold_count=10,
            archive_threshold_total_mb=50,
            zstd_level=2,
            zstd_threads=-1,
            streaming_multipart_enabled=True,
        )
        assert mock_dm.upload_files.called
        _, kwargs = mock_dm.upload_files.call_args
        # Forwarded knobs
        assert kwargs['archive_small_files'] is True
        assert kwargs['bundle_name'] == 'cfg_bundle'
        assert kwargs['metadata_name'] == 'custom_meta.json'
        assert kwargs['archive_threshold_count'] == 10
        assert kwargs['archive_threshold_total_mb'] == 50
        assert kwargs['zstd_level'] == 2
        assert kwargs['zstd_threads'] == -1
        assert kwargs['streaming_multipart_enabled'] is True
        # Existing args still correct
        assert kwargs['extra_subfolders'] == ['foo', 'bar']
        assert kwargs['file_extension'] == '.yaml'
        assert kwargs['file_names'] == ['test']


def test_download_and_store_cfg_file_forward_knobs(manager, tmp_path):
    """
    Ensure download_and_store_cfg_file forwards bundle-aware knobs to AlphaDataManager.download_files
    when provided by the caller.
    """
    file_name = 'test.yaml'
    symbol = 'AAPL'
    tag = 'v1'
    date = '20230101'
    local_path = tmp_path
    # Create a fake path and make the DM return it, so the method proceeds to load
    fake_path = tmp_path / symbol / date / file_name
    fake_path.parent.mkdir(parents=True)
    fake_path.write_text(yaml.dump({'foo': 'bar'}))
    with patch.object(manager, '_alpha_data_manager') as mock_dm:
        mock_dm.download_files.return_value = [str(fake_path)]
        success, loaded = manager.download_and_store_cfg_file(
            file_name=file_name,
            symbol=symbol,
            tag=tag,
            date=date,
            local_path=local_path,
            extra_subfolders=['x', 'y'],
            use_archive=True,
            archive_bundle_name='cfg_bundle',
            metadata_name='custom_meta.json',
        )
        assert success
        assert loaded == {'foo': 'bar'}
        assert mock_dm.download_files.called
        _, kwargs = mock_dm.download_files.call_args
        # Forwarded knobs
        assert kwargs['use_archive'] is True
        assert kwargs['archive_bundle_name'] == 'cfg_bundle'
        assert kwargs['metadata_name'] == 'custom_meta.json'
        # Existing args still correct
        assert kwargs['extra_subfolders'] == ['x', 'y']
        assert kwargs['file_extension'] == '.yaml'
        assert kwargs['file_names'] == ['test']
