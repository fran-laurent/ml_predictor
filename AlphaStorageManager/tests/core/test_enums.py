"""Tests for the enumerations defined in core.enums."""
import pytest
from alpha_storage_manager.core.enums import AlphaFlavor


class TestAlphaFlavor:
    """Tests for the AlphaFlavor enum."""

    def test_enum_members_exist(self):
        """Test that all expected AlphaFlavor members exist."""
        assert AlphaFlavor.BASE is not None
        assert AlphaFlavor.RAW_ROOT_PARENT is not None
        assert AlphaFlavor.ROOT_PARENT is not None

    @pytest.mark.parametrize(
        "flavor, expected_folder_suffix, expected_feather_filename",
        [
            (
                AlphaFlavor.BASE,
                "base_alpha_values",
                "base_alphas.feather",
            ),
            (
                AlphaFlavor.RAW_ROOT_PARENT,
                "raw_root_parent_alpha_values",
                "raw_root_parent_alphas.feather",
            ),
            (
                AlphaFlavor.ROOT_PARENT,
                "root_parent_alpha_values",
                "root_parent_alphas.feather",
            ),
        ],
    )
    def test_flavor_properties(
        self, flavor: AlphaFlavor, expected_folder_suffix: str, expected_feather_filename: str
    ):
        """Test the folder_name_suffix and feather_filename properties for each flavor."""
        assert flavor.folder_name_suffix == expected_folder_suffix
        assert flavor.feather_filename == expected_feather_filename

    def test_get_default_flavor(self):
        """Test that get_default returns the correct default flavor."""
        assert AlphaFlavor.get_default() == AlphaFlavor.RAW_ROOT_PARENT

    def test_enum_uniqueness(self):
        """Test that enum values (tuples) are unique."""
        values = [member.value for member in AlphaFlavor]
        assert len(values) == len(set(values)), "Enum values are not unique"

    def test_enum_member_types(self):
        """Test the types of the properties for an enum member."""
        member = AlphaFlavor.BASE
        assert isinstance(member.folder_name_suffix, str)
        assert isinstance(member.feather_filename, str)
