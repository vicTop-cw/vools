# Changelog — vools-rx

本文件记录 `vools-rx` 的变更。版本号遵循语义化版本。

> **统一版本线**：vools 生态（`vools` / `vools-bridges` / `vools-actus` /
> `vools-rhop` / `vools-rx` / `vools-dll32` / `vools-pyk` / `vools-xl`）
> 自 0.9.0 起**版本号对齐**，同一版本号代表互相兼容的一组。

## [0.9.1] - 2026-12-15

> 生态线补丁版（`VERSIONING.md`）。计划：`PLAN_ecosystem_fix_20261215.md`（W3）。

### 键鼠钩子：卸载契约修正 + 回调对象悬垂（真崩溃根因）

**修前（实测，位图级证据）**

- 鼠标钩子单开 5/5 崩：`0xC000041D`（`STATUS_FATAL_USER_CALLBACK_EXCEPTION`）/
  访问冲突，`faulthandler` 栈指到 `mouse.py:545`（`PeekMessageW` 派发回调处）：
  ```
  [mark] ms started
  Windows fatal exception: access violation
  File .../mouse.py, line 545 in _run
  ```
- 键盘钩子单开 5/5 干净 —— 差异点：键盘把回调存进了 `self._hook_proc`，
  鼠标把 `_HOOKPROC(_low_level_mouse_proc)` **内联**进 `SetWindowsHookExW`，
  临时对象被 GC 后系统回调的就是已释放的 thunk（W3 的 H3 假设）。
- 契约违规（与 Win32 文档冲突）：`stop()` 在**调用方线程** `UnhookWindowsHookEx`，
  `_run` 的 `finally` 又调一次；双调虽被 handle 判空兜住，但"谁能卸载"已经错了。

**修法**

- 回调对象持引用：`self._hook_proc = _HOOKPROC(...)` 先挂实例再装钩子；
  卸载后**故意不置 None**（卸载与进程退出之间可能仍有在途回调）。
- `stop()` 只置 `_stop_event` + `join`；卸载只在 `_run` 的 `finally`（安装线程）。
  join 超时只 `log.warning`，**不**跨线程硬 unhook（钩子随进程销毁回收）。
- `_cleanup()` 幂等（`_hook_handle` 已空直接返回）。

**修后（实测）**

- `_hook_stress_probe.py --serial 10` → `ok=10 bad=0`
- `--concurrent 8 --rounds 20` → `total=160 bad=0`
- `pytest -n 8 rx/tests/test_reactive_keyboard_mouse.py` ×3 轮 → 每轮 `41 passed`
  （8 workers，涵盖原先 4/6 偶崩的整批跑法）
- 新增 `test_win32_keyboard_unload_contract` / `test_win32_mouse_unload_contract`
  （stop 幂等 / 安装线程卸完 / 回调持续持有）—— 修前鼠标用例
  `AttributeError: '_Win32MouseBackend' object has no attribute '_hook_proc'` 必红。

**归因结论（H1–H4）**

| 假设 | 结论 | 证据 |
|---|---|---|
| H1 跨线程 unhook | 非 AV 主因 | 崩溃发生在 `stop()` 之前（sleep 段），且修契约前后均无法解释鼠标/键盘差异 |
| H2 `CallNextHookEx(None)` | 排除 | 键盘与鼠标**同一写法**，键盘 5/5 干净 |
| **H3 回调对象生命周期** | **确认** | 唯一差异点；改为持引用后 10/10 + 160/160 全绿 |
| H4 无消息队列 | 排除 | 消息泵代码两侧同构，键盘干净 |

**语义变更（注意）**：`stop()` 返回后不再由调用方线程同步 unhook；
但 `stop()` 内部 `join` 成功即代表 `_run` 已退出（卸载在其 `finally` 完成），
所以"stop 返回 → 不再收事件"的既有调用约定**仍然成立**。join 超时（线程卡死）
时不再硬卸，改为告警 + 交给进程退出回收。

## [0.9.0] - 2026-10-27

vools-rx 统一并入 0.9.0 版本线。

### 🔧 变更

- **版本对齐**：本包版本号对齐到 0.9.0（此前为 0.7.6），与 vools 生态其余包一致。
- **依赖下限抬齐**：`vools` 依赖下限由 `vools>=0.7.1` 提升到 `vools>=0.9.0`，
  确保安装时拿到与本版配套的核心实现，而不是更早的 0.7.x/0.8.x。

### ✅ 验证

- wheel `twine check` 通过
- 干净目录 `pip install` 后导入正常、CLI（若有）可用
- vools 核心同版本 0.9.0 全量测试 691 passed（本包自身用例见其 tests/）
