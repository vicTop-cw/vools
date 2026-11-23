# R10 文档/索引一致性审计（Lane C · fist 任务 T0r3.3.1）

- 日期：2026-11-23
- 身份：`r10_docs`，namespace `vools-actus-infra`
- 性质：只读审计 + 最小文档修正；**未跑全量门禁**（统帅后台执行），未改产品代码 / tests / actions / 生成产物。
- 审计对象：上轮 T0R9 产出的 `docs/assets-inventory.md`、`CHANGELOG.md` Unreleased、`_meta/actions.index.json`、根 `analysis/T0R9_INFRA_ITERATION.md`。

---

## 1. 审计结果总表

| # | 审计项 | 结论 | 处置 |
|---|---|---|---|
| 1 | `assets-inventory.md` 16 项路径 100% 存在性 + 阶段0出口判定 | **漂移 1 处**（item#14 兄弟仓测试路径失效）；出口判定与 future_plan §4 **一致** | 已做最小修正 1 行（见 §2.3） |
| 2 | `CHANGELOG.md` Unreleased T0r9 条目描述 vs 代码真实 | **一致** | 零改动 |
| 3 | `_meta/actions.index.json` stale（14 action md5） | **内容一致**（14/14 md5+sha256+fingerprint 全匹配）；仅 `generated_at` 时间戳较旧 | 不改生成产物；无需重建（见 §4） |
| 4 | 根 `analysis/T0R9_INFRA_ITERATION.md` 门禁数字 vs artifacts 日志 | **一致** | 零改动 |

汇总：**3 项一致 / 1 项漂移（已最小修正）/ 0 项需重建**。

---

## 2. 审计 1：`docs/assets-inventory.md`

### 2.1 16 项路径 100% 存在性核验

以 `E:/IDEProjects/AI/` 为基准，对 16 项声明的「核心逻辑位置 + 既有测试路径」逐条做 `os.path.isfile` 实核验，并对 item#13 的 `Actus/actions/system/dialog_*.actus.md` 通配做 glob 展开。

- 显式路径：**58 条**（原文档声明），实测 **57 存 / 1 失效**；
- 通配 `dialog_*.actus.md`：**9 个匹配**（alert/confirm/form/input/multi/single/text/toast/wait）；
- 失效项：**item#14** 的 `Actus/tests/test_repo_contracts_r64.py`（兄弟仓 Actus 侧该文件不存在；`Actus/tests/` 下仅 `test_repo_publish.py`、`test_bugreport.py`、`test_mcp_bugreport.py`）。同项另一测试路径 `vools/actus/tests/test_repo_contracts_r64.py` **存在**，故 item#14 证据强度 A 仍成立（核心模块 `repo.py` + 本仓测试文件实存）。

统计核验（含 A/B/C 分级复算）：16 项 = A 9（#1/#6/#7/#8/#9/#12/#13/#14/#15）/ B 7（#2/#3/#4/#5/#10/#11/#16）/ C 0，与文档第 48 行声明「A=9、B=7、C=0」一致。

### 2.2 阶段0出口判定 vs `future_plan §4`

- `future_plan.txt:67` §4 阶段0出口原文：`docs/assets-inventory.md` 盘点 **≥ 10 项**；
- `future_plan.txt:94` §6 止损：盘点后可动作化资产 **< 8 项 → 停**；
- 文档第 47–52 行结论：`16 ≥ 10 达成`、`16 ≥ 8 未触发止损` —— 与 §4/§6 **完全一致**，无漂移。

### 2.3 最小修正清单（本审计唯一文档改动）

| 文件 | 位置 | 修正前 | 修正后 | 理由 |
|---|---|---|---|---|
| `actus/docs/assets-inventory.md:34` | item#14 测试路径列 / 证据来源列 | `...test_repo_contracts_r64.py`；`Actus/tests/test_repo_contracts_r64.py`；证据「双仓测试文件实存」 | 删除失效的兄弟仓路径；证据来源改为「本仓测试文件实存（兄弟仓 `Actus/tests/test_repo_contracts_r64.py` 实测不存，已移除；单仓测试路径仍满足证据强度 A）」 | 只登记有实证资产；消除路径声明与文件系统的不一致。16 项 / A9-B7-C0 / 阶段0达成结论均不变。 |

修正后复验：显式路径 **57 条 / missing = 0**，16 项全部仍满足「核心逻辑位置 + 既有测试路径实证」。

---

## 3. 审计 2：`CHANGELOG.md` Unreleased T0r9 条目

逐条核对第 13–23 行三项声明与代码/测试/索引真实状态：

| CHANGELOG 声明 | 核验方式 | 实测结果 | 一致性 |
|---|---|---|---|
| `validate.py` 新增 `check_orchestration_targets`，kind=bundle 且 deps/members/target 全空 → validate 判错，前移到静态校验 | `grep -n check_orchestration_targets validate.py` | L22 `__all__` 含该函数；L392 `validate_action` step 12b 接线 `errors.extend(check_orchestration_targets(action))`；L1240 定义 `def check_orchestration_targets` | ✅ 一致 |
| 新增 `tests/test_deps_orch_acceptance_r9.py`（9 项） | 读文件 + 数 `def test_` + `@pytest.mark.parametrize` | 6 个 `def test_`；其中 `test_bundle_with_any_target_passes` 参数化 4 例（deps 串 / members list / members 逗号串 / target）→ pytest 收集 **5 + 4 = 9 项**，与「9 项」一致 | ✅ 一致 |
| 共 62 项定向回归全绿 | 交叉核对 future_plan §3 #7 与根 T0R9 报告 §3.1 | future_plan.txt:58 与 T0R9 报告 §3.1 均记「62 项定向回归全绿」（9 新 + 53 契约/族/e2e）；三处文本一致 | ✅ 一致（未重跑门禁，按三处文本交叉） |
| `docs/assets-inventory.md` 16 项（A=9/B=7/C=0），达 §4 ≥10 出口，止损未触发 | 见 §2 | 数量/分级/出口判定均一致；唯一漂移为 item#14 兄弟仓路径，已最小修正，不影响 16 项与出口结论 | ✅ 一致（路径细节见 §2.3） |
| future_plan §3 #7 🔶→✅ | 读 future_plan.txt:58 | 落地状态已为 ✅，明载 `validate.py` 新增 `check_orchestration_targets`、0 bundle 误伤面、62 项回归，与 CHANGELOG 措辞吻合 | ✅ 一致 |

结论：Unreleased T0r9 条目描述与代码/测试/索引真实状态一致，**零改动**。

---

## 4. 审计 3：`_meta/actions.index.json` stale 检查

用只读方式 `build_index(write=False, write_cache=False)` 在内存重建（不落盘），逐 action 对比磁盘索引的 `md5`/`sha256`，并比 `parser_fingerprint`。

- 磁盘 `generated_at` = `2026-11-22T20:11:45+08:00`；实时重建 = `2026-11-23T09:15:12+08:00`；
- actions 数：磁盘 14 / 实时 14；
- **14/14 action 的 md5 + sha256 全部一致，diff = 0**；
- `parser_fingerprint`：磁盘 `42972f4cd19e062d` = 实时 `42972f4cd19e062d`（一致）。

结论：索引**内容不 stale**（14 项内容哈希与当前 action 文件完全匹配、指纹一致）。`generated_at` 仅为时间戳较旧（每次 build 都会刷新为当前时刻，不代表内容变化），**无需重建**。按纪律未改该生成产物（被 .gitignore 忽略，重建属另一 lane）。

> 备注：若团队后续统一刷新时间戳，可由负责索引重建的 lane 执行 `registry build`；本次审计不触发。

---

## 5. 审计 4：T0R9 报告门禁数字 vs artifacts 日志

核对根 `analysis/T0R9_INFRA_ITERATION.md` §3.1「门禁（状态声明 = 实测）」表：

| 报告声明 | 证据来源 | 实测日志 | 一致性 |
|---|---|---|---|
| 排除崩溃文件全量门禁 `6271 passed / 37 skipped / 0 failed`（1466.65s，日志 `r9-gate-no-crash-file.log`） | `artifacts/r9-gate-no-crash-file.log:346` | `================ 6271 passed, 37 skipped in 1466.65s (0:24:26) ================`（无 failed 行，输出即 0 failed） | ✅ 一致 |
| 崩溃文件单独复测 `test_probe_parallel.py` **11 passed**（RC=0） | 旁证 `docs/BASELINE_R10H.md:159`：`test_probe_parallel.py \| 11 \| 2.0 \| passed 11` | 本仓未留存 T0R9 当时的独立复测 stdout 日志；artifacts 内 `r9-full-gate-baseline.log:172` / `r9-full-gate-final.log:173` 记该处 `Windows fatal exception: code 0x80000003`（即崩溃原状，与报告「首次全量在 test_probe_parallel 处崩溃」吻合）。11 项总数由 BASELINE_R10H 旁证 | ✅ 一致（11 项有基线旁证，独立复测日志未留存如实登记） |
| 完整证据链 `6271 + 11 = 6282 passed` | 上述两项 | 算术一致；6271 有原始日志、11 有基线旁证 | ✅ 一致 |
| Lane B 定向 62 passed（9 新 + 53 契约/族/e2e） | 见 §3 | future_plan §3 #7 与 CHANGELOG 同口径，三处一致 | ✅ 一致 |

结论：报告门禁数字与 artifacts 日志**吻合**，**零改动**。唯一需如实登记的事实：崩溃文件「单独 11 passed」的独立复测 stdout 未归档到 artifacts，数字由 `BASELINE_R10H.md` 旁证；不影响 6271 的日志实证与 6282 的算术一致性。

---

## 6. 证据命令汇总

| 用途 | 命令 / 工具 | 关键实测输出 |
|---|---|---|
| 16 项路径存在性 | Python `os.path.isfile(base+p)`（base=`E:/IDEProjects/AI/`） | 原 58 条：57 存 / 1 失效（`Actus/tests/test_repo_contracts_r64.py`）；修正后 57 条：missing=0；`dialog_*.actus.md` glob 9 匹配 |
| A/B/C 分级 | 逐项读 `assets-inventory.md:21-36` 强度列 | A=9 / B=7 / C=0 |
| future_plan 出口/止损 | `Grep` future_plan.txt | L67「≥ 10 项」；L94「< 8 项 → 停」；L58 #7 已 ✅ |
| validate 函数 | `Grep check_orchestration_targets validate.py` | L22 / L392 / L1240 |
| 测试项数 | 读 `test_deps_orch_acceptance_r9.py` | 6 `def test_` + 1 `@parametrize(4)` = 9 collected |
| index stale | Python `indexer.build_index(meta_dir=..., write=False, write_cache=False)` 对比磁盘 json | 14/14 md5+sha256 一致，diff=0，fingerprint 一致，仅 generated_at 时间戳不同 |
| 门禁汇总 | `Grep 'passed\|skipped\|failed' r9-gate-no-crash-file.log` | L346 `6271 passed, 37 skipped in 1466.65s` |
| 11 项旁证 | `Grep '11 passed' actus/` | `docs/BASELINE_R10H.md:159` `test_probe_parallel.py \| 11 \| ... \| passed 11` |
| 崩溃原状 | `Grep test_probe_parallel artifacts/` | r9-full-gate-baseline.log:172 / final.log:173 `Windows fatal exception: code 0x80000003` |

---

## 7. 范围纪律声明

- 产品代码 / tests / actions / `_meta` 生成产物：**零改动**。
- 仅改动：`docs/assets-inventory.md`（1 行最小修正，见 §2.3）。
- 新增本审计报告 `analysis/R10_DOCS_AUDIT.md`。
- `CHANGELOG.md`：审计后**无漂移，未改动**。
- 未整仓格式化、未删文件、未跑全量门禁。

*（审计由 AI 基于本机实证生成，只读核验 + 最小修正，结论可复核。）*
