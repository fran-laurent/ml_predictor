"""This module defines enumerations used throughout the AlphaStorageManager project."""
from enum import Enum

class AlphaFlavor(Enum):
    """Defines different flavors of alpha data, their source folder names, and target Feather filenames."""

    BASE = ("base_alpha_values", "base_alphas.feather")
    RAW_ROOT_PARENT = ("raw_root_parent_alpha_values", "raw_root_parent_alphas.feather")
    ROOT_PARENT = ("root_parent_alpha_values", "root_parent_alphas.feather")
    RAW_PRICE = ("", "raw_prices.feather")

    def __init__(self, folder_name_suffix: str, feather_filename: str):
        self._folder_name_suffix = folder_name_suffix
        self._feather_filename = feather_filename

    @property
    def folder_name_suffix(self) -> str:
        """The suffix for the source subfolder name (e.g., 'raw_root_parent_alpha_values')."""
        return self._folder_name_suffix

    @property
    def feather_filename(self) -> str:
        """The target Feather filename (e.g., 'raw_root_parent_alphas.feather')."""
        return self._feather_filename

    @classmethod
    def get_default(cls) -> 'AlphaFlavor':
        """Returns the default alpha flavor."""
        return cls.RAW_ROOT_PARENT
