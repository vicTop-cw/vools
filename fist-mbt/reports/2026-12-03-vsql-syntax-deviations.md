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

## B. plan.json 契约换轨（已落地，T0.5.1 commit 12cae8a4 / T0.5.2 commit ae53b62b）

- **真源**：SYNTAX §7「顶层 `version`/`template`/`vars[]`/`loops[]`/`checks[]`/
  `statements[]`/`saves[]`/`segments[]`；只追加字段、忽略未知键、破坏性变更才升
  version」；§5.3 节点命名 `{名}` / `{名}__N`。
- **vools 本轮实现**：
  - 产出侧 `job_to_plan` 完全换轨 §7 扁平契约，`version` 恒 1；不再产出
    `src`/`base_dir`/`source`/`nodes[]`。加性键 `template_path`/`template_root`/
    `deps`/`loops[].parent`/`loops[].order` 按 §7 忽略。
  - 读取侧 `plan_to_job` 双轨：新 `segments+template` 与旧 `src/nodes` 均可装载；
    旧键 `pg`/`run_file` 归一为 `dialect`/`run_form`（仅 run 家族）；`version!=1`
    报 `PlanError`。
  - 下游适配清单（不得静默失效）：`parser.py::Job.template`（别名 `source`，
    `run_key` 同源）；`parallel.py` / `emitter.py` 无 plan 结构依赖、随 Job 适配
    自动生效；四方言 emitter 不回退。详见 `plan_schema.md`「下游逐处适配清单」。
- **判据**：产出字段集与 §7 逐项对照 + 圆往返 `emit_sql` 逐字一致 + 旧 plan 零回归；
  mbt golden 逐字段对拍按可达性 ratchet（`test_vsql_conformance.py`），range 款
  `start`/`end` 为 mbt 私有扩展，不纳入 vools 硬判据。
- **风险**：旧消费者若硬依赖 `nodes[]` 需改走读取侧兼容路径或新扁平字段；已由双轨
  兼容兜底。

## C. `@save` 裸路径/堆叠（已落地，T0.2.1 commit edb714ee）

- **真源**：SYNTAX §4.7「裸路径 `--@save out/a.sql` 为兼容形态，映射到文件形态；
  堆叠合法：一段可堆叠多条 `@save`，产出多个文件；单条 save 永远只产一个文件」。
- **vools 本轮实现**：`parser.py` 一段可堆叠多条 `@save`（`Segment.saves` 列表 +
  `save` 兼容首条视图），裸路径归一为 `file` 形态；`runtime.py` 逐条渲染落盘；
  `lint` 出 `E_SAVE_NO_WRITE` / `E_SAVE_LOOP_FIXED`；plan `saves[]` 逐条序列化
  （裁决 B 扁平契约）。**不视为污染**——真源明列兼容形态。
- **判据**：`test_vsql_save_stacking.py`（全绿）；conformance allowlist 中 D8 的
  4 个语料（06/106/409/414）已可解析，随 T0.6.1 ratchet 移除。
- **风险**：无（真源认可形态，非自造语法）。

## D. conformance ratchet（T0.6.1 commit 见本叶）

- **可解析率**：基线 65/80 → 72/81（T0.2.1 补齐 @save/@include 后 7 语料转为
  可解析），`_PARSE_RATE_FLOOR=72`；allowlist 16 → 9。
- **项目 DAG 对拍**：SYNTAX §8 三方一致 DAG；可达 case 301/305/307/315 逐字节
  对拍金样，全绿；不可达（D5 range-loop / mbt loop 无 `{`）登记为 mbt 侧动作。
- **handoff 纪律**：A 的 Clip MissingVar、D5/D7 的 mbt 自造形态均只登记，不代改
  Clip / 不追 mbt 在途；第四路冻结资产（`.gitignore`/`vools/sql/backfill.py`/
  `tests/sql/g1g7`）未碰。
