---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: 9f2a11add43fbf12a546606fb2b962ab_ec68c574ea8311f1961f525400f8a581
    ReservedCode1: 2j9oVpxFPX+wrvLz4RB+i48zF5ko3KSv5ilkeqUEU4P8hzmEAdJvYsM8djCbdKpY7aTnx5ePv7PnoqYR+XB4j7wwbs3HcZcHkv/o4IuL81exS61nM/lBY6mOrg9y5Qo/9zZof+mDLFZlh+ToJbNiA/OK6E8NkOK4qpcoG+EkX32K6NJFpj318BSVAWY=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: 9f2a11add43fbf12a546606fb2b962ab_ec68c574ea8311f1961f525400f8a581
    ReservedCode2: 2j9oVpxFPX+wrvLz4RB+i48zF5ko3KSv5ilkeqUEU4P8hzmEAdJvYsM8djCbdKpY7aTnx5ePv7PnoqYR+XB4j7wwbs3HcZcHkv/o4IuL81exS61nM/lBY6mOrg9y5Qo/9zZof+mDLFZlh+ToJbNiA/OK6E8NkOK4qpcoG+EkX32K6NJFpj318BSVAWY=
---

# PostgreSQL 数据库工具 {#029}

> **模块路径**：`vools.sql.postgres`
> **依赖版本**：Python 3.6+
> **平台支持**：Windows/macOS/Linux
> **测试状态**：✅ 已测试（连接层 36 例单测；真库校验需先装驱动）
> **编号**：#029
> **最后更新**：2026-11-27

## 概述

`vools.sql.postgres` 模块提供 PostgreSQL 数据库的方言层与连接层实现，基于
`psycopg2`（优先）或 `psycopg`（兜底）驱动。模块实现 `Dialect` 抽象基类的全部方法，
可直接接入统一的连接、类型映射与 SQL 构建体系。

与 SQLite 的嵌入式形态不同，PostgreSQL 需要独立的服务进程；`vools.sql` 的 `@loop`
并行执行器亦以 PostgreSQL 任务表为唯一后端（见「限制说明」）。

## 依赖说明

| 驱动 | 说明 |
|------|------|
| `psycopg2` | 首选。可用 `psycopg2-binary` 预编译版本，免系统编译依赖 |
| `psycopg` | 兜底。psycopg3，仅在 `psycopg2` 导入失败时尝试 |

`is_available()` 按 `psycopg2` → `psycopg` 的顺序探测，两者均缺失时返回 `False`
而不抛异常；连接层则在 `connect()` 时才抛出驱动缺失异常，便于上层按可用性降级。

```bash
pip install psycopg2-binary     # 推荐：预编译，无需系统库
pip install psycopg2            # 需要编译，依赖系统 postgresql 开发库
pip install psycopg             # psycopg3
```

## 连接管理

### 基础连接

模块级 `connect()` 便捷函数在创建连接后立即建立会话：

```python
from vools.sql.postgres import connect

conn = connect(
    host='127.0.0.1', port=5432,
    user='postgres', password='***', database='postgres',
)

result = conn.execute('SELECT 1 AS value')
print(result.first()['value'])   # 输出: 1
print(conn.driver_name)          # 输出: psycopg2（或 psycopg）

conn.close()
```

### 使用方言类创建连接

需要方言配置、类型映射等能力时，先取方言实例再创建连接：

```python
from vools.sql import get_dialect

DialectCls = get_dialect('postgres')
dialect = DialectCls()

print(dialect.is_available())     # psycopg2 / psycopg 是否可用
print(dialect.get_paramstyle())   # 'pyformat'
print(dialect.get_config().default_port)  # 5432

conn = dialect.create_connection(host='127.0.0.1', database='testdb')
conn.connect(password='***')
```

### 上下文管理器

`Connection` 基类提供上下文管理器：正常退出时 `commit()`、异常退出时 `rollback()`，
最后统一 `close()`，异常不被吞掉（`__exit__` 返回 `False`）：

```python
from vools.sql.postgres import PostgresConnection

with PostgresConnection(host='127.0.0.1', password='***', database='testdb') as conn:
    conn.execute('CREATE TABLE IF NOT EXISTS users (id SERIAL, name VARCHAR(100))')
    conn.execute('INSERT INTO users (name) VALUES (%s)', ('Alice',))
    # 退出 with 时自动 commit 并关闭连接；中途抛异常则自动 rollback
```

### 连接参数校验

构造 `PostgresConnection` 时即做参数校验，避免错误延迟到驱动层才暴露：

| 参数 | 约束 | 违规异常 |
|------|------|----------|
| `host` | 非空字符串 | `ValueError` |
| `port` | 整数且在 `1..65535` | 非整数 `TypeError`；越界 `ValueError` |
| `user` / `password` / `database` | 必须为字符串 | `TypeError` |

`driver_name` 只在连接成功后置位，未连接时为 `None`，可用于状态判断。
`connect(**kwargs)` 可覆盖初始化时的参数，其余键（如 `sslmode`、`connect_timeout`）
原样透传给驱动。

## 基本 CRUD 操作

PostgreSQL 采用 `pyformat` 参数风格，占位符为 `%s`（统一写法，不区分类型）：

```python
from vools.sql.postgres import connect

with connect(host='127.0.0.1', password='***', database='testdb') as conn:
    # Create
    conn.execute('''
        CREATE TABLE IF NOT EXISTS products (
            id SERIAL PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            price NUMERIC(10, 2) NOT NULL,
            stock INTEGER DEFAULT 0
        )
    ''')
    conn.execute(
        'INSERT INTO products (name, price, stock) VALUES (%s, %s, %s)',
        ('Apple', 3.99, 100),
    )
    conn.executemany(
        'INSERT INTO products (name, price, stock) VALUES (%s, %s, %s)',
        [('Banana', 1.99, 50), ('Orange', 2.49, 75)],
    )

    # Read
    result = conn.execute('SELECT * FROM products ORDER BY id')
    print(result.rowcount)                        # 3
    print(result.scalar())                        # 首行首列
    for row in result:
        print(row.id, row['name'], row.price)     # 属性式与下标式均可

    # Update
    conn.execute('UPDATE products SET stock = stock + 10 WHERE name = %s', ('Apple',))

    # Delete
    conn.execute('DELETE FROM products WHERE stock < %s', (40,))
```

参数化写入会把值交给驱动做绑定，避免字符串拼接引入注入风险：

```python
# 正确：参数绑定
conn.execute('SELECT * FROM users WHERE name = %s', ("O'Brien",))

# 错误：手工拼接（不要这样写）
conn.execute("SELECT * FROM users WHERE name = '%s'" % "O'Brien")
```

## 事务处理

默认不自动提交，需显式 `commit()`；`executemany()` 返回受影响总行数（驱动不返回时
退化为参数组数）：

```python
conn = connect(host='127.0.0.1', password='***', database='testdb')
conn.execute('CREATE TABLE IF NOT EXISTS accounts (id INTEGER, balance NUMERIC)')
conn.execute('INSERT INTO accounts VALUES (%s, %s)', (1, 1000))
conn.execute('INSERT INTO accounts VALUES (%s, %s)', (2, 500))
conn.commit()

# 回滚示例
conn.execute('UPDATE accounts SET balance = balance - 100 WHERE id = 1')
conn.rollback()
print(conn.execute('SELECT balance FROM accounts WHERE id = 1').scalar())  # 1000
conn.close()
```

原子性事务建议交给 `with` 块：块内任一步失败即整体回滚。

## ResultSet 与 Row

| 成员 | 说明 |
|------|------|
| `columns` / `rowcount` | 列名列表 / 受影响行数 |
| `first()` / `scalar()` | 首行 `Row` / 首行首列值 |
| `fetchone()` / `fetchmany(n)` / `fetchall()` | 按 PEP 249 语义取行 |
| `to_list()` | 转为 `[{列名: 值}]` 列表 |
| `__iter__` / `__len__` / `__getitem__` | 直接遍历与切片 |
| `Row.as_dict()` / `keys()` / `values()` / `items()` / `get(k, default)` | 行级字典化访问 |
| `Row.__getattr__` / `Row[列名或序号]` | 属性式与下标式取值 |

DDL / DML 语句的 `description` 为 `None`，此时 `columns` 为空、`rows` 为空，
仅 `rowcount` 有意义。

## 方言配置

| 配置项 | 值 |
|--------|-----|
| `name` | `postgres` |
| `driver` | `psycopg2` |
| `default_host` | `localhost` |
| `default_port` | `5432` |
| `default_user` | `postgres` |
| `default_database` | `postgres` |
| `paramstyle` | `pyformat`（`%s`） |
| `identifier_quote` | `"` （双引号，内部 `"` 转义为 `""`） |
| `string_quote` | `'` （单引号，内部 `'` 转义为 `''`） |

`get_builder_class()` 返回 `BaseSqlBuilder`。

## 标识符与字符串引用

PostgreSQL 对未加引号的标识符会折叠为小写，需要保留大小写时必须双引号引用：

```python
from vools.sql import get_dialect

dialect = get_dialect('postgres')()

print(dialect.quote_identifier('MyColumn'))   # "MyColumn"
print(dialect.quote_identifier('a"b'))        # "a""b"
print(dialect.quote_string("O'Brien"))        # 'O''Brien'
```

## 类型映射

Python → PostgreSQL（`bytes` 与 `uuid.UUID` 由本方言覆盖基础映射，其余沿用基础表）：

| Python 类型 | PostgreSQL 类型 |
|-------------|-----------------|
| `int` | `INTEGER` |
| `float` | `DOUBLE` |
| `bool` | `BOOLEAN` |
| `str` | `VARCHAR` |
| `bytes` | `BYTEA`（覆盖基础的 `BLOB`） |
| `uuid.UUID` | `UUID` |
| `decimal.Decimal` | `DECIMAL` |
| `dict` / `list` | `JSON` |
| `datetime.date` | `DATE` |
| `datetime.datetime` | `DATETIME` |

PostgreSQL → Python（基础表 + 本方言增补项）：

| PostgreSQL 类型 | Python 类型 |
|-----------------|-------------|
| `SERIAL` / `BIGSERIAL` | `int` |
| `JSONB` / `JSON` | `dict` |
| `UUID` | `uuid.UUID` |
| `BYTEA` | `bytes` |
| `TIMESTAMPTZ` / `TIMESTAMP WITH TIME ZONE` | `datetime.datetime` |
| `ARRAY` | `list` |
| `INTEGER` / `INT` / `BIGINT` / `SMALLINT` / `TINYINT` | `int` |
| `FLOAT` / `DOUBLE` / `REAL` | `float` |
| `BOOLEAN` / `BOOL` | `bool` |
| `VARCHAR` / `CHAR` / `TEXT` / `STRING` / `CLOB` | `str` |
| `BLOB` / `BINARY` / `VARBINARY` | `bytes` |
| `DATE` | `datetime.date` |
| `DATETIME` / `TIMESTAMP` | `datetime.datetime` |
| `DECIMAL` / `NUMERIC` | `decimal.Decimal` |

## vsql 发射器能力

`PostgresEmitter`（`vools/sql/vsql/emitter.py`）已注册，能力契约如下：

| 能力 | 支持 | 说明 |
|------|------|------|
| `cte_in_select` | ✅ | PG 允许 `WITH` 直接挂在 `INSERT` 的 `SELECT` 侧，`INSERT INTO t WITH ... SELECT ...` 保持原文不改写 |
| `ordinal_as_expression` | ✅ | `group by 1` / `order by 2 desc` 展开为 SELECT 列表对应项的表达式本体；`case ... end as 别名` 的别名不能替代占位数字 |
| `cte_hoist` | ❌ | 不做 WITH 提升（PG 无此必要） |
| `show_partitions` / `show_databases` | ❌ | `supports_table_show("postgres", ...)` 返回 `False` |

```python
from vools.sql import vsql

sql = vsql.emit_statement(
    "select a, count(*) as cnt from t group by 1 order by 2 desc",
    dialect="postgres")
# -> select a, count(*) as cnt from t group by a order by count(*) desc
```

## 测试与校验

```bash
# 连接层单元测试（Fake 连接打桩，无需真库）
.venv36\Scripts\python.exe -m pytest tests\test_sql_postgres_connection.py ^
    tests\test_postgres_connection_validation_regression.py -q
# 实测：36 passed

# SQL 全套（含方言注册、vsql 发射器与序数展开）
.venv36\Scripts\python.exe -m pytest vools/tests/sql tests/sql -q
```

真实连库校验由 `realtime_dialect_check.py` 承担，缺省尝试
`127.0.0.1:5432` / `postgres` / `postgres` 库，可用环境变量覆盖：

```bash
set PG_HOST=127.0.0.1 & set PG_PORT=5432 & set PG_USER=postgres
set PG_PASSWORD=*** & set PG_DBNAME=postgres
.venv36\Scripts\python.exe vools\tests\sql\realtime_dialect_check.py postgres
```

脚本在同一组 3 个用例上校验（`group by` 序数含 `case` 别名、`order by` 序数降序、
`show partitions`/`show databases` 能力否定）。**未安装驱动或实例不可达时输出
`[SKIP]` 而非伪造通过**——本仓库 `.venv36` 当前未装 `psycopg2`/`psycopg`，
该项为 `[SKIP] postgres connect psycopg2 未安装`。

## 限制说明

- **`@loop` 并行执行器仅支持 PostgreSQL 任务表**：`vools/sql/vsql/parallel.py` 以
  `vic_vsql_tasks` 表 + 多 engine `FOR UPDATE SKIP LOCKED` 抢任务，其它方言无并行后端。
- **未声明 SQL Server / MySQL 语法的转译**：本方言只做参数风格、引用与类型映射适配，
  不做跨方言 SQL 改写。
- **`ARRAY` → `list` 为静态映射约定**，实际返回值取决于驱动解析结果（驱动未注册
  适配器时可能返回字符串形态），跨方言搬运数组字段需自行校验。
- **`DATETIME` 不在 PostgreSQL 原生类型内**：如需 `TIMESTAMP`/`TIMESTAMPTZ` 精确列类型，
  建表时手写 DDL，或先 `register_type(datetime.datetime, 'TIMESTAMP')` 覆盖默认映射。

## 相关模块

| 模块 | 说明 |
|------|------|
| [vools.sql](index.md) | SQL 工具概览 |
| [vools.sql.sqlite](sqlite.md) | SQLite 支持 |
| [vools.sql.spark](spark.md) | Spark SQL 支持 |
| [vools.sql.oracle](oracle.md) | Oracle 支持 |
*（内容由AI生成，仅供参考）*
