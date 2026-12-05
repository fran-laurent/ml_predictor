import pytest
from pathlib import Path
from unittest.mock import patch, mock_open, MagicMock

from alpha_storage_manager.utils.file_converter import process_csv_folder_to_feather, SUPPORTED_COMPRESSIONS
from alpha_storage_manager.core.enums import AlphaFlavor
import pandas as pd
import pyarrow.feather as feather
import os
import numpy as np

# Helper function to generate expected DataFrame
def _get_expected_base_dataframe() -> pd.DataFrame:
    """Generates a predefined Pandas DataFrame used for baseline comparison.

    The DataFrame includes multiple 'files' (columns) with timestamps,
    simulating merged data from several CSVs, including NaNs and ffill logic.
    """
    ts1_ns = int(pd.Timestamp('2023-01-01 10:00:00').timestamp() * 1e9)
    ts2_ns = int(pd.Timestamp('2023-01-01 10:01:00').timestamp() * 1e9)
    ts3_ns = int(pd.Timestamp('2023-01-01 10:03:00').timestamp() * 1e9)
    ts4_ns = int(pd.Timestamp('2023-01-02 12:00:00').timestamp() * 1e9)

    expected_data = {
        'Timestamp': pd.to_datetime([ts1_ns, ts2_ns, ts3_ns, ts4_ns], unit='ns'),
        'file1':        [10.0,  np.nan, 12.0,  np.nan],
        'file2_sensor': [np.nan, 100.5, 102.5, np.nan],
        'metric_data':  [np.nan, np.nan, np.nan, 200.0]
    }
    expected_df = pd.DataFrame(expected_data).set_index('Timestamp')
    for col in ['file1', 'file2_sensor', 'metric_data']:
        expected_df[col] = expected_df[col].ffill()
    expected_df = expected_df.reset_index()
    return expected_df

@pytest.fixture
def default_alpha_flavor() -> AlphaFlavor:
    """Returns a default AlphaFlavor instance for most tests."""
    return AlphaFlavor.RAW_ROOT_PARENT # Or any default you prefer for most tests

# Updated fixture to create a main folder with a flavor-specific subfolder
@pytest.fixture
def dummy_flavor_root_folder(tmp_path: Path, default_alpha_flavor: AlphaFlavor) -> str:
    """Creates a temporary directory structure for testing CSV to Feather conversion.

    Sets up a main folder with a flavor-specific subfolder (determined by
    `default_alpha_flavor`) containing sample CSV files with 'Timestamp' and 'Value'
    columns. These files simulate raw data to be processed.

    Args:
        tmp_path (Path): Pytest's temporary path fixture.
        default_alpha_flavor (AlphaFlavor): The AlphaFlavor to use for naming
                                            the subfolder and for processing.

    Returns:
        str: The path to the created main input folder.
    """
    main_folder_path = tmp_path / "main_csv_data_folder"
    main_folder_path.mkdir()

    flavor_specific_subfolder = main_folder_path / default_alpha_flavor.folder_name_suffix
    flavor_specific_subfolder.mkdir()

    # CSV data (same as before, but in the flavor-specific subfolder)
    data1 = {
        'Timestamp': [1672567200000000000, 1672567380000000000], # 10:00, 10:03
        'Value': [10.0, 12.0]
    }
    pd.DataFrame(data1).to_csv(flavor_specific_subfolder / "file1.csv", index=False, header=False)

    data2 = {
        'Timestamp': [1672567260000000000, 1672567380000000000], # 10:01, 10:03
        'SensorValue': [100.5, 102.5]
    }
    pd.DataFrame(data2).to_csv(flavor_specific_subfolder / "file2_sensor.csv", index=False, header=False)

    metric_data = {
        'Timestamp': [1672660800000000000], # Jan 2, 12:00
        'Data': [200.0]
    }
    pd.DataFrame(metric_data).to_csv(flavor_specific_subfolder / "metric_data.csv", index=False, header=False)

    return str(main_folder_path) # Return the main input folder path

@pytest.fixture
def output_temp_dir_path(tmp_path: Path) -> str:
    """Fixture to provide a temporary output directory path."""
    return str(tmp_path)

@pytest.mark.parametrize("compression_to_test", ["zstd", "lz4", None, "uncompressed"])
def test_convert_csv_folder_to_feather_with_flavor_and_compressions(
    dummy_flavor_root_folder: str, 
    output_temp_dir_path: str, 
    default_alpha_flavor: AlphaFlavor, 
    compression_to_test: str
):
    """Test converting CSVs to Feather with various compressions, using AlphaFlavor.

    Verifies that `process_csv_folder_to_feather` correctly converts CSV files
    from a flavor-specific subfolder into a single Feather file using different
    supported compression algorithms. Checks if the output file is created and if
    its content matches the expected merged and ffilled DataFrame.
    """
    process_csv_folder_to_feather(
        main_input_folder_path=dummy_flavor_root_folder, 
        alpha_flavor=default_alpha_flavor, 
        output_folder_path=output_temp_dir_path, 
        compression=compression_to_test
    )

    # Construct expected output file path based on flavor
    expected_output_file = Path(output_temp_dir_path) / default_alpha_flavor.feather_filename
    assert expected_output_file.exists()

    df_read = pd.read_feather(expected_output_file)
    expected_df = _get_expected_base_dataframe()

    # Sort by Timestamp and ensure columns are in expected order for comparison
    df_read = df_read.sort_values(by='Timestamp').reset_index(drop=True)
    expected_df = expected_df.sort_values(by='Timestamp').reset_index(drop=True)
    # Ensure expected_df has its columns in the same order as df_read before comparison
    expected_df = expected_df[df_read.columns]

    pd.testing.assert_frame_equal(df_read, expected_df, check_dtype=False)

def test_convert_folder_not_found(output_temp_dir_path: str, default_alpha_flavor: AlphaFlavor):
    """Test FileNotFoundError for non-existent main input folder.

    Ensures that `process_csv_folder_to_feather` raises a FileNotFoundError
    if the specified `main_input_folder_path` does not exist.
    """
    with pytest.raises(FileNotFoundError, match=f"Input flavor folder not found: .*/{default_alpha_flavor.folder_name_suffix}"):
        process_csv_folder_to_feather(
            main_input_folder_path="non_existent_folder",
            alpha_flavor=default_alpha_flavor,
            output_folder_path=output_temp_dir_path
        )

def test_convert_empty_flavor_subfolder(tmp_path: Path, output_temp_dir_path: str, default_alpha_flavor: AlphaFlavor):
    """Test FileNotFoundError if flavor subfolder contains no CSV files.

    Verifies that `process_csv_folder_to_feather` raises a FileNotFoundError
    if the target flavor-specific subfolder exists but is empty (contains no CSVs).
    """
    main_folder_path = tmp_path / "main_with_empty_flavor_subfolder"
    main_folder_path.mkdir()
    flavor_subfolder = main_folder_path / default_alpha_flavor.folder_name_suffix
    flavor_subfolder.mkdir() # Exists but is empty

    with pytest.raises(FileNotFoundError, match=f"No CSV files found in folder: .*{default_alpha_flavor.folder_name_suffix}"):
        process_csv_folder_to_feather(
            main_input_folder_path=str(main_folder_path), 
            alpha_flavor=default_alpha_flavor, 
            output_folder_path=output_temp_dir_path
        )

def test_deduplicate_repeated_timestamps(tmp_path, output_temp_dir_path, default_alpha_flavor):
    """Test that repeated timestamps in a CSV are deduplicated, keeping only the last occurrence."""
    ts1 = pd.Timestamp('2023-01-01 10:00:00')
    ts2 = pd.Timestamp('2023-01-01 10:01:00')
    ts3 = pd.Timestamp('2023-01-01 10:03:00')
    df = pd.DataFrame({
        'Timestamp': [ts1.value, ts1.value, ts2.value, ts3.value, ts3.value, ts3.value],
        'Value': [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    })
    folder_path = _create_dummy_folder_with_bad_csv(tmp_path, default_alpha_flavor, "dupes.csv", df)
    process_csv_folder_to_feather(folder_path, default_alpha_flavor, output_temp_dir_path)
    output_file = os.path.join(output_temp_dir_path, default_alpha_flavor.feather_filename)
    result_df = pd.read_feather(output_file)
    # Only the last values for each timestamp should be present
    expected_timestamps = [ts1, ts2, ts3]
    expected_values = [2.0, 3.0, 6.0]
    assert result_df['Timestamp'].tolist() == expected_timestamps
    assert result_df['dupes'].tolist() == expected_values

# Helper to create a dummy flavor root folder with one specific bad CSV
def _create_dummy_folder_with_bad_csv(tmp_path: Path, alpha_flavor: AlphaFlavor, csv_name: str, df_content: pd.DataFrame) -> str:
    """Helper to create a dummy flavor root folder with a single specific CSV file.

    Used for testing scenarios with malformed or problematic CSV data.

    Args:
        tmp_path (Path): Pytest's temporary path fixture.
        alpha_flavor (AlphaFlavor): The AlphaFlavor for the subfolder.
        csv_name (str): The name for the CSV file (e.g., "bad_columns.csv").
        df_content (pd.DataFrame): The Pandas DataFrame to write into the CSV.

    Returns:
        str: The path to the main input folder containing the subfolder with the bad CSV.
    """
    main_folder_path = tmp_path / f"main_csv_data_bad_{csv_name.replace('.', '_')}" # Make folder name unique
    main_folder_path.mkdir(exist_ok=True)
    flavor_specific_subfolder = main_folder_path / alpha_flavor.folder_name_suffix
    flavor_specific_subfolder.mkdir(exist_ok=True)
    df_content.to_csv(flavor_specific_subfolder / csv_name, index=False, header=False)
    return str(main_folder_path)

@pytest.mark.parametrize("compression_to_test", ["zstd", "lz4", None, "uncompressed"])
def test_convert_csv_folder_to_feather_with_flavor_and_compressions(
    dummy_flavor_root_folder: str, 
    output_temp_dir_path: str, 
    default_alpha_flavor: AlphaFlavor, 
    compression_to_test: str
):
    """Test converting CSVs to Feather with various compressions, using AlphaFlavor.

    Verifies that `process_csv_folder_to_feather` correctly converts CSV files
    from a flavor-specific subfolder into a single Feather file using different
    supported compression algorithms. Checks if the output file is created and if
    its content matches the expected merged and ffilled DataFrame.
    """
    process_csv_folder_to_feather(
        main_input_folder_path=dummy_flavor_root_folder, 
        alpha_flavor=default_alpha_flavor, 
        output_folder_path=output_temp_dir_path, 
        compression=compression_to_test
    )

    # Construct expected output file path based on flavor
    expected_output_file = Path(output_temp_dir_path) / default_alpha_flavor.feather_filename
    assert expected_output_file.exists()

    df_read = pd.read_feather(expected_output_file)
    expected_df = _get_expected_base_dataframe()

    # Sort by Timestamp and ensure columns are in expected order for comparison
    df_read = df_read.sort_values(by='Timestamp').reset_index(drop=True)
    expected_df = expected_df.sort_values(by='Timestamp').reset_index(drop=True)
    # Ensure expected_df has its columns in the same order as df_read before comparison
    expected_df = expected_df[df_read.columns]

    pd.testing.assert_frame_equal(df_read, expected_df, check_dtype=False)

def test_convert_csv_incorrect_column_count(tmp_path: Path, output_temp_dir_path: str, default_alpha_flavor: AlphaFlavor):
    """Test ValueError if a CSV file does not have exactly two columns.

    Checks that `process_csv_folder_to_feather` raises a ValueError if any CSV
    file in the input subfolder contains a number of columns different from the
    expected two ('Timestamp' and a value column).
    """
    bad_df = pd.DataFrame({'Timestamp': [1672567200000000000], 'Val1': [1], 'Val2': [2]})
    folder_path = _create_dummy_folder_with_bad_csv(tmp_path, default_alpha_flavor, "bad_col_count.csv", bad_df)
    with pytest.raises(ValueError, match="must have exactly two columns"):
        process_csv_folder_to_feather(folder_path, default_alpha_flavor, output_temp_dir_path)

def test_convert_csv_missing_timestamp_column(tmp_path: Path, output_temp_dir_path: str, default_alpha_flavor: AlphaFlavor):
    """Test ValueError for CSV with one column (missing conceptual 'Timestamp' or 'Value').
    
    Simulates a CSV that, after removing headers, effectively only has one column
    of data, which is invalid as two columns are expected.
    """
    bad_df = pd.DataFrame({'Date': [1672567200000000000]}) 
    folder_path = _create_dummy_folder_with_bad_csv(tmp_path, default_alpha_flavor, "single_column.csv", bad_df)
    # Expect error about incorrect number of columns
    with pytest.raises(ValueError, match=r"CSV file .*/single_column.csv must have exactly two columns."):
        process_csv_folder_to_feather(folder_path, default_alpha_flavor, output_temp_dir_path)

def test_convert_csv_non_numeric_timestamp(tmp_path: Path, output_temp_dir_path: str, default_alpha_flavor: AlphaFlavor):
    """Test ValueError if 'Timestamp' column contains non-numeric data.

    Ensures `process_csv_folder_to_feather` raises ValueError when the 'Timestamp'
    column in a CSV cannot be converted to datetime due to non-numeric or invalid entries.
    """
    bad_df = pd.DataFrame({'Timestamp': ['not-a-date-or-number'], 'Value': [1]})
    folder_path = _create_dummy_folder_with_bad_csv(tmp_path, default_alpha_flavor, "non_numeric_ts.csv", bad_df)
    expected_error_regex = r"CSV file .*/non_numeric_ts\.csv: 'Timestamp' column cannot be converted from nanoseconds since epoch\."
    with pytest.raises(ValueError, match=expected_error_regex):
        process_csv_folder_to_feather(folder_path, default_alpha_flavor, output_temp_dir_path)

def test_convert_unsupported_compression(dummy_flavor_root_folder: str, output_temp_dir_path: str, default_alpha_flavor: AlphaFlavor):
    """Test ValueError for unsupported compression algorithm.

    Verifies that `process_csv_folder_to_feather` raises a ValueError if an
    unsupported string is provided for the `compression` argument.
    """
    with pytest.raises(ValueError, match="Unsupported compression algorithm: bogus"):
        process_csv_folder_to_feather(dummy_flavor_root_folder, default_alpha_flavor, output_temp_dir_path, compression='bogus')

def test_process_with_different_alpha_flavors(tmp_path: Path, output_temp_dir_path: str):
    """Test processing for different AlphaFlavor members.

    Ensures correct subfolder and output naming based on the `AlphaFlavor` enum.
    It iterates through different alpha flavors, creates corresponding data, processes it,
    and checks if the output Feather file is named and placed correctly according to the flavor.
    """
    for flavor in AlphaFlavor:
        # RAW_PRICE does not use a subfolder or CSVs, so skip it for this test
        if flavor == AlphaFlavor.RAW_PRICE:
            continue
        main_folder_path_root = tmp_path / f"main_for_flavor_{flavor.name}"
        main_folder_path_root.mkdir()

        flavor_subfolder = main_folder_path_root / flavor.folder_name_suffix
        flavor_subfolder.mkdir()

        # Create a simple CSV for this flavor
        pd.DataFrame({'Timestamp': [1672567200000000000], f'Value_{flavor.name[:4]}': [1.0]}).to_csv(flavor_subfolder / "data.csv", index=False, header=False)

        process_csv_folder_to_feather(
            main_input_folder_path=str(main_folder_path_root),
            alpha_flavor=flavor,
            output_folder_path=output_temp_dir_path,
            compression='zstd'
        )

        expected_output_file = Path(output_temp_dir_path) / flavor.feather_filename
        assert expected_output_file.exists(), f"Output file for flavor {flavor.name} not found."
        
        df_read = pd.read_feather(expected_output_file)
        assert not df_read.empty
        assert 'Timestamp' in df_read.columns
        # The column name in feather will be 'data' (from data.csv filename)
        assert 'data' in df_read.columns 
        # Clean up for next iteration to avoid file name clashes if output_temp_dir_path is not unique per flavor in test setup
        # This is important if output_temp_dir_path is the same for all iterations.
        # If tmp_path is used directly for output_folder_path, files might accumulate.
        # A better approach for output_temp_dir_path in this specific test might be to make it unique per flavor.
        # For now, let's assume output_temp_dir_path is fresh or files are cleaned, or flavor.feather_filename is unique enough.
        expected_output_file.unlink() # Ensure cleanup for subsequent flavors if output dir is reused

def test_alpha_flavor_type_error(dummy_flavor_root_folder: str, output_temp_dir_path: str):
    """Test TypeError if alpha_flavor is not an AlphaFlavor instance.

    Checks that `process_csv_folder_to_feather` raises a TypeError if the
    `alpha_flavor` argument is not an instance of the `AlphaFlavor` enum.
    """
    with pytest.raises(TypeError, match="alpha_flavor must be an instance of AlphaFlavor enum."):
        process_csv_folder_to_feather(
            main_input_folder_path=dummy_flavor_root_folder,
            alpha_flavor="NOT_AN_ENUM_MEMBER", # type: ignore 
            output_folder_path=output_temp_dir_path
        )

# Test for empty CSV files resulting in an empty (but valid) Feather file
def test_process_empty_csv_files(tmp_path: Path, output_temp_dir_path: str, default_alpha_flavor: AlphaFlavor):
    """Test processing of empty CSV files.

    Verifies that if all input CSV files for a flavor are empty (or contain only headers
    but no data rows), `process_csv_folder_to_feather` produces a valid, albeit empty,
    Feather file. The resulting DataFrame read from this Feather file should be empty
    but may contain a 'Timestamp' column if that's how an empty frame is structured by default.
    """
    main_folder_path = tmp_path / "main_empty_csv_data"
    main_folder_path.mkdir()
    flavor_subfolder = main_folder_path / default_alpha_flavor.folder_name_suffix
    flavor_subfolder.mkdir()

    # Create an empty CSV (only headers)
    pd.DataFrame(columns=['Timestamp', 'Value']).to_csv(flavor_subfolder / "empty1.csv", index=False, header=False)
    # Create another empty CSV
    pd.DataFrame(columns=['Timestamp', 'Sensor']).to_csv(flavor_subfolder / "empty2.csv", index=False, header=False)

    process_csv_folder_to_feather(
        main_input_folder_path=str(main_folder_path),
        alpha_flavor=default_alpha_flavor,
        output_folder_path=output_temp_dir_path
    )

    output_file = Path(output_temp_dir_path) / default_alpha_flavor.feather_filename
    assert output_file.exists()
    df_read = pd.read_feather(output_file)

    # Expect a DataFrame with a 'Timestamp' column and other columns from CSV filenames
    # The content should be all NaNs after ffill if the initial DataFrame from CSVs was empty or only NaNs.
    # If merged_df starts truly empty (no columns from CSVs), after reset_index, it will have 'Timestamp'.
    # An empty feather file from an empty DataFrame will be read back as an empty DataFrame.
    # If CSVs had headers, merged_df will have those columns. If they were empty of data, ffill will make them NaNs.
    # The current file_converter code ensures merged_df always has a Timestamp column if it was initially None/empty.
    assert 'Timestamp' in df_read.columns
    assert 'empty1' in df_read.columns
    assert 'empty2' in df_read.columns
    # All data rows should be NaN, or the frame is empty if there were no timestamps at all to begin with.
    # If only headers in CSVs, no rows. So df_read.empty should be True after reading that feather file.
    # The `merged_df.reset_index(inplace=True)` on an empty df with just index adds 'Timestamp' column, but df is still empty.
    assert df_read.empty, "DataFrame from empty CSVs should be empty after conversion."

# Test for behavior when one CSV is empty and another has data
@pytest.mark.filterwarnings("ignore:Downcasting object dtype arrays on .fillna, .ffill, .bfill is deprecated:FutureWarning")
def test_process_mixed_empty_and_data_csvs(tmp_path: Path, output_temp_dir_path: str, default_alpha_flavor: AlphaFlavor):
    """Test processing with a mix of empty and data-containing CSVs.
    
    Ensures that when a flavor's subfolder contains some empty CSVs and some with data,
    `process_csv_folder_to_feather` correctly merges them. The columns from empty CSVs
    should appear in the output Feather file, filled with NaNs where appropriate after ffill.
    """
    main_folder_path = tmp_path / "main_mixed_csv_data"
    main_folder_path.mkdir()
    flavor_subfolder = main_folder_path / default_alpha_flavor.folder_name_suffix
    flavor_subfolder.mkdir()

    # Empty CSV
    pd.DataFrame(columns=['Timestamp', 'ValueA']).to_csv(flavor_subfolder / "empty_val_a.csv", index=False, header=False)
    # CSV with data
    data_b_ts = int(pd.Timestamp('2023-01-01 10:00:00').timestamp() * 1e9)
    data_b = {'Timestamp': [data_b_ts], 'ValueB': [100.0]}
    pd.DataFrame(data_b).to_csv(flavor_subfolder / "data_val_b.csv", index=False, header=False)

    process_csv_folder_to_feather(
        main_input_folder_path=str(main_folder_path),
        alpha_flavor=default_alpha_flavor,
        output_folder_path=output_temp_dir_path
    )

    output_file = Path(output_temp_dir_path) / default_alpha_flavor.feather_filename
    assert output_file.exists()
    df_read = pd.read_feather(output_file)

    expected_df = pd.DataFrame({
        'Timestamp': pd.to_datetime([data_b_ts], unit='ns'),
        'empty_val_a': [np.nan],  # empty_val_a should be all NaN and then ffilled (if other data exists at same/earlier times)
                                    # If data_val_b is the only one, and empty_val_a has no timestamps, it stays NaN.
        'data_val_b': [100.0]
    })

    df_read = df_read.sort_values(by='Timestamp').reset_index(drop=True)
    expected_df = expected_df.sort_values(by='Timestamp').reset_index(drop=True)
    expected_df = expected_df[df_read.columns] # Align columns

    pd.testing.assert_frame_equal(df_read, expected_df, check_dtype=False)

def test_column_order_from_json_config(tmp_path):
    """
    Test that process_csv_folder_to_feather applies column order from a JSON config file
    for ROOT_PARENT/RAW_ROOT_PARENT flavors.
    """
    import json
    # Setup: create a main folder, subfolder, and some CSVs
    from alpha_storage_manager.core.enums import AlphaFlavor
    main_folder = tmp_path / "main_csv_data_folder"
    main_folder.mkdir()
    subfolder = main_folder / AlphaFlavor.ROOT_PARENT.folder_name_suffix
    subfolder.mkdir()

    # Simulate CSVs named after alpha_names in config
    alpha_names = ["alpha1", "alpha2", "alpha3"]
    csv_data = {
        "alpha1": [(1672567200000000000, 1.1), (1672567260000000000, 1.2)],
        "alpha2": [(1672567200000000000, 2.1), (1672567260000000000, 2.2)],
        "alpha3": [(1672567200000000000, 3.1), (1672567260000000000, 3.2)],
    }
    for name, rows in csv_data.items():
        pd.DataFrame(rows).to_csv(subfolder / f"{name}.csv", index=False, header=False)

    # Create config file with column order
    config = {
        "TESTSYM": {
            "alpha_parameters": [
                {"type": "signal", "alpha_names": alpha_names}
            ]
        }
    }
    config_path = tmp_path / "test_config.json"
    with open(config_path, "w") as f:
        json.dump(config, f)

    # Call process_csv_folder_to_feather with config
    feather_bytes = process_csv_folder_to_feather(
        main_input_folder_path=str(main_folder),
        alpha_flavor=AlphaFlavor.ROOT_PARENT,
        output_folder_path=None,
        compression="uncompressed",
        config_file_path=str(config_path),
        symbol="TESTSYM"
    )
    # Read back feather and check column order
    import io
    df = pd.read_feather(io.BytesIO(feather_bytes))
    # The columns should be: Timestamp, alpha1, alpha2, alpha3 (in this order)
    expected_cols = ["Timestamp"] + alpha_names
    assert list(df.columns)[:len(expected_cols)] == expected_cols


def test_convert_csv_folder_to_feather_return_bytes_with_flavor(
    dummy_flavor_root_folder: str, 
    default_alpha_flavor: AlphaFlavor
):
    """Test returning Feather data as bytes when output_folder_path is None, using AlphaFlavor."""
    feather_bytes = process_csv_folder_to_feather(
        main_input_folder_path=dummy_flavor_root_folder, 
        alpha_flavor=default_alpha_flavor, 
        output_folder_path=None, # Key for returning bytes
        compression='zstd'
    )

    assert isinstance(feather_bytes, bytes)
    assert len(feather_bytes) > 0

    # Optional: verify content by reading bytes
    import io
    df_read = pd.read_feather(io.BytesIO(feather_bytes))
    expected_df = _get_expected_base_dataframe()
    df_read = df_read.sort_values(by='Timestamp').reset_index(drop=True)
    expected_df = expected_df.sort_values(by='Timestamp').reset_index(drop=True)
    expected_df = expected_df[df_read.columns]
    pd.testing.assert_frame_equal(df_read, expected_df, check_dtype=False)
