# PLAN — vools[vsql] 实现文件夹编排（引用统一规范）

> 2026-12-02 修订。语法与 schema **唯一真源**：
> - [`../vsql-mbt/PLAN_DAG_MODES_20261201.md`](../vsql-mbt/PLAN_DAG_MODES_20261201.md)（v0.6：节点模型 / DAG 生成 / plan schema / 金样口径）
> - [`../vsql-mbt/docs/GRAMMAR_NOTES.md`](../vsql-mbt/docs/GRAMMAR_NOTES.md)（现网兼容语义 + v2 差异 §D + 配置裁定 §E）
> - [`../vsql-mbt/PLAN_SYNC_SINK_TRANSFORM_DIALECT_20261202.md`](../vsql-mbt/PLAN_SYNC_SINK_TRANSFORM_DIALECT_20261202.md)（`@transform` / `@sink` / `@dialect`）
>
> 本仓（`vools/sql/vsql/` Python 库侧）只列本仓范围；语法定义不在此复制。
> 本仓增量对齐计划另见 [`docs/PLAN_vsql_align_mbt_v2_20261202.md`](docs/PLAN_vsql_align_mbt_v2_20261202.md)。
> 关联：[PLAN_WHL_UNZIP_20261130.md](PLAN_WHL_UNZIP_20261130.md)（W1~W3 jar 缺口，本计划与其并行不冲突）。

## 修订记录（2026-12-02）

- 指针由 `vsql-mbt/PLAN_FOLDER_ORCH_20261201.md`（**已归档**）改指 `PLAN_DAG_MODES_20261201.md`；
- **删除 `--@node` 条目**：v2 已废弃该注解，段名统一来自 `--@sql <名>`（兼任）、`@block` 块名，或 `file#段号`；
- 金样改指 `vsql-mbt/tests/golden/`（**100–327**）＋ `tests/golden/project/`（**301–336**）。

## 范围

- [ ] 新模块 `vools/sql/vsql/project.py`：工程级编译入口
      `build_project(root, dialect) -> Plan`（扫描 `project.yaml` + `**/*.vsql`）。
- [ ] 注解支持：`--@dep db.tb`（保留）、`--@after <file>[#N|#[..]|#段名]`（新增）；
      节点粒度与建边算法按规范（**段 = 节点**；段序边 + loop 组边 + 显式 after 边 → 传递冗余消除至直接前驱）。
- [ ] 变量两级渲染契约（F9）落在本仓已有 runtime：`globals` / `skip_render` 配置进
      `Runtime`；工程库 schema 的 `vars.kind` 与 jvm-runtime 语义一致。
- [ ] 产物：`Plan.emit_plan_db(path)`（sqlite；工程级 schema **version=2**，见规范 §6）
      + `Plan.emit_task_rows(path)` 导出器；py3.6 兼容（sqlite3 标准库，无新依赖）。
      **注**：单文件 IR `plan.json` 仍为 **v1**（只追加键），两者是不同产物，勿混。
- [ ] 测试：`tests/sql/test_vsql_folder_orch.py`（G8 系列）接入 `tests/golden/project/` **301–336**；
      与既有 `test_vsql_api_sync_g1_g7.py` 同风格。
- [ ] 打包：`pyproject.toml` 补新模块（吸取 0.9.0 漏打 parallel/ordinals/plan 的教训）。

## 与 jvm-runtime 的一致性验收

1. 金样 301–336 全绿（py3.6）。
2. 同一工程目录 build 的 `plan.json` 与 jvm-runtime / vsql-mbt 语义一致（规范化比对：键序无关、行尾 LF、路径 POSIX）。
3. 角色定位：本仓是 **py 库参考实现**；生产部署走 Clip（见 Clip 仓同名计划），
   纯分发走 jvm-runtime jar。三实现互为 parity 校验。
