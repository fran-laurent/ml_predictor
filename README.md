# SL

## Setup virtual environment

In the project root directory, run:

`uv venv --python 3.11`

and activate the venv:

`source .venv/bin/activate`

### Install requirements  

With the venv activated, install the requirements:

`uv pip install -r requirements.txt`

## Install cuda (ubuntu24 for example)

```bash
sudo apt update
sudo apt install -y nvidia-driver-580
sudo apt install -y nvidia-cuda-toolkit
sudo reboot
```

## Install AlphaStorageManagerk

```bash
git submodule update --init --recursive
uv pip install -e AlphaStorageManager
```
