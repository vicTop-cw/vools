# Clip API 与 vools 复刻面 intentional diffs 登记

格式：`Clip API | vools API | 差异 | 理由`。仅登记**字面级差异**；
签名级差异（参数名/顺序/kind/default）必须为零（门禁 §4.2），
行为级差异必须为 SQL/数据语义等价或已在本表说明。

| Clip API | vools API | 差异 | 理由 |
|---|---|---|---|
| `sql_utils.discard_comments`（块注释 `/* */` 替换为 1 个空格，如 `select /* x */ 1` → `select   1`） | `vools.sql_utils.discard_comments`（委托 `VText.discard_comments`，块注释替换策略产生 2 空格：`select  1`） | 块注释移除后遗留空白宽度 ±1 | SQL 语义等价（空白宽度不影响解析执行）；`vools/data/vtext.py` 不在阶段 B 允许改动清单内，不为此微差改 core 算法；其余 7 组对照输入（行注释/字面量内 `--`/双写转义/反引号/空输入/空行丢弃/行尾 rstrip）逐字一致 |
| `universal_compress` 3 常量 + 7 公开名默认值（`ALGO_DEFAULT=lzma / N_DEFAULT=1024 / MAX_BYTES_DEFAULT=8388608`；`compress_file MaxRows=50000`；`pack_bytes task/ds/note/part/n/max_bytes/algo/raises`） | `vools.universal_compress` 同名同值 | **无差异**（逐项比对一致） | 适配层字面 default 与真源 def 求值结果 repr 相等，签名门禁 7 函数逐参通过；实现转发 `vools.rhop.compress`（rhop-vools compress.py 与真源逐字同构），算法零重写 |
