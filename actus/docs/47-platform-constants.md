# docs/47 — Actus 动作契约常量段（platform 枚举单一真源镜像）

> 本页是 `vools-actus-infra` 仓库内的 constants 段落地页。
> 平台枚举的**唯一真源**是实现层 `actus/vools/actus/constants.py:37` 的 `PLATFORMS`；
> 本页与 `actus/contracts/action.schema.json` 的 `properties.platform.oneOf[].enum`
> 均为该真源的**镜像声明**，三者必须逐项相等。
> 回归锁定：`actus/tests/test_platform_enum_single_source_r6.py`。

## 2. constants 段 — platform 枚举（8 值）

| 序 | 值 | 语义 |
|---:|---|---|
| 1 | `desktop` | 通用桌面运行域 |
| 2 | `web` | 浏览器 / WebView 运行域 |
| 3 | `macos` | macOS 专属 |
| 4 | `harmonyos` | HarmonyOS 专属 |
| 5 | `linux` | Linux 桌面 / 服务器 |
| 6 | `windows` | 本机 Win 桌面 |
| 7 | `wsl` | WSL 桥 |
| 8 | `android` | 模拟器 |

与实现真源逐字一致的声明（摘自 `constants.py:37-38`）：

```python
PLATFORMS = ('desktop', 'web', 'macos', 'harmonyos', 'linux',
             'windows', 'wsl', 'android')
```

## 3. 引用关系（单向依赖，不复制判定逻辑）

- **真源**：`actus/vools/actus/constants.py::PLATFORMS`（`constants.py:37`）
- **判定入口**：`is_known_platform()`（`constants.py:184`）→ `validate.check_platform()`（`validate.py:885`）
- **契约镜像**：`actus/contracts/action.schema.json::properties.platform.oneOf[0].enum`（单值形态）与 `oneOf[1].items.enum`（数组形态），其 description 反向注明本页
- **回归锁定**：`actus/tests/test_platform_enum_single_source_r6.py`

> 变更流程：新增/删除平台值必须先改 `constants.py::PLATFORMS`，再同步本段与 schema 两处 enum，
> 最后跑 `test_platform_enum_single_source_r6.py` 与既有 `test_platform_enum_alignment.py`。
> 严禁反向——不得只改文档或 schema 而留下实现层口径分裂。

## 4. trust↔测试绑定 / `meta.tests`（跨仓指针）

> 本节为**指针，不复刻规范**。`contracts/action.schema.json` 中 `meta.tests`（路径绑定，
> schema:399）与测试声明（schema:428）两处引用的「docs/47 §4」，权威定义在兄弟仓库：
>
> **`E:/IDEProjects/AI/Actus/docs/47-资产化治理规范.md` §4「trust↔测试绑定」**（:53 起）。
>
> 该节规定 `audit`/`trusted` 与测试绑定的硬约束、以及 `meta.tests` 相对路径语义。
> vools 侧本页只承载 platform 单一真源镜像（§2/§3）与本仓执行登记（§8），
> 不复制治理判定逻辑。引用方请以兄弟仓权威 §4 为准，避免双份文档漂移。

## 8. 存量资产迁移登记（vools/actus 作用域）

> **实况说明**：本页由 platform 治理轮新建，原仅含 §2/§3，**本轮前无 §8**。
> 三批次迁移路线的**权威定义**在兄弟仓库 `Actus/docs/47-资产化治理规范.md §8`
> （该文件 §4 定义 trust↔测试绑定 / `meta.tests`）；本段仅登记 `vools/actus` 作用域内的执行状态，
> 不替代权威 §8，也不复制其判定逻辑。
> `contracts/action.schema.json` 中 `docs/47 §4`（`meta.tests` 路径绑定）与
> `actus/docs/INFRA_DIAGNOSTIC.md:157` 的 `docs/47 §4` 引用均指向上述 Actus 侧 §4，非本页 §4。

| 批次 | 权威 §8 范围 | 本作用域（`actus/actions/**`）实测 | 本轮处置 |
| --- | --- | --- | --- |
| 1 | 缺 `platform` 的 24 个动作 | 0 个候选：6/6 已含 `platform: ["desktop"]` | 无可补齐项，如实记录 |
| 2 | `trust=trusted/audit` 无测试绑定的 66 个动作 | 0 个候选：5 个 trusted/audit 均含 `tests`；`probe` 为 sandbox 不在范围 | 无可补齐项，如实记录 |
| 3 | `usage` 纯描述的动作 | 6 个候选：6/6 的 `usage` 均无 `actus run` 可执行示例 | **本轮补齐 6/6** |

**批次 3 迁移前后对照证据**（治理自新动作生效原则下，仅动存量数据，不碰产品源码）：

- `grep -l 'actus run' actus/actions/*.md | wc -l`：**0 → 6**
- `cfg` JSON 解析复验：**6/6 合法且 `usage` 含 `actus run`**
- 逐动作 `usage` 字段 diff：6 条 `-/+\` 行，统一追加
  `\nCLI 可执行示例: actus run <id> [args]`（`<id>` 取各动作 cfg 的 `id`）
- 覆盖范围：`foo` / `probe` / `zh` / `zhdocsb` / `zhzh` / `zhzhai` 六个存量动作
- 附带实况：`actus/_meta/actions.index.json` 的 `sha256`/`md5` 在本轮前即与源文件不一致
  （索引 `generated_at=2026-11-13T21:03:17+08:00`），属既有 stale 数据，非本轮引入，故不在此重写索引。
