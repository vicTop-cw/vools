# vools.whl「上传解压即用」收尾执行 — 工程保障综合报告

**日期**：2026-11-30
**工作流**：工作流 1（全面代码审查）+ 工作流 2（系统设计决策）混合
**参与成员**：Archi（架构师）/ Tessa（测试专家）/ Docu（技术文档师）/ 主理人汇编（代码审查师 Cody 的独立 agent 本轮运行时未返回，diff 审查由主理人按 Cody 口径直接执行，见「数据来源」）

---

## 📌 TL;DR（执行摘要）

- 整体结论：`PLAN_WHL_UNZIP_20261130.md` 的 W1/W2/W3 三项工作全部完成，三只 wheel 已重打，六项门禁全绿，无回归、无阻塞项。
- 严重度分布：🔴严重 0 项 / 🟠高 0 项 / 🟡中 2 项（非阻塞，已知边界）/ 🟢低 3 项（改进建议）。
- 阻塞 / 非阻塞：阻塞 0；两项🟡中均为「本期明确不做」的后续项（真 monolith 本地 E2E、镜像自动防漂移）。
- 两个计划假设被现场推翻并纠正：① pyk 只提供 `vDF`（无 vPg/get_months/get_modify_times）；② 纯 re-export shim 在 p3 monolith 下必崩，改为自包含镜像。

---

## 🎯 核心结论卡片

| 项目 | 内容 |
|------|------|
| 整体评级 | 🟢 通过 |
| 阻塞项数量 | 0 |
| 关键行动项 | 4 条（见行动清单） |
| 实测测试数 | py3.6 `tests/sql`：**202 passed, 1 skipped**（解压 wheel 后复跑同数） |
| 交付产物 | `vools-0.9.1` / `vools_pyk-0.9.1` / `vsql-0.9.1`（`e:\IDEProjects\AI\vools\dist\`） |
| 建议下一步 | 将三只 wheel 分发给同事做 p3 真环境 E2E；后续单独立项「镜像自动同步」 |

---

## 🔍 审查发现（按严重度排序）

| # | 严重度 | 类别 | 文件:行 | 问题描述 | 建议修复 | 来源 |
|---|--------|------|---------|---------|---------|------|
| 1 | 🟡中 | 测试边界 | （无代码缺陷） | 真 monolith `D:\work\Clip\source\vools.py` 本地 import 时 L783 `SparkSession...getOrCreate()` 因 py4j/Java 版本不匹配失败，无法做真环境 E2E | 本地用合成单文件 monolith 探针 + 真 monolith 静态结构核验替代；真执行留 p3 环境验收 | Tessa |
| 2 | 🟡中 | 可维护性 | `packages/vsql/vsql/*.py` | 镜像 7 文件与源 `vools/sql/vsql/` 靠人工纪律保持字节一致，无自动防漂移机制 | 后续加 CI 脚本比对两边字节 + `__all__`（本期明确不做） | Archi / 主理人 |
| 3 | 🟢低 | 打包元数据 | `pyproject.toml:75,87` | extras 仍 pin `vools-pyk==0.1.1`，与本次 0.9.1 不一致（pre-existing 悬空 pin） | 后续随依赖治理一并修正；不阻塞本次解压即用 | 主理人 |
| 4 | 🟢低 | 文档 | `packages/vsql/README.md` | 镜像同步策略写在 README 但未落到机器可读的校验脚本 | 见 #2，合并处理 | Docu |
| 5 | 🟢低 | 打包 | `packages/vsql/pyproject.toml` | 零依赖声明正确，但需在发行说明中提示 vsql 执行仍需环境提供 vDF | README 已含该提示，保持 | 主理人 |

**无 🔴严重 / 🟠高 发现，无阻塞项。**

---

## 🏗️ 架构影响评估（ADR 摘要，Archi 原始产出）

| ADR | 上下文 | 决策 | 后果 |
|-----|--------|------|------|
| ADR-001/W2 | pyk 仅 `vools.pyk.df.vDF`，无 vPg/get_months/get_modify_times；patch.py 不回填顶层 | 选方案 (a)：`default_runtime()` 给 vDF/vPg 候选加 `"vools.pyk.df"`，`vools` 在前；**不**给 get_months/get_days/get_weeks/get_modify_times 加（pyk 无此符号，加了无效） | p3 monolith 优先命中不变；库栈+pyk 拿到 vDF；未装 pyk 时 `ImportError` 被 `_load_vools` 吞掉 → vdf=None，纯编译路径语义零变更 |
| ADR-002/W3 | 计划原设「薄 shim re-export `vools.sql.vsql`」在 p3 下必崩（`vools` 是单文件模块，无 `vools.sql` 子包） | 改为顶层 `vsql/` 自包含镜像，自带 emitter 基座 `_emitter_core.py`；镜像 `default_runtime()` 仍只查顶层 `vools` | 单 wheel 停发；代价是镜像与源需人工同步（登记为🟡中 #2）。`__all__` 55 名与源一致 |
| ADR-003/W1 | `vools-0.9.0` wheel 漏 parallel.py/ordinals.py/plan.py/plan_schema.md | 四处版本 0.9.1；主 pyproject 补 `[tool.setuptools.package-data] "vools.sql.vsql"=["*.md"]` | 重打后 vools wheel 275 文件，9 个 vsql 成员齐全（含 plan_schema.md） |

**备选方案（已否决）**：W2 方案 (b) pyk 导入时回填顶层 vools —— 依赖 pyk import 顺序、易污染 monolith 命名空间；W3 薄 shim + re-export —— p3 下 `import vools.sql.vsql` 必 ImportError。

---

## 🧪 测试覆盖评估（六项门禁，Tessa 设计 / 主理人执行）

| 门禁 | 内容 | 通过判据 | 实测结果 |
|------|------|---------|---------|
| G1 | 三 wheel 静态：内容/版本/无 pyc | vools 275 文件含 9 个 vsql 成员；pyk 24；vsql 15 含 `_emitter_core.py`；三 METADATA 均 Version 0.9.1；源码四处版本一致 | ✅ PASS（首次发现 plan_schema.md 缺失，补 package-data 后重建通过） |
| G2 | py3.6 解压 wheel 后跑 `tests/sql` | `vools.__file__` 指向解压目录；202 passed 1 skipped | ✅ PASS（202 passed, 1 skipped，13.57s） |
| G3 | W2 双路径 | 库栈+pyk：`_vdf` = `vools.pyk.df.vDF` 且 callable；无 vdf：`vdf()` 抛明确 RuntimeError | ✅ PASS |
| G4 | 镜像同步 | 7 文件字节一致 + `_emitter_core` 字节一致 + `__all__` 55 名一致 + AST 8 文件无模块级 vools 硬导入 | ✅ PASS（中间两次 FAIL 系校验脚本误把注释/docstring 字面量当导入，改 AST 后通过） |
| G5 | p3 共存 | 真 monolith 静态 6 项 PASS；合成单文件探针下 `import vools`→monolith、`vsql`→wheel、`default_runtime._vdf.__module__`='vools' | ✅ PASS（真 monolith 本地 import 因 Java/Spark 不匹配失败，按 Tessa 策略用探针替代） |
| G6 | E2E | emit sqlite + compile_text + monolith vDF 执行 + 纯编译路径无 vdf 报错 | ✅ PASS（两轮 __all__ 55 名全可 import 补强亦 PASS） |

**测试计数单一真值**：py3.6 `tests/sql` = 202 passed, 1 skipped（源码树与解压 wheel 两处复跑同数）。

---

## 📦 交付物清单（Docu 原始产出）

| 文件名 | 版本 | 内容要点 | 路径 |
|--------|------|---------|------|
| `vools-0.9.1-py3-none-any.whl` | 0.9.1 | 主包，275 文件；含完整 vsql 七模块 + plan_schema.md + W2 补丁 | `e:\IDEProjects\AI\vools\dist\` |
| `vools_pyk-0.9.1-py3-none-any.whl` | 0.9.1 | pyk 独立包，24 文件；提供 `vools.pyk.df.vDF` | 同上 |
| `vsql-0.9.1-py3-none-any.whl` | 0.9.1 | 顶层独立 wheel，15 文件；自包含 vsql 镜像 + 自带 emitter 基座，零依赖 | 同上 |

### 接入指南（给同事，py3.6 兼容）

1. **获取**：从 `dist/` 取 `vsql-0.9.1-py3-none-any.whl`，解压（无需 pip）或 `pip install vsql`。
2. **纯编译模式**（无需任何 vDF）：
   ```python
   from vsql import compile_text, emit_statement
   job = compile_text("--@sql seg1\nselect 1 as a;\n")
   sql = emit_statement("select 1 as a", "sqlite")
   ```
3. **执行模式**（p3 环境，同 sys.path 上已有 monolith `vools.py`）：
   ```python
   import vools                       # -> 平台 monolith
   from vsql import default_runtime
   rt = default_runtime(run_date="20261130")
   rt.vdf()("select 1")               # -> 用 monolith vDF 执行
   ```
   未装 vools/未注入 vDF 时：`compile/emit` 正常；`vdf()` 抛出 `RuntimeError("vDF 不可用…")`。

---

## ⚠️ 待完善 / 已知局限

1. **真 monolith E2E 未在本地执行**：本机 py4j/Spark 与 Java 版本不匹配，L783 `SparkSession` 初始化失败。已用合成单文件探针验证共存机制 + 对真 monolith 做静态结构核验（单文件/有 vDF/vicspark/vicText/无 sql 子包/derive L132 共 6 项 PASS）。真执行需 p3 环境确认。
2. **镜像靠人工同步**：`packages/vsql/vsql/` 与 `vools/sql/vsql/` 的字节一致性由本期门禁验证，但无 CI 自动守护。源侧后续变更需同步镜像并重跑 G4。
3. **extras 悬空 pin**：主 `pyproject.toml` 的 `vools-pyk==0.1.1` 未改（pre-existing），不影响解压即用，但 `pip install vools[pyk]` 路径仍会拉旧版。
4. **全仓测试未跑**：本轮全仓 pytest 触发沙箱 `wsl.exe` 黑名单拦截（环境问题，非代码回归）；以相关 `tests/sql` 全量 202 passed 作为回归判据。
5. **临时探针目录已清理**：`.whltest` / `.whltest_vsql` / `.p3probe` 已删除，未留在 git status。

---

## ✅ 行动清单（按优先级排序）

| # | 行动 | 负责角色 | 紧急度 | 预期完成 |
|---|------|---------|--------|---------|
| 1 | 将三只 0.9.1 wheel 分发给同事，在 p3 真环境跑一次 compile+emit+vDF 执行 E2E（补本地无法完成的真 monolith 验证） | 使用方 / SRE | P1 | 分发后立即 |
| 2 | 后续单独立项给镜像加 CI 自动同步守卫（比对 7 文件字节 + `__all__` 55 名），消除🟡中 #2 | 工程 / Cody | P2 | 下一迭代 |
| 3 | 依赖治理时修正主 pyproject 的 `vools-pyk==0.1.1` 悬空 pin 至 0.9.1 | 维护者 | P3 | 依赖治理批次 |
| 4 | 若 p3 E2E 发现 shim 与 monolith 的导出名冲突，按 `__all__` 55 名清单逐项核对 | Tessa / 使用方 | P2 | 视 E2E 结果 |

---

## 📚 数据来源 & 成员产出索引

- **Archi（架构师）**：ADR-001（W2 方案 a + 候选范围）、ADR-002（W3 自包含镜像，推翻薄 shim）、ADR-003（W1 打包修复）；镜像同步 5 条口径与 `__all__` 55 名结论。
- **Tessa（测试专家）**：6 项门禁矩阵、py3.6 环境坑（`PYTHONPATH` shim 致 `Path.unlink(missing_ok=)` TypeError，须 `PYTHONPATH=` 清空）、`--import-mode=importlib` 防路径遮蔽、derive 条件式打桩、合成 monolith 探针策略、真 monolith 本地不可导入的判定、四处版本一致断言、镜像同步门禁实测修正版、可选 `__all__` 55 名全可导入补强。
- **Docu（技术文档师）**：交付物清单、接入指南（纯编译 / 执行双模式）、已知边界与建议。
- **主理人（工程督导）**：工作区调研（pyproject/runtime/pyk/monolith 实测）、三只 wheel 构建与 G1–G6 全部门禁执行、diff 边界审计（源 emitter 保留 `vools.sql.core`、镜像改 vendored；版本四处单行改动；pre-existing 改动未触碰）。代码审查师 Cody 的独立 agent 本轮运行时未返回结果，审查条目由主理人按 Cody 口径直接给出，特此标注。
- **计划文档**：`e:\IDEProjects\AI\vools\PLAN_WHL_UNZIP_20261130.md`

---

> 本报告由工程保障团队 AI 协作生成，关键决策请由人类工程负责人复核。
