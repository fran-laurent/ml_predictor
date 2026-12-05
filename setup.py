from setuptools import setup, find_namespace_packages

setup(
    name="ml_predictor",
    version="0.1.0",
    packages=find_namespace_packages(
        include=["ml_predictor", "ml_predictor.*"],
        exclude=["*tests*"],
    ),
)
