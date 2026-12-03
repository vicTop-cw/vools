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

另以项目默认 addopts 复跑 `python -m pytest -q vools/tests/sql`：进度到 `[100%]`，exit=0，无 F（failure）无 E（error）。263 = 72×3 + 47，与计划 §0 基线一致。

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
