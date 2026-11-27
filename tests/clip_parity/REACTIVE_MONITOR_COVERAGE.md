# Clip 侧监控能力 → vools.reactive 覆盖核对表（T0.5.1）

真源：`D:/work/Clip/Jump/p0/monitorclip.py`（104 行，**只读，未改**）。
核对对象：`rx/vools/reactive/monitoring/` 下 clipboard.py / file_watcher.py / folder_watcher.py /
keyboard.py / mouse.py / window.py，以及既有 `rhop/vools/rhop/clipboard.py`。
判据（计划 §3.3）：复用现有；只补 Clip 侧缺失的触发语义；clip 侧不扩张。

## 结论表

| # | Clip 侧能力（真源证据） | 落点 | 结论 | 理由 / 证据 |
|---|---|---|---|---|
| 1 | `push`：系统剪贴板变化 → 共享 `clipboard.txt`（`run_role("push")` → `_rhop_bridge.clipboard_sync(role="push", interval=...)`，L55-61） | `reactive.monitoring.clipboard` + `rhop.clipboard` | **已有覆盖** | `clipboard.ClipboardDispatcher`（`_PollingBackend` 的 `on_change`/`interval`，`duplicate_count`/`self_filtered_count` 去重）提供剪贴板变化触发；单向落文件由 `rhop.clipboard.ClipboardFileSync(role="push")` 的 `sync_once` / `run_forever` 承接（内容不同才原子 `os.replace` 写）。补差：无。 |
| 2 | `pull`：共享文件变化 → 系统剪贴板（`run_role("pull")`，L55-61） | `reactive.monitoring.file_watcher` / `folder_watcher` + `rhop.clipboard` | **已有覆盖** | `file_watcher.FileDispatcher/FileSubject`（Win32/inotify/polling 三后端）与 `folder_watcher.FolderDispatcher/FolderSubject` 提供文件/目录变化触发；实际拉取由 `ClipboardFileSync(role="pull")` 的 `_last_text` 去重 +  clipboard 写入失败明确返回 reason 承接。补差：无。 |
| 3 | `test`：打印当前剪贴板内容，读失败打印原因（`test_clipboard()` L63-72） | `rhop.clipboard` + `reactive.monitoring.clipboard` | **已有覆盖** | `rhop.clipboard.read_clipboard()` / `last_read_reason()` 逐字对应；reactive 侧 `ClipData.now()` / `from_clipboard()` 可拿结构化快照。补差：无。 |
| 4 | `sync` 子命令（真源 L92-93 自身标注「已废弃」：rhop 只有 push/pull，双向无法可靠判新旧） | — | **不适用** | 真源已废弃且无触发语义；计划 §7.1 不搬平台入口脚本与 main。保持废弃，不补。 |
| 5 | `_default_dir(role)`：按角色选共享目录 / `CLIP_DIR` 兜底（L41-53） | — | **不适用** | 属配置与入口参数，不是监控触发语义；计划 §3.2 配置统一走 `vools/config.py:PATHS` + env，本叶不触碰。 |
| 6 | `vools-clip/channel.py` 的 watch 段（计划 §3.3 提及） | `reactive.monitoring` | **不适用** | 现存 `channel.py` 仅 59 行，公开面 `push/ClipboardChannel/FileChannel/PGChannel`，**无 watch 段**；clipboard/file/folder 三类变化触发已在 reactive 覆盖，按 §3.3「clip 侧不扩张」不新增。 |
| 7 | `keyboard.py` / `mouse.py` / `window.py` | reactive 原模块 | **不适用** | `monitorclip.py` 无键盘 / 鼠标 / 窗口事件监控需求；三模块已有各自 `Dispatcher/Subject/Observer` 且 import 期按平台容错，保持原样不补。 |
| 8 | 边界四问（空输入 / 极值 / 非法输入 / 资源极限） | — | **不适用（声明）** | 本叶为只读核对，未新增任何触发语义代码，故无新用例；既有 reactive 模块的边界用例归其自身测试套件，本叶不重写、不扩张。 |

## 核对边界

- 未修改 `rx/vools/reactive/monitoring/` 下任何文件；未修改 `rhop/`；未修改 `vools-clip/`；未修改 `D:/work/Clip/Jump`（真源只读）。
- 未新建 clip 承载库、未新增公开 API、未新增依赖（计划 §7.1）。
- 本表结论为「无补差」：Clip 侧 push/pull/test 三类触发与落盘语义均可由既有 reactive + rhop 能力组合覆盖，无需在 reactive 或 clip 侧新增代码。
