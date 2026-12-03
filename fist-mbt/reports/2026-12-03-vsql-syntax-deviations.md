# 2026-12-03 vools.sql.vsql 对 SYNTAX 真源的偏差登记

> 唯一真源：`E:/IDEProjects/AI/vsql-mbt/SYNTAX/vsql_syntax.md`（12-03 15:01 定稿）。
> 本文件只登记**三方行为差异与本仓裁决**，不复制语法定义；判定一律引 SYNTAX 条款号。
> 计划：`workbuddy/plan/PLAN_vsql_syntax_truth_20261203.md`。

## A. 未绑定 `${X}`：vools 对齐真源，Clip 生产仍抛 MissingVar（T0.3.1/T0.3.2 登记）

- **真源**：SYNTAX §3 表 `base_ctx`「不消费、不校验；未绑定的 `${X}` 原样透传」；§3 规则 1「`X ∉ flow_ctx` → 原样保持，由 lint 出 `W_VAR_UNBOUND`」；§6 `W_VAR_UNBOUND` 为 warning。
- **vools 本轮实现**（T0.3.1 commit a57cb8df）：`Runtime.render` 只替换 `flow_ctx` 命中项，未绑定引用以哨兵保护后原样还原，不再 `KeyError → MissingVar`；`lint` 出 `W_VAR_UNBOUND`（排除循环变量、转义形态）。两处旧硬报错测试期望按裁决 A 同步调整。
- **Clip 偏差（不代改）**：生产实现 `D:/work/Clip/Jump/common/vsql.py:1228-1231` 仍为硬报错：

```
        try:
            return rt.render(text, c), c
        except KeyError as e:
            names = str(e).strip("'").split(";")
            raise MissingVar("%s:%d  %s  缺失变量：%s"
                             % (self.path, seg.line, seg.name or "seg", ", ".join(names)))
```

  该文件属于 Clip 仓，本轮范围纪律为「Clip 不改」，差异登记为**三方 handoff 项**，另走跨仓流程；本仓不复制其语法判定、不修改其代码。
- **判据**：vools `emit_sql` 中 `${NOPE}` 逐字保留且 `W_VAR_UNBOUND` 不阻断（`LintReport.ok == True`）；Clip 侧保持上述现状直到 handoff 落地。
- **风险**：同一份模板在 Clip 执行仍会因未绑定变量失败；vools 作为参考实现率先对齐真源，时序差由本登记承接。

## B. plan.json 契约换轨（预留，T0.5.1/T0.5.2 填充）

真源 SYNTAX §7；裁决 B：产出侧完全重写为真源扁平契约，读取侧兼容旧 v1，`version` 恒 1。本轮证据与下游适配清单在 P4 叶完成后补入。

## C. `@save` 裸路径/堆叠（预留，T0.6.1 填充）

真源 SYNTAX §4.7 明列为兼容形态 + 堆叠合法；T0.2.1（commit edb714ee）已按裁决 C 补齐，不视为污染。最终汇总在 P5 补入。
