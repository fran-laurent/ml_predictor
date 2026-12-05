"""Setup script for the alpha_storage_manager package."""
from setuptools import setup, find_packages

setup(
    name='alpha_storage_manager',
    version='0.1.1',
    packages=find_packages(),
    description='A library to manage uploading and downloading alpha data.',
    long_description=open('README.md').read(),
    long_description_content_type='text/markdown',
    author='mukesh-b-deepr',
    author_email='mukesh.behera@equtick.com',
    url='https://github.com/deepranalytics/AlphaStorageManager',
    install_requires=[
        'boto3>=1.26.0',
        'pandas>=1.1.2',
        'pyarrow>=10.0.0',
        'PyYAML>=6.0', 
        'pydantic>=2.0.0', 
    ],
    classifiers=[
        'Programming Language :: Python :: 3',
        'Operating System :: OS Independent',
    ],
    python_requires='>=3.8',
)
