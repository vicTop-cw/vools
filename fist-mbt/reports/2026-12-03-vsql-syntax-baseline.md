# 2026-12-03 vools.sql.vsql 对齐 SYNTAX 真源 — P0 基线冻结报告

> 执行叶：T0.1.1（P0 基线冻结）。唯一执行依据：`workbuddy/plan/PLAN_vsql_syntax_truth_20261203.md`。
> 语法唯一真源：`E:/IDEProjects/AI/vsql-mbt/SYNTAX/vsql_syntax.md`（2026-12-03 15:01 定稿）；本报告不复制语法定义，判定一律引 SYNTAX 条款号。

## 1. 真源版本确认

在 `E:/IDEProjects/AI/vsql-mbt` 实测（`git log --oneline -- SYNTAX/vsql_syntax.md`）：

```
a553cd0 feat(render): 双 ctx 渲染模型——未绑定 ${X} 原样透传(PLAN_DUAL_CTX 裁定 2)+ @save 堆叠回退(裁定 1)
9405571 docs(syntax): SYNTAX 三遍复核——错误码全量对源码修正
63082e9 fix(scan): @run 家族以 Clip 为准——条目右值引号形态,移除独立行前缀自造
6f35d46 docs(syntax): SYNTAX 三遍复核——错误码全量对源码修正
af46fb6 docs(syntax): SYNTAX/ vsql 语法唯一真源 + 双上下文四裁定落地计划
f19248a docs(syntax): 三方 handoff 文档 + plan.db 消费方执行路径样例
```

当前 `vsql-mbt` HEAD = `ce6e979`（`f19248a` 在其前序）。计划 §0 记录的五个版本提交 `f19248a / a553cd0 / 9405571 / 63082e9 / af46fb6` 全部存在且与计划描述一致；定稿版本锁定成立。

SYNTAX 文件 sha256（供 T0.1.2 复核节逐字引用）：

```
b46a12b2a2c3ffd245e203d6b6f570e53bd4a3d80a24d3bac3ba50b47e8ec314 *SYNTAX/vsql_syntax.md
```

## 2. 基线测试（263 例全绿）

命令（cwd = `E:/IDEProjects/AI/vools`）：

```
python -m pytest -o addopts="" -q vools/tests/sql
```

逐字输出末行：

```
263 passed, 13 warnings in 6.50s
```


警告为非判据项：`asyncio_mode` 未知配置警告、`runtime.py:358` 的 `maxsplit` 位置参数弃用警告、花括号转义相关警告；零 F/E。

## 3. 工作区状态

`git status --porcelain=v1 -uall` 实测：

```
?? workbuddy/plan/PLAN_vsql_syntax_truth_20261203.md
```

即：无已跟踪文件修改、无新增未跟踪源码；唯一未跟踪项为**本批次唯一执行依据的计划文件**（由任务树审查阶段落盘，非无关项）。为使基线满足"工作区干净"，本叶提交将该计划文件与本报告一并纳入版本控制；除此之外不改动任何冻结资产。

冻结资产复核：`.gitignore`、`vools/sql/backfill.py`、`vools/tests/sql/g1g7` 均未触碰。

## 4. 硬约束登记（本叶起持续生效）

- 本仓独有能力不回退：emitter 四方言 / ordinals / parallel / or-create / WITH 直通 / saveAsTable / 表返回语句。
- Runtime 不 import pyspark；tb_meta 运行时按需 import。
- py3.6 兼容：禁 f-string / walrus。
- 旧 golden 与既有 263 例零回归。
- 只格式化本批次变更文件；Clip 不改、mbt 在途不追；第四路冻结资产不碰。
- 语法判定引 SYNTAX 条款号，本仓文档不复制语法定义。

## 5. 结论

P0 基线冻结成立：真源版本锁定、263 例 exit=0 全绿、工作区（纳入计划文件后）干净。后续 P1–P5 以本文件与计划 §3/§4/§5 为唯一判据基线，任何偏差按真源条款号登记。

---

## 6. 独立复核节（T0.1.2，与 T0.1.1 互为复核，不重复实现）

复核时点：2026-12-03；复核人：syntax-executor-gp（FIST 叶 T0.1.2）。

### 6.1 SYNTAX 真源 sha256（独立重算）

命令（cwd `E:/IDEProjects/AI/vsql-mbt`）：`sha256sum SYNTAX/vsql_syntax.md`

```
b46a12b2a2c3ffd245e203d6b6f570e53bd4a3d80a24d3bac3ba50b47e8ec314 *SYNTAX/vsql_syntax.md
```

与 §1 记录逐字一致，真源在 T0.1.1→T0.1.2 之间未被改动。

### 6.2 vsql-mbt 当前 HEAD

命令：`git rev-parse --short HEAD` + `git log --oneline -3`

```
ce6e979
ce6e979 feat(cli): run 子命令骨架——执行就绪产物输出(R1 合规)
4e35f65 docs(reports): W8-0 spike 第二段实证——sqlite3.c amalgamation 静态编入 musl 二进制
f19248a docs(syntax): 三方 handoff 文档 + plan.db 消费方执行路径样例
```

计划 §0 所列五个定稿提交仍全部可达；HEAD 未回退、未跳跃。

### 6.3 vools/tests/sql 263 例逐字输出

命令：`python -m pytest -o addopts="" -q vools/tests/sql`

```
........................................................................ [ 27%]
........................................................................ [ 54%]
........................................................................ [ 82%]
...............................................                          [100%]
263 passed, 13 warnings in 6.50s
```

exit=0，无 F（failed）、无 E（error）。警告项同 §2，均非判据。

### 6.4 git status 干净（文本截图）

T0.1.1 提交 `de28fa93` 之后（`git status --porcelain=v1 -uall`，无输出即为空）：

```
(empty output — clean working tree)
```

`git log --oneline -1`：

```
de28fa93 docs(vsql): T0.1.1 P0 基线冻结报告与真源对齐计划落库
```

### 6.5 复核结论

真源版本锁定、sha256 一致、263 例 exit=0、工作区干净四项全部独立复现；与 T0.1.1 报告互为复核，无重复实现、无判据放宽。P0 冻结继续生效。
