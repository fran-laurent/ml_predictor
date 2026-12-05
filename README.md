# SL

## Licence

**Copyright © 2026 Francois Laurent. All rights reserved.**

This code is proprietary. It is owned solely and exclusively by Francois Laurent.

### Permitted use

You may run this code **only** as part of the CS230 (Deep Learning) course project at Stanford University. That includes running it for coursework, grading and review by the CS230 teaching staff.

### Prohibited use

Any use outside the CS230 project at Stanford University is prohibited. That includes, without limitation:

- using, copying, modifying, merging or distributing the code, in whole or in part;
- publishing, sublicensing or selling it;
- using it for any personal, academic, research or commercial purpose unrelated to the CS230 project;
- reusing it in any other project, product or service.

### Proprietary methodology

The methodology this code implements is also proprietary to Francois Laurent and confidential. That covers the modelling approach, the data processing and feature engineering, the training and optimisation procedures, and the evaluation design. Communicating, disclosing, presenting or publishing it in any form outside the CS230 project is not allowed without the prior written consent of Francois Laurent.

### No warranty

The code is provided "as is", without warranty of any kind, express or implied. In no event shall the author be liable for any claim, damages or other liability arising from the code or from its use.

For any request about using the code or the methodology outside CS230, contact Francois Laurent.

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


