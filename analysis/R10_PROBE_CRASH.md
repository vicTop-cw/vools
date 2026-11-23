# R10 — `test_probe_parallel.py` 并发 GC 崩溃判定报告

- 日期：2026-11-23
- 轮次：T0r10 / Lane B（fist 任务 `T0r3.2.1`，namespace `vools-actus-infra`，agent `r10_probe`）
- 范围：仅侦察 + 三向判定 + 报告；零产品代码 / 零测试改动
- 对象：`vools/actus/probe/__init__.py` 并行段 + `actus/tests/test_probe_parallel.py`

---

## 1. 现象回溯

T0R9 两次全量门禁均在 `tests/test_probe_parallel.py` 触发 **Windows Store Python 致命崩溃**：

- 崩溃形态：GC 期间 `<invalid frame>`，进程 RC=3，进度约 55%。
- 崩溃栈指向 `vools/actus/probe/__init__.py:222`（`concurrent.futures.as_completed`）
  与 `:208`（`_task`）。
- 该文件**单独跑稳定通过**：历史连测 3 次均 11 passed（≈1.25s），本轮复验同样 11 passed。
- 排除该文件后全量门禁 RC=0（6271 passed / 37 skipped / 0 failed）。
- 历史定性（`analysis/T0R9_INFRA_ITERATION.md` §3.1、§5）：
  「并发 GC 环境伪影，非本轮引入」，「根治需改 probe 并发实现或换运行时，超出本轮基建范围」。

本轮任务：在不改运行时前提下，评估是否可在代码层最小修复；用探针证据做三向判定。

---

## 2. 崩溃点代码机理

`probe()` 并行段（`probe/__init__.py:199-238`）：

```python
workers = max(1, min(_MAX_PROBE_WORKERS, len(probers)))   # =10
progress_lock = threading.Lock() if verbose else None
results_by_index = [None] * len(probers)

def _task(index, ProberClass):                            # :207
    results = _run_prober(ProberClass)
    ...
    return index, results

with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:  # :217
    futures = {}
    for index, ProberClass in enumerate(probers):
        futures[executor.submit(_task, index, ProberClass)] = (index, ProberClass)
    for future in concurrent.futures.as_completed(futures):                   # :222
        index, ProberClass = futures[future]
        try:
            index, results = future.result()
        except Exception as exc:
            ...
        results_by_index[index] = results
```

逐项核查（结论：**无代码层并发缺陷**）：

1. **线程池生命周期正确**：`with ThreadPoolExecutor` 退出时自动 `shutdown(wait=True)`，
   工作线程全部 join 完毕，不存在悬空线程。
2. **无循环引用回到 executor**：`futures` 是局部字典，值为 `(index, ProberClass)`；
   `_task` 闭包只捕获 `progress_lock`，**不引用** `executor` / `futures` / `results_by_index`。
   `Future → _WorkItem(fn=_task)` 是单向链，GC 可回收。探针 2/3 实测线程计数
   `1 → 1`，无泄漏。
3. **结果回填无竞态**：`as_completed` 消费 + `results_by_index[index]` 定址写入，
   不同 future 写不同下标；最终按 `probers` 原顺序 `extend`，顺序稳定（测试已钉住）。
4. **异常双保险**：`_run_prober` 兜一层，`future.result()` 再兜一层，单点失败不拖垮整体。
5. **模式来源**：`with executor` + `submit` 建 futures + `as_completed` + `result()`
   是 CPython 官方文档的标准范式，非项目自创。

崩溃落到 `:222`/`:208`，说明 GC 在遍历**这些线程栈帧对象图**时遇到 `<invalid frame>`——
这是 CPython 对象图遍历层的问题，不是 Python 层逻辑错误。全仓唯一「每次调用都新建 10 线程
并频繁创建/销毁」的位置就在这里，所以全量门禁长时 GC 压力大时它最先被点名；但「被点名」≠「缺陷在此」。

### 统帅补充证据（T0r10 终审，推翻「崩点固定在 probe 并发」的推断）

本报告写就后，统帅在**排除 `test_probe_parallel.py`** 的情况下重跑全量门禁，**仍在 54% 处崩溃**
（RC=3，日志 `artifacts/r10-gate-baseline.log`），但崩点已转移：

| 轮次 | 崩溃测试 | 崩溃栈顶 | 单独复跑 |
|---|---|---|---|
| T0R9 两次 | `test_probe_parallel.py` | `probe/__init__.py:222 as_completed` | 11 passed |
| T0r10 本次 | `test_probe_actions.py:477`（排除上者后） | **`yaml/scanner.py:289 stale_possible_simple_keys`，标记 `Garbage-collecting`** | 12 passed |

**关键修正**：崩溃根因不是「probe 线程池并发」，而是 **Windows Store Python 3.13 在长时 GC 压力下，
PyYAML C 扩展 / CPython 对象图遍历触发 `<invalid frame>` 致命错误**——崩点随机落在任何**正在做
yaml 解析且处于 GC 压力窗口**的测试上（首轮恰在 probe_parallel 的线程帧、次轮在 probe_actions 的
yaml scanner）。崩点不固定 ⇒ 排除单个文件无效，必须靠**分段独立进程**取证（见补充 lane T0r4）。

**判定不变**：仍为 **B（环境固有，不改产品代码）**——新增证据反而强化此判定：崩点跨两个无关测试
随机游走，且两者单独均全绿，进一步排除「本仓某处代码逻辑缺陷」的可能。

---

## 3. 受控复现尝试

测试环境：`/c/Users/victo/AppData/Local/Microsoft/WindowsApps/python.exe`
→ **Windows Store Python 3.13.14**
（`PythonSoftwareFoundation.Python.3.13_3.13.3824.0_x64__qbz5n2kfra8p0`）。
探针均为隔离脚本（缓存重定向到临时目录，探测器打桩避免真跑 80s），不触碰仓库真实缓存。

| # | 探针 | 方法 | 结果 |
|---|---|---|---|
| 0 | 基线 | 单独跑 `tests/test_probe_parallel.py` | **11 passed，RC=0**（≈1.2s） |
| 1 | 单进程高频 + GC | `probe()` 连调 1500 次，每 50 次 `gc.collect()`，`-X dev` | **STRESS_OK，RC=0**（32.43s） |
| 2 | 并发 + 嵌套线程池 | 8 线程 × 150 次并发调 `probe()`（内层各 10 worker），完成即 `gc.collect()`，`-X dev` | **CONC_OK，RC=0**（13.54s），active thread `1→1` |
| 3 | GC 风暴竞态 | 后台线程持续造 3000 dict/轮 + `gc.collect()`/0.5ms，主线程并发调 `probe()` 1000 次，`-X dev` | **GCSTORM_OK，RC=0**（36.98s），active=1 |
| 4 | 严格资源告警 | `-X dev -W error::ResourceWarning` 跑测试文件 | **11 passed，RC=0**，仅 `pytest_asyncio` 的 `PytestDeprecationWarning`（与本问题无关），**无 ResourceWarning** |

**复现结论：4 组压力探针 + 基线全部无法复现崩溃。** 包括最接近全量门禁的
「持续 GC 风暴 × 嵌套线程池频繁创建/销毁」竞态场景（探针 3）仍稳定通过。
崩溃为**环境偶发，与长时负载 / GC 时序相关**，而非本仓代码逻辑可稳定触发的缺陷。

---

## 4. 三向判定

### A（可修）— 排除

假定为「GC 与 ThreadPoolExecutor 析构竞态 / future 字典循环引用」，候选最小修复为
`del futures`、调整 `gc.collect()` 时机、限制 `workers`、显式 `shutdown(wait=True)`。
逐条否定：

- `with` 已等价显式 `shutdown(wait=True)`，再加一遍是冗余；
- `_task` 不闭包 `executor`/`futures`，无循环引用，`del futures` 无对象可救；
- 探针 1–3 在 `workers=10`（默认满并发）下高频 + 并发 + GC 风暴均不崩，
  限制 `workers` 无证据支撑，且会牺牲 KPI（89s → <15s 的根基）；
- 探针 4 无 ResourceWarning，无资源泄漏。

按「宁可判 B/C 也不要为修 bug 做无证据防御性改动（制造 churn）」的纪律，
**无探针证据支撑代码层缺陷，A 不成立**。

### B（环境固有）— 成立

- 单独跑稳定是强证据（历史 3 次 + 本轮基线共 4 次 11 passed）；
- 4 组探针（含 GC 风暴竞态）均无法复现，说明代码逻辑不触发崩溃；
- 崩溃为 Windows Store Python 在长时 GC 下的 `<invalid frame>` 致命错误，
  属该发行版 CPython 构建的对象图遍历层缺陷；
- 与 T0R9 既有定性一致（同一文件、同一栈、同一分段取证处置）。

判定：**B — 环境固有，与本仓代码逻辑无关。不改产品代码 / 测试。**

### C（需运行时变更）— 部分吸收为建议

若强制根治（让全量门禁单进程跑完不崩），确实需要超出本轮的手段：

1. 换 CPython 发行版（如 python.org 官方安装版 / WSL CPython），脱离 Windows Store 构建；
2. 或改 `probe()` 架构：复用长生命周期线程池、改进程池、或把探测器改成惰性/串行采集，
   消除「每次调用新建 10 线程」的模式。

二者均超出本轮基建范围（涉及运行时更换或核心采集架构重写），**只报方案，不实施**。

---

## 5. 结论与建议

**判定 B**：崩溃是 Windows Store Python 3.13.14 长时 GC 下的已知环境固有偶发，
与本仓 `probe/__init__.py` 的并发逻辑无关；4 组压力探针全部无法复现，代码层无并发缺陷、
无循环引用、无资源泄漏。按纪律不做无证据的防御性改动。

建议（T0r10 修订）：**放弃「排除单个文件」的旧取证方式**——本轮实证排除
`test_probe_parallel.py` 后崩点转移到 `test_probe_actions.py`，证明崩点随机游走、不可靠单点排除。
改用**按测试文件名分片的独立进程取证**（补充 lane T0r4，见 `analysis/R10_GATE_EVIDENCE.md`）：
每个 pytest 进程只跑一个字母段，降低单进程 GC 累积压力，使全部测试在多次独立进程中跑完。
崩溃不得误报为本轮回归，也不得掩盖，按环境伪影如实登记。

---

## 6. 改动清单

| 文件 | 性质 |
|---|---|
| `analysis/R10_PROBE_CRASH.md` | 新增（本报告） |

产品代码改动：**0**；测试改动：**0**；其他 analysis / docs / CHANGELOG / actions：**0**。
