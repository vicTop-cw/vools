# R9 / T0r2.2.1 — deps 语义与编排验收强制（future_plan §3 #7）

- 身份：lane_deps_verify（Lane B）
- 作用域：`vools-actus-infra` / actus 子项目 `E:/IDEProjects/AI/vools/actus`
- 判定：**A — 确属静态校验缺口，已最小补强并落地回归测试**
- 日期：2026-11-22

---

## 1. 侦察结论（代码真实，非读码推断）

### 1.1 关键文件与真实位置

任务书指称的 `vools/actus/validator.py` 在本仓**不存在**；真实实现文件是
`vools/actus/validate.py`。`indexer.py:23` 实际为：

```python
from .validate import (
    validate_action, validate_graph, analyze_graph,
    resolve_test_binding, governance_notices, split_validation,
)
```

`indexer.py:749`：`graph_issues = analyze_graph(valid_actions)`。

### 1.2 现行校验分工（补丁前）

| 层 | 函数 | 对编排动作做了什么 | 缺什么 |
|---|---|---|---|
| 单动作 schema | `validate_action`（`validate.py:287`） | 必填 id/name/version/trust + platform + kind 合法性 + entry（仅 exec）+ Ω-gate（bundle 有 entry 时） | **不检查 bundle 是否声明任何编排目标** |
| Ω-gate 契约 | `check_omega_gate`（`validate.py:1207`） | bundle 有 entry 且无 contract/data.status → 错误；**无 entry 的 bundle 直接豁免** | 只管容错解包，不管有没有成员 |
| 治理提示 | `governance_notices`（`validate.py:1236`） | 普通带 deps 动作缺契约 → notice（不判失败，docs/47 §5 明确规定） | 无（符合设计） |
| 图级 | `validate_graph` / `analyze_graph`（`validate.py:1258/1317`） | deps 存在性 + 环检测 + 下游传播 | 无（#7 口径即「图校验沿用 analyze_graph」，不改） |
| 执行期 | `executor._execute_bundle_kind`（`executor.py:172`） | bundle 用 **members / target**（非 deps）取成员；空成员 → `param_invalid` | 运行期才拒绝，validate 阶段放行 |

### 1.3 规范与契约口径

- `future_plan.txt` §3 #7：修正方向「deps = 动作间依赖（execute 目标），薄编排动作必须列出 deps 并含验收」；
  落地状态 🔶：「语义写入 docs/47 §5；引擎层依赖图校验沿用 analyze_graph，**编排验收未强制**」。
- `contracts/action.schema.json`：`required = ["id","name","version","trust"]`（**platform/deps/kind 均不在 required**）；
  `deps` 为 `array<string>`、`default: []`、无 `minItems`；`kind` enum 含 `bundle`；仅 `kind=exec` 时 `allOf` 追加 `entry` required。
  → schema 层不可能强制 bundle 有 deps。
- `docs/47-资产化治理规范.md`（Actus 权威仓）§5：bundle 必须声明 Ω-gate 契约；普通带 deps 动作缺契约只是 notice。
- `tests/test_kind_family_e2e.py::BUNDLE_ACTION`：合法 bundle 样例用 `members: [myapp.target, myapp.link]`，**无 deps**。
  → 「bundle 无 deps」本身不是错，members 是 executor 的成员真源。

### 1.4 漏洞的精确界定

探针与执行器交叉验证后，缺口**不是**笼统的「bundle 没写 deps」——
`members`/`target` 非空时无 deps 是合法编排（`executor` 与 e2e 样例均如此）。
真正的缺口是：

> **空编排（kind=bundle 且 deps / members / target 三者全空）在 validate_action
> 与 analyze_graph 双层绿灯，直到 executor._execute_bundle_kind 才以
> param_invalid 拒绝。** 这使空编排在索引/MCP 目录被当作可用资产，违反 #7
> 「薄编排动作必须列出 deps 并含验收」的强制意图。

---

## 2. 语言层探针（最小复现，实测输出）

环境：`/c/Users/victo/AppData/Local/Microsoft/WindowsApps/python.exe`（3.13.14）；
隔离：`tests/_ai_local_bootstrap.install()`；构造最小 `Action` 字典直接调 `validate_action(check_index=False)`。

### 2.1 补丁前

```
S1 bundle 无 deps 无 entry
validate_action errors: []
governance_notices   : ['info: 缺 usage 字段——建议补一行可执行调用示例（docs/47 §3.5）']
S2 bundle 无 deps 有entry+契约 -> []
S3 bundle deps=[a,b]            -> []
S4 exec deps=[demo.a]           -> [usage notice, Ω-gate notice]（无真实错误）

analyze_graph:
S1 analyze_graph: {}
missing dep analyze_graph: {'demo.probe': {'code':'dependency_missing', ...}}
```

结论：空 bundle 全程绿灯，确认缺口存在。

### 2.2 补丁后（同一探针）

```
S1 bundle 全空目标 -> real: ['deps: kind=bundle 编排动作未声明任何执行目标 ...']  ← 已拦截
S2 bundle deps=[a,b]        -> real: []
S3 bundle members=[a]       -> real: []
S4 bundle members=逗号串     -> real: []
S5 bundle target=a          -> real: []
S6 exec deps=[a]            -> 无 deps 类错误（仅探针自身缺 block 的 entry 提示）
S7 exec 无 deps             -> 同上
check_orchestration_targets in __all__: True
```

---

## 3. 三向判定

- **A（采纳）**：确属静态校验缺口，且可安全最小补强。
  - 安全依据：存量 14 个动作（`_meta/actions.index.json`）kind 分布 `exec:5 / template:5 / demo:4`，
    **0 个 bundle、0 个带 deps** → 新规则对存量零误伤。
  - 兼容依据：接受 `deps` / `members` / `target` 任一非空，保留 executor 的 members 真源与 e2e 合法样例。
  - 对齐依据：把 executor 运行期已有的 `param_invalid` 拒绝前移到 validate，消除「validate 绿灯、execute 红灯」不一致。
- **B（不采纳）**：若判定「deps 本就可选 / bundle 语义用 members」而完全不改，会留下已实证的
  「空编排绿灯进目录」缺口，#7 状态无法从 🔶 收敛到 ✅。本补丁已通过「接受 members/target」规避
  bundle 语义差异这一误伤面。
- **C（不采纳）**：改动仅在 `validate.py` 新增一个纯函数并在 `validate_action` 内接线，
  不触碰 schema / executor / indexer，不改变对外 API，误伤面经实测为零。

---

## 4. 改动清单（严格在授权范围内）

| 文件 | 改动 | 说明 |
|---|---|---|
| `vools/actus/validate.py` | `__all__` 增 `check_orchestration_targets` | 导出新判定函数 |
| `vools/actus/validate.py` | 新增 `check_orchestration_targets(action)`（置于 `check_omega_gate` 之后） | 约 35 行：bundle 三目标字段全空 → `deps:` 真实错误 |
| `vools/actus/validate.py` | `validate_action` step 12 后插入 step 12b | 接线，最小侵入 |
| `tests/test_deps_orch_acceptance_r9.py` | **新建** | 9 项回归，锁定空编排打回 + 三目标兼容 + 非 bundle 不误伤 + 图级不变 |
| `analysis/R9_DEPS_ACCEPTANCE.md` | **新建** | 本报告 |

**未改**：`indexer.py` / `executor.py` / `contracts/action.schema.json` / 其它 tests /
`CHANGELOG` / `docs` / `Find_BUG`；未整仓格式化；未删任何文件。

> 注：任务书授权路径写作 `vools/actus/validator.py`，本仓真实文件为 `vools/actus/validate.py`
> （`indexer.py:23` 实证）；补丁落在真实文件上。

---

## 5. 回归结果

命令（统一使用指定解释器 + `-o addopts=""`，仅定向子集，未跑全量门禁）：

```
PY=/c/Users/victo/AppData/Local/Microsoft/WindowsApps/python.exe
$PY -m pytest tests/test_deps_orch_acceptance_r9.py -o addopts="" -q
# 9 passed in 7.65s

$PY -m pytest tests/test_validate_contracts_r32.py tests/test_kind_family_e2e.py tests/test_kind_family.py -o addopts="" -q
# 53 passed in 50.55s
```

合计 **62 项定向测试全绿**。全量门禁由统帅在后台执行，本 Lane 未运行。

---

## 6. 状态声明

`future_plan.txt` §3 #7 的 🔶 差距「编排验收未强制」已由本补丁在单动作静态校验层收敛：
空编排动作现在被 `validate_action` 判为真实错误（`deps:`），
而 `members`/`target`/`deps` 任一非空的编排与所有存量动作行为不变。
文档（`docs/47 §5` / `future_plan.txt` 状态列）与 `CHANGELOG` 按范围纪律**未改**，
留待统帅统一回写。
