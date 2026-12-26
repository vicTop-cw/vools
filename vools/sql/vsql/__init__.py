# -*- coding: utf-8 -*-
"""vools.sql.vsql — vsql（SQL 注解 DSL 编译器）Python 版。

搬迁自 Clip 真源 D:/work/Clip/Jump/common/{vsql.py, vsql_runtime.py}
（2026-11-24 W2，计划 §3-W2），拆分为 errors / parser / runtime 三模块；
对外 compile_text / compile_file 签名与行为不变（A2.1）。

- errors.py  异常族：VsqlError / ParseError / MissingVar / CheckFailed / Unsupported
- parser.py  @var/@loop/@check/@sql/@save 注解解析 -> IR（VarDef/Segment/LoopNode/Job）
- runtime.py split_statements / deps_of / guard_readonly / Runtime（显式不 import
  pyspark，vDF 由 Runtime(vdf=...) 注入）

12 月 MoonBit 版（vsql-mbt）将共享同一 IR（plan.json schema v1，见 plan_schema.md）。
"""
from .errors import (
    VsqlError, ParseError, MissingVar, CheckFailed, Unsupported,
    DateUnbound, DateExprError,
)
from .runtime import (
    Runtime, default_runtime, get_months, CTX,
    strip_sql_noise, deps_of, writes_of, split_statements, split_cte_select,
    guard_readonly,
    RunRejected, RunShapeError, AssertShapeError, AssertFailed,
    RenderGuardError, render_sites, format_render_plan,
    check_render_declaration, verify_rendered_sql,
)
from .parser import (
    VarDef, Segment, LoopNode, Job,
    compile_text, compile_file, run_vsql, available_dialects, main,
)
from .emitter import (
    VsqlSqlEmitter, SparkEmitter, PostgresEmitter, OracleEmitter, SqliteEmitter,
    statement_to_ir, select_node, statement_node, emit_statement,
    supports_table_show,
)
from .ordinals import expand_ordinals, split_select_items, strip_alias
from .plan import (
    SCHEMA_VERSION, PlanError, job_to_plan, plan_to_job, dump_plan, load_plan,
)
from .lint import (
    LintFinding, LintReport, lint, lint_with_severity, render_lint_text,
    SEVERITY_LEVELS,
)
from .project import (
    ProjectError, DagNode, DagWarn, DagGraph,
    build_dag, lift_dag, render_dag_text, dag_to_dict,
    scan_project, build_project, parse_project_yaml, read_project_yaml,
    node_key, make_flow_ctx, emit_plan_db, emit_task_rows,
    PLAN_DB_SCHEMA_VERSION,
)
# 并行执行器：psycopg2 可选导入（本模块 import 不依赖 psycopg2，见 parallel.py）
from .parallel import (
    TASKS, DDL_TABLE, DDL_INDEX, DDL_INDEX_NAME, RETRY_HINTS, log_msg,
    is_retryable, get_dsn, auto_engine_id, TaskQueue, run_parallel,
    main as parallel_main,
)

__all__ = [
    # 异常族
    "VsqlError", "ParseError", "MissingVar", "CheckFailed", "Unsupported",
    "DateUnbound", "DateExprError",
    "RunRejected", "RunShapeError", "AssertShapeError", "AssertFailed",
    # IR 模型
    "VarDef", "Segment", "LoopNode", "Job",
    # 对外入口
    "compile_text", "compile_file", "run_vsql", "available_dialects", "main",
    # 运行时
    "Runtime", "default_runtime", "get_months", "CTX",
    "strip_sql_noise", "deps_of", "writes_of", "split_statements",
    "split_cte_select",
    "guard_readonly",
    "RenderGuardError", "render_sites", "format_render_plan",
    "check_render_declaration", "verify_rendered_sql",
    # 发射器（IR -> 方言 SQL；与 Dialect 抽象并存）
    "VsqlSqlEmitter", "SparkEmitter", "PostgresEmitter",
    "OracleEmitter", "SqliteEmitter",
    "statement_to_ir", "select_node", "statement_node",
    "emit_statement", "supports_table_show",
    # 序数展开（group by / order by 数字 -> 表达式本体）
    "expand_ordinals", "split_select_items", "strip_alias",
    # plan.json schema v1（IR 序列化 / 重装载）
    "SCHEMA_VERSION", "PlanError", "job_to_plan", "plan_to_job",
    "dump_plan", "load_plan",
    # 静态 lint（对齐 vsql-mbt analyze/lint 的 W7 规则集 + severity）
    "LintFinding", "LintReport", "lint", "lint_with_severity",
    "render_lint_text", "SEVERITY_LEVELS",
    # 工程级段序 DAG（对齐 vsql-mbt emit/dag）
    "ProjectError", "DagNode", "DagWarn", "DagGraph",
    "build_dag", "lift_dag", "render_dag_text", "dag_to_dict",
    "scan_project", "build_project", "parse_project_yaml", "read_project_yaml",
    "node_key", "make_flow_ctx", "emit_plan_db", "emit_task_rows",
    "PLAN_DB_SCHEMA_VERSION",
    # @loop 并行执行器（PG 任务表 + 多 engine 抢任务）
    # G6：补导出常量/工具与 parallel_main 别名，供 Clip 消费方从包层 import
    "TASKS", "DDL_TABLE", "DDL_INDEX", "DDL_INDEX_NAME", "RETRY_HINTS",
    "log_msg", "is_retryable", "get_dsn", "auto_engine_id",
    "TaskQueue", "run_parallel", "parallel_main",
]
