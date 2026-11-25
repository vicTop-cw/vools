---
status: 已定案
decided_by: human_steward
decided_at: 2026-11-25
decision: approved
proposed_by: commander
scope: full（默认全量复刻 A/B/C/D 四组 22 个 API；如需子集须派单前由 human_steward 明示）
based_on:
  - E:/IDEProjects/AI/vools/pyk/vools/pyk/patch.py（现有幂等 monkey-patch 机制）
  - E:/IDEProjects/AI/vools/pyk/vools/pyk/df.py（纯函数式 DataFrame 工具落点）
  - MrPowers/quinn README（复刻 API 基线，见 §三）
---

# 2026-11-25 Quinn API 复刻到 vools-pyk

## 一、背景与目标

p3（Linkis Spark，Python 3.6）禁止 `pip install`，第三方 `quinn`（MrPowers/quinn，pyspark DataFrame 验证/扩展/转换工具库）装不了。同事的工作流想用 quinn 的能力但装不上。

**目标**：把 quinn 的 API 复刻一份进 vools 库的 pyk 子包，随 vools-pyk 发布版一起解压到 p3 decos，做到「无第三方依赖、py3.6 可跑、p3 直接 import」。

**复刻基线**：MrPowers/quinn README 列出的全量 API（见第三节清单）。如用户需删减子集，派单前告知；默认全量复刻。

## 二、落点与约束

- **只改 `E:\IDEProjects\AI\vools\pyk\vools\pyk\` 下的文件 + `pyk/tests/`**。不动 vools 核心库、不动 Clip 真源（`D:\work\Clip`）、不动 `vools/data/pack.py`。
- pyk 是独立分发包（`vools-pyk`，namespace 包 `vools/pyk/`），spark 能力已集中于此。
- 现有扩展机制：`patch.py` 的 `install_patch()` 幂等 monkey-patch（`DataFrame` / `SparkSession` 已挂；`Column` 注释标「待扩展」）；`df.py` 放纯函数式 DataFrame 工具。

## 三、复刻范围（Quinn API 清单）

### A. DataFrame Validations（函数式，放 `quinn.py`）
| API | 行为 |
|---|---|
| `validate_presence_of_columns(df, col_list)` | df 缺任一列则抛 `ValueError` |
| `validate_absence_of_columns(df, col_list)` | df 含任一列则抛 `ValueError` |
| `validate_schema(df, required_schema)` | df 缺 required_schema 任一 StructField 则抛 `ValueError`（按字段名+类型匹配，nullable 策略与 quinn 一致） |

### B. Column 函数（返回 `Column`，放 `quinn.py`）
| API | 行为 |
|---|---|
| `single_space(col)` | 多空格压成单空格：`regexp_replace(col, "\\s+", " ")` |
| `remove_all_whitespace(col)` | 去所有空白：`regexp_replace(col, "\\s+", "")` |
| `anti_trim(col)` | 去内部空白保留首尾：`regexp_replace(col, "(?<=\\S)\\s+(?=\\S)", "")` |
| `remove_non_word_characters(col)` | 去非单词字符：`regexp_replace(col, "[^\\w]", "")` |
| `multi_equals(value)(*cols)` | 所有列都等于 value 返回 True |
| `exists(func)(col)` | 数组列任一元素满足 func（高阶函数，pyspark 2.4+ `exists` SQL 函数可用；若版本不支持回退 UDF） |
| `forall(func)(col)` | 数组列所有元素满足 func |

### C. Transformations / Helpers（函数式，放 `quinn.py`）
| API | 行为 |
|---|---|
| `snake_case_col_names(df)` | 列名转 snake_case（大写转小写、空格/标点转下划线） |
| `sort_columns(df, order)` | 按字母序排列列（order="asc"/"desc"） |
| `column_to_list(df, col)` | 列转 Python list（`.rdd.map` 或 `.select().collect()`） |
| `two_columns_to_dictionary(df, key, val)` | 两列转 dict |
| `to_list_of_dictionaries(df)` | df 转 `list[dict]` |

### D. 类型扩展（monkey-patch，扩展 `patch.py`）
| 目标 | 方法 | 行为 |
|---|---|---|
| Column | `isFalsy()` | None 或 False → True |
| Column | `isTruthy()` | 非 None 且非 False → True |
| Column | `isNullOrBlank()` | null 或空/纯空白串 → True |
| Column | `isNotIn(list)` | 不在 list 中 → True |
| Column | `nullBetween(lower, upper)` | 区间判断，上下界可为 null |
| DataFrame | `transform(func)` | 链式转换（`df.transform(f).transform(g)`）——pyspark 3.0+ 原生已有，2.4 补挂载 |
| SparkSession | `create_df(data, schema)` | 简写版 createDataFrame |

## 四、文件改动清单

1. **新建** `pyk/vools/pyk/quinn.py` —— A/B/C 三组函数式 API（无 monkey-patch，纯 `from pyspark.sql import functions as F` 实现）。
2. **改** `pyk/vools/pyk/patch.py` —— 新增 `_patch_column()` 挂 D 组 Column 方法；`_patch_dataframe()` 加 `transform`；`_patch_spark_session()` 加 `create_df`；`install_patch()` 调用 `_patch_column`。全部幂等。
3. **改** `pyk/vools/pyk/__init__.py` —— `_SUBMODULES` 和 `__all__` 注册 `quinn`（懒加载，不主动 import pyspark）。
4. **新建** `pyk/tests/test_quinn.py` —— 覆盖 A/B/C/D 全部 API（用 conftest 里的本地 spark）。
5. **改** `pyk/pyproject.toml` 如有必要 —— 确认 python_requires>=3.6、依赖不含 quinn。

## 五、py3.6 + pyspark 2.4 兼容硬约束（必须遵守）

1. **禁 f-string**：用 `%` / `.format()` / 字符串拼接（仓内 `taskkit.lint` 会拦 f-string）。
2. **禁 walrus `:=`**、禁 `typing.Literal`/`Protocol` 等 3.8+ 特性；类型注解用 `# type: ignore` 或简单注解。
3. **禁 dataclasses**（3.6 无标准库）：用普通类或 attrs。
4. **模块级 `__getattr__` 在 py3.6 不生效**（已知缺口，刻意不补）：新增的 `quinn` 子模块靠 `from vools.pyk import quinn`（from-import 退回直接导入子模块，3.6 可用）即可，不要依赖属性访问懒加载。
5. **pyspark 2.4 兼容**：`exists`/`forall` 优先用 Spark SQL 高阶函数（2.4+ 支持），若不可用回退 `pandas_udf`/普通 UDF；`regexp_replace` 等 2.x 都有。
6. **零第三方依赖**：不 import quinn、不新增依赖（pandas/numpy pyk 已有）。
7. **Linkis 兼容**（若 p3 直接调用）：禁 `sys.exit`（用 `raise`）；`print` 走 stderr。本任务是库代码，一般无 print。

## 六、p3 发布流程（实现完成后，由主会话执行，不在 agent 范围内）

1. `cd E:\IDEProjects\AI\vools\pyk && python setup.py bdist_wheel`（或 `python -m build`）产出 `vools_pyk-x.y.z-py3-none-any.whl`。
2. 走已有部署链路把 wheel 投到 p3，用 `scripts/install_p3.sh <wheel> /mnt/bdap/nabops_victorchen/AAAAA/decos vools` 解压（禁 pip）。
3. p3 上 `from vools.pyk.quinn import validate_presence_of_columns` 冒烟通过。
4. 同事侧两种用法二选一：`sys.path.insert(0, decos)` 或 `sc.addPyFile` HDFS 同步版（注意同名缓存坑，已有清缓存片段）。

## 七、验收标准（agent 完成后，主会话逐项核）

- [ ] `pyk/vools/pyk/quinn.py` 存在，A/B/C 三组函数都定义、无语法错误
- [ ] `pyk/vools/pyk/patch.py` 的 `install_patch()` 调用后，`F.col("x").isFalsy()` 等 D 组方法可用且幂等
- [ ] `from vools.pyk import quinn` / `from vools.pyk.quinn import validate_presence_of_columns` 在本地（py3.8+）和 py3.6（如有环境）均 import 成功
- [ ] `cd E:\IDEProjects\AI\vools\pyk && python -m pytest tests/test_quinn.py` 全绿（清 `__pycache__` 后跑）
- [ ] 现有 pyk 测试无回归：`python -m pytest tests/` 全绿
- [ ] 无 f-string、无 3.7+ 语法（grep 自查）
- [ ] `git -C D:\work\Clip status --short` 干净（真源零改动）
- [ ] 不引入 `import quinn` 或新依赖（grep 自查）

## 八、禁止事项

- 不动 vools 核心库（`vools/` 根目录下除 pyk 外的文件）
- 不动 `D:\work\Clip`（真源只读）
- 不做计划外重构、不重命名现有 API
- 不把 quinn 当依赖装进来（要的是源码复刻，不是 wrapper）
- 不在库代码里 `sys.exit`

## 九、派单说明

本计划完成后，由主会话通过本地常驻 fist-agent（网关 127.0.0.1:18640）派单，让 agent 按本计划实现 + 写测试 + 跑 pyk 测试全绿。主会话负责验收。
