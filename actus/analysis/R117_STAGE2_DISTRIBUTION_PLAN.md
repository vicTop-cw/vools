# R117 — 阶段 2 可信任分发：本地技术验收计划（2026-12-07 立项）

> 承接：`future_plan.txt` §4 阶段 1 已于 2026-12-07 满窗收官（三锚定案，
> CHANGELOG 同日落账）。本计划只覆盖阶段 2 的**本地技术验收半场**；
> 「1 个真实小团队用 3 周有反馈」为外部依赖半场，待 owner 安排真人试用，另行挂起。
>
> **【2026-12-07 收官】W1~W4 全部达成（3/3 ALL_GREEN），本地技术验收半场收官。**
> 逐项证据见 CHANGELOG 2026-12-07 各段 + `R117_W4_ACCEPTANCE.md`。
> W4 验收抓到并修复 CLI 接线 bug（scope 误传 ActionInstaller 构造）。

## 现状盘点（2026-12-07 实测）

| 能力 | 状态 | 证据 |
|---|---|---|
| `install`（Git 仓库形态） | ✅ 已有 | `cli.py:2350 _cmd_install` → `installer.ActionInstaller`（repo_url/branch/tag/commit + scope + 配置保护） |
| `uninstall`（清单制） | ✅ 已有 | `cli.py:2385`（只删清单目录，`--force` 才删非清单） |
| `run` | ✅ 已有 | 阶段 1 全链路终验三链全绿（12-07 omega 6/6） |
| `pack`（.actuspack 动作包） | ❌ 未实现 | cli 无子命令、无模块文件 |
| `inspect`（包体检报告） | ❌ 未实现 | 同上 |
| install 吃 pack 产物 | ❌ 未支持 | 现 install 仅 git 形态 |

## 工作项

### W1 — pack：动作目录 → `.actuspack`
- 打包对象：动作目录（含 `.actus.md` / `.actus.schema.md` + `.sig`）。
- 包内 manifest：动作清单（id/version/trust/kind）+ 每文件 md5 + **来源追溯**
  （git remote + commit，§0「分发必须有来源追溯，不靠信我」）。
- 格式：zip（标准库 `zipfile`，py3.8 兼容，无新依赖）；单文件产物便于流转。
- **验收**：pack 兄弟仓 demo 目录 → 产物存在 + manifest 动作数/文件 md5 与源目录
  逐项一致（零漂移口径：文件计数 + 关键件 MD5 逐一比对）。

### W2 — inspect：读包输出人类可读信任报告
- 输入 pack 产物（或动作目录），输出：trust 分级 / permissions / platform /
  args 形态 / secrets 声明（env 注入形态，值不展示）/ 来源追溯（remote+commit）/
  成本提示（执行语言与运行时依赖）。
- 机器可读 `--json` 与人类可读双形态。
- **验收**：inspect W1 产物 → 报告含全部 118 included 动作中抽样 ≥3 个的
  trust/permissions 与索引值一致；敏感动作（jump 系）的 secrets 声明如实呈现
  且**零凭据值泄漏**。

### W3 — install 扩展：吃 `.actuspack`
- `install --pack <file>` 分支（与既有 git 形态并列）：解包到 scope 目录、
  沿用清单制（记录进安装清单，uninstall 可回收）与配置保护
  （默认保留用户手改的 `.actus.scope` / `.actus.visibility`）。
- **验收**：W1 产物 → install --pack → 索引可见（动作数一致）→ uninstall 回收
  干净（零残留）。

### W4 — 三轮干净环境验收（出口条件，可机械判定）
- 干净环境定义：临时目录 + 隔离 `ACTUS_REPO_ROOT` / `ACTUS_META_DIR` /
  `ACTUS_VAULT2_DIR`，py3.13 与（可用的）第二解释器双车道。
- 链路：`pack → inspect → install → run` 全绿 ≥ 3 轮，每轮落回执。
- **出口**：3/3 全绿 + W1~W3 验收逐条过 → 阶段 2 本地技术验收收官，
  团队反馈半场移交 owner。

## MVP 边界（本轮不做）

- pack 产物**签名验签**不做 MVP（remote 形态的 `--require-signature` 已有；
  pack 本地签可后置 stretch）。
- 不做在线 registry / 动作市场（§5 不做清单）。
- 团队反馈半场不做（外部依赖）。

## 风险与既知坑位

- 打包计数与 MD5 对齐走「零漂移」纪律（目录复制教训：文件计数 + 关键件 MD5）。
- inspect 展示 secrets 时只报**声明形态**（env 名），值一律不读不展示。
- install 清单制是审计修成果（P1：名字传错删任意目录）——pack 分支必须沿用
  清单，不得绕开。
