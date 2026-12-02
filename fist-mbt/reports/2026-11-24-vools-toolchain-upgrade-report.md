# 2026-11-24 vools 工具链升级 —— 最终报告（七段式）

> 按计划 §6 交付：结果摘要 / 资源消耗 / 任务分配 / 遗留风险 / 后续建议 / 超额 / 来源。
> 状态快照时间：2026-11-25 15:55（GMT+8）。所有计数均为成员 fresh-eyes 独立实测或主理人直驱核对，非转述。

## 1. 结果摘要

11-24 定案计划（`fist-mbt/plan/draft/2026-11-24-vools-toolchain-upgrade.md`）**全面收官**：FIST 任务树 `vools-toolchain-upgrade` 达成 **33/33**（9 父 + 23 叶全「已完成」，not-done=NONE），T0 根已上卷。W1–W9 全部交付物在位，A8.2 按主理人终局裁决**未执行**（三项阻断未消除）。

本轮在原计划之外，主理人授权追加完成三份衍生工作，均已验收：

| 工作 | 状态 | commit / 证据 |
|---|---|---|
| 11-24 W1–W9 主体 + 收官上卷 | ✅ 33/33 | 23 笔既有提交；T0 根 verify 2026-11-25T07:18Z |
| vsql @loop 并行对齐 Clip `vsql_parallel.py` | ✅ 验收通过 | `ca40ca8` |
| vsql API 缺口 G1/G2/G3/G5/G6/G7 补齐（拆解官审查口径） | ✅ 验收通过（附归属警示） | `06b9eaa` |
| Quinn API 复刻 22 个（11-25 新计划，全量） | ✅ 弹回#1闭环后通过 | `06fcec4` + `6b5d258` |

验收裁定：4 条线全部通过；弹回共 1 次（Quinn 真 3.6.8 的 `ast.NamedExpr` 缺陷，已修复复验）。无驳回遗留。

## 2. 资源消耗

- **提交跨度**：`b731ee4`（11-24 14:06）→ `6b5d258`（11-25 15:51），本批净 15 文件 **+1974 / −66 行**。
- **本轮新增 4 笔提交**：
  | commit | 时间 | 内容 | diff |
  |---|---|---|---|
  | `ca40ca8` | 11-24 15:05 | vsql 并行（IR+执行器+schema+测试） | 8 文件 +870/−54 |
  | `06b9eaa` | 11-25 15:32 | vsql 缺口 G1–G7 | 7 文件 +274/−20 |
  | `06fcec4` | 11-25 15:33 | Quinn 22 API | 5 文件 +839/−3 |
  | `6b5d258` | 11-25 15:51 | Quinn py3.6 测试守卫修复 | 1 文件 +3/−1 |
- **门禁机时**：真 Python 3.6.8 / 3.13.14 / 3.12.13 三口径多轮；验收官多次使用 `git worktree add --detach` 隔离验证（06b9eaa 纯态、06fcec4 基线对比、6b5d258 复验），全部非破坏式、事后 remove。
- **团队**：指挥官 1 + 拆解官 / 执行官 / 验收官各 1；无 butler 独立巡检轮（任务树终态由验收官顺带裁定）。

## 3. 任务分配

| 成员 | 承担 | 产出 |
|---|---|---|
| fist-mbt-planner | ① 原计划 W1–W9 拆解（33 任务树）；② API 对齐审查（矩阵 + 8 缺口清单）；③ Quinn 全量实现 + 弹回修复 | 任务树 33 节点；`06fcec4` + `6b5d258` |
| fist-mbt-executor | ① W1–W9 叶子执行与提交；② T0.7.3 Omega 链补链；③ vsql 缺口 G1–G7 实现 | `ca40ca8` 前置各笔 + `06b9eaa` |
| fist-mbt-verifier | ① 逐批 fresh-eyes 复核；② ca40ca8 独立复核（14 项逐字 diff 全 PASS）；③ 33/33 上卷；④ 双代码线复核（1 通过 / 1 弹回）；⑤ 弹回复验 | 4 份复核报告；T0 根 verify |
| team-lead | 模式路由 / 计划审阅与勘误 / G3·G5 裁决 / Quinn 网关替换裁决 / 跨线冲突协调 / 最终汇编 | 本报告 |

裁决留痕：
- **G3 DSN**：保持 vools env 优先（去生产耦合初衷），vault 与 env 同时存在且不同时 `log_msg` 告警一次。
- **G5 emitter 回灌**：`run_statement` 对 WITH 开头 SQL 幂等透传 + emitter/runtime 双 docstring 写死。
- **Quinn 派单**：计划 §9 指定的网关 `127.0.0.1:18640` 实测仅为 `svc-atomcode` 健康服务（/dispatch|task|submit|send|run|invoke 全 404），无法派单，等价替换为团队内实现；已为计划补 frontmatter 定案头（scope=full 22 API）。

## 4. 遗留风险

| # | 风险 | 现状 | 建议 |
|---|---|---|---|
| R-A8.2 | Clip 生产目录 shim 化未执行 | 三项阻断未消除：活跃生产目录无 git/CI 兜底、`p0_mail_replay.log` 仍在写；p2/p3 是否已部署 `vools-pyk` 未知；`vkit.full_table` 默认库改动属静默漂移。8 文件备份 6506 行已就绪（`D:/work/Clip/Jump/common/_backup_shim_20261124/`） | 维持升级 human_steward，三项全消才执行 |
| R-BLEND | **提交混合 / 双计划撞车** | `06b9eaa` 按文件暂存时混入第四路 backfill 的 2 处实现（`parallel.py::export_csv` +34 行、`runtime.py::_mask_escapes` 花括号掩码 +4 行），无对应测试；而该 backfill 的 `parser.py` 87 行仍未提交 → 已提交态呈「半成品」 | 需主理人裁决：将这 2 处归还 backfill 计划，待其整体提交时一并收敛；勿在 G1–G7 成果中计入 |
| R-4TH | 第四路未提交成果 | Trae 主会话授权的独立计划（`2026-11-24-vsql-api-sync-backfill.md`，G1–G7 编号含义完全不同：`<~` 映射/延迟渲染/循环上限 5000/backfill 执行器/export_csv）成果未提交：`parser.py` 87 行、`vools/sql/backfill.py`、`tests/sql/test_vsql_api_sync_g1_g7.py`、两份 plan/report 文档 | 全程未触碰、未 stash/checkout；由该工作流自行提交。注意其 `<~` 映射与循环上限语义与已提交的 G1–G7 不冲突但编号同名，沟通时须标明口径 |
| R-REAL | 真机依赖未端到端验证 | 并行任务表 `FOR UPDATE SKIP LOCKED` 真并发、60s 心跳刷新、reclaim_stale 超时回收未连真 PG；Quinn B/D 组真 Spark 行为与 py3.6.8 + Spark 2.4.3（Java8）组合未实测（本机仅 3.12/3.13，pyspark 缺失致 5 skip） | 部署环境补真 PG/真 Spark 冒烟；计划口径已接受 mock/sqlite 等价 |
| R-KEY | run_key 跨机路径隔离 | Clip 同款设计：`run_key` 含模板绝对路径，同模板不同机器路径 → 不同批次 | 协作部署统一路径或接受批次隔离 |
| R-DOC | 文档漂移 | lang-zone `demo/README.md`、`ceres-seed/CHANGELOG.md` 滞后代码（非本计划范围，历史遗留） | 单独立项处理 |

## 5. 后续建议

1. **先裁决 R-BLEND/R-4TH**：明确第四路 backfill 的归属与提交顺序，避免 `parser.py` / `runtime.py` / `parallel.py` 三文件继续双线演进。建议 backfill 整体提交时，把混入 `06b9eaa` 的 2 处作为其一部分在报告中交叉引用，不撤回已提交态（功能已验证无害）。
2. **A8.2 待三项阻断消除后单独执行**：执行前确认 p2/p3 已部署 `vools-pyk`、`full_table` 默认库漂移已获业务确认、生产写入窗口已停。
3. **p3 发布（Quinn 计划 §六，留主会话）**：`cd pyk && python setup.py bdist_wheel` → 解压式投 p3 decos（禁 pip）→ `from vools.pyk.quinn import validate_presence_of_columns` 冒烟。
4. **12 月 vsql-mbt 衔接**：消费 plan.json v1（本轮已追加 `source` / `loop.parallel_work_id` 两个可选字段，旧 plan 兼容），共享 golden case。
5. **MoonBit golden case 目录**：`vools/sql/vsql/tests/golden/*.json` 尚未建，12 月前补齐。

## 6. 超额内容

- **vsql 并行对齐**（原计划 W2 未包含 `vsql_parallel.py`）：从"只搬串行"升级为"串行+并行双路"，新增 506 行执行器 + plan schema 两字段，验收官 14 项逐字 diff 全 PASS。
- **API 对齐审查矩阵**：拆解官产出完整符号级对照（解析器/运行时/并行三组，全部对齐确认），额外发现 G1–G8 八个缺口并推动 G1–G7 落地。
- **Quinn 全量复刻**：11-25 新计划，22 API + 397 行测试 + 定案头补齐，弹回一次后全绿。
- **质量纪律超额**：验收官三次使用隔离 worktree 做基线对比，证伪了 3 处失准口径（"4 failed 基线"实为 0 fail 基线、"Spark worker 崩溃"实为 pyspark 缺失、"真 3.6 feature_version"实为 3.12 模拟），并守住第四路未提交成果零改动。

## 7. 来源

- 计划真源：`fist-mbt/plan/draft/2026-11-24-vools-toolchain-upgrade.md`（含 §8.1 勘误 E1/E2）；`fist-mbt/plan/draft/2026-11-25-quinn-api-port-to-vools-pyk.md`（含本轮补的定案头）；`fist-mbt/plan/draft/2026-11-24-vsql-api-sync-backfill.md`（第四路，未提交成果来源）。
- 回灌清单：`fist-mbt/docs/sync-back.md`；A8.2 备份：`D:/work/Clip/Jump/common/_backup_shim_20261124/`。
- 任务树：FIST namespace `vools-toolchain-upgrade`，直驱 `list` 实测 33 任务状态；Omega 链与 run_check call_log 由验收官独立核验。
- 门禁证据：真 3.6.8（清 env runner）+ 3.13.14 Store Python + 3.12.13 三口径；`scripts/check_wheels.py`（A7.1 vools=256/pyk=21）、`scripts/smoke.py`（A7.4 3 checks）、`scripts/check_modules_doc.py`（A8.3 6 模块符号一致）、`pyk/tests/test_quinn.py`。
- 提交历史：`git log b731ee4..6b5d258`（4 笔本轮 + 原计划各笔）。
- 复核报告：验收官 4 份（ca40ca8 复核 / 33/33 上卷 / 双代码线复核 / 弹回#1复验）+ 拆解官 API 对齐矩阵。
