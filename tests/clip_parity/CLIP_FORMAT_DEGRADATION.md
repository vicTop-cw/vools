# clip 格式层退化薄别名核对表（T0.5.2）

判据（计划 §3.5 / §7.1）：`vault.py` / `channel.py` / `deploy.py` 逐步退化为对
`crypto` / `rhop.clipboard` + `reactive` / `rhop.sync_folder` 的薄别名，**不再新增 API**；
`task.py` / `codec.py` 保留；不新建 clip 承载库。
落点：`vools-clip/vools/clip/{vault,channel,deploy}.py`。

## 委托与差异表

| clip 符号 | 退化后落点 | 结论 | 理由 / 差异登记 |
|---|---|---|---|
| `channel.ClipboardChannel.send(text, target=None)` | `vools.rhop.clipboard.write_clipboard`（L123） | **已退化（薄别名）** | 删除自建 PowerShell 子进程（原 L22-29）；函数内惰性 import，返回 False / ImportError 一律抛 RuntimeError，保持 `push` 的剪贴板→文件回退语义。变化触发语义归 `vools.reactive.monitoring.clipboard`（本模块不扩张）。 |
| `deploy.sha256(path)` | `vools.crypto.sha256`（`core.py` L715） | **已退化（薄别名）** | 读取文件字节后转发；删去本地 hashlib 累加器与 `import hashlib`。实测 `sha256(b"abc")` 与 stdlib `hashlib.sha256` 逐字一致。 |
| `vault.decrypt(token)` | 保持 `vools.data.vtext.VText.unZipB64` | **差异登记（无 crypto 等价物）** | `vools.crypto` 公开面仅 `Encryptor/Decryptor/CryptoRegistry/encryptable/decryptable` + hash/HMAC + `generate_key/generate_token`，无 enc1 / `unZipB64` 等价算法；enc1 令牌语义属 `codec.py`（§3.5 保留），故不伪造 crypto 委托。 |
| `vault.get / pg_dsn / config_path` | 保持原实现 | **不适用（非加解密）** | 配置读取（环境变量 / `~/.vools/config.py`）在 `vools.crypto` 无等价物；保持 CLIP_\* 优先级与明文凭据禁令。 |
| `channel.push / FileChannel.send / PGChannel.inject` | 保持薄封装 | **不适用（无等价物）** | `push` 的「剪贴板优先、异常回退文件」是 clip 注入语义；`reactive.monitoring.clipboard.write_to_clipboard` 是 Rx operator，不是直接写函数；PG 注入无 DSN 时 fail-closed。 |
| `deploy.put / delete / list_files` | 保持薄实现 | **差异登记（无单文件 put 等价物）** | `vools.rhop.sync_folder.sync_folder_once`（L186）是**目录级 pull**（manifest 驱动，source→target），无「单文件覆盖前备份 + 原子 `os.replace` + sha256 校验」等价物；强套会改变 `test_a9_3_put_write_backup_sha256` 的既有语义，故保持薄实现。 |
| `task.py / codec.py` | 保留 | **不适用** | `.task` 语法是 Clip 专属格式；enc1 令牌语义与 `taskcodec.py` 同源，vools 无等价物（计划 §3.5）。 |

## 公开面未扩张核对

| 模块 | 退化前 `__all__` | 退化后 `__all__` |
|---|---|---|
| `vools.clip` | `["task","deploy","codec","vault","channel"]` | 同左（未改 `__init__.py`） |
| `vault` | `["get","pg_dsn","decrypt","config_path"]` | 同左 |
| `channel` | `["push","ClipboardChannel","FileChannel","PGChannel"]` | 同左 |
| `deploy` | `["put","delete","list_files","sha256"]` | 同左 |

未新增 wheel、未新建 clip 承载库、未新增硬依赖；py3.6 兼容（无 f-string / walrus）；
未修改 `D:/work/Clip/Jump` 任何文件。
