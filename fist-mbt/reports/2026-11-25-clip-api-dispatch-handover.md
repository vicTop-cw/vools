# 交接文档：clip-api-dispatch 任务树执行（2026-11-26 12:55 二次冻结）

> ✅ **已收官（2026-11-27）**：29/29 任务终态通过，根 `T0` 已归档；本交接文档的断点与派单指令已失效，勿再按 §3/§5 派发。终报见 `fist-mbt/reports/2026-11-25-clip-api-dispatch-report.md`。保留本文仅作过程留痕。
> 实测纠正：7 个 W 级父任务 `omega_required=True`（本文 §2.5 记为无需复验属状态漂移），已按真实字段补录 Omega 四步链。

> 交接原因：额度耗尽（连续 3 次 429 `额度已用尽`，最后一次 2026-11-26 12:4x），执行中断。本文档供接班 agent **自包含**接手，无需读取原会话。
> 状态口径：以下数据来自 2026-11-26 12:5x 的 FIST 数据库实测 + git log 实测 + `.venv36` 实跑，非口头宣称。
> ⚠️ **不要再尝试恢复/派发任何 teammate 继续本任务**——额度耗尽环境下只会再次 429；请换有额度的环境或由人类接手，从本文档断点续跑。

## 1. 任务目标与真源

**目标**：把 `D:/work/Clip/Jump/{common,p0}` 的可复用 API 按依赖归因分发到 vools 既有子库（pyspark→pyk / PG任务·通道·剪贴板→rhop / 监控→reactive / 纯标准库→core），复用优先、不新建 clip 承载库、不新建 wheel。

**唯一验收真源**：`E:/IDEProjects/AI/vools/fist-mbt/plan/draft/2026-11-25-clip-api-dependency-distribution.md`（frontmatter 已定案：status=已定案 / decision=approved / scope=full）。每叶判据原文已由拆解官 upsert 写回 FIST 任务描述——**接手后先 `get <叶ID>` 读描述里的判据原文**，以它为准，不得放宽。

**FIST 任务树**：namespace=`clip-api-dispatch`，29 任务 = 根 T0 + 7 W 级（T0.1–T0.7）+ 21 叶。库文件：`E:/IDEProjects/AI/vools/fist-mbt/fist-mbt/ns/clip-api-dispatch.db`。

## 2. 接入手册（必读，踩过的坑全在这里）

1. **Node 直驱**：`node E:/IDEProjects/AI/FIST-Mbt/dist/fist-mbt.js serve`，cwd **必须** `E:/IDEProjects/AI/vools/fist-mbt`。驱动脚本 `fist-mbt/.fist-mbt/tmp/fist_driver.mjs`（支持 `@file` 传请求 JSON 数组）。
2. **每次 driver 调用的请求数组第一条必须**：`{"method":"tools/call","params":{"name":"store_open","arguments":{"namespace":"clip-api-dispatch","data_dir":"fist-mbt/ns"}}}`。driver 每次 spawn 新 server 进程，`store_open` 是进程内状态不跨调用持久——漏了会路由到 `.fist-mbt/data/` 空库（BUG-420）。
3. **时间戳禁传 now**（BUG-33，服务端盖章）。
4. **ACL 已全部授权**（can_write=true，均在正确库）：team-lead / fist-mbt-planner / fist-mbt-executor / executor-rhop / verifier / **human_steward**（verify 终验身份，fp=6527cca83946fae6）。新身份要先 `agent_acl_grant(agent_id=<原始身份>, namespace="clip-api-dispatch", can_write=true, by="human_steward")`。
5. **Omega 链（21 叶均 [omega:required]，硬约束）**：`claim(assignee=<执行身份>)` → `omega_spec_create(author="human_steward", content=判据原文)` → `omega_spec_review(reviewer="verifier", verdict="approve")` → `execute(deliverable)` → `omega_result_verify(reviewer="verifier", verdict="approve")` → `submit` → `verify(verifier="human_steward")`。禁止伪造 approved、禁止跳过、禁止放宽判据。父任务叶子全绿自动上卷"待验收"，禁止重新 claim（非法转移）；根 T0 omega_enabled=false 走 execute→submit→verify→archive。
6. **content 含 `${}` / `{{}}` / `$$` 时**：bash 单引号内 `$` 仍被 driver 侧解析破坏 JSON → 用 Write 写 JSON 文件 + driver `@路径` 传请求（已验证稳定）。
7. **门禁环境**：`.venv36` = `E:/IDEProjects/AI/vools/.venv36/Scripts/python.exe`（3.6.8 + pyspark 2.4.3）。跑测试必须清 PYTHONPATH：`env -u PYTHONPATH ./.venv36/Scripts/python.exe -m pytest ...`（WorkBuddy shim 注入会导致 `unlink(missing_ok)` TypeError）。`atexit PermissionError`（pytest tmpdir 清理）是 Windows 噪音，非失败。
8. **py3.6 语法守卫**：禁 f-string/walrus/dataclasses/`pathlib.unlink(missing_ok=)`；`ast.NamedExpr` 用 `getattr(ast,"NamedExpr",None)` 守卫。

## 3. 状态快照（实测，19:35）

### 已完成 14 叶（FIST status=已完成，commit 本地落库，未 push）
| 叶 | 内容 | commit |
|---|---|---|
| T0.6.1/6.2/6.3 | export_csv / 花括号 G4 认领补测试 + CHANGELOG 归属 | f90b2fc / f734ac2 / d29ba16 |
| T0.1.1 | pyk `_SUBMODULES` 补 json_udfs/tb_meta/vkit | e592356 |
| T0.1.2 | conftest `_NAMESPACE_SUBPACKAGES` 补 rhop | 7855667 |
| T0.1.3 | A 线门禁（②间歇失败按重跑判据闭环） | （FIST 已完成，无独立 commit） |
| T0.2.1 | `vools/sql_utils.py` discard_comments 薄别名 | 0e6de64 |
| T0.2.2 | `vools/universal_compress.py` 薄适配 + INTENTIONAL_DIFFS | 86f6865 |
| T0.2.3 | `vools/data/vtool.py` core 落位 + `vools.vtool` 惰性注册 | 599ae77 |
| T0.3.1 | vkit 日期函数改调 `vools.datetime` + json_udfs 补差 | d12513f |
| T0.3.2 | 新建 `pyk/vools/pyk/tprobe.py` 表探针（538 行 + 243 行测试） | c1f5711 |
| T0.4.1 | rhop.task ready_rules 纯规则函数搬迁 | 95e4aec |
| T0.4.2 | tasks_dag 搬迁 + look_upon_x 差异核对收口 | da41cf1 |
| T0.4.3 | runclip/deploykit/sftp_* 复用面核对 + 阶段 D 门禁 | 8d53584 |
| T0.7.1 | 边界审视单元 1（ready_rules 四问） | 3e6f80c |

**父任务已上卷"待验收"**：T0.1 / T0.2 / T0.4 / T0.6 —— 各叶子全绿，**待 verify(verifier="human_steward")**，禁止重新 claim。

### 断点 2 叶（FIST status=已领取，工作树有未提交半成品）
| 叶 | 精确断点 | 接班动作 |
|---|---|---|
| **T0.3.3**（pack_adapters + C 线门禁） | `pyk/vools/pyk/pack_adapters.py`(183 行) + `pyk/tests/test_t033_pack_adapters.py`(338 行) **未提交**；FIST 状态「已领取」；**实测 `1 failed, 24 passed`**：`FAILED pyk/tests/test_t033_pack_adapters.py::test_c3_module_does_not_ship_a_second_protocol` → 断言 `'_compress_bytes' not in src` 失败，即模块内出现了协议实现（`_compress_bytes`），违反"协议核心复用 `vools/data/pack.py`、不造第二套协议"判据 | **先修这个失败**：把 `_compress_bytes` 的实现改为转发 `vools.data.pack`（或确认它只是薄封装并被测试认可——需改测试断言则须登记 INTENTIONAL_DIFFS 且不得放宽判据），跑全绿后 commit → Omega 链 execute/result_verify/submit/verify。再做 C 线门禁：真 Spark 冒烟（`tests/_spark_env.py` 前置，local[1] select 1，FAIL 不 skip）+ quinn 22 API 不回归（`pyk/tests/test_quinn.py`）。 |
| **T0.7.2**（边界审视单元 2） | `rhop/tests/test_boundary_d2.py`(338 行) **未提交**；FIST 状态「已领取」 | 跑该测试确认绿 → commit → Omega 链收口 → 再做 T0.7.3（待领取）。 |

### 未开始 5 叶
- T0.5.1–5.3（E 线）：reactive 监控核对（`vools/reactive/monitoring/`）；clip 格式层退化（`vools-clip/vools/clip/` 改薄别名，不再新增 API）；全量门禁（.venv36 全量 pytest 0 failed / import ≤400ms / Clip 真源 mtime 不变 / 不新增 wheel）。
- T0.7.3：边界审视单元 3（`get` 任务读[边界四问]原文）。

### 已验证门禁证据（主会话独立实跑，非口头）
- `vools/tests/test_universal_compress_alias.py + rhop/tests/test_reuse_surface.py + rhop/tests/test_boundary_d1.py` → **45 passed**
- `vools/tests/data/test_vtool.py + universal_compress` → **28 passed**
- `pyk/tests/test_t033_pack_adapters.py` → **1 failed / 24 passed**（上面断点的失败，非环境噪音）
- `test_concurrent_submissions` 间歇性 disk I/O error：执行官基线 worktree 失败 + 主会话 HEAD 单次跑绿 → 定性环境间歇失败，T0.1.3 已按 3 次 ≥2 绿判据闭环。

### 工作树遗留（如实记录，接手勿误判）
- **本计划未提交半成品**（接手第一优先级）：`pyk/vools/pyk/pack_adapters.py`、`pyk/tests/test_t033_pack_adapters.py`（T0.3.3，含 1 例失败待修）、`rhop/tests/test_boundary_d2.py`（T0.7.2）。这三个是本计划产物，须修复/提交/收口；**不要**与下面的"第四路遗留"混淆。
- `M vools/sql/vsql/parser.py`：**第四路 backfill 的 87 行未提交修改**（Trae 主会话授权，非本计划范围）——禁止提交/改动。
- `M .gitignore`：11-24 计划遗留未提交改动（`!vools/db/` 否定规则）——随下一批提交或单独提交，非本计划产物。
- untracked：`vools/sql/backfill.py`、`tests/sql/test_vsql_api_sync_g1_g7.py`、两份 backfill plan/report 文档（第四路）；`AGENTS.md`、`.atomcode/`、`fist-mbt/memory/`、`fist-mbt/server.log`、`fist-mbt/tmp/`——全部记录不碰。
- `vools/db/__pycache__/`：运行产物，勿提交。

## 4. 已裁决口径（接手后沿用，勿重开）

1. **06b9eaa 两处混入**（`export_csv` / 花括号转义）：方案 A 就地认领——已全部完成（F 线三叶）。
2. **DAG 保持现状**：拓扑串行但 `dag_ready` 未阻塞阶段首叶；`dag_publish` 不调用；`goal_drift_check` 假阳性仅记录。
3. **BUG-78 禁动**：`pyk/__init__.py` L135-155 的 py3.6 `__getattr__` 缺口刻意不补；py3.6 下 `from vools.pyk import json_udfs` 仍拿 None 属刻意豁免，deliverable 如实双口径记录即可。
4. **第四路工作树与 `D:/work/Clip` 绝对只读**。
5. **test_concurrent_submissions 间歇失败**：重跑 3 次 ≥2 绿判据（见 §3 进行中断点）。

## 5. 收尾流程（剩余工作做完后）

1. 各 W 级叶子全绿自动上卷"待验收"→ `verify(verifier="human_steward")`（W 级若卡 deliverable 空则先 execute 填交付描述再 verify）。
2. 根 T0：`execute(deliverable=总结)` → `submit` → `verify(verifier="human_steward")` → `archive(by="human_steward")`。
3. 七段式最终报告写到 `fist-mbt/reports/2026-11-25-clip-api-dispatch-report.md`（结果摘要/资源消耗/任务分配/遗留风险/后续建议/超额内容/来源）。
4. CHANGELOG.md 补收尾段；不 push（用户未授权 push）。

## 6. 验收独立性要求

接班 agent 必须以数据库 `get/list` + `git log` 实测为准，**不接受口头"完成"**（本会话曾出现一次通知口径超前于落库的时序差）。verify 前 fresh-eyes 复跑关键测试。
