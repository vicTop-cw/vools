# 版本线规则（vools 生态）

> 2026-12-14 定案。此前 xl CHANGELOG 写「自 0.9.0 起统一版本线」，实际 actus
> 已走到 0.11.0（PyPI 上 0.10.0 在售）、而 vools/xl 仍在 0.9.x —— 规则与实况
> 已脱节，本文件为**唯一真源**，各包 CHANGELOG 的有冲突表述以本文件为准。

## 两条线

| 线 | 包 | 版本规则 |
|---|---|---|
| **生态线** | `vools`、`vools-bridges`、`vools-xl`、`vools-pyk`、`vools-rhop`、`vools-rx`、`vools-dll32` | 同一个 `0.9.x` 主线，**新增 API/修复都进 0.9.x 的 patch 位**；重大不兼容才起 `0.10`/`1.0`。本线内互相兼容 |
| **引擎线** | `vools-actus` | 独立版本线（当前 `0.11.x`），承载 Actus 引擎的语义演进；对生态线的依赖用**下限声明**（`vools>=0.9.0`、`vools-bridges>=0.9.0`） |

## 跨线兼容承诺

1. `vools-actus` 的依赖一律写**下限**而非精确 pin —— 引擎可与生态线任意更高 patch 组合；
2. 生态线内的包**不反向依赖** actus（依赖方向：actus → 生态线）；
3. 发布顺序：生态线先（vools / bridges / xl），引擎后（actus）——保证 actus
   上传时其依赖下限已在 PyPI 可得。

## 当前版本对照（2026-12-14）

| 包 | 当前版本 | PyPI 在售 | 说明 |
|---|---|---|---|
| vools | 0.9.1 | 0.9.0 | 0.9.1 含 vsql 工程级入口/F9/emit 导出器，本次补发 |
| vools-xl | 0.9.1 | 0.9.0 | 0.9.1 含 pythonic 便捷层 + AI 高频 API，本次补发 |
| vools-actus | 0.11.1 | 0.11.1 | 0.11.0 pack/inspect/install/demo 语义化/MCP config 修复；0.11.1 SSE 传输重写（多会话隔离） |
| vools-bridges | 0.9.2 | 0.9.2 | 0.9.1 Go 桥 cgo 修复；0.9.2 探测层性能（include_wsl 透传、WSL 批量预检/TTL 缓存、VOOLS_WSL_FALLBACK 开关） |
| vools-pyk | 0.9.1 | 0.9.1 | 已在售 |

> 发布批次：2026-12-14 一次上线 vools 0.9.1 / vools-bridges 0.9.1 / vools-xl 0.9.1 /
> vools-actus 0.11.0，四包 sha256 上传后回读一致（详见 `changelog/v0.9.1.md`）。