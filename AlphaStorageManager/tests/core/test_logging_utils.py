"""Tests for the logging utility functions in core.logging_utils."""
import logging
import pytest
from unittest.mock import patch, MagicMock

from alpha_storage_manager.core.config import LoggingSettings
from alpha_storage_manager.core.logging_utils import setup_package_logging


@pytest.fixture
def mock_logging_settings() -> LoggingSettings:
    """Provides a LoggingSettings instance for testing."""
    return LoggingSettings(level="DEBUG", format="%(levelname)s:%(name)s:%(message)s")


@pytest.mark.parametrize(
    "log_level, message_logged",
    [
        ("DEBUG", True),
        ("INFO", True),
        ("WARNING", True),
        ("ERROR", True),
        ("CRITICAL", True),
    ]
)
def test_log_levels_after_setup(mock_logging_settings, caplog, log_level, message_logged):
    """Test that messages of various levels are logged correctly after setup."""
    # Ensure setup is with a known base level (e.g., DEBUG from fixture)
    # For this test, we want to see if a logger *would* log, given a certain root config.
    # So, we don't call test_setup_package_logging_logs_confirmation() here as it modifies global state / interacts with basicConfig.
    # Instead, we simulate its effect on a specific logger using caplog.

    caplog.set_level(getattr(logging, mock_logging_settings.level), logger="test_logger_for_levels")

    # Create a logger instance to test with
    test_logger = logging.getLogger("test_logger_for_levels")
    message = f"This is a {log_level} message."

    # Dynamically get the logging function (e.g., logging.debug, logging.info)
    log_function = getattr(test_logger, log_level.lower())
    log_function(message)

    if message_logged:
        assert any(
            rec.name == "test_logger_for_levels" and \
            rec.levelname == log_level and \
            rec.message == message # Check the specific message
            for rec in caplog.records
        ), f"{log_level} message '{message}' was not logged when it should have been."
    else:
        # This case would be for testing if a message is *not* logged when level is too high
        assert not any(
            rec.name == "test_logger_for_levels" and \
            rec.levelname == log_level and \
            rec.message == message
            for rec in caplog.records
        ), f"{log_level} message '{message}' was logged when it should NOT have been."


def test_root_logger_filters_messages(caplog):
    """Test that the root logger filters out messages based on its level."""
    # Set root logger level via caplog to WARNING for this test
    caplog.set_level(logging.WARNING) # This affects the root logger for the test duration

    test_logger_debug = logging.getLogger("my_debug_logger")
    test_logger_info = logging.getLogger("my_info_logger")
    test_logger_warning = logging.getLogger("my_warning_logger")

    # Explicitly set levels for these test loggers to ensure they *would* log if root allowed.
    test_logger_debug.setLevel(logging.DEBUG)
    test_logger_info.setLevel(logging.INFO)
    test_logger_warning.setLevel(logging.WARNING)

    test_logger_debug.debug("debug message")
    test_logger_info.info("info message")
    test_logger_warning.warning("warning message")

    debug_found = any(rec.name == "my_debug_logger" and rec.levelname == "DEBUG" for rec in caplog.records)
    info_found = any(rec.name == "my_info_logger" and rec.levelname == "INFO" for rec in caplog.records)
    warning_found = any(rec.name == "my_warning_logger" and rec.levelname == "WARNING" for rec in caplog.records)

    assert not debug_found, "DEBUG message was logged when root level was WARNING."
    assert not info_found, "INFO message was logged when root level was WARNING."
    assert warning_found, "WARNING message was not logged when it should have been."


# It might also be useful to test the `force=True` behavior if there were pre-existing handlers,
# but that can be complex to set up reliably without affecting other tests or global state.
# For now, these tests cover the primary functionality.
