---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: 9f2a11add43fbf12a546606fb2b962ab_ef959fd0ea8311f1a20652540072b1e8
    ReservedCode1: vg1Z7MFydio7frm4K3ghLyU9DqfS1i518uuE5zd5HTTDr9RLf4KBasH7hcqrO7c3ym95JPqwH8Los8QCjtdaMDIK+qgiptub3+wx4wle/8ax3E6X1ZYg3+0V+5cuZOj5HoSHhQUszkerFTChGQUuIdSyjwZDggL7TERUjVYJk0h0WwoMsm1cgPN1o50=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: 9f2a11add43fbf12a546606fb2b962ab_ef959fd0ea8311f1a20652540072b1e8
    ReservedCode2: vg1Z7MFydio7frm4K3ghLyU9DqfS1i518uuE5zd5HTTDr9RLf4KBasH7hcqrO7c3ym95JPqwH8Los8QCjtdaMDIK+qgiptub3+wx4wle/8ax3E6X1ZYg3+0V+5cuZOj5HoSHhQUszkerFTChGQUuIdSyjwZDggL7TERUjVYJk0h0WwoMsm1cgPN1o50=
---

# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased] - vools 工具链升级（兼容破坏迁移说明）

### 2026-12-15（PLAN_ecosystem_fix_20261215）

- **vools 0.9.2**：extras 由精确 pin 改下限（`vools[actus]` 不再把引擎降级回 0.8.0）
  —— 详见 [`changelog/v0.9.2.md`](changelog/v0.9.2.md) 的 `vools 0.9.2` 段。
- **vools-rx 0.9.1**：键鼠钩子卸载契约修正 + 鼠标回调悬垂（`0xC000041D` /
  访问冲突）根因修复 —— 详见 [`rx/CHANGELOG.md`](rx/CHANGELOG.md) `[0.9.1]`。
- **vools-actus 0.11.3**：`GoRuntime` 补 `GOCACHE`/`GOTMPDIR` 兜底；`TriggerEngine`
  支持 `webhook_port`/`webhook_host`（`port=0` 原样透传，`status` 报实际端口）
  —— 详见 [`actus/CHANGELOG.md`](actus/CHANGELOG.md) 的 R124 段。

### vsql 对 SYNTAX 真源对齐封版（2026-12-03，namespace `vsql-syntax-20261203`，12 叶）

- **语法唯一真源**：`E:/IDEProjects/AI/vsql-mbt/SYNTAX/vsql_syntax.md`（12-03 定稿）；
  本仓文档语法判定一律引 §1–§8 条款号，逐字复制定义行实测为 0。
- **P1 语法面补齐**：`@include` 片段内联 / `@dep` 顶层声明 / `@save` 裸路径与堆叠（§4.6/§4.7，裁决 C）；
  `--@endloop` 弹栈 / `@run` 方言归一 / `@dialect` 码 / 配置发现顺序。
- **P2 双上下文渲染**：未绑定 `${X}` 按 §3 原样透传 + `W_VAR_UNBOUND`；`run_date` 引用绑定；
  Clip 生产 MissingVar 偏差登记 handoff（裁决 A，不代改）。
- **P3 检查码**：SYNTAX §6 的 24 码（12 error + 12 warning）finding 齐；`lint:` severity 经
  `DagGraph` 生产调用链生效。
- **P4 plan 契约换轨**（裁决 B）：产出侧完全重写为 §7 扁平契约
  （`version`/`template`/`vars`/`loops`/`checks`/`statements`/`saves`/`segments`），`version` 恒 1；
  读取侧双轨兼容旧 v1（含 `pg`/`run_file` 旧键归一）；`Job.template` 别名 `source` 供 `run_key` 同源；
  DAG 补 loop 组边（`group`，加性）+ 双轨语义键 `{名}/{名}__N`。
- **P5 门禁与文档**：golden 可解析率 ratchet 65/80 → 72/81、allowlist 16 → 9；project DAG
  301/305/307/315 逐字节对拍；`docs/sql/vsql_grammar_v2.md` / `plan_schema.md` 同步；偏差登记 A/B/C/D。
- **测试**：`vools/tests/sql` 263 旧例 + 95 新增 = **358 passed 0 failed**；
  Python 3.13 与 3.6 双解释器全绿；py3.6 AST 无 f-string/walrus；旧 golden 零回归。
- **报告**：`fist-mbt/reports/2026-12-03-vsql-syntax-truth-report.md`（七段式）、
  `2026-12-03-vsql-syntax-baseline.md`、`2026-12-03-vsql-syntax-deviations.md`。
- 本仓独有能力（四方言/ordinals/parallel/or-create/WITH 直通/saveAsTable/表返回）不回退；
  Runtime 不 import pyspark；冻结资产未碰。

### Oracle 方言子模块 + 专项测试 + 真库校验转 PASS（2026-11-27）

- **新增 `vools/sql/oracle/` 方言子模块**：`OracleDialect` 实现 `Dialect` 抽象全部方法
  （`get_type_mapper` / `create_connection` / `quote_identifier` / `quote_string` /
  `get_builder_class` / `get_paramstyle` / `is_available` / `get_config`）：`paramstyle='named'`、
  标识符双引号（内嵌引号转义为 `""`）、字符串单引号转义；`is_available()` 依次探测
  `oracledb` → `cx_Oracle`，均缺时返回 False（不伪造可用）。`OracleConnection` 同样双驱动兜底，
  `dsn` 缺省按 `host:port/service_name` 拼接。已接入 `vools/sql/__init__.py` 延迟加载与
  `_auto_register_dialect`，`has_dialect('oracle')` 转 True、`list_dialects()` 含 `oracle`。
- **Oracle 类型映射**：Python → SQL：`int`/`Decimal` → `NUMBER`、`float` → `BINARY_DOUBLE`、
  `bool` → `NUMBER(1)`、`str` → `VARCHAR2`、`bytes` → `BLOB`、`date` → `DATE`、`datetime` → `TIMESTAMP`；
  SQL → Python：`NUMBER/NUMERIC/DECIMAL`→`Decimal`、`INTEGER/INT`→`int`、
  `FLOAT/BINARY_FLOAT/BINARY_DOUBLE`→`float`、`VARCHAR2/NVARCHAR2/CHAR/NCHAR/CLOB/NCLOB/LONG`→`str`、
  `BLOB/RAW`→`bytes`、`DATE/TIMESTAMP(+TZ)`→`datetime`（Oracle 的 `DATE` 自带时分秒，不映射为 `date`）。
- **测试（新增 121 例）**：`vools/tests/sql/test_oracle_emitter.py`(18，序数展开语义 +
  `supports` / `supports_table_show` 契约)、`tests/sql/test_oracle_dialect.py`(50，方言层单元)、
  `tests/sql/test_oracle_connection.py`(52，Fake driver/cursor 打桩 + 真库用例)、
  `tests/sql/test_lazy_dialect_attrs.py` 6→7 例（oracle 已声明）。sql 双根合计
  **172 → 293 例，293 passed（0 fail / 0 error / 0 skip）**。
- **Oracle 真库校验由 SKIP 转 PASS**：`.venv36`（Python 3.6.8）安装 `oracledb 1.4.2`
  （thin 模式），连本机 Oracle 23ai Free；`realtime_dialect_check.py oracle`
  → `2 pass, 0 fail, 0 skip`。dsn 缺省依次尝试 `127.0.0.1:1521/FREEPDB1`（23ai Free）→
  `127.0.0.1:1521/XEPDB1`（21c XE），`ORA_DSN` / `ORA_USER` / `ORA_PASSWORD` 仍可覆盖。
- **文档与导出面**：新增 `docs/sql/oracle.md`（连接方式 / 方言配置 / 类型映射表 /
  vsql 发射器能力 / 测试与真库校验命令 / 限制说明），`docs/sql/index.md` 与
  `mkdocs.yml` 导航同步；`vools/sql/__init__.py` 的 `__all__` 与模块 docstring 把
  `oracle` 移入"已实装方言"（`from vools.sql import *` 实测 1.0s 完成，未触发
  BUG-77 的空头名卡死）。
- **SQL 文档四方言齐全（2026-11-27 收尾）**：新增 `docs/sql/postgres.md`（编号 #029，
  体例对齐 `sqlite.md` / `spark.md`，覆盖连接参数校验、`ResultSet`/`Row`、
  类型映射、`PostgresEmitter` 能力契约与真库校验命令）；`docs/sql/index.md`
  子模块表与 `mkdocs.yml` 导航补入 PostgreSQL；修正 `sqlite.md` / `spark.md`
  中指向 `../postgres/index.md` 的失效链接并补齐 Oracle 互链；
  `vools/sql/README.md` 第 28/278/361 行 Oracle「⏳ 计划中」标记已订正。
  `HANDOFF_SUMMARY.md` 顶部加「历史文档」过期声明，标注其 2 FAILED / 17 ERROR
  旧账已全部闭环。

### vsql 序数展开 + insert or create table + 四方言（2026-11-27）

- **`or create table` 字面子句（新增能力，Clip 无此语法）**：
  `insert [into|overwrite] or create table T [partition(...)] <table-returning SQL>`
  先跑尾部 SQL 得到 DataFrame，表不存在则按 schema 建表（`create_only` / `df_ext`
  / Spark 原生 `saveAsTable(limit(0))` 三选一），再动态分区写入；表已存在视为幂等。
  `insert into` → append，`insert overwrite` → overwrite。
- **尾部表返回语句放宽**：insert/create 尾部不再限定 `with|select`，支持
  `show partitions` / `show databases` / `describe` / `values` / `explain`
  （表返回头 `_TABLE_RETURN_HDR`）；`create table ... show databases` 等可直接跑。
- **`group by` / `order by` 数字序数展开（新模块 `vools/sql/vsql/ordinals.py`）**：
  把 `group by 1` / `order by 2 desc` 展开成 SELECT 列表对应项的**表达式本体**。
  关键裁决：`case ... end as xxx` 的别名 `xxx` **不能**代替 1 占位——展开成
  `case ... end`，否则 Oracle 方言拒绝。`1+2` 等算术不误伤；子查询内序数不碰；
  无法可靠解析时原样返回。
- **四方言 emitter**：新增 `OracleEmitter` / `SqliteEmitter`；`emit_statement`
  与所有 emitter 统一在发射前展开序数；`supports_table_show(dialect, feature)`
  做方言能力查询（show partitions/databases 仅 Spark/Hive 声明支持，其余不硬跑）。
- **测试**：新增 `test_vsql_ordinals_dialects.py`（12 例）+ emitter 四方言断言（3 例），
  sql 全套 39 → 75 例；`.venv36` 与 3.13.14 双口径均 `75 passed`。
- **四方言真实连库**（`vools/tests/sql/realtime_dialect_check.py`）：
  PostgreSQL 18.1 PASS（密码 123456 实连）、SQLite3 内存库 PASS、
  Spark 2.4.3 PASS（序数展开 SQL + show databases）；
  **Oracle PASS**——`.venv36` 装 `oracledb 1.4.2` 后连本机 Oracle 23ai Free
  （`127.0.0.1:1521/FREEPDB1`）实跑通过（早前因无驱动/无监听为 SKIP，已在
  「Oracle 方言子模块」条目中闭环）；`ORA_DSN`/`ORA_USER`/`ORA_PASSWORD` 可覆盖重跑。
  Spark 建表落盘：本机已有 `E:/Tools/hadoop/bin/{winutils.exe,hadoop.dll}`，
  需显式设 `-Djava.library.path=<HADOOP_HOME>/bin`（driver/executor），否则报
  `UnsatisfiedLinkError: NativeIO$Windows.access0`；补齐后 `create table ... as +
  序数展开 + saveAsTable` 端到端真实落盘通过（`realtime_spark_e2e.py` PASS）。
- 运行隔离：Spark 需显式设 `PYSPARK_PYTHON` / `PYSPARK_DRIVER_PYTHON` 指向
  `.venv36`，否则 WorkBuddy 3.13 shim 污染 worker 致 `WinError 10038`。

### vsql insert/create 语法面补齐（2026-11-27 Clip 真源 14:18 版）

- **结论**：Clip 真源**没有**字面 `or create table` 关键字；语法是两条独立语句——
  `insert [into|overwrite] [table] T [partition(...)] [with ...] select ...`
  与 `create table [if not exists] T partition(...) as|with ... select ...`。
- **`as` 前缀兼容**：`create table ... partition(...) as select / as with ... select`
  之前掉进 `run_sql` 直接透传（Spark 2.4.3 不接受），现按真源用 `^as\b` 剥离后走
  `create_only + insertInto` 建表写入路径；`asset` 等标识符不被误剥。
- **Spark 2.x 动态分区**：补 `hive.exec.dynamic.partition=true` 与
  `hive.exec.dynamic.partition.mode=nonstrict` 两开关，连同
  `spark.sql.sources.partitionOverwriteMode=dynamic` 按 `old_vals` 全量恢复
  （真源 14:18 版新增，缺两开关会报 strict mode requires at least one static partition column）。
- **测试**：`test_vsql.py` 补 3 例（insert into/overwrite × partition 重排 4 形态、
  create as select 动态分区三开关与恢复、as with CTE + 无回归），36 → 39 例；
  `.venv36` 与 3.13.14 双口径均 `39 passed`。

### clip-api-dispatch 任务树收官（2026-11-27）

- FIST namespace `clip-api-dispatch` **29/29 终态通过**：根 `T0` 已归档，7 父任务 + 21 叶全部「已完成」。
- 7 个 W 级父任务实测 `omega_required=True`（交接文档记为无需复验，属状态漂移），已按任务描述原文补录 `spec_create → spec_review → result_verify → verify` 四步链，29/29 回执 OK，判据未放宽。
- 根 `T0` 因父任务验收自动上卷「待验收」，`execute`/`submit` 被状态门禁拒绝；`verify` + `archive` 通过，交付物 19930 字符（上卷汇总）。如实记录，不伪造执行步骤。
- 终报：`fist-mbt/reports/2026-11-25-clip-api-dispatch-report.md`；第四路 `parser.py` 87 行未提交改动保持冻结；未 push（用户未授权）。

### vsql 真源增量对齐（2026-11-27 Clip 14:18 版）

- **`@var` 日期边界 API**：按 Clip 真源 `D:/work/Clip/Jump/common/vsql_runtime.py`
  （mtime 2026-11-27 14:18）同步 `_to_std_date` / `_day_add` 两个内部函数，
  `Runtime.namespace()` 新增注入 `run_date_std`（`run_date` 的 `yyyy-MM-dd` 形态）
  与 `day_add(dt, n, fmt=None)`（同格式日期加减，供 `@var` 里算边界，免去 SQL 内
  `cast(date_add(to_date(...)))`）。非 `yyyyMMdd` 输入原样返回，None/空串不抛异常。
- **对齐口径**：仅新增，签名与真源逐字一致；`_extra_ns` 与 `ctx` 覆盖顺序不变
  （仍可覆写内置注入）。未改 Clip 真源。
- **测试**：`vools/tests/sql/test_vsql.py` 补 6 例（namespace 注入、双格式加减、
  负数与 fmt、非八位透传、`@var` 端到端、花括号转义共存），30 → 36 例。
- **门禁**：`.venv36`（3.6.8 + pyspark 2.4.3）清 env `36 passed`；3.13.14
  default env `36 passed`；两环境零回归。

### vsql API 对齐缺口补齐（拆解官审查 G1/G2/G3/G5/G6/G7）

- **G1 `Runtime` 规则检查可注入**：`__init__` 末尾新增 `check_rule_fn` /
  `check_inline_fn` 注入点（位置参数兼容不变）。`check_rule` / `check_inline` 优先用注入函数；
  否则按 `vools.pyk.tb_meta → tb_meta` 顺序加载，均缺失时抛明确 `VsqlError`
  （提示装 vools-pyk 或注入函数），不再笼统包成 check 执行异常。
- **G2 create-table spark 兜底**：`__init__` 末尾新增 `spark` 注入点；create-table …
  with 分支取值顺序改为 `df.sparkSession → 注入 spark → vools.vicspark`，
  全无才 `RunRejected`。import 期仍不拉 pyspark（A2.4 保持）。
- **G3 DSN 配置漂移告警**：`parallel.get_dsn()` 保持 env 优先口径；当 `LUX_PG_DSN`
  与 `vault.pg_dsn()` 同时存在且值不同，向 stderr 告警一次（`log_msg`），不改变优先级。
- **G5 emit 回灌幂等透传**：`run_statement` 对 WITH 开头的语句直接透传给 vDF，
  不再走 insert/create 重排；契约写死在 emitter docstring 与 runtime 模块 docstring
  ——「emit 后的 SQL 不得回灌 run_statement，除非是 WITH 开头的幂等形态」。
- **G6 导出层补齐**：`parallel.__all__` 与包 `__all__` 补出 `TASKS` / `DDL_TABLE` /
  `DDL_INDEX` / `DDL_INDEX_NAME` / `RETRY_HINTS` / `log_msg` 与 `parallel_main`
  （指向 `parallel.main`），供 Clip 消费方从包层 import。
- **G7 索引名随表派生**：`DDL_INDEX` 的索引名由 `TASKS` 派生
  （默认表名下仍逐字为 `idx_vic_vsql_tasks_claim`，无协议漂移）。
- 双口径门禁：真 3.6.8 与 3.13.14 的 `test_vsql.py`、sql 全套、vools/tests 全套
  （76 passed）均零回归；`check_modules_doc.py` 文档一致性通过（vsql 公开符号 41→48）。

### `06b9eaa` 归属认领登记（clip-api-dispatch 阶段 F，T0.6.1/6.2/6.3）

- **背景**：commit `06b9eaa`（补齐拆解官审查 API 缺口）因 git 按文件暂存，同文件并入了
  第四路 `vsql-api-sync-backfill` 计划的两处未提交实现：`parallel.py:295` 的
  `TaskQueue.export_csv`（summary/failures 导出）与 `runtime.py` 的 `_mask_escapes`
  花括号转义（`{{ }}` → `\x00LBR\x00`/`\x00RBR\x00` 掩码 + 还原链）。
- **裁决口径（方案 A·就地认领）**：两处实现**保留在主干、产品代码零改动**，本阶段仅补
  测试护体并登记归属，不改产品代码、不碰第四路未提交工作树。
- **T0.6.1（export_csv 护体）**：`vools/tests/sql/test_vsql.py` 补入
  `test_f1_export_csv_summary_failures_and_bom`（等价自第四路 `TestG7ExportCsv`），
  覆盖 summary(state,count)+failures 明细+utf-8-sig BOM+返回失败行数；fake DB-API 无 psycopg2。
- **T0.6.2（花括号转义护体）**：补入 3 例（等价自第四路 `TestG4`），验证 `{{X}}` 保留字面
  花括号、`${X}` 变量替换、与 `$$` 转义共存、端到端 emit_sql 三形态；`runtime.py` 产品代码零改动。
- **门禁**：`.venv36`（3.6.8）清 env 跑 `test_vsql.py`，T0.6.1 后 27 passed、T0.6.2 后
  30 passed，原 26 例零回归；py3.6 语法守卫通过。
- **归属**：两处实现的原始设计/实现归第四路 `vsql-api-sync-backfill` 计划；本阶段仅认领
  「已入主干代码 + 补测试护体」，不主张实现 authorship。第四路工作树
  （`parser.py` 87 行未提交修改、`backfill.py`、两份 backfill 文档、第四路测试文件）收口复核
  mtime/size/sha256 与基线一致，未改动。

工具链升级批次 2 引入以下语义变化，旧调用点需按本节迁移（已获用户授权「允许破坏兼容，旧入口 shim 保留」）：

- **vools.pyk.vkit（T0.3.1）**：`SHARE_DIR` 默认值不再写死 Clip 生产路径，改走
  `vools.pyk.configs.share_dir()`（可用环境变量覆写）；`full_table(tb)` 的默认库不再硬编码
  生产库名，改走 `configs.default_db()`。需要旧行为的调用点请显式设置 `vkit.SHARE_DIR`
  或传 `full_table(tb, db=...)`。`ds` 系列仍为本地实现（`vools.datetime` 无等价函数）。
- **vools.pyk.look_upon（T0.5.4）**：p3 表体系版以 pyk 冻结版为基线，
  保留 `cli_execute` / `jsonb_encode` / `jsonb_decode` / DAG `deps`（含跨表
  `deps_task_tables`）能力；模块级 `add_tasks` 接受 dict 任务与 default_* 参数，
  不再限于 `List[str]`。回灌真源修复：模块级 `run_until_done` 现在无论成功或异常
  均 `close()` JDBC 连接，避免带事务连接泄漏阻塞后续 DDL。`get_replaced_sql` 的
  SQL 文件改由 `PYK_UPON_SQL_FILE` / `configs.upon_sql_file()` 指定，不再硬编码生产路径。
  基于 sqlite3 的 A5.6 链路测试已覆盖 add_tasks → run_until_done → reset_tasks；
  真机 PG（含 `FOR UPDATE SKIP LOCKED` 并发语义）待部署环境验证。
- 精确 API 差异与逐条处置结论见 `fist-mbt/.fist-mbt/tmp/look_upon-diff.md`。

末批（W7/W8/W9）交付与遗留：

- **vools-clip（W9）**：新增独立 sidecar 包 `vools-clip`（namespace `vools/clip/`），
  承载 task/deploy/codec/vault/channel；压缩/base64 复用 `vools.data.pack`。
  `pip install -e vools-clip` 为开发态；部署态 wheel 解压式安装（A9.6，pip list 不变）。
- **依赖声明（W7）**：`vools-pyk` 的 `pandas`/`numpy` 下界放宽到 p3 实际版本
  （>=0.22 / >=1.14），仅 `[spark]` extra；生产安装一律 `--no-deps`。
  作者/邮箱元数据中性化（A7.5：分发 wheel 内无账号字面量）。
- **产物（W7）**：`scripts/smoke.py`（pack/vsql/vkit 冒烟，不依赖 PG）、
  `scripts/check_wheels.py`（A7.1 无 __pycache__ 校验）、`scripts/install_p3.sh`（解压式安装）。
- **文档一致性（W8）**：新增 `docs/MODULES.md`，由 `scripts/check_modules_doc.py`
  与 6 个模块 `__all__` 逐字符号比对（A8.3 通过）。
- **A8.2（Clip 侧 shim 化）本轮未执行**：回灌清单 `fist-mbt/docs/sync-back.md` 与
  8 个候选文件的备份（`D:/work/Clip/Jump/common/_backup_shim_20261124/`，6506 行，可逆）
  已就绪，但**未改写任何 Clip 生产文件**。三项阻断（主理人 2026-11-24 终局裁决）：
  (1) Clip 真源目录在仓库外、无 git/CI 兜底且 `p0_mail_replay.log` 当日仍在写（活跃生产），
  不授权改写；(2) p2/p3 是否已部署 `vools-pyk` 未知，未部署时 re-export 必然 import 失败；
  (3) `vkit.full_table` 默认库从硬编码 `ddsai_biz_nycindy_share_work` 改为 `None`
  属静默行为漂移，不接受。A8.2 升级 human_steward 裁决，理论执行前提为三项阻断全部消除。

**vsql 并行对齐（2026-11-24，Clip `vsql_parallel.py` 真源）**：

- **解析器/IR（W2 增量）**：`@loop NAME(VAR) parallel_work_id="..."` 声明解析对齐真源。
  `parallel_work_id` 三态：`None`（缺省，串行行为完全不变）/ `""`（运行期决定 engine）/
  非空（固定 engine）。仅允许最外层 `@loop`，未知 KV 参数报 `ParseError`。
  `Job` 新增 `parallel_loop()` / `groups(ctx)` / `run_key(ctx)` / `_exec_one()`，
  `run()` 改为复用 `_exec_one()`，保证串行与并行任务执行语义一致（真源同构抽取）。
- **新模块 `vools.sql.vsql.parallel`**：PG 任务表并行执行器——`TaskQueue`
  （建表 / 幂等插入 / `FOR UPDATE SKIP LOCKED` 抢任务 / 完成与重试 / 过期回收 /
  汇总与重置）、60s 独立连接心跳、资源类错误重试白名单、`run_parallel` 主循环、
  `run/tasks/reset` CLI（`python -m vools.sql.vsql.parallel`）。
  **vools 化差异**：psycopg2 改为可选导入（缺失只影响建 `TaskQueue`，不影响 import
  全链）；DSN 可注入（`TaskQueue(dsn=...) > LUX_PG_DSN > vools.clip.vault`，不硬依赖
  vault）；表名可用 `LUX_VSQL_TASK_TABLE` 覆盖（默认 `vic_vsql_tasks`，与真源协议兼容）。
- **plan.json schema v1 追加两个可选字段**：顶层 `source`（模板原文，`run_key` 需要）与
  `loop.parallel_work_id`。按 schema 兼容规则仅追加、读取缺字段时回退串行/空串，
  旧 plan 仍可装载；`MOONBIT` 侧读取方忽略未知字段即可。
- **验证**：`vools/tests/sql/test_vsql.py` 从 11 → 18 例（新增并行 KV 三态、白名单、
  groups/run_key、plan round-trip、重试分类、`TaskQueue` fake DB-API 全链、
  `run_parallel` 端到端）；py3.6 守卫扩展到 `plan.py`/`parallel.py`。
  真 3.6.8 与 3.13.14 各 18 passed；sql 全套 39 passed；全仓 68 passed，零回归。

### Clip API 分发阶段 D（rhop 核对补差，T0.4.1/4.2/4.3）

真源（只读对照）`D:/work/Clip/Jump/common/{tasks_ready,tasks_reaper,look_upon_x,tasks_dag,runclip,deploykit,sftp_*}.py`。

- **新增 `vools.rhop.task.ready_rules`**（T0.4.1）：工作流批次编排纯规则层——
  `ACTIVE` / `RETRYABLE_HINTS` 常量、`is_retryable` / `last_line` / `split_list` /
  `skip_reason` / `shift_date` / `is_month_end` / `yesterday_str` / `weekday_of` /
  `today_str`、状态推进 `tick`（纯 DB-API）、告警组装 `alert_blocked`、头节点
  `Ready`（`main` 不搬）；`default_dsn` 走 `LUX_PG_DSN` > vault > configs 惰性回退。
  psycopg2 全程惰性导入，import 模块不崩。
- **新增 `vools.rhop.task.dag_tools`**（T0.4.2）：工作流依赖图谱工具——
  `mark` / `edge_label` / `resolve_run_id` / `build_graph`（tpl|runner 双数据源）/
  `layer_map` / `why_text` / `render_ascii` / `render_mermaid` / `render_dot` /
  `render_json` / `write_share`；networkx 全部函数内惰性导入；`run` / `main` 不搬。
  `pyproject.toml` 新增 `dag = ["networkx>=2.5,<3"]` optional extra。
- **`vools.db.look_upon` 差异收口**（T0.4.2）：补真源配置区 `PG_KWARGS` 符号与
  `default_backend` 分支（默认空，零行为变化）；逐符号 `inspect.signature` 比对
  `LookUponX` / `PgBackend` / `JdbcBackend` 全公开方法通过（落点仅追加尾部可选参数）。
- **复用面核对**（T0.4.3）：`runclip.clip_get/clip_set` → `rhop.clipboard.read_clipboard/
  write_clipboard` 已覆盖（CLI 运行面不搬）；`deploykit` 文件同步面 →
  `rhop.sync_folder.sync_folder_once` 已覆盖（.task 任务生成面归 clip 格式层，不造第二份）；
  `sftp_push/pull` → `rhop.transport.online.SftpChannel`（put/get/available/close）
  已覆盖（rhop-A.json 配置驱动脚本属运行面不搬）。
- **INTENTIONAL_DIFFS 登记**：`default_dsn` 优先级（steward 指定 LUX_PG_DSN 优先，
  真源为 vault 优先）与 `alert_blocked` 发送段（`vools.pyk.pack.mail_bytes` 存在才调用，
  回退落盘临时 JSON，不复刻 compress_pack 写表），见 `ready_rules.INTENTIONAL_DIFFS`。
- **测试**：`rhop/tests/` 新增 `test_ready_rules.py`（36）、`test_dag_tools.py`（26）、
  `test_look_upon_x_diffs.py`（6）、`test_reuse_surface.py`（8）共 76 例全绿
  （`.venv36` py3.6.8，fake conn / fake Ready / fake factory，无真 PG）；
  `vools/tests/sql/` 51 例并行执行器零回归（该目录零修改）。

## [0.7.9] - 2026-10-13

发出去的三个包：`vools 0.7.9`、`vools-bridges 0.7.9`、`vools-actus 0.7.9`。

**这一版的主题是"把 09-27 之后写的东西真正发出去"。** 0.7.8 发布于 09-27，
而 Actus 侧 docs/41（内置化 / 零散化 / 分发）与 `vools.security.otp` 是
10-11 / 10-12 才写的 —— 它们**从未进过任何已发布的 wheel**。本地源码与 PyPI 上的
0.7.8 内容并不相同，所以必须靠版本号区分，而不是覆盖 0.7.8。

### ✨ 新增（Actus 引擎侧 / docs/41）

- **`vools.actus.sigma`** — sigma-Law 规约引擎（17 条 Iron Laws / verify /
  spec JSON / spec2judge / bootstrap）。仅标准库，与上游三端验证器的 Python 端对齐。
- **`vools.actus.scattered`** — 零散动作：任意路径 `.actus.md` / `.actus/` 即插即用。
  默认 private + audit；路径逃逸 / 成环 / 缺入口结构化报错；核心依赖注入白名单 +
  `project.actus.toml` 显式声明。TOML 解析为三级兜底
  （`tomllib` → `tomli` → 内置最小子集），三级各自实测可用。
- **`vools.actus.repo` / `vools.actus.publisher`** — `.actus` 开发仓检索 / 安装 / 更新，
  以及发布三途径 + 三重门（sigma / Omega 语料 / actus 契约）。
- **`vools.bridge.md.runner` 新增 `known_languages()` / `is_routable()` /
  `reset_known_languages()`** —— 语言可路由性的**单一真源**，供 actus 侧
  `validate.check_block_languages()`（docs/03 §6.5）复用，避免两处各持一份语言清单。
  `known_languages()` 按进程缓存：不缓存时其首次构造要付编译器探测
  （含 `rustc --version` 子进程）的账，会让 `build_index` 从 6.9s 涨到 19.8s。
- **`vools.actus.cost.alert_budget_if_over()`** — 预算告警最小版（docs/31 阶段 4），
  超支经 notify 模块告警；告警通道失败不影响预算判定。
- **`vools.actus.scaffold.ENTRY_DRIVER` + `_with_entry_driver()`** — 骨架生成时把
  模块级入口驱动插进最后一个 python 块的闭栏**之前**（docs/38 §1）。
- **`vools.security.otp`** 随本版首次进入 `vools` 主包。

### 🐛 修复（Actus 引擎侧 / docs/41）

- **`scaffold` 生成的骨架不是合法动作** —— `_INLINE_PYTHON_TEMPLATE` 还是
  `.format()` 时代的写法（JSON 里全写 `{{ }}`），但渲染走 `.replace()`，
  于是 `{{` 原样留在产物里：cfg 块不是合法 JSON；python 块
  `{{"status": "ok"}}` 是"含 dict 的 set"，执行期 `TypeError: unhashable type`。
  同时把入口驱动补上（原先只有 `if __name__ == "__main__":`，而 md 引擎以
  `__name__='__md_block__'` 执行块 ⇒ 动作"每次都成功但 data 恒为 null"）。
  新增 `tests/actus/test_scaffold.py` 5 条回归（反证：改回双括号会有 2 条转红）。
- **`health.check_vault()` 在纯 vools 安装下永远误报** —— 它只写
  `from actuscore.vault import Vault`，而 `actuscore` 是 **Actus 仓的顶层包名**，
  vools 独立安装时不存在，于是这条健康检查恒返回 warn。改为先试
  `actuscore.vault`（从 Actus 仓调用时那才是 CLI/MCP 跑的那份），
  再退回 `vools.actus.vault`。新增 `tests/actus/test_health_fallback.py` 2 条。
- **`vools.actus.cost` 缺 `alert_budget_if_over`** —— Actus 侧 `test_cost.py`
  有 4 条断言它，vools 侧却没有这个函数（P1 回灌遗漏）。

### 📌 依赖下限（本次必须同批发布）

- `vools-actus 0.7.9` 的 `dependencies` 把 `vools-bridges` 下限从 `>=0.7.7`
  抬到 **`>=0.7.9`**：`validate` 走 `is_routable`，而实测**已发布的 0.7.8 wheel 里
  没有这个符号**（装 0.7.8 后 `from vools.bridge.md.runner import is_routable`
  直接 ImportError）。钉 0.7.7 / 0.7.8 会解析出"装得上但校验一跑就炸"的组合。
- 根 `pyproject.toml` 的 extras 是**精确 pin**，`bridges` / `bridge-md` / `actus` /
  `all` 四处从 `==0.7.7` / `==0.7.8` 一并抬到 `==0.7.9`。

### ✨ 新增（桥接层：编译器位置单一真源 + Pentad）

- **`bridges/vools/bridge/configs.py` 成为编译器位置的单一真源** — 新增
  `ToolchainSpec` + `DEFAULT_SPECS`，用「环境变量名 + 相对工程根的 glob 模板」声明每种语言
  在哪找工具链，模块内不再包含任何用户机器绝对路径。新增运行时层
  `overrides / project_roots / discovered` 与用户 JSON（默认 `~/.vools/bridge_config.json`，
  可用 `VOOLS_BRIDGE_CONFIG` 覆盖），只在本机生成、**不进仓库、不发布**。
  探针发现后把结果回写该 JSON（`probe.save_probe_result`），跨进程可复现。
- **新增 Pentad 桥接** `bridges/vools/bridge/pentad/` — `PentadBridge` / `@pentad` /
  `compile_and_run`，经 `p5c run -q` 解释执行；参数以 `let argN = <literal>` 绑定注入。
- **`bridge/manager.py` 注册 tnr / lz / zi / pentad** — `compiler_paths` 注册时由
  `configs.resolve_compiler()` 解析；`_check_status` 未命中时回退 configs，运行期可变。

### 🐛 修复

- **Tnr 中文乱码** — `text=True` 让 `subprocess` 用系统 locale（Windows 为 GBK）解码
  Tnr/Pentad 的 UTF-8 stdout，中文变成 `浣犲ソ`。改为去掉 `text`，stdout/stderr 显式
  `.decode('utf-8', errors='replace')`。
- **LZ rustc E0432** — 转译后编译缺 `--extern lz_builtins`；命中
  `configs.resolve_aux('lz','lz_builtins_rlib')` 时追加 `--extern` 与 `-L dependency=<deps>`。
- **`configs.clear_runtime()` 未复位惰性加载标志** — 之前只清三个运行时字典，
  `_USER_CONFIG_LOADED` / `_AUTO_DISCOVERED` 仍为 True，清完状态后下一次
  `resolve_compiler` 不会重新加载用户 JSON / 重新扫描工程根，导致依赖工具链解析的桥接
  在共享进程里失效。现一并复位。
- **桥接模块独立调用时工具链不可见** — `resolve_compiler` / `resolve_aux` 开头
  `_ensure_user_state()` 懒加载用户 JSON 并按需 `discover_project_roots()`。

### 📦 位置不再硬编码

- 删除 `tnr/compiler.py` 的 `_TNR_PROJECT_CANDIDATES`、`lz/compiler.py` 的
  `_LZ_PROJECT_CANDIDATES`、`zi/compiler.py` 的 `_ZHI_SRC` 常量，全部改走 configs。
- `grep -R IDEProjects bridges/vools/bridge --include=*.py` 现返回空；README/docstring
  里的历史示例说明一并改写。

### ✅ 验证

- 新增 `tests/test_configs.py`（单一真源 / 不硬编码 / 用户 JSON 往返 /
  override / project_root / discovered / register_spec）与
  `tests/test_pentad_bridge.py`（工具链探测 / 执行 / 参数注入 / 装饰器）。
- 相关套件 `test_configs + test_pentad_bridge + test_tnr_bridge + test_lz_bridge +
  test_zi_bridge + test_probe_manager` = **61 passed / 0 failed**。

### 📦 vools-pyk 拆包（pyk 独立分发）

- **`vools/pyk/` 整目录从核心库迁出**，成为独立分发包 **`vools-pyk`**（仓库子目录 `pyk/`，
  命名空间包 `vools/pyk/`，安装后并入 `vools` 命名空间）。核心库 `vools` 不再携带
  pyspark / PostgreSQL 重依赖，安装体积与导入纯度都下降。
- **安装入口改写**：`pip install "vools[pyk]"`（自动拉 `vools-pyk` + `pyspark` +
  `pandas` + `numpy`）或 `pip install vools-pyk`；旧的 `vools[spark]` 仍保留为「只拿
  pyspark 运行时」的兼容指令。
- **`vools.__init__` 的惰性导入提示改写**：`vools.pyk` / `vools.vicspark` 缺失时，报错
  信息从「请装 `vools[spark]` / pyspark」改为「请装 `vools[pyk]` / `vools-pyk`」。
- **删除核心库测试**：`tests/test_pyk.py` 与 `tests/data/test_pyk_heavy_align.py`
  随包迁出（对应用例移到 `pyk/tests/`）；`tests/decorators/__persist__/*.json` 因
  cache 签名变化刷新。
- **pyproject extras 对齐**：新增 `pyk = ["vools-pyk==0.1.1"]`，并加入 `[all]`；
  `[all]` 内的 `vools-pyk==0.1.1` 一并补齐。
- `pyk/` 子包自带 `pyproject.toml`（`vools-pyk 0.1.1`）、`README.md`、`docs/`
  （`CHANGELOG` / `LOOKUPON` / `MODULES`），与核心库解耦，可独立发布与回归。

### ✅ 验证

- `vools` 核心库 `vools.pyk` 在**未装 `vools-pyk`** 时正确抛 `AttributeError`；
  装回 `vools-pyk` 后 `import vools.pyk` 正常解析（命名空间合并无冲突）。
- 核心库测试拓扑在移除 `tests/test_pyk*` 后全绿（见 `docs/appendix/benchmark.md`
  与 `tests/` 运行记录）；`pyk/tests/test_pyk.py` 在 `vools-pyk` 包内独立运行。

## [0.7.8] - 2026-09-27

发出去的三个包：`vools 0.7.8`、`vools-bridges 0.7.7`、`vools-actus 0.7.8`
（**`vools-actus` 是该发行名的第一次发布**，此前 PyPI 上 404）。

### 🐛 修复

- **`vools` 0.7.7 的 wheel 在 py3.11 上编译不过** — `md/advanced.py` 用了 py3.12 才允许的嵌套同引号
  f-string。提版到 0.7.8 的直接原因（实测：0.7.7 wheel 在 3.11 上 `compile()` → SyntaxError，0.7.8 → OK）
- **`vools-bridges` 0.7.6 缺 `_build_prelude_env`** — `actus/mdtest.py` 模块级直取该符号，按旧下限
  装出来一 import 就炸；随 0.7.7 发出，`vools-actus` 的硬依赖下限同步抬到 `>=0.7.7`
- **`vools/actus` 三个入口模块 AttributeError** — `cli.py` / `mcp_server.py` / `panel.py` 按
  `actuscore.build_index()` 调用，但包命名空间没转 indexer 那个符号；改为直取子模块
- **`bridges/md/webview2.py` 内嵌脚本** — 宿主分支 `f"…: {{e}}"` 把异常消息打成字面量；
  SDK 与 pywebview 双缺失时 `sys.exit(1)` 连带杀掉宿主，改为回退默认浏览器。
  注意模板内的 `{{x}}` 是**刻意双写**（渲染成 `{x}` 交给生成的脚本插值），不是转义 bug
- **`vools-actus` wheel 里没有 License 元数据** — `actus/pyproject.toml` 声明了 `license = { file }`
  而 `actus/LICENSE` 不存在；补根 LICENSE 的逐字节副本（三份 git blob 同号），不改授权意图

### 📦 打包

- **`vools-actus` 版本元数据** — 此前写死 0.7.0 又另写 `[tool.setuptools.dynamic]`，而 `[project]`
  没有 `dynamic = ["version"]`、包里也没 `__version__` ⇒ setuptools 静默忽略 dynamic 段。
  现在用静态版本，与主包对齐到 0.7.8
- **三处装不出来的 extras pin** — `[actus]` 钉从未发布过的 `vools-actus==0.7.0`、
  `[bridge-md]` 与 `[all]` 钉从未存在过的 `vools-bridge-md==0.5.0`（`vools.bridge.md` 实际由
  vools-bridges 分发）。实测 `pip install --dry-run "vools[actus]==0.7.8"` 与 `vools[all]==0.7.8`
  均可解析；已发布的 0.7.7 METADATA 里根本没有这两个 extra，所以 0.7.8 是首次对外提供

### ✅ 验证

- `tests/actus` + `tests/md` + 新增的 `tests/test_webview2_template_callsite.py`
  = **287 passed / 0 failed**（QClaw CPython 3.11，五根 PYTHONPATH 的产品导入拓扑）
- 下游 Actus 全量套件在"兄弟源码 / 本地 wheel / 从 PyPI 装"三种装法下各跑一次，
  均 **1586 passed / 0 skipped / 0 failed**；细则 `Actus/CHANGELOG.md` 的 `[pypi-release-20260927]`

## [0.7.7] - 2026-09-15

### 🆕 新特性

- **`.actus.schema.md` 动作格式规范** — 定义硬性约定格式规范（ACTUS_SCHEMA_SPEC.md），替代 JSON 配置
- **双格式兼容** — 同时支持旧格式（`#!cfg JSON`）和新格式（`.actus.schema.md` YAML front-matter）
- **新增 md 子库测试** — 6 个测试文件覆盖 parser/generator/html/utils/advanced/ecosystem 全模块
- **新增 actus 测试** — 10 个测试文件覆盖 model/trust/eventbus/vault/security/dependency/registry/sandbox/workflow/executor
- **新增 sql 测试** — 4 个测试文件覆盖 builder/types/sqlite_dialect/dialect_registry
- **新增 serialize 测试** — 6 个测试文件覆盖 core/backends/sentinel/type_registry/context/config
- **新增 concurrent 测试** — 8 个测试文件覆盖 futures/queues/threading_mod/delegates/multiprocessing_mod

### 🐛 修复

- **修复 `md/generator.py` 有序列表生成** — `item.index` 不存在属性错误，改为 `enumerate` 计数
- **修复 `md/parser.py` 标签提取** — 支持 `# tag: xxx` 新格式标签解析
- **修复 `md/parser.py` 代码块指令分离** — 正确分离 fence 指令与块内 `#!` 指令

### 🔧 项目整理

- **统一 `__all__` 导出** — 为全库 60 个缺少 `__all__` 的文件补充了标准导出声明
- **修复 57 处 `__all__` 语法错误** — 将 `__all__ = [...)` 修正为 `__all__ = [...]`
- **去除 2 处 BOM 头** — `sys/compile_cmd.py` 和 `sql/spark/scala_bridge.py` 的 UTF-8 BOM 导致编译失败
- **修复 `scaffold.py` 无效转义序列** — docstring 中的 `\.` 改为 raw string
- **清理 `actus/__init__.py` `__all__`** — 将 21 行中文注释从列表中移出，改为分组变量聚合
- **补全 2 个子包 README** — `actus/README.md` 和 `concurrent/README.md`
- **修正 README 中 bridge/ 描述** — 明确 bridge 已拆分为独立分发包 `vools-bridges`
- **CHANGELOG 与版本号同步** — 补齐 0.7.2~0.7.6 记录

## [0.7.6] - 2026-09-12

### 🐛 修复

- **修复 bridge 懒加载递归** — `importlib` 导入时避免循环依赖
- **新增 md bridge loader** — 支持 Markdown 文件中的桥接加载

## [0.7.5] - 2026-09-10

### 🐛 修复

- **修复 bridge 标志和 xl DLL** — 所有 bridge 导入改为懒加载，跟踪 libxl.dll

## [0.7.4] - 2026-09-09

### 🔧 打包

- **跟踪 vools/config.py** — 确保打包时包含必需模块

## [0.7.3] - 2026-09-08

### 🔧 发布

- **API 修复** — 移除死导出（smart_partial/shotcutEx/asyncify/log_calls）

## [0.7.2] - 2026-09-06

### 🔧 架构

- **拆分子包** — bridge/reactive 拆分为独立分发包
- **修复测试** — 适配子包拆分后的测试结构
- **验证 API** — 确保拆分后 API 兼容

## [0.7.1] - 2026-07-29

### 🐛 修复

#### `flex_pos` 在 Python 3.6 / Spark / eval 环境中无法获取源码

- 新增 `_get_source` 辅助函数，在 `inspect.getsource` 失败时 fallback 直接读取物理源文件
- 支持通过 `co_filename` 和 `linecache` 获取动态执行环境中的源码
- 保留原有行为，所有 67 个 flex_pos 测试继续通过

## [0.7.0] - 2026-07-29

### ✨ 新增功能

#### `flex_pos` 灵活占位符装饰器

- 新增 `vools.decorators.flex_pos` 装饰器，支持 `_` 表达式占位符自动转 lambda
- 支持 `_` / `__` 作为函数签名中的可变参数标记（分别转换为 `*args` / `**kwargs`）
- 支持装饰类和嵌套装饰器
- Python 3.6+ 兼容，仅使用标准库

### 🔧 项目整理

- 测试文件归位：`tests_flex_pos/test_flex_pos.py` → `tests/decorators/test_flex_pos.py`
- 清理根目录和 `voxc/voxc-rs/` 下大量构建日志、临时文件和构建产物目录
- 更新 `.gitignore`，排除虚拟环境、Rust 缓存和编译产物

### 🧪 测试

- 新增 `TestHighPressure` 高压测试类
- Python 3.6.8 和 Python 3.10.11 双环境通过

## [0.4.4] - 2026-07-02

### 🐛 兼容性修复

- **修复 attrs 旧版本兼容性问题** - `dataclass_compat` 模块兼容 attrs 17.4.0 等旧版本
  - 问题：`TypeError: attrib() got an unexpected keyword argument 'factory'`
  - 原因：attrs 19.2 以下版本不支持 `factory=` 关键字参数
  - 修复：
    1. 新增 `_detect_attr_capabilities()` 自动检测 attrs 版本支持的特性
    2. 旧版本 attrs 使用 `attr.Factory(callable)` 替代 `factory=` 参数
    3. 同时兼容 `auto_attribs` 和 `frozen` 参数在旧版本中的缺失

## [0.4.3] - 2026-06-29

### 🐛 紧急修复

- **修复 dll32 模块返回 None 的问题** - wheel 包中缺少 DLL 文件和 32 位 Python 运行时
  - 问题：`vb6plus.base64_encode_utf8('Hello')` 返回 None
  - 原因：`pyproject.toml` 配置错误，setuptools 把 `_python32/Lib/site-packages/` 当作 Python 子包发现，导致 DLL 和核心运行时文件未正确打包
  - 修复：
    1. 在 `packages.find` 中排除 `vools.dll32._python32` 和 `vools.dll32._dlls` 子包
    2. 在 `package-data` 中精确指定需要打包的 DLL 和 32 位 Python 运行时文件
    3. wheel 包大小从 63MB 精简到 19MB（仅包含必要的运行时文件）

- **修复 xl 模块无法导入** - wheel 包中缺少 `libxl.dll`
  - 添加 `xl/_dlls/*.dll` 到 `package-data` 配置

## [0.4.2] - 2026-06-29

**已撤回（yanked）** - 存在 wheel 打包问题，dll32 和 xl 模块无法正常工作

## [0.4.1] - 2026-06-28

- 未发布（存在 wheel 打包问题）

## [0.4.0] - 2026-06-28

### ✨ 新增功能

#### Table / QAX 数据集重写（重大更新）

- **Row 类重写** - 继承 `Seq` 并使用 `@rself` 装饰器，支持行级链式操作（map/filter/where/select/take/skip 等）
- **Column 类重写** - 继承 `Seq` 并使用 `@rself` 装饰器，支持列级链式操作，保留 sum/avg/min/max/count/distinct 等聚合方法
- **Table 类重写** - 继承 `Seq` 并使用 `@rself` 装饰器，复用 Seq 的 20+ 链式操作方法，所有原有 API 完全向后兼容
- **四种迭代方式** - `iter_rows()` / `iter_cols()` / `iter_cells_row_major()` / `iter_cells_col_major()`，支持按行、按列、先行后列、先列后行四种遍历视角
- **Qax 类（新增）** - 继承 `Table` 并使用 `@rself` 装饰器，提供 **60+ SqlCel QAX 风格 API**（PascalCase 命名）
  - 创建类：`QAX()`, `ArrayToQax()`, `FileToQax()`, `ExcelToQAX()`
  - 信息类：`QAXRows()`, `QAXCols()`, `QAXColNames()`, `QAXName()`, `SetQaxName()`
  - 访问类：`GetCell()`, `GetCell2()`, `GetRow()`, `GetCol()`, `GetCols()`
  - 修改类：`SetCell()`, `SetCell2()`, `DelRow()`, `DelCol()`, `NewRow()`, `AddCol()`, `InsertRow()`, `InsertCol()`
  - 数据操作：`QAXSelect()`, `QAXSort()`, `QAXDistinct()`, `QAXFilter()`, `QAXTop()`
  - 聚合类：`QAXSum()`, `QAXAvg()`, `QAXCount()`, `QAXMax()`, `QAXMin()`, `QaxGroup()`, `QAXCompute()`
  - 连接合并：`QaxJoin()`, `QAXMerge()`
  - 更新类：`QAXUpdate()`, `QAXReplace()`, `QAXClear()`
  - 字符串类：`QAXSubstr()`, `QAXSplit()`, `QAXConcat()`
  - 转换类：`QAXToArray()`, `QAXToFile()`, `showQax()`, `QAXToDictList()`
  - 列操作：`QAXColToDate()`, `QAXColToNum()`, `QAXColToStr()`, `SetColName()`, `SetOrdinal()`
- **`__from_parent__` 机制** - 所有子类（Row/Column/Table/Qax）实现类型自动转换，Seq 操作结果自动转回正确的子类类型

#### FreeBASIC 编译器集成

- **内置 FreeBASIC 编译器** - 开箱即用的 32/64 位 FreeBASIC 编译器（`compiler/` 目录），无需手动安装
- **9 个第三方 DLL 库** - 内置 SQLite3、libmysql、Cairo、SDL3(+image/mixer/ttf)、Scintilla、mCtrl 等常用库到 `libs/win64/` 目录
- **loader 扩展 API** - `get_fb_lib()`, `list_fb_libs()`, `FbLibraryLoader` 类等
- **Python 端 SQLite3 shim** - `freebasic.is_sqlite3_available()`, `freebasic.connect()` 等
- **.bas 封装模块**（`modules/`） - 三个简化封装层（`sqlite3_wrapper`, `cairo_wrapper`, `sdl3_wrapper`），统一以 `fb_` 前缀命名
- **编译参数注入** - `compile_and_run` 新增 `extra_includes` / `inc_paths` / `lib_paths` 参数
- **运行时 DLL 依赖解析** - 通过 `os.add_dll_directory` 自动解决第三方 DLL 的传递依赖

### 🔧 架构优化

- **统一继承体系** - Row/Column/Table/Qax 全部基于 Seq + @rself 架构，减少重复代码，提升可维护性
- **双向引用保持** - Row 和 Column 始终持有所属 Table 的引用，支持数据同步修改
- **向后兼容保证** - Table 所有公开 API 签名不变，现有代码零迁移成本

### 🐛 修复

- 修复 fbc 链接器在缺少 .a 导入库时的失败问题（已为所有内置 DLL 预生成 `lib<name>.a`）
- 修复 xl 测试文件路径设置问题，确保使用本地开发版本而非已安装版本

### 🔧 项目优化与清理 (v0.4.0 附带)

#### 测试组织规范化

- **调整 pytest 配置** - 默认运行 functional、decorators、data、curried、oop、core、serialize、task、datetime、utils、reactive 等核心测试
- **新增 `scripts/` 目录** - 存放调试、对比、探索等辅助脚本
- **新增 `docs/` 目录** - 存放技术文档和分析报告
- **清理 `tests/misc/`** - 将调试脚本移到 scripts/，文档移到 docs/
- **清理 `py36_test/`** - 删除重复测试文件

#### 架构一致性

- **统一缓存装饰器实现** - `vools/cache/` 为唯一官方实现，`decorators/cache.py` 改为 re-export + deprecated 警告
- **迁移生产代码测试** - `vools/data/test_qax.py` 迁移到 `tests/data/`
- **xl 测试标准化** - 33 个标准 pytest 测试

#### 代码质量提升

- **清理生产代码测试块** - 清理 19 个模块中的 `if __name__ == "__main__":` 测试/调试代码
- **移除冗余 sys.path.insert** - 88 个测试文件移除冗余路径设置
- **修复硬编码路径** - 17 处用户特定路径改为 `os.path.expanduser('~')`
- **消除 import 副作用** - `import vools` 不再产生任何输出

#### 文档完善

- **更新 data/README.md** - 添加 Row、Column、Qax 类的完整 API 文档

### 🔄 依赖变更

- **废弃 `vools.decorators.cache`** - 该模块改为 re-export，导入时会发出 DeprecationWarning，建议迁移到 `vools.cache`

### ✅ 测试

- **1000+ 核心测试** 默认运行，全部通过
- **向后兼容** - 公共 API 完全不变

## [0.3.0] - 2026-06-25

### ✨ 新增功能

- **编译器自动发现辅助包** - 新增 `vools.bridge` 子包的自动发现功能
  - 支持 27 种编程语言编译器/解释器自动探测
  - 多源路径发现：系统 PATH、常见安装路径、Windows 注册表
  - WSL 环境编译器自动发现（支持所有 WSL 发行版）
  - 通配符路径展开（如 `C:\Program Files\Java\jdk*\bin`）
  - 一键发现并配置：`discover_all()` / `auto_discover()`
  - 格式化发现报告：`get_discovery_report()`
  - 配置持久化：保存/加载编译器配置到 JSON 文件

### 🔧 核心模块

#### `vools.bridge.probe` - 编译器探测模块
- `probe_environment()` - 探测当前环境所有支持的编译器
- `probe_with_extra_paths()` - 带额外路径的探测
- `probe_all_wsl()` / `probe_wsl()` - WSL 环境探测
- `search_windows_registry()` - Windows 注册表搜索
- `expand_wildcard_paths()` - 通配符路径展开
- `list_wsl_distributions()` - 列出所有 WSL 发行版
- `print_report()` - 生成格式化报告
- `get_available_languages()` - 获取可用语言列表

#### `vools.bridge.manager` - 配置管理模块
- `BridgeManager.auto_discover()` - 自动发现并配置编译器
- `BridgeManager.save_config()` / `load_config()` - 配置持久化
- `BridgeManager.register()` / `unregister()` - 语言配置注册
- `BridgeManager.get_status()` / `is_available()` - 状态查询
- `BridgeManager.clear_cache()` - 清除缓存
- `LanguageCompilerHelper` - 语言编译器辅助类

#### `vools.bridge.auto_discovery` - 一键发现入口
- `discover_all()` - 发现本机和 WSL 所有编译器
- `discover_local()` - 仅发现本机编译器
- `discover_wsl()` - 仅发现 WSL 编译器
- `get_discovery_report()` - 获取格式化发现报告
- `configure_from_discovery()` - 从探测结果配置管理器

### 🐛 修复与优化

- 修复 Windows 环境下 `which` 命令缺失问题（改用 `shutil.which`）
- 修复 WSL 子进程输出编码问题（支持 UTF-8/GBK/Latin-1 多编码容错）
- 修复通配符路径未实际展开的问题
- 增强跨平台兼容性（Windows / Linux / WSL）

### 📝 支持的语言

Python, Nim, C, C++, C#, Java, Kotlin, Scala, Go, Rust, Ruby, PHP, Perl, Lua, Julia, R, Dart, Swift, Zig, TypeScript, JavaScript, Mojo, MoonBit, FreeBASIC, VBScript, PowerShell, Shell, 苍颉 (Cangjie)

### ✅ 测试

- 新增 35+ 个综合测试用例
- 覆盖 probe / manager / auto_discovery 三个模块
- 集成测试：发现 → 配置 → 保存 → 加载 完整流程
- Python 3.10 / 3.13 双版本验证通过
- Windows / WSL (Linux) 双平台验证通过
*（内容由AI生成，仅供参考）*
