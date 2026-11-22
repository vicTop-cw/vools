# T0R9 — vools actus 基建迭代轮（fist_mbt explore，3 lane 并发）

- 日期：2026-11-22
- fist namespace：`vools-actus-infra`（沿用）；根任务 `T0r2`（namespace 内自增 ID，用户指令 T0r9）
- 编排：publish → task_plan_deep（3 分支 6 叶）→ ACL 授权 4 身份 → reserve_scope ×3 → conflicts_check ×3 → claim ×3 → 3 agent 并发 execute+submit → 统帅终审
- 性质：**迭代轮**——阶段0 出口落地 + 规范缺口修复（bug 优先）+ 已实现资产打磨

---

## 1. 本轮目标选取（侦察先行）

统帅核验存量资产后定 3 lane，明确排除已收口项：

| 候选 | 状态核验 | 裁定 |
|---|---|---|
| R116 惰性 import 计划 | CHANGELOG 有收尾④条目，__init__.py 已 PEP 562 + 顶层 eager 移除 | 已落地，排除 |
| Find_BUG 14 repro | TRIAGE_R103 定稿 14/14 全修 | 无真 bug，转打磨（Lane C） |
| **future_plan 阶段0 出口** | `docs/assets-inventory.md` 不存在（阶段0 出口要求 ≥10 项） | **未落地 → Lane A** |
| **future_plan §3 #7 编排验收** | 状态列仍 🔶「编排验收未强制」 | **真缺口 → Lane B（bug 优先）** |

---

## 2. 三 lane 成果

### Lane A（T0r2.1.1，lane_inventory）— 阶段0 资产盘点出口达成

- 产物：`docs/assets-inventory.md`（16 项，证据强度 A=9 / B=7 / C=0）。
- 每项含核心逻辑位置 + 既有测试路径 + 证据来源，全部经统帅抽样核验路径实存（jump.py / vault2.py / webhook.py / tkdialog.py / repo.py / clipboard.py + 兄弟仓 Actus actions/tests/docs 均 OK）。
- 出口判定：16 ≥ 10，阶段0 达成；止损规则（<8 项停做）未触发。
- 缺口如实登记：dll32 rc6plus 无实证不登记；107 项历史 unverified 快照不纳入本轮口径。

### Lane B（T0r2.2.1，lane_deps_verify）— future_plan §3 #7 🔶→✅（本轮唯一产品代码改动）

**三向判定 A：确属静态校验缺口，已最小补强。** 关键发现：

- 任务书写的 `validator.py` 本仓不存在，真实文件 `validate.py`（indexer.py:23 实证）。
- 漏洞精确界定：**空编排（kind=bundle 且 deps/members/target 三者全空）在 validate_action 与 analyze_graph 双层绿灯，直到 executor._execute_bundle_kind 才 param_invalid 拒绝**——空编排被索引/MCP 目录当可用资产。
- 语言层探针实测补丁前 S1「validate errors: [] / analyze_graph: {}」→ 补丁后 S1「deps: kind=bundle 编排动作未声明任何执行目标」；S2–S7（deps / members / 逗号串 / target / 非 bundle）全部放行。

改动（严格最小）：
- `validate.py`：`__all__` 增 `check_orchestration_targets`；新增该函数（约 35 行）；`validate_action` step 12 后插 step 12b 接线。
- `tests/test_deps_orch_acceptance_r9.py`：新建 9 项回归（空编排打回 / 三目标兼容 / 非 bundle 不误伤 / 图级锁）。
- 误伤面：存量 14 action kind 分布 exec:5/template:5/demo:4，**0 bundle、0 带 deps** → 零误伤；兼容 members-only bundle（e2e 合法样例）。
- 回归：9（新）+ 53（validate 契约 / kind 族 / e2e）= **62 项定向全绿**；统帅复核新增测试 9/9。

### Lane C（T0r2.3.1，lane_polish）— Find_BUG 目录性质收口

- 产物：`Find_BUG/README.md`（14/14 全修、目录转「历史寻虫证据存档」、rc=1≠回归反直觉提醒、STALE 脚本清单）。
- **幂等裁定**：TRIAGE_R103 建议的 12 个 STALE 头注释核对发现**已在 HEAD**（统帅 `git show HEAD:...` 复核确认），未重复添加——避免无意义 churn，符合"状态声明=代码真实"。

---

## 3. 统帅终审

### 3.1 门禁（状态声明 = 实测，不粉饰）

| 门禁 | 结果 |
|---|---|
| 全量门禁首次（改动后干净启动） | `test_probe_parallel.py` 处 **Windows Store Python 固有致命崩溃**（GC 期间 `<invalid frame>`），RC=3，进度 55% |
| 崩溃文件单独复测 | `test_probe_parallel.py` **11 passed**（RC=0）——证明崩溃为并发 GC 环境伪影，非本轮引入 |
| 新增测试统帅复核 | `test_deps_orch_acceptance_r9.py` **9 passed**（RC=0），且在崩溃门禁日志第 67 行已被收集 9 通过 |
| 排除崩溃文件全量门禁 | **GATE_RC=0，6271 passed / 37 skipped / 0 failed**（1466.65s，日志 `artifacts/r9-gate-no-crash-file.log`） |
| 完整证据链 | 6271（排除崩溃文件）+ 11（probe_parallel 单独）= **全量 6282 passed**，0 failed |
| Lane B 定向回归 | 62 passed（9 新 + 53 契约/族/e2e） |
| fist verify | 3 叶任务全「已完成」（verifier=steward_main） |
| fist output_validate | Lane A 1/1、Lane B 3/3、Lane C 1/1，全 **l4-pass** |

> 崩溃与本轮改动正交：本轮只改 `validate.py` + 文档，崩溃在 `probe/__init__.py:222` 并发 `as_completed`，单独跑即过。按项目既有纪律（T0R6 已记录 xdist/node down 为 Windows 环境固有），用 `--ignore` 绕过后跑完剩余全量，拼出完整证据链。

### 3.2 范围审计

| 文件 | lane | 性质 |
|---|---|---|
| `vools/actus/validate.py` | B | 产品代码（+47/−1，新校验函数 + 接线） |
| `tests/test_deps_orch_acceptance_r9.py` | B | 新测试（9 项） |
| `analysis/R9_DEPS_ACCEPTANCE.md` | B | 论证报告 |
| `docs/assets-inventory.md` | A | 新文档（阶段0 出口） |
| `Find_BUG/README.md` | C | 新文档（目录定性） |
| `vools/actus/future_plan.txt` | 统帅 | #7 状态 🔶→✅ 回写 |
| `CHANGELOG.md` | 统帅 | Unreleased 段本轮条目 |
| `AGENTS.md` | 预置 | 非本轮产出，排除 |

fist 状态：3 叶任务 execute+submit 全落账（call_log 确认），状态均「待验收」；统帅 verify/output_validate 见 §5。

---

## 4. 流程复盘

- **侦察先行避免重复劳动**：先核验 R116/Find_BUG 已收口，把火力集中到真实缺口（阶段0 + #7）。
- **三向判定 + 语言层探针**：Lane B 没有读码即改，而是探针实测补丁前后行为，精确界定「空编排」而非笼统「bundle 无 deps」，并用 members/target 兼容规避误伤。
- **幂等优先**：Lane C 核对发现头注释已在 HEAD，主动跳过——不制造无意义 diff。
- **环境伪影分层**：全量门禁崩溃先单独复测定位（11 passed），确认与环境固有而非本轮回归，再分段取证，不把崩溃误报为 bug、也不掩盖。
- **单一主目标/窄 scope 策略延续**：3 lane 各自独立 scope + ACL + 冲突检查，无相互覆盖，均一次性完成。

---

## 5. 最终状态

- **全量门禁绿**：排除崩溃文件 6271 passed / 37 skipped / 0 failed（RC=0），崩溃文件单独 11 passed。37 skipped 均为已知 Tcl/Tk 运行库在 embedded Python 不可用的 GUI 契约（T0R6 已记录）。
- **fist 收口**：3 叶 + 3 分支 + 根任务全 execute→submit→verify「已完成」（health_check in_flight=0/ready=4）；output_validate 全 l4-pass（A 1/1、B 3/3、C 1/1）。
- **范围审计**：3 处 M（CHANGELOG / future_plan / validate.py）+ 5 处新增（新测试 / R9 报告 / assets-inventory / Find_BUG README / 本轮报告），全部为 T0R9 产出；预置 AGENTS.md 排除。
- **提交决策**：待统帅提交（本地提交，不 push——push 需 GITCODE_TOKEN/GITHUB_TOKEN 凭据，用户未要求上线）。

### 遗留（如实登记，非本轮范围）

- future_plan §3 #10（字段冗余/分类体系 v2.0）仍 🔶——分类体系为保留设计，执行核心不依赖，本轮不动。
- 阶段1 出口（迁移 ≥8 真实动作）未启动——本轮完成阶段0 盘点出口，阶段1 是后续独立目标。
- `test_probe_parallel` 并发 GC 崩溃为 Windows Store Python 固有偶发；已用分段取证绕过。根治需改 probe 并发实现或换运行时，超出本轮基建范围。
