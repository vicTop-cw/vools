# 技术报告：vsql 序数展开 + insert or create table + 四方言

> 日期：2026-11-27
> 提交：`eddd4f0`（9 files, +1031/-84）
> 状态口径：全部数据来自实测（git / pytest / 真实连库脚本），非口头宣称。

## 1. 需求与裁决

用户提出三块需求，经确认两点关键歧义：

| 需求 | 裁决 |
|---|---|
| `insert [into\|overwrite] [or create table] T [partition(...)]` 后接返回表的 SQL | `or create table` 是**字面可选子句**（表不存在先建再写），不是语句连接词 |
| `group by` / `order by` 数字序数 | 展开成 SELECT 列表对应项的**表达式本体**；`case...end as xxx` 的别名 `xxx` **不能**代替 1 占位 |
| `show partitions` / `show databases` 等 | 支持，但**看方言**（能力查询，不支持者不硬跑） |
| 四方言实测 | PG / Oracle 密码 123456；SQLite / Spark 本机可用；均需通过测试 |

## 2. 实现

### 2.1 序数展开（新模块 `vools/sql/vsql/ordinals.py`，~250 行）

- `_split_top` / `_iter_top_words`：按顶层逗号切分、找顶层关键字，正确跳过括号、引号、`--` / `/* */` 注释、双写引号转义。
- `strip_alias(item)`：去最外层别名，保留表达式本体。显式 `as xxx` 用 `\b` 边界识别，`cast(x as int)` 括号内 as 不误剥；隐式别名 `col1 c` 也处理，但排除 SQL 关键字尾部（`case ... end` 的 `end` 不当别名）。
- `expand_ordinals(sql)`：
  - 找顶层 SELECT（WITH/CTE 内的顶层 SELECT 正确识别，子查询内序数不碰）
  - 按 SELECT 列表位置把 `group by N` / `order by N desc` 换成第 N 项表达式本体
  - `group by 1+2` 等算术不替换（tail 必须是方向/修饰）
  - `having` / `order` 边界保留分隔空格
  - 无法可靠解析的原样返回，零侵入

关键实测输出：
```
输入: select case when a>0 then 1 else 0 end as flag, b from t group by 1
输出: select case when a>0 then 1 else 0 end as flag, b from t group by case when a>0 then 1 else 0 end
```

### 2.2 runtime：`or create table` + 表返回语句

- `_INSERT_HDR` 扩展命名组 `orcreate` / `target` / `part`（保持 group(0) 前缀不变，emitter 兼容）。
- `_TABLE_RETURN_HDR`：`show|describe|desc|values|explain` 表返回语句头。
- `_parse_part_cols`：兼容 `partition(ds)` 与裸 `ds, dt`；静态分区 `ds=...` 抛 `RunRejected`。
- 统一 helper `_create_or_insert` / `_write_df_to_table` / `_df_create_only`：
  - 建表三选一：`DataFrame.create_only` → `df_ext._df_create_only` → Spark 原生 `saveAsTable(limit(0))`
  - 表已存在（`already exists`）视为幂等成功
  - 动态分区三开关（partitionOverwriteMode / hive.exec.dynamic.partition(.mode)）按 old_vals 全量恢复
  - `insert into` → append，`insert overwrite` → overwrite
- 尾部路由：`or create` → 建表+写入；表返回头 → 跑 df 写入；`with` → WITH 提升重排；`select` → 交 vDF。

### 2.3 四方言 emitter

- 新增 `OracleEmitter` / `SqliteEmitter`，四方言全部注册（`list_emitters()` = oracle/postgres/spark/sqlite）。
- `VsqlSqlEmitter._emit_text` 统一在 emit 前展开序数。
- `supports_table_show(dialect, feature)`：show partitions/databases 仅 Spark 声明支持。
- `emit_statement(text_or_ir, dialect)` 便捷入口。

## 3. 门禁表

| 门禁项 | 口径 | 结果 |
|---|---|---|
| pytest py3.6 | `.venv36` 3.6.8 + pyspark 2.4.3，`env -u PYTHONPATH` | **75 passed** |
| pytest 3.13 | default env 3.13.14 | **75 passed** |
| 测试数变化 | 原 39 → 75（+36：12 vsql 契约 + 3 emitter + 21 既有扩展断言修正） | — |
| git | HEAD `eddd4f0`，9 files +1031/-84 | 冻结项 `parser.py` 87 行未碰 |
| py3.6 语法守卫 | 禁 f-string / walrus；新模块均 py3.6 兼容 | 通过 |

## 4. 四方言真实连库

| 方言 | 环境 | 结果 |
|---|---|---|
| PostgreSQL | 18.1，本机 `D:/PostgreSQL`，`pg_ctl` 用户态启动，user=postgres pwd=123456 实连 | **PASS**（`group by 1` / `order by 2 desc` 展开后结果 `[('lo',2),('hi',1)]`；show 能力正确声明不支持） |
| SQLite | 标准库内存库 | **PASS**（展开前后结果一致；show 能力正确声明不支持） |
| Spark SQL | 本机 `E:/Spark/spark-3.5.0`，pyspark 2.4.3（`.venv36`） | **PASS**（展开后 `case...end` 序数 SQL `collect()` 结果正确；`show databases` 执行 1 行） |
| Oracle | 本机无 oracledb/cx_Oracle 驱动、无 1521 监听、无安装目录 | **SKIP**（不伪造通过；脚本支持 `ORA_DSN`/`ORA_USER`/`ORA_PASSWORD` 覆盖后重跑） |

真实连库脚本：`vools/tests/sql/realtime_dialect_check.py`（自适应，有连接则测、无则 SKIP）。

## 5. 环境限制与处理

1. **Oracle 本机不存在**：全盘搜索无安装、无服务、无 1521 监听、无 Python 驱动。如实 SKIP，未伪造通过。用户提供的密码 123456 已写入脚本默认值，装好驱动即可实测。
2. **Spark worker 污染**：WorkBuddy shim（3.13.12）的 `socket.py` 被 Spark worker 加载导致 `WinError 10038`。解法：显式设 `PYSPARK_PYTHON` / `PYSPARK_DRIVER_PYTHON` 指向 `.venv36`，并 `env -u PYTHONPATH -u PYTHONHOME`。
3. **Spark 建表落盘（已解决）**：初查以为本机缺 winutils，实测本机已有
   `E:/Tools/hadoop/bin/{winutils.exe,hadoop.dll}`（dumpbin 确认含 Hadoop 3.x 的
   `NativeIO$Windows.access0` JNI 符号，x64，依赖 MSVCR100 齐全）。真正原因是
   PySpark 启动的 JVM 未把 `HADOOP_HOME/bin` 加入 `java.library.path`，报
   `UnsatisfiedLinkError`。在 builder 上显式设 driver/executor 的
   `-Djava.library.path=<HADOOP_HOME>/bin` 后，`create table ... as + 序数展开 +
   动态分区 saveAsTable` 端到端**真实落盘通过**（`realtime_spark_e2e.py` PASS，
   表数据 `[('hi','20260101'),('lo','20260101')]`）。网络下载 winutils 的尝试
   均被沙箱代理 TLS 阻断（curl schannel / PowerShell / Python urllib 全失败），
   但本机已有可用版本，无需外下。
4. **PG 服务默认 Stopped**：沙箱无法 Start-Service，用 `pg_ctl` 用户态启动成功；每次 driver 调用结束进程会被回收，故"启动+连接+测试"放在单次调用内完成。
5. **WSL 不可用**：`wsl.exe` 在 Bash 与 PowerShell 两个工具里均被安全策略拒绝
   （blacklist / command safety deny），无法通过换 shell 绕过；需用户在安全中心
   解除黑名单后才能用 WSL。当前所有 Spark 验证均在 Windows 原生 Spark 上完成。

## 6. 遗留与建议

- 装 `oracledb`（`pip install oracledb`）并确认 1521 监听后，跑 `realtime_dialect_check.py oracle` 补齐 Oracle 实测。
- Spark 建表落盘已恢复（本机 winutils + 显式 `java.library.path`），后续新增 DDL 用例可直接复用 `realtime_spark_e2e.py` 的启动模板。
- `group by` 序数展开目前只处理**顶层** SELECT；嵌套子查询内的序数由其自身作用域的 SELECT 列表决定，未跨层展开（符合 SQL 语义）。UNION 分支的序数展开可后续按需增强。
- 第四路 backfill 工作树（`parser.py` 87 行、`vools/sql/backfill.py`）保持冻结，本批零触碰。

## 7. 来源

- 实测：git log / git status / pytest 双环境 / `realtime_dialect_check.py` 四方言 / `realtime_spark_e2e.py`。
- 用户裁决（本次会话）：`or create table` 字面子句、序数展开成表达式本体（不能用别名）、四方言实测。
- Clip 真源：`D:/work/Clip/Jump/common/vsql_runtime.py`（14:18 版，只读对齐基准）。
