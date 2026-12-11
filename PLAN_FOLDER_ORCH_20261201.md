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

## 范围（2026-12-09 账实对账回写）

- [x] 新模块 `vools/sql/vsql/project.py`：工程级编译入口
      `build_project(root, dialect) -> Plan`（扫描 `project.yaml` + `**/*.vsql`）。
      **✅ 已落地**（commit 3cdd7df3，S16 对齐 vsql-mbt emit/dag.mbt；全套
      build_dag / lift_dag / build_project / lint_project / dag_to_dict /
      render_dag_text）。
- [x] 注解支持：`--@dep db.tb`（保留）、`--@after <file>[#N|#[..]|#段名]`（新增）；
      节点粒度与建边算法按规范（**段 = 节点**；段序边 + loop 组边 + 显式 after 边 → 传递冗余消除至直接前驱）。
      **已落地**（parser --@after v2 对齐 mbt + S16 建边；307_redundant 金样
      验证传递冗余消除；**注意**：v2 已废弃 `--@node`，见修订记录）。
- [ ] 变量两级渲染契约（F9）落在本仓已有 runtime：`globals` / `skip_render` 配置进
      `Runtime`；工程库 schema 的 `vars.kind` 与 jvm-runtime 语义一致。
      **◐ 未落地**：runtime 无 globals/skip_render（grep 实证）；两阶段渲染的
      mbt 语义对齐已由 G1 收官（346~362 金样）覆盖，缺的是配置面接线。
- [ ] 产物：`Plan.emit_plan_db(path)`（sqlite；工程级 schema **version=2**，见规范 §6）
      + `Plan.emit_task_rows(path)` 导出器；py3.6 兼容（sqlite3 标准库，无新依赖）。
      **注**：单文件 IR `plan.json` 仍为 **v1**（只追加键），两者是不同产物，勿混。
      **◐ 未做**（plan.py 无 emit_plan_db / emit_task_rows，grep 实证）。
- [x] 测试：`tests/sql/test_vsql_folder_orch.py`（G8 系列）接入 `tests/golden/project/` 金样；
      与既有 `test_vsql_api_sync_g1_g7.py` 同风格。
      **✅ 2026-12-09 补齐**：11 passed——4 金样 DAG 文本逐行对齐 vsql-mbt
      （301/305/307/315，语义一致性核心验收）+ 3 个 range @loop fail-closed
      契约锚（303/306/308，SYNTAX §113 私有扩展仅 mbt 支持，本仓报错为契约
      内行为）+ scan/dict/deps 形态 + 309_errors 整目录 E_AFTER_SEG。
      金样本仓化（`tests/golden/project/` 84 文件零漂移复制）。
- [x] 打包：`pyproject.toml` 补新模块——实测主仓 include=["vools*"] 通配，
      project.py 自动进包 ✅（0.9.0 漏打是旧包 include 问题；W1 重打 wheel
      时以 wheel 解包核验确认）。

## 与 jvm-runtime 的一致性验收

1. 金样 301–336 全绿（py3.6）——**◐ project 目录金样 301–322 已绿（3.13 口径，
   G8 11 passed）；py3.6 口径待 W1 重打 wheel 时一并对账**。
2. 同一工程目录 build 的 `plan.json` 与 jvm-runtime / vsql-mbt 语义一致（规范化比对：键序无关、行尾 LF、路径 POSIX）——**✅ DAG 层已达**（dag.txt 逐行
   一致）；plan.json v2 工程级产物待 emit 导出器落地后对账。
3. 角色定位：本仓是 **py 库参考实现**；生产部署走 Clip（见 Clip 仓同名计划），
   纯分发走 jvm-runtime jar。三实现互为 parity 校验。

## 对账记录（2026-12-09）

- 账实漂移修正：六项 checkbox 此前全空，实际 project.py / 注解支持 / G8 测试
  三项已落地（代码先行的 S16 工程推进快于文档回写）；
- 新暴露真缺口两项：F9 配置面接线（globals/skip_render 进 Runtime）、
  emit_plan_db/emit_task_rows 导出器；
- range @loop：SYNTAX §113 明文「仅 mbt 支持」——G8 将其锁定为 fail-closed
  契约锚（不修 parser 支持），若未来要全量对齐 mbt 语料属独立设计决策，
  需 owner 拍板（对齐阵营：303/306/308 金样全绿的前提）。
