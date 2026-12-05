"""Unit tests for the S3StorageAdapter."""

import pytest
from unittest.mock import patch, MagicMock, ANY
import boto3
from botocore.exceptions import ClientError, NoCredentialsError, PartialCredentialsError
import re

from alpha_storage_manager.adapters.s3_adapter import S3StorageAdapter, ALPHA_FILENAME
from alpha_storage_manager.core.exceptions import DataNotFound, StorageError, ConfigurationError, InputValidationError

# All S3 specific constants, fixtures, and test functions below this line have been moved
# to the tests/adapters/s3_adapter_tests/ directory and its sub-files (conftest.py, etc.)
# This file should ideally be empty or only contain non-S3 specific adapter tests if any.
