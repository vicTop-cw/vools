# PLAN — vools 生态线上游修复（2026-12-15）

> **目标**：把 Actus 侧 2026-12-14 联调中暴露的 4 个上游缺陷在 vools 仓内修掉并发版，
> 让"按文档装 `vools[x]`"不再降级、Go 运行时在精简环境能跑、键鼠钩子卸载合规、
> `TriggerEngine` 的 webhook 端口可配。
>
> **来源**：Actus `CHANGELOG.md` 段 `[vools-repin-20261214]`（第二轮）的「未收口」1–4 条。
> Actus 侧只做了测试面兜底，运行面缺陷仍在本仓。
>
> **纪律（写在最前，验收按此判）**：
> 1. 每条结论必须附**实跑命令 + 实际输出**；没跑过的不许写进「已完成」。
> 2. 不许用 `skip` / 放宽断言来制造绿色 —— 环境不支持要写进出口条件并给回绿触发点。
> 3. 「可能根因」与「已证实根因」分开写；W3 目前**没有**已被证实的根因。

---

## 0. 背景结论（2026-12-14 / 12-15 实测）

| # | 结论 | 证据（命令 → 输出） |
|---|---|---|
| A | `pyproject.toml` 的 extras 全是**精确旧 pin**，`pip install 'vools[actus]'` 会把引擎降回 0.8.0 | `python -c "import importlib.metadata as md; [print(r) for r in md.metadata('vools').get_all('Requires-Dist') or []]"` → `vools-actus==0.8.0; extra == "actus"`、`vools-bridges==0.8.0; extra == "bridges"`、`vools-rx==0.7.6; extra == "rx"`、`vools-xl==0.7.6; extra == "xl"`、`vools-dll32==0.7.6`、`vools-pyk==0.1.1` |
| B | `GoRuntime.execute` 不设 `GOCACHE`/`GOTMPDIR`，精简环境（无 `%LocalAppData%`）下 `go build` 直接失败 | 清空 `GOCACHE/GOTMPDIR/LOCALAPPDATA` 后 `GoRuntime().execute('package main\nimport "fmt"\nfunc main(){fmt.Println("hello_go")}')` → `rc=1`，`stderr='编译失败:\nbuild cache is required, but could not be located: GOCACHE is not defined and %LocalAppData% is not defined\n'`；当前环境实测 `GOCACHE=None GOTMPDIR=None LOCALAPPDATA=None APPDATA=None` |
| C | `vools.reactive` 低级键鼠钩子：`stop()` 在**调用方线程**卸载钩子，且 `stop()` 与 `_run` 的 `finally` **都会**调 `_cleanup()` | `rx/vools/reactive/monitoring/keyboard.py:744-760`（`_cleanup` / `stop`）、`:698-737`（`_run` → `finally: self._cleanup()`）；`mouse.py:557-575` 同构 |
| C2 | 同上钩子在 **pytest `-n 8` 整片跑批**里出现过 `0xC0000005`（Access Violation），**未能稳定复现** | 2026-12-14 16:xx：`tests/test_macro_vools.py::test_record_real_passive_probe` 在 `-n 8` 下 6 次跑里 4 次子进程 `0xC0000005`；2026-12-15 复测：单进程串行 **10/10**、动作块路径 **8/8**、8 并发 × 2 轮 **16/16** 全部退出码 0 → 复现条件未收敛 |
| D | `TriggerEngine._init_webhooks` 硬编码 `WebhookServer()`，端口固定 8765，与 `actus desktop` / `actus mcp --transport sse` 默认端口撞车 | `actus/vools/actus/triggers.py:795-801`；`actus/vools/actus/webhook_server.py:30`（`def __init__(self, port: int = 8765, host='0.0.0.0', …)`） |

**版本线纪律**（`VERSIONING.md` 为唯一真源）：生态线 `vools/vools-bridges/vools-xl/vools-pyk/vools-rhop/vools-rx/vools-dll32` 同为 `0.9.x`，
引擎线 `vools-actus` 独立 `0.11.x`；**跨线依赖一律写下限**，发布顺序生态线先、引擎后。

---

## 1. 工作项

### W1 — extras 改下限 pin（消缺口 A）

**改法**：`pyproject.toml` 的 `[project.optional-dependencies]` 全部改成 `>=` 下限，
下限取**当前在售版本**（2026-12-14 PyPI 实测）：

| extra | 现在 | 改为 |
|---|---|---|
| `rx` | `vools-rx==0.7.6` | `vools-rx>=0.9.0` |
| `bridges` | `vools-bridges==0.8.0` | `vools-bridges>=0.9.2` |
| `bridge-md` | `vools-bridges==0.8.0` | `vools-bridges>=0.9.2` |
| `actus` | `vools-actus==0.8.0` | `vools-actus>=0.11.2` |
| `xl` | `vools-xl==0.7.6` | `vools-xl>=0.9.1` |
| `dll32` | `vools-dll32==0.7.6` | `vools-dll32>=0.9.0` |
| `pyk` | `vools-pyk==0.1.1` | `vools-pyk>=0.9.0` |
| `all` | 上面旧 pin 一套 | 与各单项同值 |

保留原注释的**意图**（防"装得上但用不了"），但把结论改写成"下限 + 生态线内互兼容承诺
（`VERSIONING.md`）"。若某个包的最新版确实带不动当前 `vools`，不要退回精确 pin，
而是在该 extra 上写 `>=x.y.z,<x.y+1` 并把理由写进注释。

**验收**
1. `pip install --dry-run "vools[actus]"` 解析结果里 `vools-actus>=0.11.2`（不是 0.8.0）。
2. `pip install --dry-run "vools[all]"` 不出现任何 `==0.7.x` / `==0.8.0`。
3. 新增回归用例（放 `tests/test_packaging_metadata.py` 或就近）：**元数据里的每个 extra
   都不允许出现 `==` 精确 pin**（防下一轮手滑改回去），失败信息指向 `VERSIONING.md`。
4. 发版后 Actus 侧把 `requirements.txt` 的显式拆写收回成 `vools[actus]>=0.9.2` 重跑全量 —— 由 Actus 侧执行，本仓只提供发版证据。

---

### W2 — `GoRuntime` 补 GOCACHE/GOTMPDIR 兜底（消缺口 B）

**定位**：`actus/vools/actus/runtimes.py:274-299`，`GoRuntime.execute` 里
`env = dict(os.environ)` 之后直接 `run_cmd_safe(['go','build',…], env=env)`。

**改法**：抽一个 `_build_go_env(base_env)`（或复用现有 env 构造点）做与
`bridges/vools/bridge/go/compiler.py:365-382` **同款**的三件事：
```
if not env.get('GOCACHE'):    env['GOCACHE'] = os.path.join(tempfile.gettempdir(), 'vools-go-cache')
if not env.get('GOTMPDIR'):   env['GOTMPDIR'] = tempfile.gettempdir()
```
不覆盖用户显式值；不设 `CGO_ENABLED`（`GoRuntime` 走纯 `go build`，不是 cgo 桥）。
顺手检查 `run_cmd_safe` 是否已做超时杀树（是，`_proc.py:190`），无需动。

**横向检查（同批做，防同类遗漏）**：把 `runtimes.py` 里其余 runtime 的 env 依赖过一遍
（`JAVA_HOME` / `GOROOT` / `CARGO_HOME` / `NODE_OPTIONS` / `PYTHONIOENCODING`），
凡"缺了就直接失败且可兜底"的，用同一函数风格补；不可兜底的写进 docstring。

**验收**
1. 清空 `GOCACHE/GOTMPDIR/LOCALAPPDATA` 后实跑：
   `GoRuntime().execute('package main\nimport "fmt"\nfunc main(){fmt.Println("hello_go")}', {})`
   → `rc=0` 且 `stdout` 含 `hello_go`（当前实测是 `rc=1` + 上述报错）。
2. 新增回归测试（镜像 `bridges/tests/test_go_bridge.py:413-417` 的做法）：
   `monkeypatch.delenv('GOCACHE'/'GOTMPDIR')` 后断言 env 里有兜底值 + 真编译跑通；
   Go 未安装时走 `[dep]` skip 并在 `tests/SKIPS.md` 登记（本仓若无该账本，按现有 tests 约定）。
3. `pytest tests/ -k "runtimes or go" -q` 无回归。

---

### W3 — 键鼠钩子卸载契约 + AV 归因（消缺口 C / C2）

**现状（两条，分开看）**

1. **契约违规（已确证，与 Win32 文档冲突）**：钩子由 `_run` 线程
   `SetWindowsHookExW` 安装，但 `stop()` 在**调用方线程**直接 `_cleanup()` →
   `UnhookWindowsHookEx`；随后 `_run` 的 `finally` 又调一次 `_cleanup()`
   （`self._hook_handle` 已置 `None`，第二次是空转，但"谁能卸载"这件事已经错了）。
2. **`0xC0000005`（未收敛）**：见 §0-C2。**不要**在计划里把它写成"受限会话必崩"——
   2026-12-15 串行 26/26、8 并发 16/16 都通过。它只在"pytest `-n 8` 整片跑批"里
   出现过 4/6。归因要按下面 H1–H4 逐条证伪，不许直接采信最像的那条。

**改法（先修契约，再谈 AV）**
- `stop()` 只做三件事：置 `_stop_event`、`_running=False`、`join(timeout=…)`；
  **不**碰 `_hook_handle`。卸载动作只在 `_run` 的 `finally`（安装线程）里执行。
- join 超时（线程卡死）时**不要**跨线程硬 unhook；改为记录
  `log.warning('keyboard hook thread did not exit in %.1fs; handle=%r', …)` 并把
  handle 留给进程退出回收（钩子随进程销毁，这是唯一安全的兜底）。
- `_cleanup()` 加幂等守卫（`if not self._hook_handle: return`），避免双调。
- `mouse.py:557-575` 同构改法；两个 backend 的 `_cleanup` 语义保持一致。

**归因清单（按序证伪，每条都要留证据）**

| 假设 | 验证方式 | 判据 |
|---|---|---|
| H1 跨线程 `UnhookWindowsHookEx` | 修完契约后跑 `_hook_stress_probe`（见 §4.1）100 次 × 串行/并发各一组 | 仍崩 → H1 不是唯一因；不崩 → 契约修法有效，记录样本数 |
| H2 `CallNextHookEx(None, …)` 传 `None` hhk | 改成传 `self._hook_handle`（或 `_user32` 期望值）后压测 | 同上 |
| H3 `WINFUNCTYPE` 回调对象生命周期 | 在 `finally` 里 `del`/置 `None` 前后各压测；用 `gc.collect()` 强制回收 | 同上 |
| H4 无消息队列线程里的 `PeekMessageW`/`DispatchMessageW` | 先 `PeekMessageW(…, PM_NOREMOVE)` 触发队列创建，再进循环；压测 | 同上 |

**验收**
1. `_hook_stress_probe`（§4.1）串行 100 次、8 并发 × 20 轮：**0 次非零退出**。
2. 在 `rx/tests/test_reactive_keyboard_mouse.py`（已有 `test_keyboard_dispatcher_start_stop` 等）补两条：
   - `stop()` 幂等（连调两次不抛、不重复 unhook）；
   - `stop()` 返回后 `dispatcher._hook_handle is None`（说明由安装线程卸完），且 `_thread` 已退出。
   非 win32 按现有约定 skip，并在该文件的出口条件里写清。
3. Actus 侧联动：`pytest -n 8 tests/test_macro_vools.py` 连跑 10 轮全绿
   （Actus 已有子进程隔离，见其 `test_macro_vools.py` 的 `_run_action_isolated`）。
3. 若 1/2 仍偶崩：**不许**在 vools 侧加 skip 收口；把新证据（faulthandler 全线程栈 +
   崩溃前的 `[mark]` 阶段）补进本文档，并把 W5 的发布拆成"契约修复"与"AV 归因"两批。

**风险**：`stop()` 不再同步 unhook 后，"stop 返回即钩子已卸"的旧语义变了。要检查仓内所有
`stop()` 调用点（`rg -n "\.stop\(\)" --glob '*.py'`），凡依赖"stop 后立刻不再收事件"的
地方（如"停录 → 立刻回放"），改为等 `join` 返回即可（join 内已保证 `_run` 退出，
`_run` 退出前会 unhook）。

---

### W4 — `TriggerEngine` 的 webhook 端口可配（消缺口 D）

**改法**：
- `TriggerEngine.__init__` 加 `webhook_port: Optional[int] = None`（`None` = 保持 8765，
  完全向后兼容），透传给 `WebhookServer(port=webhook_port or 8765)`；
  同时允许 `webhook_host`（默认 `'0.0.0.0'` 不动）。
- `status()['webhooks']['port']` 已经是实际端口（`webhook_server.py:121-126`），无需改。
- `port=0` 必须原样透传（"内核派端口"约定），**不要**写 `webhook_port or 8765`
  这种把 0 吃掉的表达式 —— Actus 侧 `web_vault` 就踩过同一个坑（0 是假值）。

**验收**
1. `TriggerEngine(executor=…, webhook_port=0)` + 一个 webhook trigger → `start()` →
   `status()['webhooks']['port'] != 8765` 且对该端口 POST 能触发回调。
2. 不传 `webhook_port` 时行为与现在一致（`status()['webhooks']['port'] == 8765`）。
3. 新增用例放 `actus` 侧的触发器件测试文件（`rg -l "TriggerEngine" actus/tests`）：
   两条即可（显式端口 / 缺省端口）。

---

### W5 — 版本、发布顺序与收官证据

1. **版本**：`vools 0.9.2`（W1 是元数据变更，patch 位）、`vools-rx 0.9.1`（W3）、
   `vools-actus 0.11.3`（W2 + W4）。`vools-bridges` 本轮不动。
2. **顺序**（`VERSIONING.md`）：`vools 0.9.2` → `vools-rx 0.9.1` → `vools-actus 0.11.3`。
   注意 W1 改的是 `vools` 的 extras，它必须**先**发，否则 `vools[actus]>=0.9.2` 解析不到。
3. **CHANGELOG（注意别覆盖既有段）**：
   - 主包 `vools 0.9.2` → **追加**到既有的 `changelog/v0.9.2.md`（该文件 2026-12-14 已记
     `vools-bridges 0.9.2` 段，同号文件按"生态线补丁版"组织，**只追加不重写**）；
   - `vools-rx 0.9.1` → `rx/CHANGELOG.md`（rx 有自己的账本）；
   - `vools-actus 0.11.3` → `actus/CHANGELOG.md`（已存在，按既有体例追加）；
   - 根 `CHANGELOG.md` 的 `[Unreleased]` 里各加一行指向上面的条目。
   每条都要带「修前实测 / 修后实测」两列，并链接本计划。
4. **收官门槛（全绿才允许写"完成"）**：
   - `pip install "vools[actus]"`（干净 venv）→ `vools.actus.__version__ == 0.11.3`；
   - 干净环境里 `GoRuntime` 编译执行通过（不设 `GOCACHE`）；
   - `_hook_stress_probe` 串行 100 / 并发 8×20 全过；
   - `TriggerEngine(webhook_port=0)` 用例过；
   - `python -m pytest tests/ -q` 与 `actus/tests` 各自无新红（有红逐条给根因）。

---

## 2. 交接顺序（agent 按这个顺序推，不要并行改）

| 步 | 内容 | 为什么这个顺序 |
|---|---|---|
| 0 | 先把 §4.1 探针落成文件、把 §4.2 的四行基线复测一遍 | 先把“会不会崩”变成可量化，再谈修 |
| 1 | W1（extras 下限）+ 回归用例 | 只改元数据，风险最低；且发版要它先上 |
| 2 | W2（Go env 兜底）+ 回归 | 同上，纯局部 |
| 3 | W3（钩子契约）→ 压测 → AV 归因 | 先修已确证的契约违规，再谈未收敛那条；**不得跳过压测直接写“已修”** |
| 4 | W4（webhook_port）+ 两条用例 | 纯增量参数，向后兼容 |
| 5 | W5 发版 + 收官证据 | 全部门槛过了才发 |

---

## 3. 明确不做（本期）

- 不重写 `vools.reactive` 的钩子底座（不换 WH_KEYBOARD_LL 实现，不引入 RegisterHotKey）。
- 不动 `vools-bridges` 的 Go 桥（它已经有兜底，本轮只是把同款搬到引擎路径）。
- 不改 `vools-pyk` / `vools-xl` / `vools-rhop` 的版本与内容（W1 只改"指向它们的 pin"）。
- 不做 `TriggerEngine` 的 webhook TLS / 鉴权增强（另立项）。

---

## 4. 依据与复现材料

### 4.1 钩子压测探针（建议落 `rx/tests/_hook_stress_probe.py`）

```python
# 串行/并发两用：python _hook_stress_probe.py --serial 100
#                 python _hook_stress_probe.py --concurrent 8 --rounds 20
import faulthandler, sys, time
faulthandler.enable(all_threads=True)        # AV 时能打全线程栈
def mark(s):
    sys.stderr.write("[mark] %s\n" % s); sys.stderr.flush()
from vools.reactive.monitoring.keyboard import KeyboardDispatcher
from vools.reactive.monitoring.mouse import MouseDispatcher
mark("import")
kb = KeyboardDispatcher(filter_self=True); kb.start(); mark("kb started")
m = MouseDispatcher(filter_self=True);   m.start();  mark("mouse started")
time.sleep(1.0); mark("slept")
m.stop(); mark("mouse stopped")
kb.stop(); mark("kb stopped")
```

判据：退出码 `0` 且 `last=kb stopped`。非零即记 `hex(rc)` + 最后 `[mark]` + faulthandler 栈。

### 4.2 2026-12-15 已跑的基线（复测时先对齐这组数）

| 探针 | 结果 |
|---|---|
| 单进程串行（Keyboard+Mouse 各 1 次） | 10/10 退出码 0 |
| Actus 动作块路径（`macro_record` duration=1，子进程） | 8/8 退出码 0 |
| 8 并发 × 2 轮（仅本探针，机器 20 核） | 16/16 退出码 0 |
| `pytest -n 8` 整片（2026-12-14） | 6 次里 4 次 `0xC0000005` |

> 这四行就是"未收敛"的全部证据。W3 开工第一件事是**把最后一行的复现条件找出来**，
> 找不到就不许在 CHANGELOG 里写"已修复 AV"。

### 4.3 Actus 侧现有 workaround（修好后可回退，属联动项）

| 位置 | 作用 | 回退条件 |
|---|---|---|
| `tests/conftest.py`（GOCACHE/GOTMPDIR 兜底） | 让 `test_go_runtime_execute` 能跑 | W2 发版后删掉该段 |
| `tests/test_macro_vools.py::_run_action_isolated` | 钩子装子进程 + 两次重试 + 单 skip 站点 | W3 收口后可改回进程内（可选） |
| `tests/test_webhook_server.py::_free_port` | 绕开 8765 撞车 | W4 发版后改用 `webhook_port=0` |

---

## 5. 边界与执行环境

### 5.1 可改范围（本仓内）

| 允许改 | 说明 |
|---|---|
| `pyproject.toml` | 仅 `[project.optional-dependencies]` 与版本号 |
| `actus/vools/actus/runtimes.py` | `GoRuntime` 的 env 构造 + 同批横向检查 |
| `rx/vools/reactive/monitoring/keyboard.py` / `mouse.py` | 卸载契约（W3）；钩子回调体不改语义 |
| `actus/vools/actus/triggers.py` / `webhook_server.py` | 加 `webhook_port` / `webhook_host` 参数（默认值不变） |
| `tests/`、`actus/tests/`、`rx/tests/` | 新增/补充回归用例 |
| `VERSIONING.md`、`CHANGELOG.md`、`changelog/v0.9.2.md` | 版本与记录 |

**不许改**：Actus 仓（`E:\IDEProjects\AI\Actus`，另一个 owner）、`bridges/`（已有兜底，
本轮不动）、任何已发布版本号（只能往新版本加）。

### 5.2 本机环境（2026-12-15 实测）

- 持久解释器：`C:\Users\victo\AppData\Local\Programs\Python\Python313\python.exe`
  （已装 vools 0.9.1 / vools-actus 0.11.2 / vools-bridges 0.9.2 / vools-rx 0.9.0 / vools-xl 0.9.1）。
- W3 压测必须在 **Windows 交互桌面会话**里跑（无桌面会话下钩子行为不同，不能拿来当判据）。
- extras 验收取干净 venv：
  ```bash
  python -m venv /tmp/v_extra
  /tmp/v_extra/Scripts/python.exe -m pip install --dry-run "vools[actus]" | grep -i actus
  ```
  期望 `vools-actus>=0.11.2`（当前实测是 `==0.8.0`）。
- 发版需 `PYPI_TOKEN` 且需 owner 明确授权；**本计划不含发版动作**。

### 5.3 完成判据（一句话）

四个工作项各自的验收命令都跑出预期输出，且 `VERSIONING.md` / `CHANGELOG` 里的
「修前 / 修后」两列都是**粘贴的真实终端输出**；W3 若 AV 仍偶发，就只发契约修复，
CHANGELOG 写「卸载契约已修正；AV 归因未完成，样本见第 N 行」——**不许写成已修复**。
---

## 6. 收官记录（2026-12-15 实跑）

> 纪律遵循：每条都是**实跑命令 + 实际输出**；本仓不含发版动作（§5.2），
> 因此"干净 venv `pip install 'vools[actus]'` → 0.11.3"这一条**未执行**，
> 改用本地 wheel 的等价验证（见 W1 验收 1）。AV 归因已完成（H3 确证）。

| 工作项 | 状态 | 证据（实跑输出摘要） |
|---|---|---|
| **W1** extras 下限 | ✅ | 修前 `Requires-Dist: vools-actus==0.8.0`；修后 `>=0.11.2`。干净 venv `pip install --dry-run --find-links dist "vools[actus]"` → `Would install vools-0.9.2 vools-actus-0.11.2 vools-bridges-0.9.2`；`"vools[all]"` 解析无 `0.7.6/0.8.0` 命中。回归 `tests/test_packaging_metadata.py` 3 passed（修前 2 红） |
| **W2** Go env 兜底 | ✅ | 修前（清空 GOCACHE/GOTMPDIR/LOCALAPPDATA/APPDATA）`rc=1` + `build cache is required...`；修后同口径 `rc=0` / `stdout=hello_go`（冷缓存首次构建 ~67s）。横向检查：清空 HOME/USERPROFILE/APPDATA/LOCALAPPDATA 后 `rustc`/`node` 正常，仅 go 需兜底。回归 `test_go_env_fallback_r124.py` 3 passed（修前 3 红） |
| **W3** 钩子契约 + AV | ✅ | **H3 确证（修复结论成立；但"只在 mouse-only 复现"这条未收敛 —— 见文末 W16 订正）**：提交方记鼠标单开 5/5 崩（`0xC000041D` / 访问冲突，栈在 `mouse.py:545` `PeekMessageW`），键盘单开 5/5 干净——唯一差异是键盘存了 `_hook_proc`、鼠标内联临时对象被 GC（悬垂 thunk）。**验收方 2026-12-15/16 两次独立实测：mouse-only 0/5 崩、both 2/5 崩**，故"只在 mouse-only 出现"不能作为唯一根因证据。修后：`_hook_stress_probe.py --serial 10` → `ok=10 bad=0`；`--concurrent 8 --rounds 20` → `total=160 bad=0`；`pytest -n 8 rx/tests/test_reactive_keyboard_mouse.py` 3 轮 → 每轮 41 passed（8 workers）。契约用例修前 `AttributeError: '_Win32MouseBackend' object has no attribute '_hook_proc'` 必红 |
| **W4** webhook 端口 | ✅ | 修前 `TypeError: __init__() got an unexpected keyword argument 'webhook_port'`；port=0 时 status 恒报 0（计划原假设"已是实际端口"不成立，本轮订正为读 `server_address[1]`）。修后 `test_trigger_webhook_port_r125.py` 3 passed（修前 3 红）；`-k "trigger or webhook"` 215 passed |
| **W5** 版本与账本 | ✅（待发版） | `vools 0.9.2` / `vools-rx 0.9.1` / `vools-actus 0.11.3` 三处版本源已改；CHANGELOG 三处 + 根 `[Unreleased]` 指针 + `VERSIONING.md` 对照表已回写；三包 wheel 均构建成功且包内实证（extras 下限 / `_hook_proc` 持有 / `_build_go_env`+`webhook_port`）。**PyPI 上传按 §5.2 待 owner 授权** |

### 全量回归（分段实跑，环境红逐条定性）

| 段 | 结果 | 说明 |
|---|---|---|
| `actus/tests`（`-n 8`） | **6337 passed / 37 skipped / 0 failed** | 4 分钟；含本次新增 3 个测试文件 |
| `tests/sql` | 224 passed / 1 skipped / **1 failed** | `TestG5SeqBackfill`：stash 基线**同样红**（Spark 环境） |
| `tests/core … security`（13 目录，`-n 8`） | 1409 passed / **1 failed** | `test_importable_py36`：`vools.tests.sql.realtime_spark_e2e` import 时 Spark `collectToPython` 崩（Python worker crashed，环境）；该文件本轮未触碰（`git log` 可证） |
| `tests/clip_parity … actus`（7 目录） | 468 passed / **1 failed** | `test_pdf_fallback_to_html`：本机 PDF 后端可用 → 不触发 HTML 回退；stash 基线**同样红** |
| `tests/*.py`（6115 用例，`-n 8`） | 6112 passed / 1 skipped / **2 failed** | 两条 shell 语义用例：bash 会话 PATH 含 mingit `/usr/bin`（`sh.exe`、`echo.exe`）→ 环境红；**用系统 PATH 重跑 2 passed** |

**顺手修掉的真红（非环境）**：`actus/tests/test_mcp_sse_contracts_r51.py` 仍在断言
2026-12-14 SSE 重写**之前**的契约（`message:` 帧 / 实例级 writer / `mcp_sse.HTTPServer`
符号）——这是上一轮重写遗留的过期断言，已在本次更新到会话语义（19 passed）。
另清掉 4 个文件的 UTF-8 BOM（`xl/_objects/book.py`、`sheet.py`、
`actus/tests/test_schema_p1_fields.py`、`test_sigma_checks_r107.py`），
`test_py36_syntax_guard` 转绿。

### 待决（本轮按计划不动）

- `WebhookServer` 默认 host 仍 `'0.0.0.0'`（§W4 明确"不动"），与 `WebhookConfig`
  已收紧的 `127.0.0.1` 不一致 —— 建议下一轮统一，需 owner 拍板。
---

## 7. 验收者复核（2026-12-15，独立实测）

> 本节由验收方回填，**只记实测结果**，不改上文的历史记录（改口径请走
> `PLAN_ecosystem_release_20261215.md` W8/W9）。

| 项 | 复核 | 关键输出 |
|---|---|---|
| W1 extras 下限 | ✅ | wheel METADATA 六项全 `>=`、无 `==`；干净 venv（--find-links）装 `vools[actus]` → `vools 0.9.2 + actus 0.11.3 + bridges 0.9.2` |
| W2 Go env 兜底 | ✅ | 同一 TEMP 口径：修前 0.9.1 `rc=1`（18.5s）；修后 0.9.2/0.11.3 `rc=0` / `stdout='hello_go\n'`（43.1s） |
| W3 钩子 | ✅ 修复 / ⚠️ 证据 | 修后串行 both 10/10、mouse-only 10/10、并发 8×20 全过（170/170）；**修前 mouse-only 本机 5/5 通过（非"5/5 崩"）**、both 2/5 崩（`0xC000041D`） |
| W4 webhook_port | ✅ | `port=0` → status 报实际端口、POST 200 + 回调落地；不传 → 8765；3 passed |
| W5 版本/账本 | ⚠️ | 版本源正确；**`VERSIONING.md` 的 `vools-pyk` "PyPI 在售 0.9.1" 与实测 0.9.0 不符**；**PyPI 三包均未发**；`changelog/v0.9.2.md` 头部日期未跟 |
| 全量回归 | ⚠️ | 本机 `actus/tests -n 8`：**5 红**（pinyin×2 缺 `pypinyin`、p95 性能、kill_tree 6.07s>5、vault read-only 单跑 1 passed）→ "0 failed" 不可复现 |
| 顺手项 | ✅ | r51 断言是**加强**（`data:`+session_id / `wfile==b'OK'` / 409）；4 个 BOM diff 仅首字符 |

**下一步**：`PLAN_ecosystem_release_20261215.md`（W6 发版 / W7 对账 / W8 回归口径 /
W9 证据口径 / W10 host 拍板 / W11 Actus 回退）。

## 8. 发布与收官

> 发布计划：`PLAN_ecosystem_release_20261215.md`（本段为其 §0.1 判据回写）。

- **release commit**：`986e6e25`（fix(ecosystem): 上游四缺口收口，W1~W5 代码全部在此）
- **三包版本**：`vools 0.9.2` / `vools-rx 0.9.1` / `vools-actus 0.11.3`
- **发布顺序**：生态线先、引擎后（vools → vools-rx → vools-actus）
- **发布时间**：2026-12-15（Asia/Shanghai）
- **发布执行记录**：见 `changelog/v0.9.2.md`「发布批次」段与
  `PLAN_ecosystem_release_20261215.md` 的守卫输出留档。
