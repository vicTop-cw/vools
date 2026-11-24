# -*- coding: utf-8 -*-
"""vools.clip —— Clip 任务工具链（task / deploy / codec / vault / channel）。

无 pyspark / pandas 依赖；压缩与 base64 全部复用核心包 vools.data.pack。
配置（任务表 / 落盘目录 / PG DSN）一律走环境变量或 ~/.vools/config.py，
不写死部署路径与账号。
"""
from . import channel, codec, deploy, task, vault

__all__ = ["task", "deploy", "codec", "vault", "channel"]
