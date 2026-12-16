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

## 当前版本对照（2026-12-16）

> **本表纪律**：「PyPI 在售」列的每一格都必须能被 `pip index versions <pkg>`
> 一条命令复现；**源码版本 ≠ 在售版本**时必须在「说明」里写清差因（未发布 / 待发布）。
> 2026-12-15 曾出现 `vools-pyk` 行写「0.9.1 / 0.9.1」而 PyPI 实为 0.9.0 的假账，
> 根因与订正见 `PLAN_ecosystem_closeout_20261216.md` W12/W13。

| 包 | 当前版本 | PyPI 在售 | 说明 |
|---|---|---|---|
| **vools** | **0.9.2** | **0.9.2** | 0.9.2：extras 精确 pin → 下限（`vools[actus]` 不再把引擎降级）；2026-12-15 已发 |
| **vools-rx** | **0.9.1** | **0.9.1** | 0.9.1：键鼠钩子卸载契约 + 鼠标回调悬垂崩溃（`0xC000041D`）修复；2026-12-15 已发 |
| **vools-actus** | **0.11.3** | **0.11.3** | 0.11.3：`GoRuntime` GOCACHE/GOTMPDIR 兜底 + `TriggerEngine.webhook_port`；2026-12-15 已发 |
| vools-bridges | 0.9.2 | 0.9.2 | 本轮不动（Go 桥已有兜底；W2 只是把同款搬到引擎路径） |
| vools-xl | 0.9.1 | 0.9.1 | 本轮不动 |
| **vools-pyk** | **0.9.1** | **0.9.1** | 0.9.1：Quinn 22 API / `json_udfs` / `tb_meta` / `vkit` / `tprobe` / `pack_adapters`。2026-12-16 重打（源码 vs 旧 wheel 18 个 .py 逐字节一致、仅作者邮箱修正）并**发布**；PyPI JSON 回读 0.9.1、两件 sha256 MATCH。11-30 旧 wheel 因作者邮箱 `.invalid` 从未发出去 |
| vools-dll32 | 0.9.0 | 0.9.0 | 生态线成员；本轮不动 |
| vools-rhop | 0.9.0 | 0.9.0 | 生态线成员（`pyk` 反向依赖 rhop，见 `rhop/` 说明）；本轮不动 |

> 发布批次（2026-12-15 / 12-16，计划 `PLAN_ecosystem_fix_20261215.md` +
> `PLAN_ecosystem_release_20261215.md` + `PLAN_ecosystem_closeout_20261216.md`）：
> **生态线先、引擎后** —— `vools 0.9.2` → `vools-rx 0.9.1` → `vools-actus 0.11.3`
> → `vools-pyk 0.9.1`（补发）。
> `vools` 必须先上，否则 `vools[actus]>=0.9.2` 解析不到带新 extras 的元数据。