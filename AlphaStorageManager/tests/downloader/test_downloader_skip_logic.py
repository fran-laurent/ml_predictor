"""Tests for the skip_existing logic in AlphaDownloader.download."""
import pytest
from pathlib import Path
from unittest.mock import MagicMock, call

from alpha_storage_manager.downloader import AlphaDownloader 
from alpha_storage_manager.core.config import AppSettings
from alpha_storage_manager.core.enums import AlphaFlavor     
from alpha_storage_manager.core.base_storage_interface import BaseStorageInterface

# --- Fixtures ---

@pytest.fixture
def mock_adapter():
    """Provides a MagicMock for BaseStorageInterface."""
    return MagicMock(spec=BaseStorageInterface)

@pytest.fixture
def downloader(mock_adapter, app_settings_fixture):
    """Provides an AlphaDownloader instance initialized with a mock adapter."""
    return AlphaDownloader(storage_adapter=mock_adapter, app_settings=app_settings_fixture)

# --- Overwrite/Skip Logic Tests (skip_existing=False) ---

def test_skip_false_default_flavor_all_exist_overwrites(downloader, mock_adapter, tmp_path):
    """Test skip_existing=False (default) overwrites existing default flavor and config."""
    symbol = "DEF_OVERWRITE"
    tag = "v_def_ow"
    date = "2024-01-20"
    dest_dir = tmp_path / "skip_false_default_all_exist"
    dest_dir.mkdir()

    default_flavor = AlphaFlavor.RAW_ROOT_PARENT
    default_flavor_filename = default_flavor.feather_filename
    config_filename = f"{symbol}.json"

    existing_flavor_path = dest_dir / default_flavor_filename
    existing_config_path = dest_dir / config_filename

    original_flavor_content = b"original default flavor"
    original_config_content = b"original default config"
    existing_flavor_path.write_bytes(original_flavor_content)
    existing_config_path.write_bytes(original_config_content)

    new_flavor_bytes = b'new default flavor content'
    new_config_bytes = b'{"key": "new default config value"}'
    mock_adapter.download_data.side_effect = [new_flavor_bytes, new_config_bytes]

    # Act with skip_existing=False (implicitly, as it's the default)
    downloaded_files = downloader.download(symbol, tag, date, str(dest_dir))

    mock_adapter.download_data.assert_has_calls([
        call(symbol, tag, date, default_flavor_filename),
        call(symbol, tag, date, config_filename)
    ])
    assert sorted([str(p) for p in downloaded_files]) == sorted([str(existing_flavor_path), str(existing_config_path)])
    assert existing_flavor_path.read_bytes() == new_flavor_bytes
    assert existing_config_path.read_bytes() == new_config_bytes

def test_skip_false_multiple_flavors_all_exist_overwrites(downloader, mock_adapter, tmp_path):
    """Test skip_existing=False overwrites multiple existing flavors and config."""
    symbol = "MULTI_OVERWRITE"
    tag = "v_multi_ow"
    date = "2024-01-21"
    dest_dir = tmp_path / "skip_false_multi_all_exist"
    dest_dir.mkdir()

    flavor_a = AlphaFlavor.RAW_ROOT_PARENT
    flavor_b = AlphaFlavor.BASE
    flavors_to_download = [flavor_a, flavor_b]

    flavor_a_filename = flavor_a.feather_filename
    flavor_b_filename = flavor_b.feather_filename
    config_filename = f"{symbol}.json"

    existing_flavor_a_path = dest_dir / flavor_a_filename
    existing_flavor_b_path = dest_dir / flavor_b_filename
    existing_config_path = dest_dir / config_filename

    original_flavor_a_content = b"original flavor_a"
    original_flavor_b_content = b"original flavor_b"
    original_config_content = b"original multi config"
    existing_flavor_a_path.write_bytes(original_flavor_a_content)
    existing_flavor_b_path.write_bytes(original_flavor_b_content)
    existing_config_path.write_bytes(original_config_content)

    new_flavor_a_bytes = b'new flavor_a content'
    new_flavor_b_bytes = b'new flavor_b content'
    new_config_bytes = b'{"key": "new multi config value"}'
    mock_adapter.download_data.side_effect = [new_flavor_a_bytes, new_flavor_b_bytes, new_config_bytes]

    downloaded_files = downloader.download(symbol, tag, date, str(dest_dir), alpha_flavors=flavors_to_download, skip_existing=False)

    expected_calls = [
        call(symbol, tag, date, flavor_a_filename),
        call(symbol, tag, date, flavor_b_filename),
        call(symbol, tag, date, config_filename)
    ]
    mock_adapter.download_data.assert_has_calls(expected_calls)
    assert sorted([str(p) for p in downloaded_files]) == sorted([
        str(existing_flavor_a_path), str(existing_flavor_b_path), str(existing_config_path)
    ])
    assert existing_flavor_a_path.read_bytes() == new_flavor_a_bytes
    assert existing_flavor_b_path.read_bytes() == new_flavor_b_bytes
    assert existing_config_path.read_bytes() == new_config_bytes

# --- Skip Logic Tests (skip_existing=True) ---

def test_skip_true_all_files_exist_skips_all(downloader, mock_adapter, tmp_path):
    """Test skip_existing=True skips download if all requested flavor files and config exist."""
    symbol = "SKIP_ALL_EXIST"
    tag = "v_sae"
    date = "2024-01-22"
    dest_dir = tmp_path / "skip_true_all_exist"
    dest_dir.mkdir()

    flavor_a = AlphaFlavor.RAW_ROOT_PARENT
    flavor_b = AlphaFlavor.ROOT_PARENT
    flavors_to_download = [flavor_a, flavor_b]

    flavor_a_filename = flavor_a.feather_filename
    flavor_b_filename = flavor_b.feather_filename
    config_filename = f"{symbol}.json"

    existing_flavor_a_path = dest_dir / flavor_a_filename
    existing_flavor_b_path = dest_dir / flavor_b_filename
    existing_config_path = dest_dir / config_filename

    original_flavor_a_content = b"flavor_a content for skip"
    original_flavor_b_content = b"flavor_b content for skip"
    original_config_content = b"config content for skip"
    existing_flavor_a_path.write_bytes(original_flavor_a_content)
    existing_flavor_b_path.write_bytes(original_flavor_b_content)
    existing_config_path.write_bytes(original_config_content)

    downloaded_files = downloader.download(symbol, tag, date, str(dest_dir), alpha_flavors=flavors_to_download, skip_existing=True)

    mock_adapter.download_data.assert_not_called()
    assert sorted([str(p) for p in downloaded_files]) == sorted([
        str(existing_flavor_a_path), str(existing_flavor_b_path), str(existing_config_path)
    ])
    assert existing_flavor_a_path.read_bytes() == original_flavor_a_content
    assert existing_flavor_b_path.read_bytes() == original_flavor_b_content
    assert existing_config_path.read_bytes() == original_config_content

def test_skip_true_one_flavor_missing_downloads_missing_flavor(downloader, mock_adapter, tmp_path):
    """Test skip_existing=True downloads only the missing flavor file."""
    symbol = "SKIP_ONE_FLAVOR_MISSING"
    tag = "v_sofm"
    date = "2024-01-23"
    dest_dir = tmp_path / "skip_true_one_flavor_missing"
    dest_dir.mkdir()

    flavor_a = AlphaFlavor.RAW_ROOT_PARENT # Exists
    flavor_b = AlphaFlavor.BASE # Missing
    flavors_to_download = [flavor_a, flavor_b]

    flavor_a_filename = flavor_a.feather_filename
    flavor_b_filename = flavor_b.feather_filename # Missing
    config_filename = f"{symbol}.json" # Exists

    existing_flavor_a_path = dest_dir / flavor_a_filename
    # flavor_b_path will be created
    flavor_b_path = dest_dir / flavor_b_filename
    existing_config_path = dest_dir / config_filename

    original_flavor_a_content = b"flavor_a content here"
    new_flavor_b_bytes = b"newly downloaded flavor_b content"
    original_config_content = b"config content here"

    existing_flavor_a_path.write_bytes(original_flavor_a_content)
    existing_config_path.write_bytes(original_config_content)

    mock_adapter.download_data.side_effect = [new_flavor_b_bytes]

    downloaded_files = downloader.download(symbol, tag, date, str(dest_dir), alpha_flavors=flavors_to_download, skip_existing=True)

    mock_adapter.download_data.assert_called_once_with(symbol, tag, date, flavor_b_filename)
    assert sorted([str(p) for p in downloaded_files]) == sorted([
        str(existing_flavor_a_path), str(flavor_b_path), str(existing_config_path)
    ])
    assert existing_flavor_a_path.read_bytes() == original_flavor_a_content # Unchanged
    assert flavor_b_path.read_bytes() == new_flavor_b_bytes # Newly written
    assert existing_config_path.read_bytes() == original_config_content # Unchanged

def test_skip_true_config_missing_downloads_config(downloader, mock_adapter, tmp_path):
    """Test skip_existing=True downloads only the missing config file if flavors exist."""
    symbol = "SKIP_CONFIG_MISSING"
    tag = "v_scm"
    date = "2024-01-24"
    dest_dir = tmp_path / "skip_true_config_missing"
    dest_dir.mkdir()

    flavor_a = AlphaFlavor.RAW_ROOT_PARENT # Exists
    flavor_b = AlphaFlavor.BASE # Also Exists
    flavors_to_download = [flavor_a, flavor_b]

    flavor_a_filename = flavor_a.feather_filename
    flavor_b_filename = flavor_b.feather_filename
    config_filename = f"{symbol}.json" # Missing

    existing_flavor_a_path = dest_dir / flavor_a_filename
    existing_flavor_b_path = dest_dir / flavor_b_filename
    # config_path will be created
    config_path = dest_dir / config_filename

    original_flavor_a_content = b"flavor_a content for config miss test"
    original_flavor_b_content = b"flavor_b content for config miss test"
    new_config_bytes = b'{"key": "newly downloaded config"}'

    existing_flavor_a_path.write_bytes(original_flavor_a_content)
    existing_flavor_b_path.write_bytes(original_flavor_b_content)

    mock_adapter.download_data.side_effect = [new_config_bytes]

    downloaded_files = downloader.download(symbol, tag, date, str(dest_dir), alpha_flavors=flavors_to_download, skip_existing=True)

    mock_adapter.download_data.assert_called_once_with(symbol, tag, date, config_filename)
    assert sorted([str(p) for p in downloaded_files]) == sorted([
        str(existing_flavor_a_path), str(existing_flavor_b_path), str(config_path)
    ])
    assert existing_flavor_a_path.read_bytes() == original_flavor_a_content # Unchanged
    assert existing_flavor_b_path.read_bytes() == original_flavor_b_content # Unchanged
    assert config_path.read_bytes() == new_config_bytes # Newly written

def test_skip_true_one_flavor_and_config_missing(downloader, mock_adapter, tmp_path):
    """Test skip_existing=True downloads a missing flavor and missing config."""
    symbol = "SKIP_FLAVOR_CONFIG_MISSING"
    tag = "v_sfcm"
    date = "2024-01-25"
    dest_dir = tmp_path / "skip_true_flavor_config_missing"
    dest_dir.mkdir()

    flavor_a = AlphaFlavor.RAW_ROOT_PARENT # Exists
    flavor_b = AlphaFlavor.BASE # Missing
    flavors_to_download = [flavor_a, flavor_b]

    flavor_a_filename = flavor_a.feather_filename
    flavor_b_filename = flavor_b.feather_filename # Missing
    config_filename = f"{symbol}.json" # Missing

    existing_flavor_a_path = dest_dir / flavor_a_filename
    flavor_b_path = dest_dir / flavor_b_filename # To be created
    config_path = dest_dir / config_filename # To be created

    original_flavor_a_content = b"flavor_a for multi-miss test"
    new_flavor_b_bytes = b"new flavor_b for multi-miss test"
    new_config_bytes = b'{"key": "new config for multi-miss test"}'

    existing_flavor_a_path.write_bytes(original_flavor_a_content)

    mock_adapter.download_data.side_effect = [new_flavor_b_bytes, new_config_bytes]

    downloaded_files = downloader.download(symbol, tag, date, str(dest_dir), alpha_flavors=flavors_to_download, skip_existing=True)

    expected_calls = [
        call(symbol, tag, date, flavor_b_filename), # flavor_a is skipped
        call(symbol, tag, date, config_filename)
    ]
    mock_adapter.download_data.assert_has_calls(expected_calls, any_order=False) # Order matters
    assert mock_adapter.download_data.call_count == 2

    assert sorted([str(p) for p in downloaded_files]) == sorted([
        str(existing_flavor_a_path), str(flavor_b_path), str(config_path)
    ])
    assert existing_flavor_a_path.read_bytes() == original_flavor_a_content # Unchanged
    assert flavor_b_path.read_bytes() == new_flavor_b_bytes # Newly written
    assert config_path.read_bytes() == new_config_bytes # Newly written

def test_skip_true_default_flavor_missing_config_exists(downloader, mock_adapter, tmp_path):
    """Test skip_existing=True with default flavor missing and config existing."""
    symbol = "SKIP_DEF_FLAVOR_MISSING"
    tag = "v_sdfm"
    date = "2024-01-26"
    dest_dir = tmp_path / "skip_def_flavor_missing"
    dest_dir.mkdir()

    default_flavor = AlphaFlavor.RAW_ROOT_PARENT # Missing
    default_flavor_filename = default_flavor.feather_filename
    config_filename = f"{symbol}.json" # Exists

    default_flavor_path = dest_dir / default_flavor_filename # To be created
    existing_config_path = dest_dir / config_filename

    new_default_flavor_bytes = b"newly downloaded default flavor"
    original_config_content = b"existing config for default flavor miss test"
    existing_config_path.write_bytes(original_config_content)

    mock_adapter.download_data.side_effect = [new_default_flavor_bytes]

    # Call with alpha_flavors=None (default) and skip_existing=True
    downloaded_files = downloader.download(symbol, tag, date, str(dest_dir), skip_existing=True)

    mock_adapter.download_data.assert_called_once_with(symbol, tag, date, default_flavor_filename)
    assert sorted([str(p) for p in downloaded_files]) == sorted([str(default_flavor_path), str(existing_config_path)])
    assert default_flavor_path.read_bytes() == new_default_flavor_bytes # Newly written
    assert existing_config_path.read_bytes() == original_config_content # Unchanged
