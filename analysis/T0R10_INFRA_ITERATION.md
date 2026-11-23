# T0R10 — vools actus 基建迭代轮（fist_mbt explore，3 lane + 1 补充）

- 日期：2026-11-23
- fist namespace：`vools-actus-infra`（沿用）；根任务 `T0r3`（用户指令 T0r10），补充取证根任务 `T0r4`
- 编排：publish → task_plan_deep（3 分支 6 叶）→ ACL 授权 4 身份（沿用+新增）→ reserve_scope ×3 → conflicts_check ×3 → claim ×3 → 3 agent 并发 → 统帅终审发现门禁崩点随机 → 追加 T0r4 分段取证 lane
- 性质：**侦察判定轮**——三 lane 全部判定「无需产品代码落地」，1 处文档漂移最小修正

---

## 1. 本轮目标选取（侦察先行）

统帅先核验 git（HEAD=0c3f3b2，工作树仅预置 AGENTS.md）、fist namespace（healthy，无 in-flight）、计划状态：

| 候选 | 实况核验 | 裁定 |
|---|---|---|
| R116 / Find_BUG / 规范 #7 | 上轮已收口（#7 状态列已 ✅） | 排除 |
| future_plan §3 #10 分类体系 | 仍 🔶 但属**设计性排除**（v2.0 保留、执行核心不依赖、不做清单已记录） | 非待办，排除 |
| probe 并发 GC 崩溃 | 上轮记为环境伪影，单独跑 11 passed | **bug 优先 → Lane B 复核** |
| **future_plan 阶段1「迁移 ≥8 真实动作」** | 本仓 actions 仅 6 测试味动作，兄弟仓 Actus 有 112 真实动作 | **唯一实质未落地主线 → Lane A** |
| docs/index 一致性 | 上轮新建 assets-inventory、索引曾重建 | 打磨 → Lane C |

---

## 2. 三 lane 成果（全部「无需产品代码落地」）

### Lane A（T0r3.1.1，r10_stage1）— 阶段1 迁移判定：**C 设计性排除 + 已变相达成**

- 判定：**物理迁移 ≥8 动作进本仓是伪命题**。权威裁定：
  - 本仓 `docs/47 §8` 明写「三批次迁移权威定义在兄弟仓 `Actus/docs/47 §8`，本仓仅登记作用域执行状态」，历史无「迁入本仓」指令。
  - 本仓 6 动作在权威批次 1/2 均为 **0 候选**（6/6 已含 platform、5 个 trusted/audit 均含 tests）。
  - 兄弟仓 `Actus/docs/assets-inventory.md` 快照 included=107（P0=9/P1=41/P2=57）；**统帅复核当前 index（generated_at 11-20）实测 included=118 / verified=94**——门槛「≥8 真实动作」在动作真实归属仓早已达成且远超。
  - 两仓是「库 / 存量动作源」关系（F8：`Actus/docs/39-vools统一合并方案.md`），本仓引擎经 `<ACTUS_REPO_ROOT>/actions/` 零改动消费外部 110+ 真实动作（实测 110+ included / 0 invalid）。
  - 硬迁 8 个会触发 future_plan §5「不为凑动作数造动作」红线，破坏单一真源与测试绑定。
- **统帅纠偏**：报告初稿写「107 included」系历史 docs 快照值，与当前 index 实测 118 有 +11 差额（快照未全量重建）。已按「状态声明=代码真实」修正全部 4 处引用，标注差额，判定不变，以实测 118 为真值。
- 产物：`analysis/R10_STAGE1_PATH.md`（141 行）。

### Lane B（T0r3.2.1，r10_probe）— probe 崩溃判定：**B 环境固有**

- 4 组受控压力探针（单进程高频+GC / 并发嵌套线程池 / GC 风暴竞态 / 严格 ResourceWarning）+ 基线，全部无法复现崩溃；代码层无并发缺陷、无循环引用、无资源泄漏。
- 判定：**不改产品代码/测试**——无证据的防御性改动=churn。
- **统帅终审追加关键证据**（见下 §3）：崩点随机游走 + PyYAML GC，`--ignore` 单文件排除法失效。已修正报告根因段与建议段。
- 产物：`analysis/R10_PROBE_CRASH.md`（151 行 + 统帅补充）。

### Lane C（T0r3.3.1，r10_docs）— 文档/索引一致性：**3 一致 / 1 漂移（已修正）/ 0 需重建**

| 审计项 | 结论 | 处置 |
|---|---|---|
| assets-inventory 16 项路径 100% 存在性 | 漂移 1 处（item#14 兄弟仓测试路径失效） | 最小修正 1 行：删除失效路径，证据来源改「本仓测试实存」，A/B/C 分级与出口结论不变 |
| CHANGELOG Unreleased T0r9 条目 | 一致 | 零改动 |
| `_meta/actions.index.json` stale | 14/14 md5+sha256+fingerprint 全匹配，仅 generated_at 时间戳旧 | 内容不 stale，无需重建；不改生成产物 |
| 根 T0R9 报告门禁数字 | 6271+11=6282 与 artifacts 日志一致 | 零改动 |

- 产物：`analysis/R10_DOCS_AUDIT.md`（121 行）+ `docs/assets-inventory.md` 1 行修正。

---

## 3. 统帅终审关键发现：门禁崩点随机游走（本轮最重要）

**发现过程**：按 bug 优先，统帅在后台跑全量门禁基线（`--ignore=tests/test_probe_parallel.py`，沿用上轮取证方式）。结果**仍崩溃 RC=3**（54% 处），但崩点已转移：

| 轮次 | 崩点 | 崩溃栈顶 | 单独复跑 |
|---|---|---|---|
| T0R9 ×2 | `test_probe_parallel.py` | `probe/__init__.py:222 as_completed` | 11 passed |
| T0r10 | `test_probe_actions.py:477` | **`yaml/scanner.py:289 stale_possible_simple_keys` + `Garbage-collecting`** | 12 passed |

**结论修正**：根因不是「probe 线程池并发」，而是 **Windows Store Python 3.13 在长时 GC 压力下，PyYAML / CPython 对象图遍历触发 `<invalid frame>` 致命错误**；崩点随机落在任何正在 yaml 解析且处于 GC 窗口的测试上。⇒ **排除单个文件无效**，上轮取证法被证伪。

**处置**：
1. 统帅修正 `R10_PROBE_CRASH.md` 的根因段（推翻"崩点固定在 probe 并发"）与建议段（放弃单点排除，改分片取证）。
2. 追加补充 lane T0r4（agent r10_gate）：按测试文件名分片、每片独立 pytest 进程取证，目标拿到本轮完整绿。详见 §5。

---

## 4. 范围审计

| 文件 | lane | 性质 |
|---|---|---|
| `docs/assets-inventory.md` | C | 1 行修正（item#14 失效路径） |
| `analysis/R10_STAGE1_PATH.md` | A | 新报告（统帅修正 107→118 差额） |
| `analysis/R10_PROBE_CRASH.md` | B | 新报告（统帅修正根因+建议） |
| `analysis/R10_DOCS_AUDIT.md` | C | 新报告 |
| `actus/analysis/R10_GATE_EVIDENCE.md` | 补充 lane | 新报告（分段取证，12 片全绿） |
| `analysis/T0R10_INFRA_ITERATION.md` | 统帅 | 本轮总报告 |
| `AGENTS.md` | 预置 | 非本轮产出，排除 |

**产品代码改动：0；测试改动：0；actions 改动：0。**
分段日志 13 份落 `actus/artifacts/r10-gate-seg*.log`（被 .gitignore 忽略，生成产物不入库）。

---

## 5. 门禁与收尾

### 5.1 分段门禁取证（补充 lane T0r4，替代失效的单进程全量）

| 项 | 实测 |
|---|---|
| 首轮单进程全量（基线） | 两次 RC=3 崩溃（崩点随机：probe_parallel → probe_actions），排除单文件无效 |
| 分段方案 | 235 测试文件 → 8 片；seg4 触顶 10min（RC=124）再拆 4a–4e → **12 片有效绿片** |
| 汇总 | **收集 6319 / passed 6314 / skipped 5 / failed 0 / error 0** |
| 核算 | 1121+627+792+(91+179+95+374+92)+731+704+966+542 = 6314；skipped 5（平台前置条件） |
| 与基线对账 | R9 排除 probe_parallel 收集 6308 + 11 = 6319，吻合；本轮未排除任何文件 |
| skip 差异说明 | R9 的 37 skipped 中 32 个为 embedded Python 缺 Tcl 致 GUI 契约跳过；本轮 Store Python 真实目录含 tcl/tcl8.6，GUI 契约实跑通过 ⇒ skip 降至 5。属解释器环境差异，非行为回退 |
| 统帅独立复核 | 逐片汇总行加总 = 6314；seg5 的 `ERROR` 命中系 pytest 汇总行之后的 safe-delete 临时目录回收噪声（731 passed/4 skipped/0 failed），非测试失败；seg4 失效片由 4a–4e 完全覆盖 |

### 5.2 fist 全树收口

- T0r3（主根）+ T0r4（取证根）：叶 → 分支 → 根全 execute→submit→verify「已完成」；health_check `in_flight=0 / ready=8 / grade=healthy`。
- output_validate：A 1/1、B 1/1、C 1/1、取证 2/2 —— **全 l4-pass**。

### 5.3 提交决策

本轮零产品代码/测试/actions 改动，全部为判定报告 + 1 行文档漂移修正。按既有纪律本地提交、不 push（push 需 GITCODE_TOKEN/GITHUB_TOKEN 凭据，用户未要求上线）。

### 5.4 遗留与建议（如实登记，不在本轮擅自改动）

- ~~future_plan §4 阶段1 出口条件措辞仍写「迁移 ≥8 真实动作进资产池」~~ → **2026-11-23 victo 授权后已回写**：`future_plan.txt:68` 改为架构对齐口径（权威在兄弟仓、本仓为消费/治理作用域、门槛已达成、本仓零改动消费 118 外部动作、actions 仅承载测试夹具）。统帅落地时为实测数字加时间戳锚点并替换模糊值，详见 `analysis/R10_STAGE1_PATH.md` §5 更新注。
- future_plan §3 #10 分类体系 🔶 属设计性排除，非待办。
- probe GC 崩溃根治需换 CPython 发行版或改 probe 采集架构，超出本轮；分段取证为现行规避手段。
