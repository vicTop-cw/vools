# T0R8 — 「都处理掉」全遗留清零轮（fist_mbt explore）

- 日期：2026-11-22
- fist_mbt namespace：`vools-actus-infra`（沿用）
- 根任务：T0r8（用户指令"都处理掉"——exec r98 29F + stale 索引 + docs/47 §4 + 提交决策）
- 提交：`b3d18ae`（17 文件，+734/−9）
- 性质：**收口轮**——所有遗留项清零，全部门禁绿，成果已提交

---

## 1. 遗留清零总账

| 遗留项 | 来源 | 处置 | 状态 |
|---|---|---|---|
| executor r98 29 failed | T0R7 未解 | 根因坐实 + 修复 | ✅ 29F→40 passed |
| stale actions.index.json | T0R6 遗留 | 重建（generated_at 11-13→11-22） | ✅ |
| docs/47 §4 跨仓引用悬空 | T0R6 遗留 | 补 §4 跨仓指针 | ✅ |
| 15 处未提交改动 | T0R6/T0R7 | 范围审计 + commit b3d18ae | ✅ |

---

## 2. exec r98 29F：根因与修复（主目标，单一 agent）

### 2.1 根因：测试过期（fixture mock 签名未随实现契约更新）

证据链（agent 探针 + 统帅复核）：

| 证据 | 内容 |
|---|---|
| 旧签名 mock 探针 | `status=failed, code=internal, message="<lambda>() got an unexpected keyword argument 'write_cache'"` |
| 对齐签名 mock 探针 | 同一 execute 调用 → `status=ok` |
| 实现调用点 | `executor.py:662` → `scan_actions(actions_dir, validate=False, write_cache=False)` |
| 真实签名 | `indexer.py:475-477` `scan_actions(..., write_cache: bool = True, ...)` —— 传参合法 |
| 兜底 | `executor.py:766-770` 任意异常收敛为 `status=failed, code=internal` |
| 变更源 | HEAD `0c09205`（G1 双缓存泄漏修）把调用改为带 `write_cache=False` |
| 过期点 | `test_executor_contracts_r98.py:69` 的 mock `lambda d, validate=False: {}` |

**为什么"普遍 failed"**：L662 在 trust/concurrency/idempotent/Ω-gate/visibility 等所有门禁之前，任何走到主流程的用例都先撞 TypeError 被兜底成 internal。提前 return 的 11 个用例通过——与实测 29F/11P 完全吻合。

### 2.2 修复（最小，仅测试文件一行 + 注释）

```diff
- monkeypatch.setattr(ex, 'scan_actions', lambda d, validate=False: {})
+ monkeypatch.setattr(ex, 'scan_actions',
+                     lambda d, validate=False, write_cache=True: {})
```

**不改实现的理由**：`0c09205` 是明确的泄漏修，`scan_actions` 已同步加形参，executor 传参合法。回退实现 = 回退泄漏修复。未放宽任何断言、未删用例、未加 skip——40 个原样断言全通过。

### 2.3 实测

| 阶段 | 结果 |
|---|---|
| 修复前（统帅探测） | 29 failed / 11 passed |
| 修复后（agent） | 40 passed |
| 统帅独立复测（r98+r69+r99） | **137 passed / 0 failed，EXIT=0** |
| 提交前门禁（r98+错误码+platform） | **91 passed / 0 failed，EXIT=0** |

---

## 3. stale 索引重建（统帅内嵌）

- 只读评估：`build_index(write=False)` 对比——14 action 不变，仅 6 个的 `sha256/usage/md5` 变化（正是 T0R6 改 usage 的 6 个），无新增/删除，护栏成立。
- 落盘：`build_index(write=True, atomic_write=True)`，14 actions。
- 确认：`generated_at` 11-13 → **11-22T20:11:45+08:00**，usage 已含 `CLI 可执行示例: actus run ...`。
- 该文件被 `.gitignore`（`actus/_meta/`）忽略——生成产物不入库，符合设计。

---

## 4. docs/47 §4 跨仓引用（统帅裁定）

**裁定**：补指针，不复刻。`contracts/action.schema.json:399/428` 引用 `docs/47 §4`（meta.tests 路径绑定），权威定义在兄弟仓 `Actus/docs/47-资产化治理规范.md:53 §4「trust↔测试绑定」`。本仓 docs/47 是 platform 真源镜像页，只承载 §2/§3/§8；新增 §4 节作为跨仓指针，明确"引用方以兄弟仓权威 §4 为准，避免双份文档漂移"。符合项目"薄封装层"哲学。

---

## 5. 门禁与提交

| 门禁项 | 结果 |
|---|---|
| 统帅独立复测 | 137 passed（r98+r69+r99） |
| 提交前门禁 | 91 passed（r98+错误码+platform） |
| output_validate | 3/3 pass（l4-pass） |
| fist_mbt | T0r8.1.1 execute→submit→verify "已完成" |
| 范围审计 | 18 条目全部为 T0R6-R8 成果；预置 AGENTS.md 排除 |
| commit | `b3d18ae`，17 文件 +734/−9 |
| 提交后工作树 | 仅 `?? AGENTS.md`（预置，非本轮产出） |

---

## 6. 剩余状态

**遗留清零。** 无未处理项。工作树仅预置 AGENTS.md（历来如此，非本轮范围）。

提交 `b3d18ae` 为本地提交，未 push（push 需环境变量凭据，用户未要求上线）。如需发布到远端，按 AGENTS.md 用 `GITCODE_TOKEN`/`GITHUB_TOKEN` 环境变量认证。

---

## 7. 流程复盘

- **单一主目标 agent 策略奏效**：本轮只派 r98 一个 agent，它一次性完成定位+修复+回归；前几轮并行辅助 agent 反复丢失的问题未再出现。
- **根因分析用探针说话**：agent 用临时 Python 探针拿到 executor 返回的 error 字段（旧签名 TypeError vs 新签名 ok），一步锁定"测试过期"而非"实现 bug"，避免误改实现、回退泄漏修复。
- **护栏三步法**：只读评估（build_index write=False 对比）→ 确认差异范围 → 才落盘。索引重建零风险。
