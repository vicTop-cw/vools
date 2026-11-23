# R10 / T0r3.1.1 — 阶段1「迁移 ≥8 真实动作进资产池」落点判定（Lane A）

> 身份：r10_stage1（vools actus 基建迭代 T0r10 · Lane A）
> 归属：fist 任务 T0r3.1.1，namespace `vools-actus-infra`
> 范围：只读侦察 + 三向判定；探针在仓库外临时目录执行，未改任何产品代码 / actions / tests / 文档。
> 判定：**C（设计性排除 + 已变相达成，物理迁移为伪命题）**。

---

## 1. 事实复核（独立核验，与统帅口径对齐）

| # | 事实 | 核验方式 | 结果 |
|---|---|---|---|
| F1 | 本仓 `actus/actions/` 真实动作数 | `find ... -name '*.actus.md'` | **6**：foo / probe / zh / zhdocsb / zhzh / zhzhai，全部测试味，无一是「真实动作」 |
| F2 | 兄弟仓 `Actus/actions/` 真实动作数 | 同上（递归） | **112** 个 `.actus.md`（另 1 个 `.actus.schema.md` = 113 文件），含 jump / vault / git.ops / cli / jq / pandoc / mcp.call 等真实动作 |
| F3 | 本仓 asset_pool 逻辑 | 实读 `indexer.py:776-787` | `is_testish_id(aid) and kind not in (demo/alias/template)` → excluded，否则 included；本仓 6 个动作 id 全测试味 → **全部 excluded，本仓资产池真实动作基数 = 0** |
| F4 | 本仓 `docs/assets-inventory.md` | 实读 | 16 项（A=9 / B=7 / C=0），阶段0「≥10 项」出口达成；**其中 15/16 的落点在兄弟仓**，本仓无自有真实动作 |
| F5 | `future_plan.txt` §0/§1 定位 | 实读全文 | 「第一价值=存量资产化，动作不急着造急着迁」「分发是可选阶段」「薄封装层」「`不为凑动作数造动作`（§5）」「<8 项则停（§6）」 |
| F6 | `future_plan.txt` §4 阶段1 出口 | 实读 | 「迁移 ≥ 8 个真实动作进资产池；连续 2 周 Agent/CLI 复用零回归；凭据全部入 Vault 且动作代码无明文凭据；scan/validate/run 全链路可用」 |
| F7 | 兄弟仓权威资产盘点 | 实读 `Actus/docs/assets-inventory.md`（10-19 生成 / 11-03 局部刷新）+ 统帅复核当前 `Actus/_meta/actions.index.json`（generated_at 11-20） | docs 快照：**included=107（P0=9 / P1=41 / P2=57），excluded=6**；「批次1：P0 候选 9 个已全部补齐测试绑定，资产池入口条件达成」。**统帅实测当前 index：included=118 / verified=94（generated_at 2026-11-20）**——快照 107 与实测 118 有 +11 差额（快照未全量重建），两者均远超 ≥8 门槛，判定不变；以实测 118 为当前真值 |
| F8 | 两仓引擎分工 | 实读 `Actus/docs/39-vools统一合并方案.md` | owner 指令：vools 仓（本仓）为代码收敛目标，Actus 为引擎实现 + 112 动作真实归属；两仓是「库 / 存量动作源」关系，非「母仓 / 待灌空仓」关系 |

> 补充：兄弟仓 `engine/` 全文 grep `asset_pool` **零命中**——资产池治理口径是**本仓** indexer 的能力，兄弟仓用 P0/P1/P2 分桶管理自己的 included 动作（docs 快照 107 / 当前 index 实测 118）。两仓各有各的「资产池」，互不从属。

---

## 2. 历史裁定搜索（两仓 docs / analysis / CHANGELOG / future_plan.bak）

### 2.1 权威裁定（决定性证据）

**本仓 `docs/47-platform-constants.md` §8「存量资产迁移登记（vools/actus 作用域）」**（实读 :51-74）原文明确：

> 「三批次迁移路线的**权威定义**在兄弟仓库 `Actus/docs/47-资产化治理规范.md §8`……本段仅登记 `vools/actus` 作用域内的执行状态，不替代权威 §8，也不复制其判定逻辑。」

其登记表进一步实证（:60-64）：

| 批次 | 权威 §8 范围 | 本作用域（本仓 `actions/**`）实测 |
|---|---|---|
| 1 | 缺 platform 的 **24** 个动作 | **0 候选**（6/6 已含 platform）|
| 2 | 无测试绑定的 **66** 个动作 | **0 候选**（5 个 trusted/audit 均含 tests）|
| 3 | usage 纯描述的动作 | 6 个候选（本轮已补齐 6/6）|

**判读**：权威 §8 的 24 / 66 这个量级只可能来自兄弟仓的 112 动作；本仓 6 个测试味动作在批次 1/2 **0 候选**。历史文档早已裁定——「存量资产迁移」主战场在兄弟仓，本仓只做作用域内的治理登记（补 usage），**从未要求把兄弟仓真实动作物理迁进本仓**。

### 2.2 兄弟仓侧权威 §8（佐证已达成）

`Actus/docs/47-资产化治理规范.md §8`「存量资产迁移路线」三批次，批次 1 已收口；配合 F7 的 docs 快照 107 included / 9 P0 verified（当前 index 实测 118 included / 94 verified）——兄弟仓的资产池早已远超「≥8 真实动作」门槛。

### 2.3 其它搜索结论

- 本仓 `CHANGELOG.md`、本仓 `analysis/T0R6~R9_*.md`：仅有阶段0盘点出口与规范修订记录，**无**「阶段1迁移路径」裁定。
- 兄弟仓 `CHANGELOG.md` 全文搜 `future_plan / 阶段1 / 迁移资产池 / 8个真实`：零命中。
- `future_plan.bak.txt`：**两仓均不存在**；`future_plan.txt` 仅存在于本仓，git 历史仅 2 提交（T0R9 引入）。初版备份为文档中的指向，实体已不可考。
- `Actus/docs/39`：定位为「引擎代码收敛到 vools、发布后 Actus 依赖安装包」，讨论对象始终是 **.py 引擎模块**，不含「动作 .actus.md 物理迁入本仓」的指令。

**历史裁定小结**：不存在任何要求路径 A 的文档；存在明确把迁移权威指向兄弟仓、本仓仅登记的裁定（本仓 docs/47 §8）。

---

## 3. 语言层探针实测（隔离，不写仓库）

环境：`python.exe 3.13.14`；`ACTUS_META_DIR` 指向系统临时目录、`build_index(write=False, write_cache=False)`；所有产物在 `C:/Users/victo/AppData/Local/Temp/r10_stage1_*`，两仓零写入。

### 3.1 路径 B（引擎直接消费外部资产）—— **零代码改动即可行**

| 探针 | 结果 |
|---|---|
| `scan_actions(兄弟仓 actions/)` | 扫描出 **113** 个动作（112 `.actus.md` + 1 `.actus.schema.md`）|
| `build_index(actions_dir=兄弟仓, 内存模式)` | 113 entries，**status=valid 113 / invalid 0**，asset_pool **included=110 / excluded=3**，verification=verified **97** |
| 仅设 `ACTUS_REPO_ROOT=E:/IDEProjects/AI/Actus`（产品自带的环境变量入口，无改码） | `action_roots()` = 兄弟仓 actions/ + 包内种子 actions/；build_index 得 121 entries，included=118 / valid=121 / verified=97，抽样命中 `actus.git.ops` 同族、`cli.jq`、`cli.pandoc`、`ecosystem.mcp.call`、`vault.*` 等真实动作 |

**关键**：本仓引擎的 `_action_roots()`（`indexer.py:367-379`）原生设计「三层动作边界」——包内种子 + `<ACTUS_REPO_ROOT>/actions/` 用户项目 + 社区仓，兄弟仓正是现成的「用户项目动作根」。**路径 B 不是待改造方案，而是已实现的默认能力**；已验证 110~118 个真实动作 included、0 invalid。

> **统帅独立复验（T0r10 终审）**：以 `ACTUS_REPO_ROOT=E:/IDEProjects/AI/Actus` + 隔离 `ACTUS_META_DIR` 直接调用 `action_roots()`/`build_index(write=False, write_cache=False)`，实测 roots = `[E:/IDEProjects/AI/Actus\actions, ...\vools\actus\actions]`，entries=**121**，asset_pool=**included 118 / excluded 3**，status=**valid 121（invalid 0）**——与探针完全一致，路径 B 能力坐实。

### 3.2 路径 A（物理复制进本仓）—— **可行但制造双真源，且需额外治理**

复制 3 个真实动作（git_ops / cli_jq / vault.auth）到临时 actions 目录后 `build_index`：

| 动作 | asset_pool | status | 实测问题 |
|---|---|---|---|
| `actus.cli.jq` | included | **valid** / verified | 无——直接可入池 |
| `actus.git.ops` | included | **invalid** | trust=audit 无测试绑定；另检出明文 token 疑似凭据（token 正则告警）|
| `vools.vault.auth` | included | **invalid** | trust=trusted 无测试绑定 |

`validate_action` 直接校验得到同样错误。根因：`resolve_test_binding`（`validate.py:1017`）从动作路径上溯仓根找 `tests/`；动作一旦离开兄弟仓，绑定解析即失败。

**判读**：物理复制在技术上能让少数自包含动作 included，但（a）多数动作因测试绑定失效被判 invalid，需补 `meta.tests` + 凭据入 Vault；（b）复制即产生两份动作定义，与「薄封装层」「不为凑动作数造动作」「单一真源」直接冲突；（c）复制本身不产生任何新价值——引擎已能直接消费原仓。

---

## 4. 三向判定

### 判定：**C — 设计性排除 + 已变相达成；路径 A 是为凑 KPI 硬造的伪命题**

**四 pillar 实证：**

1. **权威裁定排除 A**：本仓 docs/47 §8 明写迁移权威在兄弟仓，本仓作用域仅 6 个测试味动作、批次 1/2 零候选；历史无任何要求物理迁入的指令。
2. **已变相达成门槛**：兄弟仓资产池 included=107、P0 候选 9 个全 verified（F7 / §2.2），「≥8 真实动作进资产池」在动作真实归属仓**早已满足且远超**。
3. **本仓按设计无真实动作**：本仓 actions/ 6 个全是测试味夹具，`asset_pool` 逻辑（F3）设计性排除；future_plan §5 明禁造动作。要求本仓「迁 8 个真实动作」等于要求把夹具仓改造成动作仓，与定位相悖。
4. **B 已原生支持，无需「迁移」动作**：实测仅设环境变量即可让本仓引擎消费兄弟仓 110+ 真实动作、0 invalid（§3.1）。引擎根本不缺消费外部资产的能力，缺的只是「把事实写回计划」。

**为何不选 A / B：**
- A：无权威依据、破坏测试绑定与单一真源、制造双份动作；且复制后多数动作 invalid，硬凑 8 个会触发 future_plan §5「不为凑动作数造动作」红线。**严禁执行**。
- B：作为「改造方案」不成立——它已是默认能力、零改造点，没有可交付的最小改造；把它列为本轮落点会制造「好像做了工程」的假象。B 的正确位置是作为 C 的佐证（能力已存在）。

**结论一句话**：阶段1出口条件「迁移 ≥8 真实动作进资产池」的落点从来不在本仓 actions/——权威定义在兄弟仓、门槛已在兄弟仓达成（当前 index 实测 118 included / 94 verified；docs 快照 107），本仓引擎更已能零改动消费外部 110+ 真实动作；本仓 6 个动作是设计性排除的测试夹具，不应为此硬迁 8 个。

### 4.1 若上级仍决定走 A（本轮只出方案，不执行）

> 仅为完整性列出；基于本轮实证，此选项**不被推荐**。候选按 inventory 证据强度 + 探针实测排序；每个均须先满足前置条件，否则 build_index 判 invalid。

| 优先 | 候选（来自兄弟仓） | 强度 | 迁移前置条件（缺一即 invalid）|
|---|---|---|---|
| 1 | `cli.jq`（`cli/jq.actus.md`）| 探针实测 valid/verified | 已自包含，可直接；注意与仓内潜在同名 id 去歧 |
| 2 | `cli.pandoc` / `cli.curl` | B | 自包含 stdlib/外部 CLI，绑定测试 + 平台标注 |
| 3 | `actus.system.checksum` / `json_util` / `text.encode_convert` | B/P1 | 自包含；`meta.tests` 指向本仓可解析测试路径 |
| 4 | `actus.cli.jq`（system 版）| B/P2 | 补测试绑定；audit 级 |
| 5 | `actus.git.ops` | B/P0 | **必补**：meta.tests + token 入 Vault（实测明文告警）|
| 6 | `vools.vault.auth` / register / set / get | A/P0 | **必补**：meta.tests 绑定；凭据走 Vault 注入；勿复制凭据值 |

任何 A 执行都需「测试文件随动作一并迁入本仓可解析路径」+「凭据零明文」+「id 命名空间去歧」三条硬前置；且需 owner 书面授权，本轮不碰。

---

## 5. 对 `future_plan.txt` §4 阶段1 出口条件的回写

> **更新（2026-11-23）**：victo 授权后，统帅已按下述口径回写 `future_plan.txt:68`（单行变更，commit 待提交）。
> 相对本节原建议稿，统帅做了两处收紧：① 为易变的实测数字加时间戳锚点（「截至 2026-11-23」「generated_at 2026-11-20」），避免计划正文再次漂移；② 将模糊的「110+ included」替换为统帅独立复验的精确值（121 entries / included 118 / valid 121 / invalid 0）。判定 C 与四项要点均不变。

现状原文把「迁移 ≥8 真实动作进资产池」写成**本仓动作数 KPI**，与两仓架构和实测事实冲突。回写为**架构对齐口径**（下列为原建议稿，实际落地措辞见 `future_plan.txt:68`）：

> | 1 | 第 2—6 周 | 存量资产迁移闭环（**权威在兄弟仓 `Actus/docs/47 §8`，本仓为消费/治理作用域**） | 动作真实归属仓（Actus）资产池 included ≥8 真实动作（**当前 index 实测 118 included / 94 verified，已达成**）；本仓引擎能经 `<ACTUS_REPO_ROOT>/actions/` 原生消费外部真实动作（**实测 110+ included / 0 invalid，零改动**）；连续 2 周 Agent/CLI 复用零回归；凭据全部入 Vault 且动作代码无明文凭据；scan/validate/run 全链路可用。本仓 `actions/**` 仅承载测试夹具，不承载真实动作迁入。 |

回写要点：① 明确「迁移」的权威仓与「消费」的本仓分工；② 把「≥8」从本仓 KPI 改为对兄弟仓资产池现状的如实陈述；③ 保留回归/凭据/全链路三项硬条件不动；④ 与 §5「不为凑动作数造动作」、本仓 docs/47 §8「0 候选」保持一致。

---

## 6. 范围纪律审计

- 本轮**仅新增** `actus/analysis/R10_STAGE1_PATH.md`（本文件）。
- 未改产品代码（`vools/actus/vools/actus/*.py`）、未动 `actions/*`、tests、CHANGELOG、其它 docs、其它 analysis。
- 未整仓格式化、未删任何文件；两仓其余目录仅只读扫描 / 内存探针。
- 探针产物全部在系统临时目录，未落两仓。

*（内容由 AI 基于两仓实况与隔离探针实证生成，仅供参考）*
