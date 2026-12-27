# vools.sql.vsql 回灌 Clip Python vsql（2026-12-21 增量）执行记录

> 本轮范围：把 Clip 2026-12-21 版 Python `vsql` 的契约和通用实现回灌到
> `vools/sql/vsql/`，同步 `packages/vsql/` 顶层分发镜像，并补齐懒加载契约与
> 脱敏模板夹具。**未部署 p3、未连接/写入生产 Hive/PG、未执行 DDL/INSERT、
> 未修改 `D:/work/Clip`、未 git commit/push/reset/clean。**

## 1. 源与目标文件 manifest

### 1.1 Clip 只读真源（审计开始快照 vs 交付时磁盘快照）

| 文件 | 审计开始（提示词/12-21 基线） | 交付时实测（只读观察） |
|---|---|---|
| `D:/work/Clip/Jump/common/vsql.py` | 102420 B, `08217278f7d79c21a59305fead4cde52dccb6ee4aafa9b1f42431acdfa4a07ac`, 2026-12-21 20:45:58 | 104396 B, `5d002831c004a5a6088055f9a0c975062cfe78e0f6580bc03a2406553e1f43e4`, 2026-12-24 20:19:56 |
| `D:/work/Clip/Jump/common/vsql_runtime.py` | 87231 B, `cece9e890c60135cf710b6e7cb5e739e6bdc2a9b4043ac149996616407f813a4`, 2026-12-15 14:48:20 | 87588 B, `36ee6cc948f48c270741f70b0e1fb128e45216803d3aa080ba6429929283c14f`, 2026-12-24 20:01:42 |
| `D:/work/Clip/Jump/common/vsql_parallel.py` | 17605 B, `dd72a14ebd8ae11f03c91349c78892214f9f094f1b28387e6804b495d69b60db`, 2026-12-02 14:41:00 | 同左（未变） |
| `D:/work/Clip/Jump/common/vsql_project.py` | 16579 B, `dfa0ab7a1d2d6c45027cad6d8aa2532daa3214d85e2da1c881bb402a7bf0a79f`, 2026-12-01 18:58:45 | 同左（未变） |

说明：交付时重新哈希发现 `vsql.py` / `vsql_runtime.py` 在 12-24 20 时左右
被并发工作线更新；本轮未写 Clip，按 12-21 契约回灌，并保留并发 agent 同期
在 vools runtime 内补入的通用能力（`deps_of` 别名/CTE 过滤、`wait_modify`、
`date_fmt`、DDL 直通、`eval_expr` globals 合并）。

### 1.2 vools 规范包（`vools/sql/vsql/`）

| 文件 | size | sha256 | mtime |
|---|---:|---|---|
| `parser.py` | 85508 | `adabfe3df61acc41cb0b4ee4466cc1feb116d7a7bb911aa7c7882007f5cddb1f` | 2026-12-24 09:54:17 |
| `runtime.py` | 76592 | `e1c175915c904efdce12e6fefe6c2a8616e2ee0e561b408a16007446ad4d4e44` | 2026-12-25 09:25:57 |
| `parallel.py` | 22574 | `813f21791ba54f99bb575f21f54ad8313f6afb66626a3d7a2b89721f95066fa0` | 2026-11-30 11:54:53 |
| `project.py` | 35785 | `7634bb15e8f8ce90538fb3556d83e4e495f3258602bf2bf76cec9323565be41c` | 2026-12-12 20:25:37 |
| `__init__.py` | 4496 | `3a31785982e52b395e1919d3100b794f8165aa084be01bccce0139534bba5d8b` | 2026-12-24 09:59:48 |
| `plan.py` | 14875 | `7eb8dcdf43554f1037b19a9c3b0633a796e8af443dd5b9467271fb10c015ac12` | 2026-12-18 16:33:17 |
| `lint.py` | 19873 | `8b7abea61fcb02b43e555943a4bc48f8be28bd3f9cc5198e22838524eb2b8c8f` | 2026-12-18 16:33:17 |

`packages/vsql/vsql/` 10 个规范包镜像文件与规范包逐字节一致；另有 `_emitter_core.py`
（源 `vools/sql/core/emitter.py`，2026-12-25 纳入门禁），合计 11 个镜像文件
（`scripts/sync_vsql_package.py --check` = OK）；
`packages/vsql/vsql_runtime.py` 为顶层懒加载 shim，1280 B，
sha256 `3196ec01add32b5a7b2d7547ed1d9db43cc0824742cc58a8def7804528f2871f`。

### 1.3 本地旧镜像 `D:/work/Clip/P3_Mirror/AAAAA/decos`（只读对照，非远端真值）

| 文件 | size | sha256 | mtime |
|---|---:|---|---|
| `vsql.py` | 38833 | `7943e4adba709114016b4a301198447d3b26f5456d87c1366d789260e5848aeb` | 2026-11-29 19:10:37 |
| `vsql_runtime.py` | 42817 | `23578116fdf9f6412c8636cc10bca729f1a98b9e973b72a8421f66d227228278` | 2026-12-03 16:46:21 |
| `vsql_parallel.py` | 17172 | `928ac21f2149f13330f6cd8c1ab254289ae8a288e3a674f6ab2922bcd69a18c9` | 2026-11-24 12:55:25 |
| `vsql_project.py` | 不存在 | — | — |

## 2. 模块映射与契约矩阵

映射关系：
- `Clip vsql.py` 的异常/IR/`compile_text`/`compile_file`/`Job`/CLI → `vools/sql/vsql/parser.py`；IR 序列化 → `plan.py`；静态规则 → `lint.py`；工程 DAG → `project.py`（vools 用 `DagGraph` 架构，保留自身 API）。
- `Clip vsql_runtime.py` → `vools/sql/vsql/runtime.py`（`Runtime`/`CTX`/`default_runtime`/渲染闸/检查站/执行器）；Clip 的 mail/xlsx/parquet/PG 连接与 sink 管线属生产 runtime-only 能力，不硬编码进通用包。
- `Clip vsql_parallel.py` → `parallel.py`（vools 保留去生产耦合增强：可选 psycopg2、dsn 注入、表名环境变量、`export_csv`、reclaim 计数修复）。
- `Clip vsql_project.py`（旧工程编译 `compile_project/write_plan_db/export_tpl_rows`）与 `project.py`（DagGraph/lift_dag/build_project/emit_plan_db/emit_task_rows）架构不同，登记为 intentional-divergence，不整体覆盖。

矩阵共 28 项（V1 审计时 → 本轮终态）：
- **审计时**：already 7 / partial 4 / missing 11 / intentional-divergence 3 / runtime-only 3
- **终态**：already 20 / partial 0 / missing 0 / intentional-divergence 5 / runtime-only 3

| # | 契约/能力 | Clip 证据 | vools 落地 | 审计时 | 终态 |
|---|---|---|---|---|---|
| P1 | `@var/@sql/@block/@loop/@after/@dep/@save/@render/@sink/@transform/@dialect` 解析 | `vsql.py:361` | `parser.py:439`；`test_vsql_v2_grammar.py`、`test_vsql_render_guard.py` | already | already |
| P2 | `compile_text/compile_file`、`Job.emit_sql(header=False)`、`emit_plan`、`deps`、render guard | `vsql.py:2189,1419` | `parser.py:1695,1409,1389`；`test_vsql_render_guard.py` | already | already |
| P3 | `Job.lint_findings()` 变量/日期诊断 | `vsql.py:1374` | `parser.py:1344`；新增测试 `test_vsql_clip_20261221_sync.py` | missing | already |
| P4 | `run_vsql`（T-1 默认 run_date、dry_run 纯 SQL、kwargs/ctx/extra_ns、保留参数） | `vsql.py:2209` | `parser.py:1700,1711`；`test_run_vsql_*` | missing | already |
| P5 | `Job.run(ctx=...)` 兼容 | `vsql.py:1688` | `parser.py:1673`；`test_run_vsql_execute_passes_ctx...` | missing | already |
| P6 | `LoopNode.end_line` 与 IR static/dynamic 模式 | `vsql.py:162,1758` | `parser.py:132`；`test_block_loop_after...` | partial | already |
| P7 | CLI `emit-sql/emit-plan/deps/run/ir/dag/dialects/lint` + 默认 T-1 | `vsql.py:2287` | `parser.py:1780`；手工 CLI smoke；`test_vsql_clip_20261221_sync.py` | partial | already |
| P8 | `build_dag(jobs, only)` Clip dict DAG API | `vsql.py:1970` | 保留 vools `project.build_dag([(file, Job)]) -> DagGraph` + `lift_dag/dag_to_dict`；CLI `dag` 适配输出 | missing | intentional-divergence |
| P9 | Clip 配置/密钥/方言连接（`load_config/_resolve_secret/_dialect_conn/_oracle_dsn`） | `vsql.py:218-343` | 不迁入通用包（无生产路径/凭据/连接配置） | runtime-only | runtime-only |
| P10 | Clip 日期异常包装类名（`DateExprVsqlError/DateUnboundVsqlError`） | `vsql.py:90,95` | 统一 vools `errors.DateExprError/DateUnbound`（带 `E_DATE_EXPR/E_DATE_UNBOUND` code），并顶层导出 | missing | intentional-divergence |
| R1 | `CTX/base_ctx`、`render`、`refs_of`、`formatter`、`${X}/$X/$$` 转义 | `vsql_runtime.py:776,1630,1820` | `runtime.py:830,1300,1451`；`test_vsql_syntax_align.py`、`test_vsql_dual_ctx.py` | already | already |
| R2 | 渲染闸 `render_sites/check_render_declaration/verify_rendered_sql` | `vsql_runtime.py:444,625` | `runtime.py:554,734`；`test_vsql_render_guard.py` | already | already |
| R3 | 日期表达式 API `_is_date_expr/date_expr_problem/date_expr_base_name/leftovers` + strict 校验 | `vsql_runtime.py:1650-1810` | `runtime.py:1320-1415,1451`；`test_date_expr_*` | missing | already |
| R4 | strict/lenient 默认与 `{{...}}` 多轮语义 | `vsql_runtime.py:782,1820`；`vsql.py:1324` | vools 默认 `strict_vars=False` 保留 SYNTAX lenient；D4 `{{…$…}}` 单轮；`run_vsql` 默认 strict=True 对齐 Clip | intentional-divergence | intentional-divergence |
| R5 | Clip 风格 `render(..., check_leftover=...)` / strict_vars=True 直接调用 | `vsql_runtime.py:1820` | `runtime.py:1451` 支持 `mode=None` 随 `strict_vars` 与 `check_leftover` | missing | already |
| R6 | depgate/resgate `check_tables/result_check/run_statement(row_expect)`、重复列名去重 | `vsql_runtime.py:829` 等 | `runtime.py:1003,1247,1703`；`test_vsql_check_align.py` | already | already |
| R7 | Clip sink/transform 执行管线（mail/xlsx/parquet/PG/Hive 写入） | `vsql_runtime.py:1065-1230` | 只保留解析/校验/render 元数据；执行端点不迁入通用包 | runtime-only | runtime-only |
| R8 | Clip `query_values_db` / PG/Spark 连接配置 | `vsql_runtime.py:1487` 等 | 不迁移生产连接逻辑；Runtime 可注入 vdf/vpg | runtime-only | runtime-only |
| L1 | 并行执行器去生产耦合增强 | `vsql_parallel.py` | `parallel.py`（psycopg2 可选、dsn 注入、env 表名、export_csv、reclaim 修复） | intentional-divergence | intentional-divergence |
| L2 | `parallel_work_id` 三态/仅最外层、串行 100/并行 5000 上限 | `vsql.py:667,1275` | `parser.py:1290-1302`；`test_vsql_clip_20261221_sync.py`、`test_vsql_api_sync_g1_g7.py` | already | already |
| J1 | 工程 DAG 架构（vools `DagGraph`/`build_project`/`emit_plan_db` vs Clip `compile_project`） | `vsql_project.py` | `project.py`（保留 vools 增强与 `dag_to_dict/build_dag/lift_dag`） | intentional-divergence | intentional-divergence |
| J2 | 工程级通用 DAG 能力（扫描、段序/after、lift、文本/JSON 输出） | `vsql_project.py:346` | `project.py`；`test_vsql_project_dag.py`、`test_vsql_folder_orch.py` | already | already |
| I1 | `packages/vsql` 镜像同步与防漂移 | `packages/vsql/vsql/` | `scripts/sync_vsql_package.py` + `packages/vsql/MIRROR_MANIFEST.json` + `test_vsql_shim_mirror.py` | partial | already |
| I2 | 顶层 `from vsql_runtime import default_runtime` 兼容 shim | `source/vools.py:6532` | `packages/vsql/vsql_runtime.py` + `pyproject.toml` `py-modules=["vsql_runtime"]` | missing | already |
| I3 | `get_months` star-import 兼容导出 | Clip 12-21 不保证导出 | `runtime.py:1847` 委托 `default_runtime().base_ctx()["get_months"]`，`__init__.py` 显式导出；不可用时明确报错 | missing | already |
| I4 | Clip `vicText.toJob` / `vDF(use_vsql=True)` 懒加载契约测试 | `source/vools.py:3484,6527` | `tests/sql/test_vsql_clip_lazy_contract.py`（最小假对象，不读生产配置） | partial | already |
| I5 | 脱敏模板 fixture（月份串/`${DSS}`/动态分区/显式隐式 INSERT/sink/transform） | 两份 FLOW_TEMPLATES 只读抽象 | `vools/tests/sql/fixtures/clip_20261221/*.vsql` + 同目录测试 | missing | already |
| I6 | 部署清单草案与 manifest | 本文件 §3/§4 | `docs/PLAN_vsql_sync_clip_20261221.md` | missing | already |

## 3. 本轮变更文件

### 规范包（vools/sql/vsql/）
- `vools/sql/vsql/runtime.py:39,76,109,198,795,1247,1285,1320-1415,1451,1847`：日期表达式 API/校验、strict/lenient 渲染兼容、render_sites 日期识别、`get_months` 兼容导出；并保留并发线新增的 `deps_of`/`date_fmt`/`wait_modify`/DDL 直通等。
- `vools/sql/vsql/parser.py:132,273,439,1135,1344,1673,1700,1711,1780`：`run_vsql`、`_default_run_date`、`Job.lint_findings`、`Job.run(ctx=)`、`LoopNode.end_line`、`available_dialects`、CLI 8 子命令。
- `vools/sql/vsql/__init__.py:17-...`：导出 `run_vsql`、`available_dialects`、`DateUnbound`、`DateExprError`、`get_months`、render guard 符号。

### packages 镜像与打包
- `packages/vsql/vsql/{__init__,parser,runtime,...}.py`：由同步脚本从规范包复制，10 个规范包镜像文件逐字节一致；`_emitter_core.py` 由 `vools/sql/core/emitter.py` 同步并纳入校验（合计 11）。
- `packages/vsql/vsql_runtime.py:1`：顶层 `vsql_runtime` 兼容 shim（`from vsql_runtime import default_runtime`，并提供 `DateUnboundError` 别名）。
- `packages/vsql/pyproject.toml:...`：增加 `py-modules = ["vsql_runtime"]`；依赖仍为空，`requires-python >=3.6`，无 console_scripts（wheel 产物含 `vsql_runtime.py`）。
- `scripts/sync_vsql_package.py:1`：最小可复核同步/校验脚本（`--write` / `--check`）；生成 `packages/vsql/MIRROR_MANIFEST.json`。

### 测试与夹具
- `vools/tests/sql/test_vsql_clip_20261221_sync.py:1`：公开导出、日期、run_vsql、check=False、loop 上限、block/after/plan、夹具测试。
- `vools/tests/sql/fixtures/clip_20261221/month_profit_wide_min.vsql:1`、`loan_fact_min.vsql:1`：脱敏最小夹具（仅演示表名/SQL，无生产连接/凭据/结果）。
- `tests/sql/test_vsql_clip_lazy_contract.py:1`：顶层 `vsql` + `vsql_runtime` shim、`vicText.toJob`/`vDF(use_vsql=True)` 模拟契约与镜像 dry-run。
- `tests/sql/test_vsql_shim_mirror.py`（原有）保持镜像逐字节门禁；`vools/tests/sql/test_vsql_conformance.py` 在并发线更新后把 `424_preflight_no_segment.vsql` 纳入 allowlist（本轮未修改该断言）。

## 4. 验证记录（本轮实测）

环境：`E:\IDEProjects\AI\vools`, Windows, Python 3.12.6（托管 `$BOX_AGENT_PYTHON`），
`TEMP/TMP/TMPDIR=artifacts/vsql_clip_20261221/tmp`，完整 `PYTHONPATH`（vools/actus/rx/bridges/pyk/rhop）。

- `vools/tests/sql`：**417 tests, 0 failures, 0 errors, 0 skipped**（`artifacts/vsql_clip_20261221/junit_vools_sql.xml`）
- `tests/sql`：**246 tests, 0 failures, 0 errors, 1 skipped**（skip：`oracledb / cx_Oracle` 未装，环境跳过；`artifacts/vsql_clip_20261221/junit_tests_sql.xml`）
- 最终聚焦回归（日期/双 ctx/渲染闸/新契约/懒加载/镜像）：82 tests, 0 failures。
- `scripts/sync_vsql_package.py --check`：初版 `OK: 10 mirrored files match; manifest matches`；非阻断项收尾后 `OK: 11 mirrored files match; manifest matches`（新增 `_emitter_core.py`）
- 构建（初版；非阻断收尾后的干净重建见 §8）：
  - `python -m build --wheel --no-isolation`（仓库根）→ `vools-0.9.2-py3-none-any.whl`（2818009 B，sha256 `141831134bea365dabd3a15d59016cdcafedb4c929236298ecd050f7f8b5a511`）
  - `python -m build --wheel --no-isolation`（`packages/vsql`）→ `vsql-0.9.1-py3-none-any.whl`（109177 B，sha256 `f7c05281446f5360c7852fa4962317c8a487c50bee2f2f7e3c07f665ae1c8f3c`；含 `vsql_runtime.py`，18 members；`vsql/runtime.py` sha256 = `e1c175915c904efdce12e6fefe6c2a8616e2ee0e561b408a16007446ad4d4e44`、`vsql/parser.py` = `adabfe3df61acc41cb0b4ee4466cc1feb116d7a7bb911aa7c7882007f5cddb1f`）
- 仓库根 import 冒烟：`vools` / `vools.sql.vsql` 来自仓库源码，star import 含 `compile_text/run_vsql/get_months`。
- 安装后 import 冒烟（`pip install --no-deps --target artifacts/vsql_clip_20261221/install_target` 两个 wheel，脱离仓库 cwd + `PYTHONPATH=install_target`）：`vools`、`vools.sql.vsql`、顶层 `vsql`、`vsql_runtime.default_runtime` 全部来自安装目录；`run_vsql(..., dry_run=True, strict=True)` 与 `job.emit_sql(default_runtime(), header=False)` 均通过。
- 构建告警（初版，已在 §8 修复）：setuptools 对 `project.license` TOML table / license classifiers 的弃用警告（既有，不影响 wheel 产出）；根 wheel 仍包含仓库既有的 `vools-clip/` 目录内容（既有打包发现范围问题，本轮未改 pyproject 包发现）。

## 5. p3 / Clip 后续部署清单草案（**仅草案，本次未部署**）

> 真实远端路径：`/mnt/bdap/nabops_victorchen/AAAAA/decos`。
> 本地 `D:/work/Clip/P3_Mirror/AAAAA/decos` 只是 11-24/12-03 旧快照，**不是远端真值**；
> 本轮禁止连接/部署 p3，因此未读取真实路径。以下命令均为后续人工执行步骤，未运行。

### 5.1 部署前只读核验（p3 上执行）
```bash
cd /mnt/bdap/nabops_victorchen/AAAAA/decos
ls -l vsql.py vsql_runtime.py vsql_parallel.py vsql_project.py 2>&1 || true
sha256sum vsql.py vsql_runtime.py vsql_parallel.py vsql_project.py 2>&1 || true
python - <<'PY'
import sys
print(sys.version)
try:
    import vsql, vsql_runtime
    print('current vsql=', getattr(vsql, '__file__', None))
    print('current vsql_runtime=', getattr(vsql_runtime, '__file__', None))
except Exception as e:
    print('current import error=', repr(e))
PY
```
将输出与 §1 Clip 四件、§1.3 旧镜像、以及本地构建 wheel hash 对照，记录
`sha256_before.txt`；不得推旧任务 `p3_fa_field_order_audit_152510`。

### 5.2 备份与回滚
1. 备份（不覆盖旧备份）：
```bash
ts=$(date +%Y%m%d_%H%M%S)
mkdir -p _bak/vsql_clip_${ts}
cp -p vsql.py vsql_runtime.py vsql_parallel.py vsql_project.py _bak/vsql_clip_${ts}/ 2>/dev/null || true
sha256sum _bak/vsql_clip_${ts}/* > _bak/vsql_clip_${ts}/sha256.txt
```
2. 回滚：停止新进程后，将 `_bak/vsql_clip_${ts}/` 中四个原文件复制回
`/mnt/bdap/nabops_victorchen/AAAAA/decos/`；删除本轮新增的隔离目录
`_vsql_pkg_20261221/`（若采用 wheel 解包方案）；重新校验 sha256 与旧版
`from vsql import compile_text` / `from vsql_runtime import default_runtime` 冒烟。
3. 任何一步失败立即回滚，不删除备份。

### 5.3 产物部署方式（二选一，待 owner 决定）
- **方案 A（保留现有直文件布局）**：按 Clip 只读真源四件 hash 部署
  `vsql.py` / `vsql_runtime.py` / `vsql_parallel.py` / `vsql_project.py`
  （注意交付时 Clip 两件已出现 12-24 并发更新，需先确认目标版本与 hash）。
- **方案 B（vools wheel 独立包布局）**：在 `decos/_vsql_pkg_20261221/` 解压
  `vsql-0.9.1-py3-none-any.whl`，校验 `vsql_runtime.py` 与 `vsql/` 内容哈希；
  通过 `PYTHONPATH` 前置隔离目录或将旧 `vsql.py` 备份移出后让 `vsql/` 包生效
  （避免同目录 `vsql.py` 与 `vsql/` 包并存造成导入歧义）。`vools-0.9.2` wheel
  可部署到 vools 环境；不得同时覆盖生产连接配置。

### 5.4 远端 import 冒烟（只编译，不执行生产任务）
```bash
PYTHONPATH=/mnt/bdap/nabops_victorchen/AAAAA/decos/_vsql_pkg_20261221 \
python - <<'PY'
from vsql import compile_text, run_vsql
from vsql_runtime import default_runtime
job = compile_text("--@var { A <- 'x' ; }\nselect '${A}' as a;", "<vdf>")
assert job.emit_sql(default_runtime(), header=False).strip() == "select 'x' as a;"
out = run_vsql("select '${run_date}' as rd;", run_date="20261130",
               dry_run=True, strict=True)
assert "20261130" in out
print("REMOTE_VSQL_IMPORT_SMOKE_OK")
PY
```
附加检查（如生产 monolith 共存）：只 import monolith `vools` 并确认
`vDF` 可解析；不运行含 `INSERT/DDL` 的模板；不执行 `--@sink`，不提交生产任务。
完成后记录 `sha256_after.txt` 并与部署清单比对。

## 6. 风险与后续拆分

- 未解决/观察项：Clip 只读真源在交付时出现 12-24 并发更新（两件 hash 漂移），
  建议下一批先冻结目标版本并做三方对拍；根 pyproject 打包发现范围仍带入
  `vools-clip/` 与测试文件（既有，非本轮回归）；`vsql_project.py` 旧工程编译
  与 vools `project.py` DagGraph 架构差异保留；生产 sink/连接能力仍为 Clip
  runtime-only，不在通用包内。
- 下一批建议：① p3 部署前只读 hash/版本冻结与部署演练；② 若需迁旧
  `vsql_project.py` 调用方，单独评估 `compile_project/write_plan_db` 兼容层；
  ③ 定期运行 `scripts/sync_vsql_package.py --check` 作为镜像门禁。

## 7. 后续门禁（2026-12-25 post-submit）

- `.github/workflows/ci.yml` 新增独立 `vsql-contract` 作业：Python 3.11，
  执行 `scripts/sync_vsql_package.py --check` 及 4 个聚焦回归文件
  （`test_vsql_shim_mirror.py`、`test_vsql_clip_lazy_contract.py`、
  `test_vsql_clip_20261221_sync.py`、`test_vsql_render_guard.py`）。
  并发线的 `test-actus-crossplatform` 改动原样保留。
- 本地按同一命令复跑：**56 tests, 0 failures, 0 errors, 0 skipped**
  （`artifacts/vsql_clip_20261221/junit_ci_vsql_contract.xml`）；YAML 解析成功，
  jobs 含 `vsql-contract`。
- 这是 FIST T0r2 提交待验收后的后续门禁增强；记录时未修改 T0r2 提交状态，
  当时仍未部署 p3、未 commit/push。

## 8. 非阻断项收尾（2026-12-25）

- 根包 wheel 发现范围：`pyproject.toml` 将 `include` 从 `vools*` 收敛为
  `["vools", "vools.*"]`，并显式排除 `vools-clip*`、`vools.tests*`。
  在剔除旧 `build/` 的干净源码副本上重建：243 members，`vools-clip` 0、
  tests 0；`vools-0.9.2-py3-none-any.whl` 2696391 B，sha256
  `39dd934cafd52b78ff1cf329ff6f47fe530971985b16daf3c42015edc0fa067f`。
- 镜像门禁：`scripts/sync_vsql_package.py` 的镜像表扩展为 `(name, source)` 映射，
  新增 `_emitter_core.py ← vools/sql/core/emitter.py`；`MIRROR_MANIFEST.json`
  现含 11 项；`tests/sql/test_vsql_shim_mirror.py` 增加对应逐字节测试。
  `vsql-0.9.1-py3-none-any.whl` 干净重建 105187 B，sha256
  `3a3b29d609d35ea54447ebcff4194f370ddd899fed72ea8fb8edc6327e7d0617`，
  含 `vsql_runtime.py` 与 `_emitter_core.py`。
- License 元数据：根包与 `packages/vsql` 均改为 PEP 639 的
  `license = "Apache-2.0"` + `license-files`，移除旧 license classifier，
  build-system 提升到 `setuptools>=77`；干净构建日志无 license 弃用警告，
  METADATA 为 `License-Expression: Apache-2.0`。
- 回归（本轮实测，`artifacts/vsql_nonblocking_20261225/`）：
  - `vools/tests/sql`：417 tests, 0 failures, 0 errors, 0 skipped；
  - `tests/sql`：247 tests, 0 failures, 0 errors, 1 skipped（Oracle 驱动缺失，环境跳过）；
  - CI 同命令聚焦回归：57 tests, 0 failures, 0 errors, 0 skipped；
  - 真实 Python 3.6.8（`E:/Python36/python.exe`）同 4 文件回归：57 tests, 0 failures, 0 errors, 0 skipped；
  - 干净 wheel 安装后 `vools` / `vsql` / `vsql_runtime` / `run_vsql` /
    `emit_sql(header=False)` 冒烟通过（`CLEAN_WHEEL_SMOKE_OK`）。
- 提交与远端同步后由 GitHub Actions `vsql-contract` 再次验证。
- GitHub Actions 首轮（提交 `9efdd996`）`vsql-contract` 在 Linux 失败：Windows
  CRLF 工作树生成的 manifest 与 LF 检出 hash/bytes 不一致。已改为对 LF 规范化
  UTF-8 文本计算 sha256/bytes，并新增 `test_vsql_manifest_hashes_use_lf_canonical_text`；
  11 个 manifest 条目对 git HEAD blob 校验 0 差异。补测后：CI 同命令 58 tests、
  `tests/sql` 248 tests（1 Oracle 环境跳过）、真实 Python 3.6.8 同 4 文件 58 tests，
  均 0 failures / 0 errors。

## 9. Clip 12-24 增量对拍（2026-12-26）

- 对 Clip 当前只读真源（`vsql.py` 104396 B / `vsql_runtime.py` 87588 B）与
  vools 四模块做符号/签名对拍：`parallel.py` 签名 0 差异；`project.py` 保留
  DagGraph 架构差异；`runtime.py` 的 `date_fmt`/`wait_modify`/`deps_of` CTE
  过滤/DDL 直通/eval_expr globals 已存在；`parser.py` 差异集中在 Clip 生产
  配置/连接/密钥（有意不迁）和外部变量语义。
- 补齐真实缺口（对齐 Clip `vsql.py:_external_var_text` / `Job.eval_vars(external=)` /
  `run_vsql`）：
  - `vools/sql/vsql/parser.py` 新增 `_external_var_text`：None→空串、
    list/tuple/set/frozenset 与 `vicList`/`VList`→逗号拼接字符串；
  - `Job.eval_vars(rt, external=None)` 预置 external 并跳过同名 `@var` 默认定义，
    后续 `@var` 依赖表达式可读取外部覆盖值；
  - `run_vsql` 将 `raw_seed = variables + run_date` 规范化后同时注入
    `extra_ns`/`eval_vars(external=seed)`/`ctx.child(seed)`；
  - `vools/tests/sql/test_vsql_clip_20261221_sync.py` 新增 2 例：外部变量覆盖
    与依赖表达式联动、vicList/None 归一化。
- 验证（`artifacts/vsql_nonblocking_20261226/`）：
  - `vools/tests/sql`：419 tests, 0 failures, 0 errors, 0 skipped；
  - `tests/sql`：248 tests, 0 failures, 0 errors, 1 skipped（Oracle 环境跳过）；
  - CI 同命令聚焦回归：60 tests；真实 Python 3.6.8：60 tests；均 0 fail/0 error；
  - 干净重建 wheel（243/18 members，无 `vools-clip`/tests；vsql wheel 含
    `vsql_runtime.py` 与 `_emitter_core.py`）：
    - `vools-0.9.2-py3-none-any.whl`：2696840 B，
      sha256 `2506f9112a06c735f06e63296a575f449998270384efac82fac67077a3e8ae13`；
    - `vsql-0.9.1-py3-none-any.whl`：105633 B，
      sha256 `beae1600e6656c003d6ca81e96505b3936ab962657506314f3e1101acb5b4cf7`；
  - 隔离安装冒烟（含外部 list 覆盖 + 依赖 `@var`）输出 `CLEAN_WHEEL_SMOKE_OK`。

## 10. CI 基础设施修复（2026-12-26）

- `.github/workflows/ci.yml`：`test` / `test-actus` 的 `runs-on` 由
  `ubuntu-latest` 固定到 `ubuntu-24.04`（3.8–3.13 均有 setup-python 缓存；
  Ubuntu 26.04 runner 缺 3.8/3.9 导致初始化失败）。提交 `47a21d6e`。
- `.github/workflows/sync-to-gitcode.yml`：fetch 前增加
  `ssh-keyscan -H gitcode.com >> ~/.ssh/known_hosts`，修复
  `Host key verification failed`。
- GitHub Actions 结果：`Sync to GitCode (mirror)` 成功；`test` 矩阵
  3.8–3.13 全部通过；`vsql-contract` 成功；仍失败的 `lint` 为
  `bridges/vools/bridge/md/` 既存 flake8 债，`test-actus` 在收集
  `tests/test_clipboard_integration.py` 时 `from vools.actus import ClipChangeType`
  报 `ImportError`（非本轮 vsql 改动），`guards` 为既存问题，`publish` 上传
  PyPI 返回 `400 File already exists ('vools_bridges-0.9.2-py3-none-any.whl')`。
  这些剩余失败不在本次 vsql 范围内。

## 11. 剩余 CI 失败清理（2026-12-27）

- `lint`（`bridges/vools/bridge/md/`，21 files）：
  - 修完 flake8 69 条：W391/E305/F401/W292/E402/F821/F822/E741/F841；
  - `sanitize.py` / `status.py` / `webview2.py` 的 `__all__` 去掉不存在或内部符号，
    `webview2.py` 的 `RichStatus` 注解改 `TYPE_CHECKING` 延迟导入；
  - `bridges/vools/bridge/core/compat/dataclass_compat.py` 增加
    `@dataclass_transform()`（仅 TYPE_CHECKING 导入 typing_extensions，运行期 no-op），
    并在 `bridges/pyproject.toml` 设 `follow_imports = "silent"` +
    `explicit_package_bases = true`，让 mypy 识别 compat dataclass；
  - 对 `vools/bridge/md/` 运行 black（21 files reformatted，原本即未满足 black 基线）；
  - 本机 `cd bridges && python -m flake8 vools/bridge/md/ && python -m black --check
    vools/bridge/md/ && python -m mypy vools/bridge/md/` 全部通过。
- `test-actus (3.9)`：`actus/tests/test_clipboard_integration.py` 在模块导入前检测
  `vools.reactive.monitoring.clipboard`，不可用（Linux 无 `ctypes.wintypes`）时按文件
  原注释 `pytest.skip(..., allow_module_level=True)`；Windows 真实剪贴板用例
  `ACTUS_TEST_ALLOW_WSL=1` 实测 23 passed。
- `publish`：`.github/workflows/ci.yml` 在 build/publish 前查询 PyPI 是否已有
  `vools-bridges` 当前版本；已存在则跳过构建与上传（`0.9.2` 查询 200 → skip=true）。
- `guards`：最新 run 的 job 日志为 runner shutdown signal（非测试失败）；本地同
  3 个门禁文件 63 passed。
- 本地回归：md 桥接/富内容相关 256 passed（1 个既有 Windows shell timeout 时序用例
  单独复跑 5.1s > 4s，未改其实现；不在 CI test job 范围）；lint 工具链三项全过。
