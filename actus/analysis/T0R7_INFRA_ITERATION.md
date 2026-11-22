# T0R7 — 用户授权修正 + 遗留侦察（fist_mbt explore）

- 日期：2026-11-22
- fist_mbt namespace：`vools-actus-infra`（沿用）
- 根任务：T0r7（用户明确授权修正 ACTUS_SCHEMA_SPEC.md platform 口径 + bug 优先复核遗留）
- 性质：**授权落地 + 诚实侦察**——核心授权项完成；辅助侦察 agent 丢失，如实归档，不伪造结论

---

## 1. 授权目标完成（核心）

用户本轮明确"授权！"——范围 = 上轮请示的 `ACTUS_SCHEMA_SPEC.md:129` platform 5→8 值修正。

### 1.1 改动（唯一一行）

```diff
-| `platform` | enum | ❌ | `desktop` / `web` / `macos` / `harmonyos` / `linux` |
+| `platform` | enum | ❌ | `desktop` / `web` / `macos` / `harmonyos` / `linux` / `windows` / `wsl` / `android` |
```
8 值顺序与实现真源 `constants.py:37-38 PLATFORMS` 完全一致。agent 全文扫描：本文件内 platform 枚举残留已全清；文件外无 5 值残留（其余均已是 8 值）。

### 1.2 重要纠正：❌ 不改（统帅上轮判断有误）

上轮我向用户请示时称"schema required 已含 platform"，**agent 实测推翻此前提**：
- `contracts/action.schema.json` 的 `required = ["id","name","version","trust"]`（统帅亲自复核确认），platform **不在 required**。
- `ACTUS_SCHEMA_SPEC.md` 表头 L120 写"必填"，但注 L134 明确"上表为**最小必要字段**"——与 schema required 是两套口径（反证：description 标 ✅ 却不在 schema required；entry 标 ✅ 但仅 kind=exec 时条件必填）。
- 因此 ❌ 在该表口径下正确，未改；也未添加"schema required 已含 platform"的假注记（会引入新错误）。

**结论：status declaration 与代码真实不一致时，以实测为准。我的上轮描述有误，已纠正。**

### 1.3 零回归

`test_platform_enum_single_source_r6.py` 9 passed（该测试锁 constants/schema/docs47 三方，不覆盖本 spec 文件，仅确认无副作用）。

---

## 2. 辅助侦察（agent 丢失，诚实归档）

### 2.1 executor r98 29F 根因侦察（agent 未回传 → 归档）

派出的只读侦察 agent 未产出、随会话丢失（与 R6/R7 辅助任务同模式），pause→archive 如实归档。统帅以独立探测替代：

| 项 | 统帅实测 |
|---|---|
| 结果 | `29 failed / 11 passed in 4.90s`（`actus/artifacts/r7-r98-probe.log`） |
| 失败覆盖面 | TestExecuteTrust / Concurrency / Idempotent / Deps / OmegaGate / ChildPath / Artifacts / ErrorContracts —— 几乎全部执行契约族 |
| 主导断言模式 | `assert 'failed' == 'ok'`（绝大多数），少数 `assert 'internal' == 'concurrency_limit'` |
| 深度探测 | 首个失败 `test_confirmed_audit_runs:247` 断言 `r['status']=='ok'` 得 `'failed'`，**无 traceback** → executor 正常返回但 status=failed，非崩溃 |

**定性（基于现象，非根因）**：不是测试断言写错，是执行路径普遍返回 failed。根因（fixture 失效 / 依赖缺失 / 契约漂移）**未深挖**，agent 丢失后统帅未越界扩散修改面。**如实标注为未解决遗留，不伪装成已修。**

### 2.2 stale 索引 + docs/47 §4 跨仓引用（agent 未回传 → 归档）

同样随会话丢失，归档。统帅只读核验：`_meta/actions.index.json` 的 `generated_at=2026-11-13T21:03:17+08:00`，确有 stale 迹象（上轮 docs agent 已记录 sha256 与源文件不一致）。本轮未处理。

---

## 3. 门禁核验表

| 门禁项 | 结果 |
|---|---|
| 授权目标修正 | ✅ 5→8 值落地，❌ 口径核实不改（统帅上轮判断被纠正） |
| 零回归 | ✅ platform 单源测试 9 passed |
| fist_mbt 留痕 | ✅ T0r7.1.1 execute→submit→verify "已完成"；两辅助任务 pause→archive |
| 工作树 | ✅ 仅新增 ACTUS_SCHEMA_SPEC.md 1 处改动；T0R6 的 14 处改动全部保留 |
| 未执行 | git add/commit/push/fmt；源码扩散修改 |
| 作用域 | ✅ 严格限定授权文件；未碰 exec r98 测试/索引（agent 只读且丢失） |

---

## 4. 改动清单（本轮新增）

| 文件 | 改动 |
|---|---|
| `actus/vools/actus/ACTUS_SCHEMA_SPEC.md` | 1 行：platform 枚举 5→8 值 |

T0R6 既有 14 处改动未动，继续挂在工作树。

---

## 5. 遗留与下一步

1. **executor r98 29F**（本轮最高优先 bug，未解）：现象已锁定（执行普遍 failed，非崩溃），根因待查。建议下轮**派单一主目标 agent 深挖**（不要并行辅助任务——反复丢失），先定位 fixture/依赖/契约漂移哪一类，再决定是否修测试或修源码。
2. **stale 索引**：`_meta/actions.index.json` generated_at 11-13，需重建（改 actions usage 后索引 stale）。下轮随 exec r98 一并处理。
3. **docs/47 §4 跨仓引用**：仍待 owner 裁定（vools 侧新 docs/47 无 §4，权威在兄弟仓）。
4. **提交决策**：T0R6 14 处 + T0R7 1 处 = 15 处改动未 commit，等 owner 决定。
5. **流程教训（三连验证）**：辅助 agent 反复随会话丢失（R6 T0.3.1、R7 T0.2.1/T0.3.1、T0r7 两辅助）。**后续只派主目标 agent，辅助项统帅内嵌处理或明确放弃**，避免空等 10 分钟。
