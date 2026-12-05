"""
Shared S3 path/key construction helper for AlphaStorageManager.
Handles flexible joining of segments, s3_path_prefix, and trailing slash logic.
"""
from typing import Optional

def build_s3_path(*segments: str, prefix: Optional[str] = None, trailing_slash: bool = False) -> str:
    """
    Join non-empty path segments into an S3 key, with optional adapter prefix and trailing slash control.

    Args:
        *segments: Arbitrary S3 key segments (e.g., symbol, tag, date, object_name). Empty or slash-only
            segments are ignored. Leading/trailing slashes are stripped from each segment before joining.
        prefix: Optional adapter-level prefix (e.g., from `S3StorageAdapter.s3_path_prefix`). If provided,
            it is prepended to the joined segments after stripping any leading/trailing slashes.
        trailing_slash: If True and the result is non-empty, ensure the final string ends with a single `/`.

    Returns:
        str: The constructed S3 key/path. If all segments are empty and no prefix is provided, returns an empty string.

    Notes:
        - This function is path-join semantics for S3 keys, not a filesystem join.
        - It never returns multiple consecutive slashes and never starts with a leading slash.
        - When `trailing_slash=True` and the path is non-empty, a single `/` is appended.
    """
    clean_segments = [str(s).strip('/') for s in segments if s and str(s).strip('/')]
    path = '/'.join(clean_segments)
    if prefix:
        prefix_clean = str(prefix).strip('/')
        path = f"{prefix_clean}/{path}" if path else prefix_clean
    if trailing_slash and path and not path.endswith('/'):
        path += '/'
    return path
