# 模块 API 索引（vools 工具链升级 W1–W6）

> 文档即实现：本文件列出本轮搬迁/新增模块的公开符号（`__all__`）。
> 一致性由 `scripts/check_modules_doc.py` 校验：任一模块 `__all__` 与下表不符即为 BUG。
> 各模块详细签名/语义见源码 docstring 与 `pyk/docs/MODULES.md`（pyk 全量 API）。

本轮新增/搬迁模块分属两个分发包：

- **vools（核心，零 pyspark/pandas 依赖）**：`vools.data.pack` / `vools.sql.vsql` / `vools.db.look_upon`
- **vools-pyk（PySpark/PG 集成，独立包）**：`vools.pyk.vkit` / `vools.pyk.tb_meta` / `vools.pyk.json_udfs`

p3 部署一律走解压式（见 `scripts/install_p3.sh`），禁止 `pip install`。

---

## vools.data.pack

CSV (xh, content) 打包协议核心；压缩/base64 唯一真源（W1）。

公开符号（13）：`ALGO_DEFAULT`, `N_DEFAULT`, `MAX_BYTES_DEFAULT`, `Batch`, `pack_bytes`, `pack_file`, `pack_text`, `pack_files`, `rows_to_csv_text`, `unpack_rows`, `unpack_to_file`, `read_meta`, `iter_meta_of`

## vools.sql.vsql

SQL 注解 DSL 编译器；compile_text/compile_file 签名对齐真源（W2）；@loop 并行模式对齐 Clip `vsql_parallel.py`（PG 任务表 + 多 engine 抢任务，psycopg2 可选依赖）。

公开符号（75）：`VsqlError`, `ParseError`, `MissingVar`, `CheckFailed`, `Unsupported`, `RunRejected`, `RunShapeError`, `AssertShapeError`, `AssertFailed`, `VarDef`, `Segment`, `LoopNode`, `Job`, `compile_text`, `compile_file`, `main`, `Runtime`, `default_runtime`, `CTX`, `strip_sql_noise`, `deps_of`, `split_statements`, `split_cte_select`, `guard_readonly`, `VsqlSqlEmitter`, `SparkEmitter`, `PostgresEmitter`, `statement_to_ir`, `select_node`, `statement_node`, `SCHEMA_VERSION`, `PlanError`, `job_to_plan`, `plan_to_job`, `dump_plan`, `load_plan`, `TASKS`, `DDL_TABLE`, `DDL_INDEX`, `DDL_INDEX_NAME`, `RETRY_HINTS`, `log_msg`, `is_retryable`, `get_dsn`, `auto_engine_id`, `TaskQueue`, `run_parallel`, `parallel_main`，新增：`writes_of`, `LintFinding`, `LintReport`, `lint`, `lint_with_severity`, `render_lint_text`, `SEVERITY_LEVELS`, `ProjectError`, `DagNode`, `DagWarn`, `DagGraph`, `build_dag`, `lift_dag`, `render_dag_text`, `dag_to_dict`, `scan_project`, `build_project`, `parse_project_yaml`, `read_project_yaml`, `node_key`

## vools.db.look_upon

轻量型 LookUponX（PgBackend/JdbcBackend 双后端，无 pyspark，可在 p0 跑，W5）。

公开符号（8）：`LookUponX`, `PgBackend`, `JdbcBackend`, `TaskFunctionError`, `default_backend`, `SCHEMA_SQL`, `ALTER_SQL`, `ACTIVE_STATES`

## vools.pyk.vkit

DataFrame/日期/CSV 工具；`full_table` 默认库改走 configs（破坏性变更，见 CHANGELOG，W3）。

公开符号（21）：`SHARE_DIR`, `toCsv`, `df_toCsv`, `write_rows`, `share`, `ensure_dir`, `sql_rows`, `run_sql_steps`, `mail_csv`, `finish`, `run_ds`, `ds`, `ds_add`, `ds_range`, `ds_last`, `full_table`, `location`, `latest_partitions`, `partition_update_time`, `part_times`, `ods_update_rows`

## vools.pyk.tb_meta

五层元数据画像 API；四表名走 configs.tb_meta_tables() 配置化（W4）。

公开符号（5）：`probe_partitions`, `profile_columns`, `probe_enums`, `describe_table`, `get_enums`

## vools.pyk.json_udfs

JSON 纯函数 + UDF 注册委托 `vools.spark.udf.register_udfs`（W6）。

公开符号（11）：`loads_safe`, `paths_of`, `leaf_keys_of`, `top_keys_of`, `get_of`, `has_of`, `type_of`, `arr_size_of`, `register_all`, `register_plain`, `_UDF_NAMES`

---

## 一致性校验

```bash
python scripts/check_modules_doc.py        # 比对上表与代码 __all__
```

比对口径：AST 静态提取各模块 `__all__` 字面量，与本文档 `公开符号（N）：...` 行的符号集合逐字比对（顺序不敏感，集合必须相等）。
