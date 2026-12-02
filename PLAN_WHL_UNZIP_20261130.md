# PLAN — vools.whl「上传解压即用」收尾计划（2026-11-30）

> 目标：让同事拿到 wheel 后**解压（无需 pip）即可使用 vsql**——纯编译层即刻可用，
> 执行层与 p3 平台 monolith `vools.py` 共存不冲突。
> 现状调研结论见文末「依据」；本计划只列待办，不含执行记录。

## 背景结论（2026-11-30 实测）

| # | 结论 | 证据 |
|---|---|---|
| A | 库内 `vools/sql/vsql/` 是生产 vsql 的合格镜像 | `tests/sql/test_vsql_api_sync_g1_g7.py` py3.6 实跑 **21 passed** |
| B | dist 里 wheel 过期 6 天 | `vools-0.9.0`（11/24）无 parallel/ordinals/plan，parser 28KB vs 当前 40KB |
| C | 库栈下执行装配不自动 | `default_runtime()` 只查顶层 `vools` 命名空间的 vDF；pyk 的 vDF 在 `vools.pyk.df.vDF`，patch.py 不回填 |
| D | 与 p3 平台 monolith `vools.py` 同名互斥 | wheel 解压出 `vools/` 包；sys.path 上包优先于同名模块，二者只能活一个 |

## 工作项

### W1 — 重打 wheel（消缺口 B）
- vools 主包版本 → `0.9.1`（或 1.0.0-dev），`pyk` 同步重打 `vools_pyk-0.9.1`。
- 构建：`python -m build`（或现有构建脚本），产物放 `dist/`。
- 打包前确认 `pyproject.toml` 的 packages/exclude 没把 `vools/sql/vsql/*` 漏掉
  （0.9.0 里就少了 parallel.py、ordinals.py、plan.py——先查漏再重打）。
- **验收**：解压新 wheel → `from vools.sql.vsql import compile_text, parallel…` 全部可 import；
  `tests/sql/test_vsql_api_sync_g1_g7.py` 用 `.venv36` 对着解压目录跑全绿
  （命令：`.venv36\Scripts\python.exe -m pytest tests\sql -q`）。

### W2 — 库栈执行装配补丁（消缺口 C）
- `vools/sql/vsql/runtime.py` 的 `_load_vools(...)` 候选加 `"vools.pyk.df"`
  （找到即取 `vDF/vPg/get_months/get_modify_times`）；
  或在 `pyk/__init__.py` 导入时把 `vDF/vPg` 回填到顶层 `vools` 命名空间。二选一，前者更稳。
- 语义不变：纯编译路径（不装 pyk）依旧 vdf=None + 明确报错。
- **验收**：
  1. 纯库栈 + pyk：`default_runtime()` 拿到 vDF，`Runtime` 能注入 monolith 同款出数链；
  2. 不装 pyk：行为与现在一致（compile/emit 正常，执行给 "vDF 不可用" 报错）；
  3. `.venv36` 全量测试无回归。

### W3 — 独立顶层 `vsql` 小 wheel（消缺口 D，p3 共存的正解）
- 新增顶层包 `vsql/`（wheel 项目可放 `packages/vsql/` 或单独 pyproject）：
  薄 shim——re-export `vools.sql.vsql` 的全部公开名
  （`compile_text / compile_file / default_runtime / Runtime / Job …`）。
- 与 p3 平台 `vools.py`（单文件模块）**无名字冲突**：
  同事解压后 `import vsql` → `default_runtime()` 照旧从 monolith `vools` 捞 vDF → 编译+执行全通。
- **验收**（共存测试，模拟 p3）：
  1. 同一 sys.path 上同时放：平台版 `vools.py`（`D:\work\Clip\source\vools.py`，sha `91023c5b`）
     + 解压后的 `vsql/` 包；
  2. `import vools` 仍是 monolith（vDF/vicspark 在）；
  3. `from vsql import compile_file, default_runtime` → 对一个真模板 emit + 用 monolith vDF 执行成功；
  4. py3.6 下全流程通过。

## 风险与边界
- W2 若走 pyk 回填方案，注意 pyk 导入顺序（`import vools.pyk` 才触发）；文档需写明。
- W3 的 shim 要保证 `default_runtime()` 的 `_load_vools` 在 shim 包名下仍查 `vools`（monolith）——
  即 shim 不改变 runtime 的查找目标。
- 明确不做（本期）：p3 平台切库栈、pyk 补齐 monolith 全量 API（formatEx/insertData 语义对齐）。
  终局路线（vools 包 + vools-pyk 替代 monolith）另行立项。

## 依据（调研快照）
- 库内 vsql 与生产对齐：parser/runtime/emitter/parallel/ordinals 均更新至 11/30；
  `tests/clip_parity/` 存放与 Clip 的规范对照文档。
- py36 环境：`.venv36`（pytest 6.2.5，cpython-36 pyc 全套），实测 `import vools` + emit 渲染正确。
- p3 侧现状（2026-11-30）：decos/HDFS vic/ 引擎加载版四方一致
  （vsql=`7943e4ad`、runtime=`89514116`、vools=`91023c5b`）——同事当前经 HDFS vic/ 两行 bootstrap 已可用 vsql，
  本计划的 wheel 路线是其产品化替代，不改变 p3 现有通道。
