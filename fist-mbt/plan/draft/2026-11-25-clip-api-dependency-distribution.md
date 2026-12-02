---
status: 已定案
decided_by: human_steward
decided_at: 2026-11-25
decision: approved
scope: full
execution: fist-mbt
supersedes: toasty-forging-tesla-r0kl17KU.md
---

# 计划：Clip API 按依赖归因分发到 vools 既有子库

> **本计划取代** `toasty-forging-tesla-r0kl17KU.md`（"统一入口 + 保留 vools-clip 独立子库"方案）。旧方案作废，不再执行。
> 状态：**已定案（2026-11-25，human_steward 授权自主决策并执行）**。

---

## 0. 决策变更与效力

用户最新裁决（原文要点）：

> `clip 不要单独起独立子库，各种api 应该分发 ... 很多都是vools 已经有的东西搬到clip中独立写了 主要看api 上的依赖的东西 在哪里，如 依赖 pyspark 妥妥的 放 pky ，不依赖 pysspark 放 rhop rx 或其他子库 ，重新写计划`

| # | 新决策 | 旧方案（已作废） |
|---|---|---|
| D1 | **不为 Clip 新建/扩张独立子库**；按 API 依赖归因分发到已有 `vools` / `pyk` / `rhop` / `reactive` | 保留 `vools-clip` 独立 wheel 并新增 11 个核心模块承载 Clip API |
| D2 | **依赖决定落点**：pyspark → `pyk`；PG 任务/通道/剪贴板/同步 → `rhop`；监控 → `reactive`；纯算法 → core | 按 Clip 模块名 1:1 建同名模块 |
| D3 | **复用优先于复刻**：已有等价实现只补注册/薄适配，禁止重写第二份 | 独立实现（"可参考 rhop，但独立实现"） |
| D4 | 仍要求与 Clip API 尽量兼容；分批不带 p0/p1/p2/p3 分层 | 同 |
| D5 | 验证环境 `.venv36` 为事实标准；WSL 为待解禁复验项，**不伪称通过** | 同 |

---

## 1. 归因总原则

### 1.1 依赖 → 承载库映射（硬规则）

| 依赖特征 | 承载库 | 判据 |
|---|---|---|
| `pyspark` / `pandas_udf` / `DataFrame` / `SparkSession` / `vicspark` | **`vools.pyk`** | 顶层或函数内出现 pyspark import，且语义是 DataFrame/Spark 计算 |
| `psycopg2` / 任务表 / 队列 / relay / 通道 / SFTP / 剪贴板 / 文件同步 | **`vools.rhop`** | 涉及任务投递、状态机、传输、跨进程/跨机 |
| watcher / monitor / observer / 键鼠 / 窗口事件 | **`vools.reactive`** | 响应式监控语义 |
| 纯标准库：文本、日期、压缩协议、SQL DSL、HTTP(urllib)、编解码 | **`vools` core 对应已有模块** | 无上述依赖，优先找已有等价物 |
| `.task` 语法 / enc1 令牌 / Clip 专属格式 | **`vools.clip` 格式层（冻结）** | 仅格式解析与序列化，不再承载通用 API |

### 1.2 复用优先三条铁律

1. **已有即注册**：`pyk`/`rhop`/core 中已有等价 API → 只补公开面注册或薄别名，不新建模块、不复制函数体。
2. **已有即适配**：协议一致但签名不同 → 写 ≤20 行的薄适配层，并登记 `INTENTIONAL_DIFFS`，不重写算法。
3. **确有缺口才新建**：core 无等价物且无 pyspark/PG/监控依赖 → 才在 core 新建模块。

### 1.3 不可越界

- Clip 真源 `D:/work/Clip/Jump` 是活跃生产目录，**全程只读**，mtime 不得变化（`p0_mail_replay.log` 仍在写）。
- 不新增 wheel；不把 `vools-clip` 作为承载库继续扩张。
- 不引入 `requests` / `networkx` 等新硬依赖；如需则进 optional extra 且函数内惰性导入。

---

## 2. 真实基线（逐项核实，状态=代码真实）

### 2.1 子库物理布局

| 子库 | 实际模块根 | 关键模块（实测） |
|---|---|---|
| core | `vools/vools/` | `data/pack.py`、`data/vtext.py`、`db/look_upon.py`、`crypto/core.py`、`datetime/`、`sql/vsql/` |
| pyk | `vools/pyk/vools/pyk/` | `core/df/text/tb/compare/postgre/cond/patch/configs/look_upon/tools/quinn` + **`json_udfs.py`/`tb_meta.py`/`vkit.py`（有文件未注册）** |
| rhop | `vools/rhop/vools/rhop/` | `compress/clipboard/sync_folder/crypto/config/core/requester/executor/transport/` + `task/`（`queue/daemon/sync/heartbeat/store/{pg,sqlite}_store`） |
| reactive | `vools/rx/vools/reactive/` ⚠️ | `core/`（Observable/Subject/150 操作符）、`monitoring/{clipboard,file_watcher,folder_watcher,keyboard,mouse,window}`、`operators/` |
| clip（冻结格式层） | `vools/vools-clip/vools/clip/` | `codec/channel/deploy/task/vault` |

> ⚠️ **纠正旧计划笔误**：rx 命名空间是 `vools.reactive`，不存在 `vools.rx`。

### 2.2 已有等价物（复用证据，均实测存在）

| Clip 模块 | vools 已有对应 | 证据 |
|---|---|---|
| `universal_compress.py` | `rhop/compress.py` + `vools/data/pack.py` | `rhop.compress` 已有 `read_meta/compress_bytes/restore_bytes/compress_file/restore_file/unpack_files/pack_bytes`；`data.pack` 有 `read_meta/pack_bytes` |
| `sql_utils.py` | `vools/data/vtext.py` | `VText.discard_comments`（L432）语义即"去 SQL 注释" |
| `vault.py` | `vools/crypto/core.py`、`vools/clip/vault.py` | 已有加解密底座 |
| `runclip.py` | `rhop/clipboard.py` | 已有 `read_clipboard/write_clipboard`（L107/L123） |
| `deploykit.py` | `rhop/sync_folder.py` | 已有 `sync_folder_once`（L186） |
| `sftp_push/pull.py` | `rhop/transport/` | 已有 `shared/local/online/relay/selector/endpoint` |
| `look_upon.py` | `pyk/look_upon.py` + `vools/db/look_upon.py` | 双后端 LookUpon 已复刻 |
| `json_udfs.py` | `pyk/json_udfs.py` | 文件已存在，缺的是 `_SUBMODULES` 注册 |
| `tb_meta.py` | `pyk/tb_meta.py` | 文件已存在；规则层需核对 |
| `vkit.py` | `pyk/vkit.py` | 文件已存在；日期函数应复用 `vools/datetime/` |
| `pg_bridge.py` | `pyk/postgre.py` | 已有 PG 辅助 |
| `configs.py` | `rhop/config.py` + `pyk/configs.py` | 已有配置层 |
| `tasks_*` / `look_upon_x` / `inject_task` / `vsql_parallel` | `rhop/task/`（`TaskQueue/TaskDaemon/TaskSync/Heartbeat/PgTaskStore`）+ `vools/sql/vsql/parallel.py` | 任务投递/状态/心跳已覆盖；并行执行器已复刻 |
| `vsql.py` / `vsql_runtime.py` | `vools/sql/vsql/` | 已完成复刻（48 公开符号） |
| `vx.py` | `vools/__init__.py` facade | Clip 副本冗余，不搬 |

### 2.3 已识别缺口（补注册，不新建）

- `pyk/__init__.py:63-65` `_SUBMODULES` 缺 `json_udfs` / `tb_meta` / `vkit`，导致 `from vools.pyk import json_udfs` 在 py3.6 拿不到模块。
- `conftest.py:17` `_NAMESPACE_SUBPACKAGES` 缺 `rhop`（`reactive` 已按 namespace 注入，需实测确认）。
- pin 偏差：`pyproject.toml` 的 `vools-pyk==0.1.1` 应随本次发布核对。

---

## 3. 分发矩阵（逐模块归因）

### 3.1 → `vools.pyk`（pyspark 依赖）

| Clip 源 | 依赖 | 落点 | 动作 | 兼容 |
|---|---|---|---|---|
| `common/look_upon.py` | `pyspark.sql` | `pyk/look_upon.py`（已存在） | 核对覆盖，补差异；不新建 | 1:1 |
| `common/json_udfs.py` | `pandas_udf` / pyspark | `pyk/json_udfs.py`（已存在） | 补 `_SUBMODULES` 注册 + 核对导出符号 | 1:1 |
| `common/tb_meta.py` | pyspark / `vicspark` | `pyk/tb_meta.py`（已存在）+ 规则层 | 复用现有；规则层如缺则补 `tb_meta_rules.py` | 1:1 |
| `common/vkit.py` | DataFrame patch | `pyk/vkit.py`（已存在） | 日期函数改调 `vools.datetime`，其余复用 | 差异登记 |
| `common/tprobe.py` | `vicspark` | `pyk/tprobe.py`（新建，仅此无等价物） | 函数内惰性 import；email_table 参数化 | 1:1 |
| `p0/compress_table.py` | spark df 适配 | `pyk/pack_adapters.py`（薄适配） | 协议核心复用 `vools/data/pack.py`；只写 df 读写适配 | 差异登记 |
| `common/tasks_worker.py`（Spark 执行段） | `vicspark` | `pyk` 执行适配 + `rhop` 状态 | 状态机归 rhop，计算归 pyk，按依赖拆分 | 差异登记 |

### 3.2 → `vools.rhop`（PG 任务 / 通道 / 剪贴板 / 同步）

| Clip 源 | 依赖 | 落点 | 动作 | 兼容 |
|---|---|---|---|---|
| `common/tasks_ready.py` | psycopg2 | `rhop/task/` 规则层 | 复用 `TaskQueue/Store`；补 `Ready/tick/is_retryable/split_list` 等纯规则函数 | 1:1 |
| `common/tasks_reaper.py` | psycopg2 | `rhop/task/daemon` | 复用守护基座；`main/parse_args` 不搬 | 1:1 |
| `common/look_upon_x.py` | psycopg2 / JDBC | `rhop/task` 状态机 + `vools/db/look_upon.py` | 优先以现有双后端为落点，补 `LookUponX/PgBackend` 差异 | 差异登记 |
| `common/inject_task.py` | `look_upon_x`/`taskcodec` | `rhop/task` | 投递复用 `TaskQueue` | 1:1 |
| `common/tasks_dag.py` | networkx | `rhop/task` DAG 层 或 core | networkx 进 optional extra；函数内导入；`run/main` 不搬 | 1:1 |
| `common/vsql_parallel.py` | psycopg2 | `vools/sql/vsql/parallel.py`（已完成）+ `rhop/task` | 已复刻；仅核对 TABLE/DSN 协议一致性 | 1:1 |
| `common/pg_bridge.py` | psycopg2 | `pyk/postgre.py`（已存在） | 复用 | 1:1 |
| `common/configs.py` | 配置 | `rhop/config.py`（已存在） | 复用；路径走 `vools/config.py:PATHS` + env | 差异登记 |
| `common/runclip.py` | Win32 clipboard | `rhop/clipboard.py`（已存在） | 复用 `read_clipboard/write_clipboard`，补缺失封装 | 1:1 |
| `common/deploykit.py` | 文件部署 | `rhop/sync_folder.py`（已存在） | 复用 `sync_folder_once`；`.task` 部分归格式层 | 差异登记 |
| `common/sftp_*.py` | paramiko | `rhop/transport/`（已存在） | 复用现有 channel；paramiko 进 optional | 差异登记 |
| `common/superset_trigger.py` | urllib + threading | `rhop/requester.py` / core http | 复用 `Requester`；凭据走 vault；`main` 不搬 | 差异登记 |
| `common/metatask.py` | `taskcodec`/`taskkit` | `rhop/task` 扇出 + clip 格式层 | 扇出逻辑归 rhop，`.task` 编解码归 clip | 差异登记 |

### 3.3 → `vools.reactive`（监控）

| Clip 源 | 落点 | 动作 |
|---|---|---|
| `p0/monitorclip.py`（可复用监控部分） | `vools/reactive/monitoring/clipboard.py` | 复用现有；只补 Clip 侧缺失的触发语义 |
| `vools-clip/channel.py` 的 watch 段 | `vools/reactive/monitoring/` | 已在 reactive 覆盖，clip 侧不扩张 |

### 3.4 → `vools` core（无第三方依赖）

| Clip 源 | 依赖 | 落点 | 动作 | 兼容 |
|---|---|---|---|---|
| `common/sql_utils.py` | 无 | `vools/data/vtext.py` | 暴露函数级别名 `vools.sql_utils.discard_comments`；不复制实现 | 1:1 |
| `common/universal_compress.py` | 纯标准库 | `rhop/compress.py` + `vools/data/pack.py` | **薄适配别名**，保留原 API 名与默认值；不重写算法 | 1:1 |
| `common/vtool.py` | stdlib + 可选 openpyxl/pyarrow/pandas | `vools/data/vtool.py`（core，无等价物） | `read_delimited/read_xlsx/read_parquet/compute_stats`；可选依赖函数内惰性 | 1:1 |
| `common/vault.py` | stdlib 加密 | `vools/crypto/` | 复用已有加解密；不新建第二份 | 1:1 |
| `common/taskcodec.py` | stdlib | `vools/clip/codec.py`（格式层） | 复用，不重写 | 1:1 |
| `common/vsql.py`/`vsql_runtime.py` | 纯标准库 / 注入 | `vools/sql/vsql/` | 已完成；G1/G2/G5 注入点已补齐 | 1:1 |
| `common/ds_workflow.py` | urllib | core http/CLI 模块 | 仅 urllib；URL/token 参数化；`main` 不搬 | 差异登记 |
| `common/vx.py` | vools facade | — | **不搬**（冗余） | — |

### 3.5 → `vools.clip`（冻结格式层，仅保留）

| 保留 | 理由 |
|---|---|
| `vools/clip/task.py` | `.task` 语法是 Clip 专属格式，无 vools 等价物 |
| `vools/clip/codec.py` | enc1 令牌语义，与 `taskcodec.py` 同源 |
| `vault.py` / `channel.py` / `deploy.py` | 逐步退化为对 `crypto` / `rhop.clipboard`+`reactive` / `rhop.sync_folder` 的薄别名，**不再新增 API** |

---

## 4. 兼容与入口收敛

### 4.1 入口注册（最小改动，不动 submodules 语义）

- `vools/__init__.py`：`_lazy_modules` / `_module_names` 注册真正新增的 core 模块（如 `data.vtool`）；`pyk`/`rhop`/`reactive` 仍按 namespace 子包处理，**不进 `__all__`**（护 BUG-1，L701-705）。
- `pyk/__init__.py`：`_SUBMODULES` 补 `json_udfs`/`tb_meta`/`vkit`；**不改 py3.6 `__getattr__` 缺口**（BUG-78，L135-155，补后 import 0.54s→1.28s 且并发测试 4/4 失败）。
- `conftest.py:17`：补 `rhop`；不补 `vools-clip` 作为新承载库。
- 不在 core 为 `pyk`/`rhop` API 做全量再导出；统一入口以 `vools.*` 命名空间自然可达为准。

### 4.2 兼容测试框架

- 新建 `tests/_clip_true_source.py`：`spec_from_file_location` 唯一名加载 Clip 真源；裸 import 经 `sys.modules` 别名映射到 vools 落点；`VOOLS_CLIP_SRC` 可覆盖根目录。
- 新建 `tests/clip_parity/INTENTIONAL_DIFFS` 登记表：签名/默认值差异必须登记并断言命中。
- 逐符号 `inspect.signature` 比对（参数名/顺序/kind/default repr）；行为等价用相同输入比对输出。
- 真 Spark 冒烟：`spark_probe.py` 断言 JDK8 → pyspark 2.4.x → `SparkSession(master='local[1]')` 跑 `select 1`；**失败即 FAIL，不 skip**，仅"未安装"才 skip 并附原始异常文本。

---

## 5. 分阶段实施（每阶段独立可回滚）

| 阶段 | 内容 | 风险 | 门禁 |
|---|---|---|---|
| A | 补注册面：`pyk._SUBMODULES`、`conftest`、`vtools` 入口 | 低 | import 耗时 ≤400ms；`test_concurrent_submissions` 绿 |
| B | core 复用别名：`sql_utils`/`universal_compress`/`vault`/`taskcodec` + 新 `data.vtool` | 中（签名兼容） | 逐符号签名比对 + 行为等价 |
| C | pyk 核对与补差：6 模块（4 已存在 + tprobe + pack_adapters） | 中（Spark） | 真 Spark 冒烟 + quinn 22 API 不回归 |
| D | rhop 核对与补差：`tasks_ready/reaper`、`look_upon_x`、DAG、runclip/deploy | 中（PG 协议） | fake DB-API 测试 + 并行执行器不回归 |
| E | reactive 监控核对 + clip 格式层退化 + 全量门禁 | 低 | 全量 pytest 0 failed |

---

## 6. 测试与验收标准

### 6.1 环境口径（诚实声明）

| 项 | 口径 |
|---|---|
| **事实标准** | `E:/IDEProjects/AI/vools/.venv36/Scripts/python.exe` = 3.6.8 + pyspark 2.4.3 + pytest 6.2.5 |
| 前置 | import pyspark 前必须 `import _spark_env`（`tests/_spark_env.py`：JDK8 / 清 SPARK_HOME / HADOOP_HOME） |
| **WSL** | 当前沙箱拦截、Docker 不可用 → **列为待解禁复验项，不声称通过**；交付代码须保持 py3.6 + pyspark 2.4.3 兼容，WSL 解禁后按同一门禁复跑 |
| 真 Spark | `test_spark_24_real_probe` 必须实证跑通，不得假 skip |

### 6.2 py3.6 语法硬约束

- 禁 f-string / walrus(`:=`) / `dataclasses` / `pathlib.unlink(missing_ok=)`。
- `ast.NamedExpr` 用 `getattr(ast, "NamedExpr", None)` 守卫（真 3.6 无此属性，已踩坑）。
- `tests/_spark_env.py` 测试临时目录清理需清 `PYTHONPATH` 避免 shim 污染。

### 6.3 验收清单

- `.venv36` 全量 pytest 0 failed；`import vools` ≤400ms；`test_concurrent_submissions` 绿。
- `from vools import *` 在 py3.6 不抛异常；`test_pep562_py36_convention.py` 通过。
- 每个复刻符号签名比对通过或差异已登记。
- Clip 真源零改动（mtime 不变）。
- 不新增 wheel；`vools-clip` 公开面未扩张。

---

## 7. 明确不做 / 待裁决

### 7.1 不做

- 不新建 clip 承载子库；不把 pyk/rhop/reactive API 在 core 全量再导出。
- 不搬 p0/p1/p2/p3 平台入口脚本与 main/常驻/守护进程。
- 不改 `pyk/__init__.py` 的 py3.6 缺口（BUG-78 豁免保持）。
- 不修改 `D:/work/Clip/Jump` 任何文件；不引入新硬依赖。

### 7.2 待用户裁决（不阻塞计划本身）

| # | 事项 | 现状 |
|---|---|---|
| 1 | 第四路 backfill 撞车：`06b9eaa` 混入 `parallel.py::export_csv` 与 `runtime.py::_mask_escapes` 两处归属 | 功能无害，需确认归属与是否保留 |
| 2 | A8.2 Clip 生产目录 shim 化三项阻断（日志在写 / p2,p3 部署未知 / full_table 漂移） | 未执行，维持 human_steward 阻断 |
| 3 | Quinn p3 发布流程 | 22 API 已落地、真 py3.6 全绿，发布未执行 |
| 4 | WSL 解禁时点 | 未知；届时按 §6.1 复跑 |

---

## 8. 关键文件清单

**新建**：`tests/_clip_true_source.py`、`tests/spark_probe.py`、`tests/clip_parity/*`、`pyk/vools/pyk/tprobe.py`、`pyk/vools/pyk/pack_adapters.py`、`vools/data/vtool.py`

**修改**：`pyk/vools/pyk/__init__.py`（补 `_SUBMODULES`）、`conftest.py`（补 `rhop`）、`vools/__init__.py`（仅新增 core 模块注册）、`pyproject.toml`（pin 核对）

**只读真源**：`D:/work/Clip/Jump/common/*.py`、`D:/work/Clip/Jump/p0/compress_table.py`
