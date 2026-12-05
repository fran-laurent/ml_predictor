import os
import pytest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))

def test_required_files_exist():
    """Tests if essential files and directories exist."""
    assert os.path.exists(os.path.join(PROJECT_ROOT, 'README.md'))
    assert os.path.exists(os.path.join(PROJECT_ROOT, 'requirements.txt'))
    assert os.path.exists(os.path.join(PROJECT_ROOT, 'setup.py'))
    assert os.path.isdir(os.path.join(PROJECT_ROOT, 'docs'))
    assert os.path.isdir(os.path.join(PROJECT_ROOT, 'alpha_storage_manager'))
    assert os.path.isfile(os.path.join(PROJECT_ROOT, 'alpha_storage_manager', '__init__.py'))
    assert os.path.isdir(os.path.join(PROJECT_ROOT, 'tests'))
    assert os.path.isfile(os.path.join(PROJECT_ROOT, 'tests', '__init__.py'))
