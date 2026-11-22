# Find_BUG 目录说明（历史寻虫证据存档）

本目录是 **历史寻虫证据存档**，不再是「待修复清单」。

全部 14 个 repro 脚本对应的缺陷已逐一甄别并修复，定性结论见
[`TRIAGE_R103.md`](./TRIAGE_R103.md)（2026-11-10 定稿）。脚本保留用于回溯当年
bug 现象与修复证据链，**请勿删除**。

## 定性结论摘要（14/14 全修）

| 类别 | 脚本 | rc | 含义 |
|---|---|---|---|
| 当年即通过 / 脆弱样本未触发 | `repro_a1_debug.py`、`repro_tail.py` | 0 | 无需处理 |
| 脚本过期（STALE-已修） | 其余 12 个 repro | 1 | 断言当年 bug 成立，缺陷已修，断言失败属预期 |

12 个 STALE 脚本清单（对应 TRIAGE_R103 §一 的 #3–#14）：

`repro_frontmatter.py`、`repro_exec_iface.py`、`repro_featured_validate.py`、
`repro_final3.py`、`repro_indexer.py`、`repro_indexer_cache.py`、
`repro_last.py`、`repro_purpose_case.py`、`repro_curator.py`、
`repro_quality_calllog.py`、`repro_supplement.py`、`repro_x1_e2e.py`。

每个 STALE 脚本顶部均带统一「STALE-已修」头注释，说明其断言语义与逐条修复证据。

## 反直觉提醒：rc=1 ≠ 回归

这批 repro 的断言是「**bug 存在的证据**」形态（assert bug 现象成立），
与常见的「通过=正常」直觉相反：

- 现在运行这些脚本得到 `AssertionError`（rc=1），意味着 **bug 已被修复**，而非回归。
- 若某天某个脚本转为 rc=0，反而说明当年缺陷可能**重新出现**，需要立即排查。

因此判定脚本状态时必须逐个读断言方向，不可只看 rc。这也是保留脚本、不删档案的原因。

## 相关

- 逐脚本定性表与终裁证据：`./TRIAGE_R103.md`
- 未深挖留档项（BD-SC1）见该报告 §三「遗留说明」。
