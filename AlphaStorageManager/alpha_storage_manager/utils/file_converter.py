import pandas as pd
import numpy as np
import pyarrow as pa
import pyarrow.feather as feather
import os
import glob
import io
from typing import Optional, Union
from pathlib import Path
from alpha_storage_manager.core.enums import AlphaFlavor
import logging

logger = logging.getLogger(__name__)

SUPPORTED_COMPRESSIONS = ['zstd', 'lz4', 'uncompressed'] # Updated for consistency

def process_csv_folder_to_feather(main_input_folder_path: str,
                                  alpha_flavor: AlphaFlavor,
                                  output_folder_path: Optional[str] = None,
                                  compression: str = 'zstd',
                                  config_file_path: Optional[str] = None,
                                  symbol: Optional[str] = None) -> Union[None, bytes]:
    """
    Converts multiple CSV files from a flavor-specific subfolder into a single Feather output.
    The output can either be written to a file (named according to the alpha_flavor)
    in the output_folder_path or returned as a byte string.

    Column Order Behavior (IMPORTANT):
    - For ROOT_PARENT or RAW_ROOT_PARENT flavors: If both config_file_path and symbol are provided,
      the column order will follow the 'alpha_parameters' list for the symbol in the config JSON file.
    - If the config file or the expected list is missing or incomplete for the symbol, the function
      will silently fall back to the default column order (no error or warning is raised).
    - For all other cases (no config, other flavors), the default column order is used.

    Args:
        main_input_folder_path (str): The path to the main folder containing flavor-specific subfolders.
        alpha_flavor (AlphaFlavor): The specific flavor of alpha to process. This determines
            the source subfolder (main_input_folder_path/alpha_flavor.folder_name_suffix)
            and the output Feather filename (alpha_flavor.feather_filename).
        output_folder_path (Optional[str], optional): The path to the folder where the output
            Feather file will be saved. If None, Feather data is returned as bytes. Defaults to None.
        compression (str, optional): The compression algorithm to use. Supported options are
            'lz4', 'zstd', or 'uncompressed'. Defaults to 'zstd'. If `None` is passed, it will be treated as 'uncompressed'.
        config_file_path (Optional[str], optional): Path to the config JSON file specifying column order.
        symbol (Optional[str], optional): Symbol to look up in the config file (e.g., 'AMD').

    Returns:
        Union[None, bytes]: None if output_folder_path is provided (file is written to disk),
            otherwise returns the Feather data as a byte string.

    Raises:
        TypeError: If `alpha_flavor` is not an instance of the `AlphaFlavor` enum.
        FileNotFoundError: If the main_input_folder_path or the specific flavor subfolder
            does not exist or contains no CSV files.
        ValueError: If any CSV file does not conform to the expected format (e.g., wrong
            number of columns, 'Timestamp' column issues) or if an unsupported compression algorithm is specified.
        IOError: If there's an error writing the Feather file to disk.

    Notes:
        - For ROOT_PARENT/RAW_ROOT_PARENT, if config_file_path and symbol are provided, column order follows the config file's 'alpha_parameters' list for the symbol.
        - If config or expected list is missing/incomplete, the function silently falls back to default column order (no error or warning is raised).
        - This fallback is intentional and ensures robust operation even with incomplete configs.
    """
    import json

    # Identify if we need to use config for column order
    use_config_order = (
        config_file_path is not None and
        symbol is not None and
        alpha_flavor.name in ["ROOT_PARENT", "RAW_ROOT_PARENT"]
    )
    config_column_order = None
    if use_config_order:
        with open(config_file_path, "r") as f:
            config = json.load(f)
        symbol_config = config.get(symbol)
        if symbol_config and "alpha_parameters" in symbol_config:
            for param in symbol_config["alpha_parameters"]:
                if param.get("type") == "signal" and "alpha_names" in param:
                    config_column_order = param["alpha_names"]
                    break
        # Use alpha_names as-is, since DataFrame columns are named after CSV filenames without extension
        # (i.e., 'foo', 'bar', ...)
        # Do not append '.csv'
        # config_column_order is already a list of column names
        else:
            logger.warning(f"No 'signal' type with 'alpha_names' found for symbol {symbol} in config file {config_file_path}.")

    # --- rest of function unchanged until after merged_df.reset_index(inplace=True) ---

    if not isinstance(alpha_flavor, AlphaFlavor):
        raise TypeError("alpha_flavor must be an instance of AlphaFlavor enum.")

    base_path = Path(main_input_folder_path)
    csv_flavor_folder_path = base_path / alpha_flavor.folder_name_suffix

    if not csv_flavor_folder_path.is_dir():
        raise FileNotFoundError(f"Input flavor folder not found: {csv_flavor_folder_path}")

    if compression not in SUPPORTED_COMPRESSIONS and compression is not None:
        # Allow None to mean 'uncompressed' for pyarrow
        actual_compression = compression if compression else 'uncompressed'
        if actual_compression not in SUPPORTED_COMPRESSIONS and actual_compression != 'uncompressed':
             raise ValueError(
                f"Unsupported compression algorithm: {compression}. "
                f"Supported options are: {SUPPORTED_COMPRESSIONS}"
            )
    
    # Normalize compression for pyarrow: None means 'uncompressed'
    pyarrow_compression = compression if compression else 'uncompressed'

    csv_files = list(csv_flavor_folder_path.glob('*.csv'))
    if not csv_files:
        raise FileNotFoundError(f"No CSV files found in folder: {csv_flavor_folder_path}")

    merged_df = None

    for csv_file_path_obj in csv_files:
        csv_file_path = str(csv_file_path_obj) # For consistency with previous error messages
        try:
            # Step 1: Read without forcing column names to check structure
            temp_df = pd.read_csv(csv_file_path_obj, header=None)
        except pd.errors.EmptyDataError:
            logger.warning(f"CSV file {csv_file_path} is empty or contains no data to parse. Treating as empty DataFrame with expected columns.")
            # Create an empty DataFrame with the expected columns. This will have 0 rows.
            # Subsequent processing (like timestamp conversion) should handle 0 rows gracefully.
            df = pd.DataFrame(columns=['Timestamp', 'Value'])
            # Skip column count validation for this deliberately created empty df with correct columns
        except Exception as e:
            raise ValueError(f"Error reading CSV file {csv_file_path}: {e}.")
        else:
            # Step 2: Validate column count (only if read was successful and not EmptyDataError)
            if len(temp_df.columns) != 2:
                raise ValueError(
                    f"CSV file {csv_file_path} must have exactly two columns. "
                    f"Found {len(temp_df.columns)} columns: {temp_df.columns.tolist()}"
                )

            # Step 3: Assign names and proceed
            df = temp_df
            df.columns = ['Timestamp', 'Value']
            try:
                df = df.astype({'Timestamp': int, 'Value': np.float64})
            except Exception as e:
                raise ValueError(
                    f"CSV file {csv_file_path}: 'Timestamp' column cannot be converted from nanoseconds since epoch. "
                    f"Ensure it contains numeric values and they are valid. Original error: {e}"
                )

        try:
            # Using errors='raise' for stricter parsing during conversion
            df['Timestamp'] = pd.to_datetime(df['Timestamp'], unit='ns', errors='raise')
        except Exception as e: # More specific exceptions could be pd.errors.OutOfBoundsDatetime, TypeError, ValueError
            raise ValueError(
                f"CSV file {csv_file_path}: 'Timestamp' column cannot be converted from nanoseconds since epoch. "
                f"Ensure it contains numeric values and they are valid. Original error: {e}"
            )

        timestamp_col = df['Timestamp']
        if not pd.api.types.is_datetime64_any_dtype(timestamp_col.dtype):
            # This check might be redundant if errors='raise' in to_datetime is effective
            raise ValueError(
                f"CSV file {csv_file_path}: 'Timestamp' column could not be successfully converted to a datetime type. Actual dtype: {timestamp_col.dtype}."
            )
        # errors='raise' should prevent NaT, but an explicit check for isnull().any() can be added if necessary after 'coerce'

        value_col_name = [col for col in df.columns if col != 'Timestamp'][0]
        csv_filename_no_ext = csv_file_path_obj.stem
        df.rename(columns={value_col_name: csv_filename_no_ext}, inplace=True)
        df.set_index('Timestamp', inplace=True)
        
        # Deduplicate: For repeated timestamps, keep only the last value
        df = df[~df.index.duplicated(keep='last')]

        if merged_df is None:
            merged_df = df
        else:
            merged_df = merged_df.join(df, how='outer')

    if merged_df is None:
        # Ensure an empty DataFrame is created if no CSVs or all CSVs are empty
        # This helps in creating an empty feather file if that's the desired behavior
        # for an empty flavor subfolder or empty CSVs.
        merged_df = pd.DataFrame(columns=['Timestamp']).set_index('Timestamp')

    # Sort by index (Timestamp) and forward fill any missing values
    # This needs to happen before reset_index if Timestamp is still the index
    merged_df.sort_index(inplace=True)
    merged_df.ffill(inplace=True)
    # Removed this line
    # merged_df = merged_df.infer_objects(copy=False)
    merged_df = merged_df.copy()  # Defragment DataFrame to improve performance and silence PerformanceWarning
    merged_df.reset_index(inplace=True) # Ensure 'Timestamp' is a column for Feather

    # Reorder columns if config_column_order is set
    if config_column_order is not None:
        # The merged_df columns: ['Timestamp', ...csv_filenames...]
        # We want: ['Timestamp'] + [csv_filename for csv_filename in config_column_order if csv_filename in merged_df.columns]
        ordered_cols = ['Timestamp'] + [csv_filename for csv_filename in config_column_order if csv_filename in merged_df.columns]
        # Add any columns not in config to the end (to avoid dropping data)
        for col in merged_df.columns:
            if col not in ordered_cols:
                ordered_cols.append(col)
        merged_df = merged_df[ordered_cols]

    if output_folder_path:
        output_dir = Path(output_folder_path)
        output_dir.mkdir(parents=True, exist_ok=True) # Ensure output directory exists
        final_output_file_path = output_dir / alpha_flavor.feather_filename
        try:
            feather.write_feather(merged_df, final_output_file_path, compression=pyarrow_compression)
            return None # Indicate success by returning None when writing to file
        except Exception as e:
            raise IOError(f"Error writing Feather file to {final_output_file_path}: {e}")
    else:
        # Return as bytes
        buffer = io.BytesIO()
        feather.write_feather(merged_df, buffer, compression=pyarrow_compression)
        return buffer.getvalue()
