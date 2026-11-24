# -*- coding: utf-8 -*-
"""setup.py：与 pyproject.toml 同步的旧 setuptools 形态（py3.6 editable 兼容）。"""
from setuptools import setup

setup(
    name="vools-clip",
    version="0.1.0",
    description="Clip task/deploy/codec utilities on top of vools core",
    packages=["vools", "vools.clip"],
    package_dir={"": "."},
    python_requires=">=3.6",
    install_requires=["vools>=0.7.9"],
)
