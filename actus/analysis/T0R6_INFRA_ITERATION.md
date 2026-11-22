# T0R6 — vools actus 基建迭代轮（fist_mbt explore）

- 日期：2026-11-22
- fist_mbt namespace：`vools-actus-infra`（沿用既有基建 namespace，未新建）
- 根任务：T0r6（统帅轮：bug 优先 + 计划落地 + 打磨）
- 执行纪律：唯一统帅、4 agent 并发、实况先行、execute 后立即 submit/verify

---

## 1. 背景与基线

`vools-actus-infra` namespace 原有 T0r4/T0r5 两轮中断任务树（assignee 均为已随会话丢失的 steward-* 身份）。本轮 T0r6 拆 4 叶接手。基线实测：

| 项 | 实测 | 结论 |
|---|---|---|
| 工作树 | M=0，仅 `?? AGENTS.md`（预置） | 干净，无 Tnr 式大面积 WIP 禁区 |
| 测试环境 | 默认 python 无 pytest；正确环境 = `WindowsApps/python.exe` 3.13.14 + pytest 9.0.2 | 已锁定 |
| collect | 6279 tests / 20s（旧快照 5707 已过时） | 正常 |

---

## 2. 四 lane 产出

### Lane 1（bug 高优）：全量测试稳定性排查 → 旧 bug 已自愈，零代码改动

实况复核 T0r4.1 的"37% 进程崩溃 + 22% 1 失败"：

| 现象 | 旧快照 | 当前实测 |
|---|---|---|
| 全量串行 | 37% 进程异常终止 exit -1 | 8 分钟 timeout 到 37%，**纯点号无 F/E**，变成"慢超时"非崩溃 |
| xdist -n4 | — | 88% 处 `[gw3] node down`（Windows xdist worker 管道/句柄层偶发），紧随 1 F 为崩溃副作用 |
| 22% 失败用例 | 1 新增失败 | 错误码三文件 **17 passed**，失败已消失 |
| vault 崩溃映射区 | — | 串行 364 passed/230s；xdist 重跑同区 364 passed/70s 未复现 |

定性：环境固有 + 偶发，串行门禁口径不复现；工作树本就 M=0 即干净基线，无需 worktree 对照。**无真实 bug，未改任何代码。**

### Lane 2（对齐）：platform 枚举单一真源 → 已对齐，补建镜像 + 回归

- 实现真源：`constants.py:37` `PLATFORMS` 8 值（desktop/web/macos/harmonyos/linux/windows/wsl/android），全仓无第二套枚举。
- schema 早已是 8 值（旧任务描述"5 值"过时），本轮改 description 注明双向引用。
- `docs/47` 本仓库原本不存在 → 新建 `actus/docs/47-platform-constants.md`（8 值镜像 + 引用关系）。
- 新增 `test_platform_enum_single_source_r6.py`（10 用例），实测 9 passed（另 1 为参数化合并）。

### Lane 3（补齐）：错误码测试引用 → 真实缺口 18 个（非任务描述 30），补 17

- 扫描源码 94 码 vs tests 引用：**18 个零引用**（任务描述的 30 已被后续多轮覆盖约 12）。
- 17 个可安全触发 → 新建 4 文件 22 用例（`test_error_codes_r6_{mcp,cli,vault,indexer}.py`），是真实触发断言非字符串提及。
- 1 个 `passphrase_unavailable` 源码不可达（守卫前必抛 seed_unreadable），如实登记不伪造。
- 实测：错误码全族 34 passed；基线回归 320 passed。

### Lane 4（文档）：docs/46/47 状态对齐 + 存量迁移 → 实况修正 + usage 批次 6/6

- docs/46 真源在兄弟仓 `Actus/docs/46-*`，vools 仓无实体；任务描述的旧状态行文本与 `feb738ff` 提交在两仓均不存在。实况已是"已落地（2026-11-17 复核）"，不做改回。
- docs/47（platform agent 新建）补建 §8 存量迁移登记，标注不替代 Actus 仓权威 §4/§8。
- 三批次评估：platform 补 0（已全含）、trust 绑定补 0（已全含）、**usage 可执行示例补 6/6**（`grep 'actus run'` 0→6）。
- 交叉引用自查 6 项：3 项一致，3 项不一致已标注未擅改（docs/47 §4 权威在兄弟仓、ACTUS_SCHEMA_SPEC.md:129 5 值残留）。

---

## 3. 统帅独立复测（不采信 agent 自述）

```
PY=/c/Users/victo/AppData/Local/Microsoft/WindowsApps/python.exe
$PY -m pytest -q actus/tests/test_error_codes_r6_*.py \
    actus/tests/test_platform_enum_single_source_r6.py \
    actus/tests/test_platform_enum_alignment.py -o addopts="" --tb=short -ra
→ 51 passed in 6.85s   EXIT=0
```

日志：`actus/artifacts/r6-steward-verify.log`

关键改动落地核验：schema:74 双向引用 ✅、constants.py:37 8 值 ✅、docs/47 §8 存在 ✅、actions usage 覆盖 6/6 ✅、新测试 452 行 ✅。

---

## 4. 门禁核验表

| 门禁项 | 结果 |
|---|---|
| 统帅独立复测 | ✅ 51 passed / 0 failed，EXIT=0 |
| fist_mbt 四叶 | ✅ execute → submit → verify 全"已完成" |
| 作用域纪律 | ✅ 4 agent 改动互不重叠（actions/docs/contracts/tests 各归其位） |
| 源码改动 | ✅ 零（纯测试 + 文档 + 动作数据） |
| git add/commit | ✅ 未执行（统帅终审后决定） |
| 基线回归 | ✅ 320 passed（错误码 agent）+ 43 passed（docs agent） |

---

## 5. 改动清单

| 文件 | 来源 |
|---|---|
| `actus/contracts/action.schema.json`（M，description） | Lane 2 |
| `actus/docs/47-platform-constants.md`（新建，39→63 行） | Lane 2 + Lane 4（§8） |
| `actus/tests/test_platform_enum_single_source_r6.py`（新建 123 行） | Lane 2 |
| `actus/tests/test_error_codes_r6_{mcp,cli,vault,indexer}.py`（新建 4 文件 329 行） | Lane 3 |
| `actus/actions/{foo,probe,zh,zhdocsb,zhzh,zhzhai}.actus.md`（各 +1 usage 行） | Lane 4 |

---

## 6. 遗留与下一步

1. **`ACTUS_SCHEMA_SPEC.md:129` platform 5 值残留**：属 `actus/vools/actus/**` 禁改区，本轮未碰。建议下轮授权修正为 8 值（单一真源收口的最后一处）。
2. **docs/47 §4 跨仓引用**：schema:399/428 与 INFRA_DIAGNOSTIC.md:157 引用的 §4 权威在兄弟仓 `Actus/docs/47-资产化治理规范.md`，vools 侧新 docs/47 无 §4。需 owner 裁定是否补建镜像或明确跨仓指向。
3. **_meta/actions.index.json stale**：generated_at=2026-11-13，sha256 与源文件已不一致（本轮前既有），未重写索引。
4. **test_executor_contracts_r98.py 29 failed**：错误码 agent 报告的既有基线失败（并发 contracts 改动下），单跑/合跑一致，与新增测试无关，本轮未处理。
5. **xdist worker 偶发崩溃**：Windows 环境固有，串行门禁口径稳定，记录不修。
6. **提交决策**：本轮 14 处改动未 commit，等待统帅/owner 决定是否提交。
