#!/bin/bash

# Exit immediately if a command exits with a non-zero status.
set -e

# Define the virtual environment directory name
VENV_DIR=".venv"

# Check if python3 is available
if ! command -v python3 &> /dev/null
then
    echo "Error: python3 is not installed or not in PATH. Please install Python 3." >&2
    exit 1
fi

# Check if pip is available for python3
if ! python3 -m pip --version &> /dev/null
then
    echo "Error: pip for python3 is not available. Please ensure pip is installed for your Python 3 environment." >&2
    exit 1
fi

# Create the virtual environment if it doesn't exist
if [ ! -d "$VENV_DIR" ]; then
    echo "Creating virtual environment in '$VENV_DIR'..."
    python3 -m venv $VENV_DIR
else
    echo "Virtual environment '$VENV_DIR' already exists."
fi

# Activate the virtual environment (using source within the script doesn't affect the parent shell,
# so we directly call the python/pip executables within the venv)
VENV_PYTHON="$VENV_DIR/bin/python3"
VENV_PIP="$VENV_DIR/bin/pip"

# Ensure the virtual environment's pip is used
if [ ! -f "$VENV_PIP" ]; then
   echo "Error: Could not find pip executable in virtual environment at '$VENV_PIP'" >&2
   exit 1
fi

# Upgrade pip in the virtual environment
echo "Upgrading pip..."
$VENV_PIP install --upgrade pip

# Install requirements
if [ -f "requirements.txt" ]; then
    echo "Installing dependencies from requirements.txt..."
    $VENV_PIP install -r requirements.txt
else
    echo "Warning: requirements.txt not found. Skipping dependency installation." >&2
fi

echo "Setup complete. To activate the virtual environment, run:"
echo "source $VENV_DIR/bin/activate"
