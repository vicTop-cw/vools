---
status: 已定案
decided_by: human_steward
decided_at: 2026-11-24
decision: approved
proposed_by: commander
based_on:
  - E:/IDEProjects/AI/FIST-Mbt/docs/plans/2026-11-23-fist-project-dev-standards.md（fist 文件体系规范）
  - E:/IDEProjects/AI/FIST-Mbt/AI-DEVELOPMENT-STANDARD.md（autoplan 计划目录规范）
  - vools/pyproject.toml（现有分发形态）
  - vools/vools/sql/core/dialect.py（现有方言抽象）
  - D:/work/Clip/Jump/common/*.py（待融入工具真源，10 文件）
  - D:/work/Clip/Jump/p0/compress_table.py（pack 协议真源；2026-11-24 勘误：原误记在 common/，见 §8.1-E1）
---

# vools 工具链升级：核心打包能力 + vsql 接入 + pyk 回灌

## 0. 背景与目标

现状问题：生产能力（vkit / tb_meta / vsql / look_upon 增强 / 压缩回传）全部沉淀在 `D:/work/Clip/Jump/common`，
靠 `sys.path` 注入 p3 的 `AAAAA/decos` 才能用，**只有指挥官这台机器可用**；同时 `vools-pyk` 里的同名模块
时间戳停在 2026-10-18，已落后一个多月，双仓持续分叉。

目标：
1. 把跨机器需要用到的能力收进 vools，任何人 `pip install`（或离线解 wheel）即可使用。
2. 按"**依赖越轻越靠核心**"重排：零依赖进 `vools` 核心，重型（pyspark）只留在 `vools-pyk`。
3. vsql（SQL 注解 DSL 编译器）接入 `vools.sql`，先 Python 版，12 月出 MoonBit 版，共享同一 IR。
4. 全过程用 fist-mbt 跟踪，遵守 fist 最新文件体系规范（本文件即按该规范落 `plan/draft/`）。

## 1. 现状盘点

### 1.1 vools 已有（复用，不重写）

| 能力 | 位置 | 说明 |
|---|---|---|
| 压缩/解压 | `vools/encoding/__init__.py` | 已有 `compress/decompress`，method 支持 gzip / zlib / lzma；`Encoder.lzma()` / `Decoder.lzma()` |
| Base64 | `vools/encoding/core.py` | `Encoder.base64()` / `Decoder.base64()` |
| 序列化 | `vools/encoding`（serialize 别名） | json / msgpack |
| SQL 方言抽象 | `vools/sql/core/dialect.py` | `Dialect` 抽象基类 + `register_dialect/get_dialect/list_dialects/has_dialect` 注册表 |
| SQL 方言实现 | `vools/sql/{spark,postgres,sqlite}` | 连接/Builder/类型映射向；**没有 emit（IR→SQL）向能力** |
| SQL 构建器 | `vools/sql/core/builder.py` | `SqlBuilder` 链式 SELECT/INSERT/UPDATE/DELETE |
| Spark UDF | `vools/spark/udf.py` | UDF 注册基础设施 |
| 表/文本工具 | `vools/data/{table,vtext,seq,vlist,qax}.py` | 大数据结构容器 |
| PG 连接 | `vools/db/postgresql.py` | `PostgreSQLConnection`，轻量型 LookUponX 将复用它 |
| 任务调度 | `vools/task/`（轻）+ `vools.pyk.look_upon` | DAG / 队列 |
| pyspark 侧 | `pyk/vools/pyk/{core,df,text,tb,compare,postgre,cond,configs,look_upon,tools}.py` | **10-18 冻结，需回灌** |
| 响应式中继 | `rx/`（vools-rx）、`rhop/`（vools-rhop） | rhop 依赖 rx：`Relay Hop Orchestration Protocol`，共享路径加密传输 + rx 触发器监控 |

### 1.2 Clip 侧待融入（真源）

| 文件 | 大小 | 外部依赖 | 归位 |
|---|---|---|---|
| `vsql.py` | 28KB | 仅标准库 + `vsql_runtime` | `vools/sql/vsql/` |
| `vsql_runtime.py` | 27KB | 仅 os/re；**显式不 import pyspark**，vDF 注入 | `vools/sql/vsql/runtime.py` |
| `compress_pack.py` | 1KB | **兼容薄壳**（转发到 compress_table，按 HERE→../p0→../common 寻源） | 不搬迁；Clip 侧保留为 shim（W8） |
| `compress_table.py`（**真源在 `Jump/p0/`**，勘误见 §8.1-E1） | 64KB/1752 行 | lzma + base64 + PG 写表 + spark df 适配 | 拆：`(xh,content)` 协议核心进 `data/pack.py`，PG 适配进 `pyk`，spark 适配进 `pyk` |
| `vkit.py` | 13KB | csv/datetime/os/re + 运行时 vDF | `vools/pyk/vkit.py` |
| `tb_meta.py` | 23KB | datetime/json/math/re + 运行时 spark | `vools/pyk/tb_meta.py` |
| `json_udfs.py` | 12KB | json/os | `vools/pyk/json_udfs.py`（复用 `vools.spark.udf`） |
| `look_upon_x.py` | 31KB | psycopg2 + 文件系统 | **轻量型** → `vools/db/look_upon.py`（详见 W5） |
| `taskkit.py` | 14KB | 纯标准库 | `vools-clip` sidecar（**必做**，W9） |
| `deploykit.py` | 13KB | base64/hashlib + taskkit | `vools-clip` sidecar（**必做**，W9） |
| `vault.py` | 9KB | 配置解密 | `vools-clip` sidecar（**必做**，W9） |

## 2. 分层与依赖 DAG

硬规则：**箭头只能从上往下，禁止反向 import**。CI 加一条 import 方向检查。

```
        ┌──────────────────────────────────────────────┐
        │  vools（核心，零强制依赖，py3.6+）            │
        │  core · db · functional · data · encoding · sql│
        │  ← 压缩/打包、vsql 编译层、轻量型 LookUponX   │
        │  可选 extra：pg(psycopg2) / serialize / security│
        └───────────────┬──────────────────────────────┘
                        │
        ┌───────────────▼──────────────┐
        │  vools-rx（响应式，仅依赖核心）│
        └───────────────┬──────────────┘
                        │
        ┌───────────────▼──────────────────────┐
        │  vools-rhop（中继协议，依赖 rx + 核心）│
        └───────────────┬──────────────────────┘
                        │（可选，弱依赖）
        ┌───────────────▼──────────────────────────────┐
        │  vools-pyk（重型：pyspark / pandas / psycopg2）│
        └──────────────────────────────────────────────┘

  vools-clip（sidecar，编排侧：taskkit/deploykit/vault）
  —— 不在主链上，谁需要谁装；不反向依赖 pyk
```

判定口径：
- **零第三方依赖** → 核心 `vools`。
- **只依赖标准库但业务是"通道编排"** → `vools-clip` sidecar（不进主链）。
- **import pyspark / pandas / psycopg2** → `vools-pyk`。
- 新增能力必须写在 DAG 内既有层，**禁止**新建平行第三层再反向依赖。

## 3. 工作项

### W1 核心：`vools.data.pack`（任意文件/bytes → CSV 行）

**目标**：把"压缩任意文件或 bytes 成 CSV"做成核心能力，脱离 PG 也能用（写文件 / 剪贴板 / 邮件附件）。

**API 草案**（py3.6 兼容，禁 f-string）：

```python
from vools.data import pack

rows = pack.pack_bytes(b"...", algo="lzma", chunk=4000)   # -> [{"xh": 0, "content": meta}, {"xh": 1, ...}, ...]
rows = pack.pack_file("/path/a.parquet", algo="lzma")
open("a.csv", "w").write(pack.rows_to_csv_text(rows))     # CSV 文本
data = pack.unpack_rows(rows)                              # -> 原 bytes
pack.unpack_to_file(rows, "/path/out.parquet")
```

**复用**：`vools.encoding.compress()/decompress()`（已有 gzip/zlib/lzma），`Encoder.base64()`。

**命名对齐决策（2026-11-24 勘误 §8.1-E2，human_steward 授权）**：真源 `p0/compress_table.py` 已有
`pack_bytes(raw, name, task="", ds="", note="", part="1/1", ...)` / `pack_file(path, **kw)` / `pack_text(...)`，
与上方草案**同名不同参**。定案：**主签名对齐真源**（`pack_bytes(raw, name, ...)` 等，协议核心逻辑直接搬迁）；
草案的 `chunk=`（分片大小）语义映射到真源既有参数 `N=`（每批行数）/ `max_b64_bytes`；`rows_to_csv_text` /
`unpack_rows` / `unpack_to_file` 作为**新增薄封装**（内部复用真源 `_build_batch` / `restore` / `unpack_files` 逻辑），
**不另造第二套协议实现**，否则 A1.3 双向兼容无从谈起。

**协议兼容**：沿用 Clip 现有 `(xh, content)` 两列协议，`xh=0` 为 meta（TASK/DS/TS/NOTE/ORIG_SIZE/COMP_SIZE/ROWS/ALGO），
`xh=1..N` 为分片；保证旧 `pack.unpack` 能解新包、新 `unpack_rows` 能解旧包。
**不做**：PG 写表适配器不进核心（进 `vools-pyk` 的 `postgre` 或单独 `pyk/pack_pg.py`）。

**验收断言**
- A1.1 `pack_bytes(b"x"*100000)` → `unpack_rows` 还原后 `== ` 原 bytes（含二进制不可见字符）。
- A1.2 `pack_file` → `unpack_to_file` 后 sha256 与源文件一致。
- A1.3 **协议 100% 兼容（定案，硬要求）**：双向验证——
       (a) `pack` 产出的 CSV 喂 Clip 现有 `compress_table.unpack_files`（p0 真源；勘误 §8.1-E2：原文写 `unpack`，该名在真源中不存在）能完整还原；
       (b) Clip 真源 `pack_bytes` / `compress_split` 产出的旧包喂 `pack.unpack_rows` 能完整还原；
       meta 行的字段名、顺序、取值语义与旧协议逐字段一致（逐字段断言，不做"大致相同"）。
- A1.4 单测覆盖：空 bytes、1 字节、跨分片边界（chunk±1）、meta 字段齐全。
- A1.5 `python3.6 -m pytest tests/data/test_pack.py` 全绿；模块内无 f-string。

### W2 核心：`vools.sql.vsql`（vsql Python 版）

**目标**：把 Clip 的 vsql（注解 DSL → 方言 SQL）收进 `vools.sql`，复用现有方言注册表。

**目录**

```
vools/sql/vsql/
├── __init__.py      # 导出 compile_text / compile_file / Runtime / 异常族
├── errors.py        # VsqlError / ParseError / MissingVar / CheckFailed / Unsupported
├── parser.py        # 从 vsql.py 迁：@var/@loop/@check/@sql/@save 注解解析 → IR
├── emitter.py       # IR → 目标方言 SQL（新增，解耦现有的"直接拼字符串"）
├── runtime.py       # 从 vsql_runtime.py 迁：split_statements / deps_of / guard_readonly / Runtime
└── plan_schema.md   # IR(plan.json) 字段定义，供 12 月 MoonBit 版对齐
```

**方言接入（关键设计）**：现有 `Dialect` 抽象是"连接向"（`create_connection/get_type_mapper/...`），
不能直接承载 "IR → SQL 文本" 的 emit 责任。做法：

1. 新增 **独立** 抽象 `SqlEmitter`（`vools/sql/core/emitter.py`），方法：`name` / `emit_node(ir) -> str` / `supports(feature) -> bool`。
2. 新增注册入口 `register_emitter(name, cls)` / `get_emitter(name)`，与 `register_dialect` **并存**，不动 `Dialect`。
3. 首批 emitter：`spark`（默认）、`postgres`；未知语句原样透传。
4. 理由：给 `Dialect` 加必填抽象方法会破坏所有既有方言（含第三方鸭子类型方言），违反"尽量兼容"。

**复用**：`vools.sql.core.dialect` 的注册表模式、`vools/encoding`（无）。
**运行时**：`Runtime(vdf=...)` 保持不 import pyspark；`run_sql` 走注入的 vDF；`guard_readonly` 原样保留。
**12 月衔接**：IR 序列化为 `plan.json`（schema v1），`plan_schema.md` 写死字段；MoonBit 版必须能读同一份 plan.json
并产出等价 SQL（两侧由同一批 golden case 校验）。

**验收断言**
- A2.1 现有 `compile_text` / `compile_file` 的对外签名与行为不变（用 Clip 现有用例做回归）。
- A2.2 `@var` 替换、`@loop` 展开、`@check` 失败抛 `CheckFailed`、未知语句透传，四类各 2 例通过。
- A2.3 INSERT + WITH 位置重排：输入 `INSERT INTO t WITH x AS (...) SELECT ...`，spark emitter 输出合法 2.4.3 形态（CTE 在 INSERT 之后或按 spark 方言折叠），PostgreSQL emitter 输出其合法形态。
- A2.4 `import vools.sql.vsql` 在**无 pyspark** 环境成功；`Runtime.run_sql` 无 vDF 时抛明确错。
- A2.5 `plan.json` 能被 `vools.sql.vsql.parser` 重新装载并 emit 出等价 SQL（round-trip）。
- A2.6 单测在 py3.6 通过；模块内无 f-string。

### W3 pyk：`vkit` 融入

**目标**：`vkit.py` → `vools/pyk/vkit.py`，去掉 Clip 路径耦合。

**复用优先**：
- `toCsv` 底层若与 `pyk.df` 的 DataFrame 扩展重叠，改为调用 `pyk.df` 的既有实现，不重复写。
- `ds / ds_add / ds_range / ds_last` 日期工具：先查 `vools.datetime` 是否已有等价函数，有则包装调用。

**改造点**：
- `SHARE_PATH` / `decos` 路径改为 `pyk.configs` 可配置项（默认值可保留 Clip 现状）。
- 删除 `from vools import *` 式隐式依赖，改为显式 import。

**验收断言**
- A3.1 `vools.pyk.vkit` 在 p3（py3.6 + pyspark 2.4.3）可 import 且 `ds_range('20261101','20261103')` 返回正确列表。
- A3.2 `run_sql_steps` 用假 vDF 完成两段 SQL 的调用轨迹断言（不连真集群）。
- A3.3 无硬编码 `D:/work/Clip` 或 `AAAAA/decos` 字面量（grep 断言为空）。

### W4 pyk：`tb_meta` 融入

**目标**：`tb_meta.py` → `vools/pyk/tb_meta.py`，与既有 `pyk/tb.py` 去重。

**职责切分**：
- `pyk/tb.py` 保留：`getCols` / `get_partitions` / `vicTableInfo` 等**元数据读取**。
- `tb_meta.py` 只保留**画像 / 枚举 / 规则**三层：`probe_partitions` / `profile_columns` / `probe_enums` / `describe_table` / `get_enums`。
- 底层取数改为调用 `tb.py` / `vkit.sql_rows`，不重写 SQL 拼装。

**改造点**：四张 daily 表名（`vic_tb_part_daily` 等）抽为模块级常量 + 可配置覆盖，不写死库名。

**验收断言**
- A4.1 `describe_table(db, tb, ds)` 用 mock 的 DataFrame 返回结构含 part/profile/enum 三段。
- A4.2 与 `pyk/tb.py` 无重复实现（人工 review + 函数清单对照表落 reports）。
- A4.3 表名常量可被 `pyk.configs` 覆盖；grep 无硬编码库名。

### W5 look_upon 双形态（轻量型 + p3 任务体系表）

**定案（human_steward 2026-11-24）**：两种形态**都保留**，各归其位，互不吞并。

| 形态 | 类 | 落点 | 驱动 | 依赖 |
|---|---|---|---|---|
| 轻量型 | `LookUponX` + `PgBackend` / `JdbcBackend` | `vools/db/look_upon.py` | 纯 SQL 队列（psycopg2 或 JDBC） | **无 pyspark** |
| p3 任务体系表 | `LookUpon`（`dbtable` 表驱动） | `vools/pyk/look_upon.py` | Spark DataFrame + 任务表 | pyspark |

**归位理由**：轻量型不含 spark，可跑在 p0 / 2跳 / 任何只装了 psycopg2 的机器——
这正是"同事装得上"的关键；重型的表体系版继续留 pyk。

**改造点**
1. 轻量型复用 `vools.db.postgresql.PostgreSQLConnection`，不另写连接管理。
2. 轻量型的 psycopg2 改为**可选导入**：缺失时给明确错误（提示装 `vools[pg]`），不让 `import vools.db` 整体崩。
3. p3 版回灌 pyk 现有实现里的 `cli_execute` / `jsonb_encode` / `jsonb_decode` / DAG `deps` 能力。
4. 旧入口保留 shim：`Jump/common/look_upon_x.py` → `from vools.db.look_upon import LookUponX, PgBackend, JdbcBackend`。
5. **允许破坏兼容**（用户已授权）：同名不同语义以更完备一方为准，CHANGELOG 写迁移说明。

**必须保留的能力**：执行期续锁、多 worker（`FOR UPDATE SKIP LOCKED`）、`clean_stale_locks` 超时回收、
result.json 幂等回传、双后端（psycopg2 / JDBC）。

**验收断言**
- A5.1 API 差异清单落 `.fist-mbt/tmp/look_upon-diff.md`，每条有处置结论。
- A5.2 轻量型：在**无 pyspark** 环境（p0）跑通 publish → claim → execute → submit → verify。
- A5.3 轻量型用 JdbcBackend 在无 psycopg2 的机器上跑同一用例。
- A5.4 续锁：锁超时 5s、任务 sleep 12s，不被判死锁重跑。
- A5.5 多 worker（≥2）并发抢任务，同一任务不重复执行。
- A5.6 p3 表体系版：`dbtable` 任务表跑通 add_tasks → run_until_done → reset_tasks。
- A5.7 `look_upon_x.py` shim 后原有调用点不改仍可用。

### W6 pyk：`json_udfs` 融入

**目标**：`json_udfs.py` → `vools/pyk/json_udfs.py`，注册逻辑复用 `vools.spark.udf`。

**验收断言**
- A6.1 在 p3 上注册 JSON 展开 UDF 后，`spark.sql` 调用返回预期列。
- A6.2 不重复实现 UDF 注册样板（改为调用 `vools.spark.udf`）。

### W7 打包与分发（决定"同事能不能装"）

**必须解决的三个坑**

1. **依赖声明与实际不符**：`pyk/pyproject.toml` 写 `pandas>=0.24` / `numpy>=1.16`，p3 实际 `pandas 0.22.0` / `numpy 1.14.0`。
   装上会升级并炸 `numba 0.36.2` / `tensorflow 1.7.0`。
   → 放宽为 `pandas>=0.22, numpy>=1.14`（或加 `python_version < '3.7'` 的 marker 分支），并在 README 写明"p3 环境请 `--no-deps`"。
2. **p3 pip 9.0.1 不认 pyproject.toml**：**定案（2026-11-24）：p3 一律走解压式，禁止调用 pip install。**
   pip 会解析依赖并覆盖现有环境（pandas/numpy/numba 全崩），所以安装脚本只做三件事：
   `unzip <wheel> -d <decos>` → 写 `*.pth` 或不写（decos 已在 sys.path）→ `python -c "import ..."` 校验。
   → 交付 `scripts/install_p3.sh`，内部**不得出现 `pip install`**。
3. **凭据分离**：`pyk.configs` / LookUpon 的 PG DSN 必须走环境变量或 `~/.vools/config.py`，**禁止**把指挥官账号打进包。

**产物**
- universal wheel：`py3-none-any`（`pip wheel --no-deps` 在 p0 构建，构建期可以用 pip，安装期不允许）。
- 每个包一个 `scripts/install_p3.sh`（解压式）+ `scripts/smoke.py`（import 冒烟）。

**验收断言**
- A7.1 p0 上构建产出 `vools-*.whl` / `vools_pyk-*.whl`，`unzip -l` 内无 `__pycache__`。
- A7.2 p3（py3.6）执行 `install_p3.sh` 后 `python -c "import vools; import vools.pyk"` 成功，
       且安装前后 `pip list` **完全一致**（一个包都不许变），这是"不覆盖现有环境"的硬判据。
- A7.3 `install_p3.sh` 内 `grep -c "pip install"` 为 0。
- A7.4 `smoke.py` 在 p3 通过（不依赖 PG 凭据的部分：pack round-trip、vsql compile、vkit ds_range）。
- A7.5 wheel 内 `grep -r "victor"` 无账号密码类字面量。

### W8 文档与同步机制（防再次分叉）

- `docs/MODULES.md` / 各子包 README 更新（新模块、新 API、p3 安装说明）。
- `CHANGELOG.md` 记录破坏性变更（look_upon API 统一）。
- **回灌清单**：`fist-mbt/docs/sync-back.md` 列出"Clip 侧只留 shim、真源在 vools"的模块及责任人。
- Clip 侧改造：`Jump/common` 下涉及模块改为薄 shim（re-export），避免双份实现。

**验收断言**
- A8.1 回灌清单存在，覆盖 W1–W6 全部模块。
- A8.2 Clip 侧对应文件不再是完整实现（行数 < 原 20%，或内容为 re-export）。
- A8.3 `docs/MODULES.md` 与代码 `__all__` 一致（脚本比对）。

### W9 `vools-clip` sidecar（必做）

**定案（2026-11-24）**：本轮交付，不做 P2 延后。

承载 `taskkit` / `deploykit` / `inject_task` / `vault` / `taskcodec`：通道编排侧工具，
不依赖 pyspark、不依赖 pandas，**也不该装进 p3**（p3 只执行任务，不投递任务）。
独立成包 `vools-clip`（namespace `vools/clip/`），单独 wheel，不进主 DAG，只依赖核心 `vools`。

**目录**

```
vools-clip/
├── pyproject.toml          # name=vools-clip，依赖 vools>=x.y
├── vools/clip/
│   ├── __init__.py
│   ├── task.py             # TaskBuilder / lint / parse / inject（原 taskkit）
│   ├── deploy.py           # put / delete / list（原 deploykit）
│   ├── codec.py            # 任务编解码（原 taskcodec）
│   ├── vault.py            # 配置与密文解密
│   └── channel.py          # 注入通道抽象（剪贴板 / 文件 / PG）
└── tests/
```

**复用优先**
- 压缩与 base64 一律走 `vools.data.pack`（W1），不重复实现。
- 剪贴板/文件落盘若与 `vools.sys` 已有工具重叠，改为调用。
- `deploy.py` 的原子替换（`os.replace`）保留，但落点路径可配置。

**改造点**
- 去掉 Clip 专属硬编码：`D:/work/Clip`、`AAAAA/decos`、`SEND/`、任务表名全部抽为配置项（默认值可保留）。
- `taskkit.push` 的剪贴板失败回退（文件通道）作为一等公民保留，并补单测。
- PG 凭据走 `vault` + 环境变量，不落明文。

**验收断言**
- A9.1 开发机（p0）`pip install -e vools-clip` 后 `from vools.clip import task, deploy, vault` 成功
       （无 pyspark/pandas；此为开发态，p3 部署仍走 A9.6 的解压式）。
- A9.2 `task.lint()` 对 3 个已知坏例（`TASK_TABLE` 无引号、正文含反斜杠、重名）各报错；对 2 个好例通过。
- A9.3 `deploy.put` 对本地临时目录完成"写入 + 备份 + sha256 校验"三步，且覆盖前自动备份。
- A9.4 剪贴板不可用时 `push` 自动回退文件通道（用 mock 模拟剪贴板异常）。
- A9.5 包内 grep 无 `D:/work/Clip` 与 `AAAAA/decos` 硬编码（A9.5 与 A3.3 同口径）。
- A9.6 单独 wheel 可解压式安装到 p0，`import vools.clip` 成功且 `pip list` 不变。

## 4. 复用 / 改造对照总表

| 现有资产 | 新落点 | 处置 |
|---|---|---|
| `vools.encoding.compress/decompress` | `vools.data.pack` 的内部实现 | **直接复用** |
| `vools.encoding.Encoder.base64` | `pack` 编码 | **直接复用** |
| `vools.sql.core.dialect` 注册表 | vsql emitter 注册 | **复用模式**，新增 `register_emitter` |
| `vools.sql.core.builder` | — | 不动（连接向 DSL 与编译向 DSL 并存） |
| `vools.spark.udf` | `pyk/json_udfs` | **复用** |
| `pyk.df` DataFrame 扩展 | `pyk/vkit.toCsv` | 有重叠则**改为调用** |
| `pyk.tb.getCols/get_partitions` | `pyk/tb_meta` | **复用**，不重写 |
| `pyk.look_upon`（77KB，`dbtable` 表驱动） | `vools/pyk/look_upon.py` | **保留 + 回灌** `cli_execute`/jsonb/DAG deps |
| Clip `look_upon_x.py`（31KB，轻量双后端） | `vools/db/look_upon.py` | **搬迁**，复用 `db.postgresql` |
| Clip `vsql.py` / `vsql_runtime.py` | `vools/sql/vsql/` | **搬迁 + 拆分** |
| Clip `compress_pack/compress_table` | `vools/data/pack.py` + pyk 适配 | **拆分，协议 100% 兼容** |
| Clip `taskkit/deploykit/vault/taskcodec` | `vools-clip` | **本轮交付**（W9） |

## 5. 风险与不做

**风险**
- R1 py3.6 约束：不能出现 f-string / walrus / `subprocess(capture_output=)`；CI 加 `python3.6 -m compileall` 检查。
- R2 pyk 冻结一个月，`look_upon` 合并可能发现"语义漂移"，需先出差异清单再动手。
- R3 vsql emitter 与现有 `Dialect` 两套抽象并存，文档必须写清"什么时候用哪个"。
- R4 p3 离线安装流程尚未实测，W7 的 A7.2 是整条链的验证点，**不通则整个计划价值打折**。

**不做**
- 不改 `apps/`（Chroma legacy）与 `legacy/`。
- 不强行兼容 look_upon 旧 API（用户已授权第 2 条：允许破坏兼容，但旧入口 shim 必须保留）。
- 不在本轮做 vsql 的 MoonBit 实现（12 月单独立项，复用 IR）。
- 不把编排侧工具塞进 `vools-pyk`（走独立的 `vools-clip`）。
- 不在根目录新增散落 PLAN-*.md。

## 6. 执行方式（fist-mbt）

**前置**（vools 仓库公开侧骨架已建好）
1. `fist-mbt/plan/{draft,active}/`、`fist-mbt/reports/`、`fist-mbt/docs/`、`fist-mbt/memory/` 已建。
2. `.gitignore` 已补 `/.fist-mbt/`（`git check-ignore` 验证通过）。
3. 本文件已落 `fist-mbt/plan/draft/`，头部已定案。

**流程**
1. ~~human_steward 定案~~ **已完成**（2026-11-24，4 条决策见 §8）。
2. `autoplan finalize <plan_id>`：把 W1–W9 作为工作项 publish 进任务池。
3. 每个工作项按 `claim → execute → submit → verify` 流转；执行期每完成一步更新交付物。
4. 全部终态后写 `fist-mbt/reports/2026-11-24-vools-toolchain-upgrade-report.md`（七段式：
   结果摘要 / 资源消耗 / 任务分配 / 遗留风险 / 后续建议 / 超额 / 来源），缺报告不得 sweep。
5. 临时文件只进 `.fist-mbt/tmp/`（如 W5 的 API 差异清单）。

**建议执行顺序**（依赖关系决定，不要并行乱序）
`W1 → W2 →（W7 提前做最小验证）→ W3 → W4 → W5 → W6 → W9 → W8`
理由：W1/W2 是核心地基；W7 的 A7.2 一旦不通，后面所有搬运都白费，应先打一个空壳 wheel 验证解压式安装链路。

**命名与守卫**
- 计划：`fist-mbt/plan/draft/YYYY-MM-DD-<topic>.md`
- 报告：`fist-mbt/reports/YYYY-MM-DD-<topic>-report.md`
- 每项工作项必须有可验证断言（本文件 §3 已给出 A1.1–A9.6），禁止"做完再说"。

## 7. 12 月 MoonBit 衔接

- Python 版 vsql 先冻结 IR：`vools/sql/vsql/plan_schema.md` 定义 `plan.json` v1 字段。
- 12 月的 `vsql-mbt` 必须能消费同一份 `plan.json` 并 emit 等价 SQL。
- 共享 golden case：两侧跑同一批用例（`vools/sql/vsql/tests/golden/*.json`），结果比对。
- vools 里预留 `vools/sql/vsql/mbt_bridge.py`（P3，可选）：调用外部 MoonBit 二进制，失败回退 Python 实现。

## 8. 已定案决策记录（human_steward 2026-11-24）

| # | 问题 | 决定 | 落到哪 |
|---|---|---|---|
| 1 | `vools-clip` 本轮做不做 | **做** | W9（从 P2 升为必做，含 A9.1–A9.6） |
| 2 | look_upon 是否保留旧入口 | **保留，且两种形态并存**：轻量型 `LookUponX`（`vools/db`）+ p3 任务体系表 `LookUpon`（`vools/pyk`） | W5 重写 |
| 3 | CSV 协议是否必须完全兼容 | **必须完全兼容**（双向逐字段） | A1.3 升为硬断言 |
| 4 | p3 安装方式 | **解压式**，禁止 `pip install`（否则覆盖现有环境） | W7 第 2 条 + A7.2/A7.3 |

补充口径：
- 第 2 条的"轻量型"指不依赖 pyspark、可在 p0/2跳 运行的 `LookUponX`（PgBackend/JdbcBackend 双后端）；
  "p3 任务体系表"指 `dbtable` 表驱动的 `LookUpon`（依赖 Spark DataFrame）。两者**不是二选一**。
- 第 4 条的判据是 `pip list` 安装前后完全一致，不只是 pandas/numpy 不变。

### 8.1 勘误记录（2026-11-24，human_steward 授权指挥官按实测修正）

| # | 原文 | 实测 | 修正 |
|---|---|---|---|
| E1 | §1.2 将 `compress_table.py` 真源记在 `Jump/common/` | 真源在 **`Jump/p0/compress_table.py`**（1752 行/64KB）；`common/compress_pack.py` 为 1KB 兼容薄壳（按 HERE→../p0→../common 寻源） | based_on 与 §1.2 已改；W1 搬迁与 A1.3(a) 一律以 p0 路径为准 |
| E2 | W1 草案 `pack_bytes(..., algo, chunk)` 与真源同名不同参；A1.3 引用 `compress_table.unpack` | 真源签名 `pack_bytes(raw, name, task, ds, note, part, ...)`（第 1363 行），解包族为 `restore / unpack_files / unpack_files_multi`（第 247/1459/1491 行），无 `unpack` 顶层名 | 主签名**对齐真源**，草案新名（`rows_to_csv_text/unpack_rows/unpack_to_file`）作薄封装；A1.3 改引 `unpack_files` 族 |
