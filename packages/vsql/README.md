# vsql — 独立顶层包（p3 共存版）

vsql（SQL 注解 DSL 编译器）的独立顶层分发包，2026-11-30 从 `vools/sql/vsql/` 镜像而来，版本与 vools 主包同步（0.9.1）。

## 为什么需要独立顶层包

p3 平台用单文件 `vools.py`（monolith）提供 vDF/vicspark 等运行时能力。wheel 若解压出 `vools/` 目录包，会与同名 `vools.py` 互斥（sys.path 上包优先，二者只能活一个）。本包顶层名为 `vsql`，与 `vools.py` 无冲突：

```
# 同一 sys.path 上：平台 vools.py  +  vsql/ 包
import vools                       # -> monolith，vDF / vicspark 可用
from vsql import compile_file, default_runtime
rt = default_runtime()             # -> 从 monolith vools 捞 vDF
```

## 用法

解压 wheel（无需 pip）后把目录加入 `sys.path`，或 `pip install vsql`：

```python
from vsql import compile_text, compile_file, Runtime, default_runtime

job = compile_text("""
@var run_date = 20261130 ;
@sql:
select * from db.tb where ds = ${run_date} ;
""")
sql = job.segments[0].render  # 编译产物
```

纯编译路径（不装 vools / 不注入 vDF）：compile / emit 正常；执行时 `Runtime.vdf()` 抛明确 `RuntimeError("vDF 不可用…")`。

## 内容一致性

本包是 `vools/sql/vsql/` 的镜像（errors / parser / runtime / emitter / ordinals / plan / parallel + plan_schema.md + 自带 emitter 基座 `_emitter_core.py`）。公开 API（`__all__`）与库内版一致；`_emitter_core.py` 由 `vools/sql/core/emitter.py` 同步，受 `scripts/sync_vsql_package.py --check` 与 `MIRROR_MANIFEST.json` 校验；其余同步来源见仓库 `vools/sql/vsql/`。
