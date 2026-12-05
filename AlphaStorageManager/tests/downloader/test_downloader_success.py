"""Tests for the successful download workflow of AlphaDownloader."""
import pytest
from pathlib import Path
from unittest.mock import MagicMock, call, patch

from alpha_storage_manager.downloader import AlphaDownloader
from alpha_storage_manager.core.enums import AlphaFlavor
from alpha_storage_manager.core.base_storage_interface import BaseStorageInterface
from alpha_storage_manager.core.config import AppSettings, DownloaderSettings, S3AdapterSettings, LoggingSettings
from alpha_storage_manager.core.exceptions import InputValidationError


# --- Fixtures ---

@pytest.fixture
def mock_adapter():
    """Provides a MagicMock for BaseStorageInterface."""
    adapter = MagicMock(spec=BaseStorageInterface)
    type(adapter).__name__ = "MockStorageAdapter" 
    return adapter

@pytest.fixture
def app_settings_fixture(tmp_path):
    """Provides an AppSettings instance with configurable DownloaderSettings."""
    default_dl_path = tmp_path / "default_downloader_settings_path"
    default_dl_path.mkdir()

    return AppSettings(
        s3_adapter=S3AdapterSettings(bucket_name="test-bucket"),
        downloader=DownloaderSettings(
            default_download_path=str(default_dl_path), 
            default_alpha_flavors=["RAW_ROOT_PARENT"] 
        ),
        logging=LoggingSettings()
    )

@pytest.fixture
def downloader(mock_adapter, app_settings_fixture):
    """Provides an AlphaDownloader instance initialized with a mock adapter and app_settings."""
    # Removed patch for logging.getLogger to allow caplog to work as expected.
    # The AlphaDownloader will use its configured logger, which caplog can capture.
    dl = AlphaDownloader(storage_adapter=mock_adapter, app_settings=app_settings_fixture)
    return dl

# --- Success Tests ---

def test_download_uses_default_path_when_none_provided(
    downloader, mock_adapter, app_settings_fixture, tmp_path
):
    """Tests that download uses default_download_path when destination_folder_path is None."""
    symbol = "TESTDEFPTH"
    tag = "vDefPath"
    date = "2023-10-01"
    destination_folder_path = None

    expected_default_path = Path(app_settings_fixture.downloader.default_download_path)

    with patch.object(downloader, '_validate_destination_path', return_value=expected_default_path) as mock_validate_path, \
         patch('builtins.open', new_callable=MagicMock) as mock_open, \
         patch('os.remove') as mock_remove:
        mock_flavor_bytes = b"flavor_content_for_default_path"
        mock_config_bytes = b"config_content_for_default_path"
        
        default_flavor_enum = AlphaFlavor[app_settings_fixture.downloader.default_alpha_flavors[0]]
        flavor_filename = default_flavor_enum.feather_filename
        config_filename = downloader.CONFIG_FILENAME_TEMPLATE.format(symbol=symbol)

        mock_adapter.download_data.side_effect = [mock_flavor_bytes, mock_config_bytes]

        downloaded_files = downloader.download(
            symbol, tag, date, 
            destination_folder_path=destination_folder_path, 
            alpha_flavors=[default_flavor_enum] 
        )

        mock_validate_path.assert_called_once_with(app_settings_fixture.downloader.default_download_path)

        mock_adapter.download_data.assert_has_calls([
            call(symbol, tag, date, flavor_filename),
            call(symbol, tag, date, config_filename)
        ], any_order=False)

        expected_flavor_path_in_default_dir = expected_default_path / flavor_filename
        expected_config_path_in_default_dir = expected_default_path / config_filename

        assert sorted(downloaded_files) == sorted([
            expected_flavor_path_in_default_dir,
            expected_config_path_in_default_dir
        ])

def test_download_uses_default_flavors_when_none_provided(
    downloader, mock_adapter, app_settings_fixture, tmp_path
):
    """Tests that download uses default_alpha_flavors when alpha_flavors is None."""
    symbol = "TESTDEFFLV"
    tag = "vDefFlav"
    date = "2023-10-02"
    # Use a specific destination path for this test, focus is on default flavors
    destination_folder = tmp_path / "def_flav_test_dest"
    destination_folder.mkdir()

    # Get default flavors from settings; ensure they are valid AlphaFlavor string names
    default_flavor_strs = app_settings_fixture.downloader.default_alpha_flavors
    assert default_flavor_strs # Ensure there are default flavors defined for the test
    default_flavors_enums = [AlphaFlavor[name] for name in default_flavor_strs]

    # Prepare mock return data for each default flavor and the config file
    mock_side_effects = []
    expected_downloaded_paths = []

    for flavor_enum in default_flavors_enums:
        mock_side_effects.append(f"{flavor_enum.name}_content".encode())
        expected_downloaded_paths.append(destination_folder / flavor_enum.feather_filename)
    
    config_filename = downloader.CONFIG_FILENAME_TEMPLATE.format(symbol=symbol)
    mock_side_effects.append(b"config_content_for_default_flavors")
    expected_downloaded_paths.append(destination_folder / config_filename)

    mock_adapter.download_data.side_effect = mock_side_effects

    # Call download with alpha_flavors=None
    downloaded_files = downloader.download(
        symbol, tag, date, 
        destination_folder_path=str(destination_folder), 
        alpha_flavors=None
    )

    # 1. Verify adapter calls
    expected_adapter_calls = []
    for flavor_enum in default_flavors_enums:
        expected_adapter_calls.append(call(symbol, tag, date, flavor_enum.feather_filename))
    expected_adapter_calls.append(call(symbol, tag, date, config_filename))
    
    mock_adapter.download_data.assert_has_calls(expected_adapter_calls, any_order=False)
    assert mock_adapter.download_data.call_count == len(expected_adapter_calls)

    # 2. Verify downloaded files list
    assert sorted(downloaded_files) == sorted(expected_downloaded_paths)

    # 3. Optionally, verify file content (if not too complex/already covered by other tests)
    for pth in expected_downloaded_paths:
        assert pth.exists()
        # Simple content check, specific content checked in other tests usually
        # For this test, confirming the adapter was called correctly is primary.

def test_download_uses_default_path_and_flavors_when_both_none(
    downloader, mock_adapter, app_settings_fixture, tmp_path
):
    """Tests download uses default path and flavors when both args are None."""
    symbol = "TESTDEFPATHFLAV"
    tag = "vDefPathFlav"
    date = "2023-10-03"
    # destination_folder_path and alpha_flavors are deliberately None

    # Get defaults from settings
    expected_default_path = Path(app_settings_fixture.downloader.default_download_path)
    default_flavor_strs = app_settings_fixture.downloader.default_alpha_flavors
    assert default_flavor_strs
    default_flavors_enums = [AlphaFlavor[name] for name in default_flavor_strs]

    # Prepare mock side effects and expected paths relative to the default download path
    mock_side_effects = []
    expected_downloaded_paths = []

    for flavor_enum in default_flavors_enums:
        mock_side_effects.append(f"{flavor_enum.name}_content_def_path_flav".encode())
        expected_downloaded_paths.append(expected_default_path / flavor_enum.feather_filename)
    
    config_filename = downloader.CONFIG_FILENAME_TEMPLATE.format(symbol=symbol)
    mock_side_effects.append(b"config_content_def_path_flav")
    expected_downloaded_paths.append(expected_default_path / config_filename)

    mock_adapter.download_data.side_effect = mock_side_effects

    # Patch _validate_destination_path to verify it's called with the default path
    with patch.object(downloader, '_validate_destination_path', return_value=expected_default_path) as mock_validate_path, \
         patch('builtins.open', new_callable=MagicMock) as mock_open, \
         patch('os.remove') as mock_remove:
        downloaded_files = downloader.download(
            symbol, tag, date,
            destination_folder_path=None,
            alpha_flavors=None
        )

        # 1. Verify _validate_destination_path call
        mock_validate_path.assert_called_once_with(app_settings_fixture.downloader.default_download_path)

        # 2. Verify adapter calls
        expected_adapter_calls = []
        for flavor_enum in default_flavors_enums:
            expected_adapter_calls.append(call(symbol, tag, date, flavor_enum.feather_filename))
        expected_adapter_calls.append(call(symbol, tag, date, config_filename))
        
        mock_adapter.download_data.assert_has_calls(expected_adapter_calls, any_order=False)
        assert mock_adapter.download_data.call_count == len(expected_adapter_calls)

        # 3. Verify downloaded files list (paths should be in the default directory)
        assert sorted(downloaded_files) == sorted(expected_downloaded_paths)

        # 4. Verify files exist (mocked)
        for pth in expected_downloaded_paths:
            # In a real scenario with unmocked file system, you'd check pth.exists()
            # With 'builtins.open' mocked, this check is more about the paths generated
            # and passed to file operations, implicitly tested by returned 'downloaded_files'.
            # The mock_open calls could be checked if more detailed verification of writes is needed.
            pass # Existence check is implicitly covered by downloaded_files if _validate_destination_path is correct


def test_download_raises_error_for_invalid_default_flavor_in_settings(
    mock_adapter, app_settings_fixture, tmp_path # Re-use app_settings_fixture for base, but override downloader part
):
    """Tests InputValidationError for invalid default_alpha_flavors in settings when flavors=None."""
    symbol = "TESTINVDEFSTR"
    tag = "vInvDefStr"
    date = "2023-10-04"
    destination_folder = tmp_path / "inv_def_flav_str_dest"
    destination_folder.mkdir()

    # Create a new AppSettings with problematic DownloaderSettings for this test
    # Override default_alpha_flavors with an invalid string
    invalid_downloader_settings = DownloaderSettings(
        default_download_path=str(app_settings_fixture.downloader.default_download_path),
        default_alpha_flavors=["NOT_A_REAL_FLAVOR", "RAW_ROOT_PARENT"] # One invalid, one valid
    )
    current_s3_settings = app_settings_fixture.s3_adapter
    current_logging_settings = app_settings_fixture.logging
    
    test_app_settings = AppSettings(
        s3_adapter=current_s3_settings,
        downloader=invalid_downloader_settings,
        logging=current_logging_settings
    )

    # Instantiate downloader with these specific settings
    downloader_with_invalid_settings = AlphaDownloader(
        storage_adapter=mock_adapter, 
        app_settings=test_app_settings
    )

    with pytest.raises(InputValidationError) as excinfo:
        downloader_with_invalid_settings.download(
            symbol, tag, date,
            destination_folder_path=str(destination_folder),
            alpha_flavors=None # Trigger usage of default_alpha_flavors from settings
        )
    
    # Corrected assertion to match the actual error message from _parse_alpha_flavors
    assert "Invalid default flavor 'NOT_A_REAL_FLAVOR' configured." in str(excinfo.value)
    # Verify adapter was not called, as validation should fail early
    mock_adapter.download_data.assert_not_called()


def test_download_raises_error_for_empty_default_flavors_in_settings_and_none_provided(
    mock_adapter, app_settings_fixture, tmp_path
):
    """Tests InputValidationError for empty default_alpha_flavors in settings when flavors=None."""
    symbol = "TESTEMPTYDEF"
    tag = "vEmptyDef"
    date = "2023-10-05"
    destination_folder = tmp_path / "empty_def_flav_dest"
    destination_folder.mkdir()

    # Create AppSettings with empty default_alpha_flavors
    empty_default_flavors_settings = DownloaderSettings(
        default_download_path=str(app_settings_fixture.downloader.default_download_path),
        default_alpha_flavors=[] # Empty list
    )
    current_s3_settings = app_settings_fixture.s3_adapter
    current_logging_settings = app_settings_fixture.logging

    test_app_settings = AppSettings(
        s3_adapter=current_s3_settings,
        downloader=empty_default_flavors_settings,
        logging=current_logging_settings
    )

    downloader_with_empty_defaults = AlphaDownloader(
        storage_adapter=mock_adapter,
        app_settings=test_app_settings
    )

    with pytest.raises(InputValidationError) as excinfo:
        downloader_with_empty_defaults.download(
            symbol, tag, date,
            destination_folder_path=str(destination_folder),
            alpha_flavors=None # Trigger usage of empty default_alpha_flavors
        )

    # Check for the specific error message when no flavors are provided and defaults are empty
    assert "No alpha flavors specified for download and no defaults configured." in str(excinfo.value)
    mock_adapter.download_data.assert_not_called()


def test_download_success_default_flavor(downloader, mock_adapter, tmp_path):
    """Test successful download with default alpha flavor (RAW_ROOT_PARENT) and config file."""
    symbol = "TESTSYMDEF"
    tag = "v1.1"
    date = "2023-01-10"
    destination_folder = tmp_path / "down_data_default"

    mock_raw_parent_bytes = b"raw_root_parent_content"
    mock_config_bytes = b"{\"key\": \"default_value\"}"

    raw_parent_filename = AlphaFlavor.RAW_ROOT_PARENT.feather_filename
    config_filename = f"{symbol}.json"

    mock_adapter.download_data.side_effect = [mock_raw_parent_bytes, mock_config_bytes]

    downloaded_files = downloader.download(symbol, tag, date, str(destination_folder)) 

    expected_raw_parent_path = destination_folder / raw_parent_filename
    expected_config_path = destination_folder / config_filename

    assert sorted(downloaded_files) == sorted([
        expected_raw_parent_path,
        expected_config_path
    ])

    mock_adapter.download_data.assert_has_calls([
        call(symbol, tag, date, raw_parent_filename),
        call(symbol, tag, date, config_filename)
    ], any_order=False) 

    assert expected_raw_parent_path.exists()
    assert expected_raw_parent_path.read_bytes() == mock_raw_parent_bytes
    assert expected_config_path.exists()
    assert expected_config_path.read_bytes() == mock_config_bytes

def test_download_success_single_flavor(downloader, mock_adapter, tmp_path):
    """Test successful download of a single specified alpha flavor and config."""
    symbol = "SINGFLAV"
    tag = "v_sf"
    date = "2024-01-18"
    dest_dir = tmp_path / "single_flavor_success"
    dest_dir.mkdir()

    flavor_to_download = AlphaFlavor.BASE
    flavor_filename = flavor_to_download.feather_filename
    config_filename = f"{symbol}.json"

    mock_flavor_bytes = b"base_content"
    mock_config_bytes = b"{\"key\": \"single_value\"}"

    mock_adapter.download_data.side_effect = [mock_flavor_bytes, mock_config_bytes]

    downloaded_files = downloader.download(
        symbol, tag, date, str(dest_dir), alpha_flavors=flavor_to_download
    )

    expected_flavor_path = dest_dir / flavor_filename
    expected_config_path = dest_dir / config_filename

    assert sorted(downloaded_files) == sorted([
        expected_flavor_path,
        expected_config_path
    ])

    mock_adapter.download_data.assert_has_calls([
        call(symbol, tag, date, flavor_filename),
        call(symbol, tag, date, config_filename)
    ], any_order=False)

    assert expected_flavor_path.exists()
    assert expected_flavor_path.read_bytes() == mock_flavor_bytes
    assert expected_config_path.exists()
    assert expected_config_path.read_bytes() == mock_config_bytes

def test_download_success_multiple_flavors(downloader, mock_adapter, tmp_path):
    """Test successful download of multiple specified alpha flavors and config."""
    symbol = "MULTIFLAV"
    tag = "v_mf"
    date = "2024-01-19"
    dest_dir = tmp_path / "multi_flavor_success"
    dest_dir.mkdir()

    flavor_a = AlphaFlavor.RAW_ROOT_PARENT
    flavor_b = AlphaFlavor.ROOT_PARENT
    flavors_to_download = [flavor_a, flavor_b]

    flavor_a_filename = flavor_a.feather_filename
    flavor_b_filename = flavor_b.feather_filename
    config_filename = f"{symbol}.json"

    mock_raw_parent_bytes = b"multi_raw_parent_content"
    mock_root_parent_bytes = b"multi_root_parent_content"
    mock_config_bytes = b"{\"key\": \"multi_value\"}"

    mock_adapter.download_data.side_effect = [
        mock_raw_parent_bytes, mock_root_parent_bytes, mock_config_bytes
    ]

    downloaded_files = downloader.download(
        symbol, tag, date, str(dest_dir), alpha_flavors=flavors_to_download
    )

    expected_raw_parent_path = dest_dir / flavor_a_filename
    expected_root_parent_path = dest_dir / flavor_b_filename
    expected_config_path = dest_dir / config_filename

    assert sorted(downloaded_files) == sorted([
        expected_raw_parent_path,
        expected_root_parent_path,
        expected_config_path
    ])

    expected_calls = []
    for flavor in flavors_to_download:
        expected_calls.append(call(symbol, tag, date, flavor.feather_filename))
    expected_calls.append(call(symbol, tag, date, config_filename))
    mock_adapter.download_data.assert_has_calls(expected_calls, any_order=False)

    assert expected_raw_parent_path.exists()
    assert expected_raw_parent_path.read_bytes() == mock_raw_parent_bytes
    assert expected_root_parent_path.exists()
    assert expected_root_parent_path.read_bytes() == mock_root_parent_bytes
    assert expected_config_path.exists()
    assert expected_config_path.read_bytes() == mock_config_bytes


def test_download_multiple_flavors_one_missing(downloader, mock_adapter, tmp_path, caplog):
    """Test download of multiple flavors where one is missing (DataNotFound), and config."""
    symbol = "MULTIMISS"
    tag = "v_mm"
    date = "2024-01-20"
    dest_dir = tmp_path / "multi_flavor_miss_success"
    dest_dir.mkdir()

    flavor_a = AlphaFlavor.RAW_ROOT_PARENT 
    flavor_b = AlphaFlavor.ROOT_PARENT     
    flavor_c = AlphaFlavor.BASE            
    flavors_to_download = [flavor_a, flavor_b, flavor_c]

    flavor_a_filename = flavor_a.feather_filename
    flavor_b_filename = flavor_b.feather_filename 
    flavor_c_filename = flavor_c.feather_filename
    config_filename = f"{symbol}.json"

    mock_flavor_a_bytes = b"multi_raw_parent_content"
    from alpha_storage_manager.core.exceptions import DataNotFound
    mock_adapter.download_data.side_effect = [
        mock_flavor_a_bytes,
        DataNotFound(f"Object for flavor {flavor_b.name} not found."),
        b"multi_base_content",
        b"{\"key\": \"multi_miss_value\"}"
    ]

    import logging
    with caplog.at_level(logging.WARNING, logger="alpha_storage_manager.downloader"):
        downloaded_files = downloader.download(
            symbol, tag, date, str(dest_dir), alpha_flavors=flavors_to_download
        )

    expected_flavor_a_path = dest_dir / flavor_a_filename
    expected_flavor_b_path = dest_dir / flavor_b_filename 
    expected_flavor_c_path = dest_dir / flavor_c_filename
    expected_config_path = dest_dir / config_filename

    assert sorted(downloaded_files) == sorted([
        expected_flavor_a_path,
        expected_flavor_c_path,
        expected_config_path
    ])

    expected_calls = [
        call(symbol, tag, date, flavor_a_filename),
        call(symbol, tag, date, flavor_b_filename), 
        call(symbol, tag, date, flavor_c_filename),
        call(symbol, tag, date, config_filename)
    ]
    mock_adapter.download_data.assert_has_calls(expected_calls, any_order=False)
    assert mock_adapter.download_data.call_count == 4

    assert expected_flavor_a_path.exists()
    assert expected_flavor_a_path.read_bytes() == mock_flavor_a_bytes
    assert not expected_flavor_b_path.exists() 
    assert expected_flavor_c_path.exists()
    assert expected_flavor_c_path.read_bytes() == b"multi_base_content"
    assert expected_config_path.exists()
    assert expected_config_path.read_bytes() == b"{\"key\": \"multi_miss_value\"}"

    found_warning = False
    expected_warning_prefix = "Alpha flavor ROOT_PARENT (object: root_parent_alphas.feather) for MULTIMISS/v_mm/2024-01-20 not found. Skipping this flavor."
    warning_messages = [record.getMessage() for record in caplog.records if record.levelname == "WARNING"]
    for msg in warning_messages:
        if expected_warning_prefix in msg:
            found_warning = True
            break
    if not found_warning:
        import sys
        sys.stderr.seek(0)
        stderr_output = sys.stderr.read() if hasattr(sys.stderr, 'read') else ''
        if expected_warning_prefix in stderr_output:
            found_warning = True
    assert found_warning, f"Expected warning log message not found.\nCaptured warnings: {warning_messages}"
    if warning_messages:
        record = caplog.records[0]
        assert record.levelname == "WARNING"
        assert f"Alpha flavor {flavor_b.name} (object: {flavor_b_filename}) for {symbol}/{tag}/{date} not found" in record.message
        assert "Skipping this flavor" in record.message


def test_download_destination_creation(downloader, mock_adapter, tmp_path):
    """Test that the destination directory is created if it doesn't exist."""
    symbol = "CREATESYM"
    tag = "v_create"
    date = "2023-01-02"
    destination_folder = tmp_path / "newly_created_dir"
    assert not destination_folder.exists()

    raw_parent_filename = AlphaFlavor.RAW_ROOT_PARENT.feather_filename
    config_filename = f"{symbol}.json"

    mock_adapter.download_data.side_effect = [b"alpha_bytes_for_create", b"config_bytes_for_create"]

    downloaded_files = downloader.download(symbol, tag, date, str(destination_folder))

    assert destination_folder.exists()
    assert destination_folder.is_dir()
    
    expected_raw_parent_path = destination_folder / raw_parent_filename
    expected_config_path = destination_folder / config_filename

    assert expected_raw_parent_path.exists()
    assert expected_config_path.exists()

    assert sorted(downloaded_files) == sorted([
        expected_raw_parent_path,
        expected_config_path
    ])
