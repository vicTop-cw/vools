---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: 9f2a11add43fbf12a546606fb2b962ab_ea165883ea8311f1961f525400f8a581
    ReservedCode1: QZddZtTjf0fB4NJUmZiq+VL5pc02Kpg2Nx8XftZKxSrv+mwY9UjJRJMJ9NVp5gI9guHbZPxsT94HiOckC6my77NjwjRODqqTuv/iC3EaaPhjgtFsP78GBRim/9zj8wGFGQBYysXEKjfj8OCL+7bGc+7VfbzHhQW7BDKMeu5KuKdbACjJ/NlG0d+rIt8=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: 9f2a11add43fbf12a546606fb2b962ab_ea165883ea8311f1961f525400f8a581
    ReservedCode2: QZddZtTjf0fB4NJUmZiq+VL5pc02Kpg2Nx8XftZKxSrv+mwY9UjJRJMJ9NVp5gI9guHbZPxsT94HiOckC6my77NjwjRODqqTuv/iC3EaaPhjgtFsP78GBRim/9zj8wGFGQBYysXEKjfj8OCL+7bGc+7VfbzHhQW7BDKMeu5KuKdbACjJ/NlG0d+rIt8=
---

# Oracle 数据库工具 {#028}

> **模块路径**：`vools.sql.oracle`
> **依赖版本**：Python 3.6+
> **平台支持**：Windows/macOS/Linux
> **测试状态**：✅ 已测试（293 例全绿，含真库校验）
> **编号**：#028
> **最后更新**：2026-11-27

## 概述

`vools.sql.oracle` 模块提供 Oracle 数据库的方言层与连接层实现，基于
`python-oracledb`（优先）或 `cx_Oracle`（兜底）。该模块实现 `Dialect` 抽象基类的
全部方法，可直接接入统一的连接、类型映射与 SQL 构建体系。

## 依赖说明

| 驱动 | 说明 |
|------|------|
| `python-oracledb` | 首选。默认 thin 模式（纯 Python，无需 Instant Client）；Python 3.6 需固定 `oracledb<2`（本仓库 `.venv36` 使用 `1.4.2`） |
| `cx_Oracle` | 兜底。需要本机 Oracle Client 库 |

两者均未安装时，`is_available()` 返回 `False`，不会抛异常；连接层在 `connect()`
时才抛出驱动缺失异常，便于上层按可用性降级。

```bash
pip install "oracledb<2"     # Python 3.6
pip install oracledb         # Python 3.8+
```

## 快速开始

```python
from vools.sql import get_dialect

DialectCls = get_dialect('oracle')
dialect = DialectCls()

print(dialect.is_available())      # 驱动是否可用
print(dialect.get_paramstyle())    # 'named'

conn = dialect.create_connection(
    host='127.0.0.1', port=1521,
    user='system', password='***',
    service_name='FREEPDB1',
)
conn.connect()
result = conn.execute('select 1 from dual')
print(result.rows)
conn.close()
```

也可直接用模块级便捷接口：

```python
from vools.sql import oracle

conn = oracle.connect(dsn='127.0.0.1:1521/FREEPDB1', user='system', password='***')
```

## 方言配置

| 配置项 | 值 |
|--------|-----|
| `name` | `oracle` |
| `driver` | `oracledb` |
| `default_port` | `1521` |
| `default_host` | `localhost` |
| `default_user` | `system` |
| `default_database` | 空（Oracle 用 service_name / dsn 定位） |
| `paramstyle` | `named`（`:param_0`） |
| `identifier_quote` | `"` （双引号，内部 `"` 转义为 `""`） |
| `string_quote` | `'` （单引号，内部 `'` 转义为 `''`） |

连接参数优先级：显式 `dsn` > `host:port/service_name`；`service_name` 为空时退化为
`host:port`（SID 风格 dsn 需自行传 `dsn`）。

## 类型映射

Python → Oracle：

| Python 类型 | Oracle 类型 |
|-------------|-------------|
| `int` / `decimal.Decimal` | `NUMBER` |
| `float` | `BINARY_DOUBLE` |
| `bool` | `NUMBER(1)` |
| `str` | `VARCHAR2` |
| `bytes` | `BLOB` |
| `datetime.date` | `DATE` |
| `datetime.datetime` | `TIMESTAMP` |

Oracle → Python：

| Oracle 类型 | Python 类型 |
|-------------|-------------|
| `NUMBER` / `NUMERIC` / `DECIMAL` | `decimal.Decimal`（精确数值，避免浮点误差） |
| `INTEGER` / `INT` | `int` |
| `FLOAT` / `BINARY_FLOAT` / `BINARY_DOUBLE` | `float` |
| `VARCHAR2` / `NVARCHAR2` / `CHAR` / `NCHAR` / `CLOB` / `NCLOB` / `LONG` | `str` |
| `BLOB` / `RAW` | `bytes` |
| `DATE` / `TIMESTAMP` / `TIMESTAMP WITH TIME ZONE` / `TIMESTAMP WITH LOCAL TIME ZONE` | `datetime.datetime` |

> `DATE` 在 Oracle 中自带时分秒，因此映射为 `datetime.datetime` 而非 `datetime.date`，避免丢失时间部分。

## vsql 发射器能力

`OracleEmitter`（`vools/sql/vsql/emitter.py`）已注册，能力契约如下：

| 能力 | 支持 | 说明 |
|------|------|------|
| `ordinal_as_expression` | ✅ | `group by 1` / `order by 2 desc` 展开为 SELECT 列表对应项的表达式本体；`case ... end as 别名` 的别名不能替代占位数字 |
| `cte_hoist` | ❌ | 不做 WITH 提升 |
| `show_partitions` | ❌ | Oracle 无此语法，`supports_table_show` 返回 False |
| `show_databases` | ❌ | 同上 |

```python
from vools.sql import vsql

sql = vsql.emit_statement(
    "select a, count(*) as cnt from t group by 1 order by 2 desc",
    dialect="oracle")
# -> select a, count(*) as cnt from t group by a order by count(*) desc
```

## 测试与校验

```bash
# 单元测试（方言层 + 连接层打桩 + 发射器语义）
.venv36\Scripts\python.exe -m pytest vools/tests/sql tests/sql -q

# 真实连库校验（缺驱动或实例不可达时 SKIP，不伪造通过）
.venv36\Scripts\python.exe vools/tests/sql/realtime_dialect_check.py oracle
```

`realtime_dialect_check.py` 的 Oracle 分支缺省依次尝试
`127.0.0.1:1521/FREEPDB1`（23ai Free）与 `127.0.0.1:1521/XEPDB1`（21c XE），
可用 `ORA_DSN` / `ORA_USER` / `ORA_PASSWORD` 覆盖。

## 限制说明

- **`@loop` 并行任务表仅支持 PostgreSQL**：`vools/sql/vsql/parallel.py` 基于 PG 任务表
  `FOR UPDATE SKIP LOCKED` 抢任务，Oracle 侧暂无并行后端。
- **thin 模式限制**：`python-oracledb` thin 模式不支持部分企业特性（如 OS 认证、
  某些高可用配置），需要时改用 thick 模式并安装 Instant Client。
- **Python 3.6 已弃用**：`oracledb` 对 3.6 仅保留兼容，运行时会有 `DeprecationWarning`（无害）。

## 子模块结构

| 文件 | 说明 |
|------|------|
| `__init__.py` | 模块入口，导出 `OracleDialect` / `OracleConnection` / `connect` / `is_available` |
| `dialect.py` | `OracleDialect`，实现 `Dialect` 全部抽象方法 |
| `connection.py` | `OracleConnection`，连接生命周期、执行、事务、游标 |
*（内容由AI生成，仅供参考）*
