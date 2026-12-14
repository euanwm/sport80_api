""" Setup file for PyPi """
from setuptools import setup

setup(
    name="sport80",
    version="2.3.0",
    description="Python API interface for the Sport80 sites",
    long_description='Intentionally empty',
    url="https://github.com/euanwm/sport80_api",
    author="Euan Meston",
    author_email="euanmeston@gmail.com",
    license="BSD",
    install_requires=["requests"],
    classifiers=[f"Programming Language :: Python :: 3.{minor}" for minor in range(11, 16)],
    python_requires='>=3.11'
)
