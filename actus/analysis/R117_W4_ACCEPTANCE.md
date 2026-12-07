# R117 W4 验收报告 — 三轮干净环境全链路（2026-12-07）

> 出口条件（R117 PLAN W4）：隔离环境 pack→inspect→install→run 全绿 ≥ 3 轮，
> 每轮落回执。**判定：3/3 ALL_GREEN，阶段 2 本地技术验收半场收官。**

## 验收矩阵

| 轮 | 解释器 | pack | inspect | install | run | 判定 |
|---|---|---|---|---|---|---|
| 1 | WindowsApps Python 3.13.14 | ✅ | ✅（完整性 0 mismatch） | ✅ 动作落位 | ✅ status=ok words=9 | **GREEN** |
| 2 | Programs\Python\Python313（第二解释器） | ✅ | ✅ | ✅ | ✅ | **GREEN** |
| 3 | WindowsApps Python 3.13.14 | ✅ | ✅ | ✅ | ✅ | **GREEN** |

- 干净环境口径：每轮独立临时根，`ACTUS_REPO_ROOT` / `ACTUS_META_DIR` /
  `ACTUS_VAULT2_DIR` / `ACTUS_INSTALLED_DIR` 全隔离。
- run 断言：装好的动作经三层动作根发现（`ACTUS_REPO_ROOT` 指向安装名目录），
  沙箱执行 `status=ok`、内置样例 words=9 精确命中、轮次参数回传正确。
- 回执：每轮 `receipt_roundN.json` 落盘于对应临时根（含各步 rc/关键指标）。

## 验收抓到的 bug（修复后 3/3）

- **CLI 接线 bug**：`_cmd_install` 的 pack 分支把 `scope` 塞进了
  `ActionInstaller.__init__`（构造无此参数，scope 是 `install_from_pack`
  方法参数）→ `__init__() got an unexpected keyword argument 'scope'`。
  W3 单元测试直接调方法层没走到这条接线——CLI 全链路验收（W4）的价值实证。
  已修（scope 改传方法参数），修复后三轮全绿。

## W1~W4 验收状态

| 工作项 | 状态 | 证据 |
|---|---|---|
| W1 pack | ✅ | 零漂移 6/6 + 端到端 git 追溯命中（commit 59489410） |
| W2 inspect | ✅ | 契约 6/6 + secrets 零值泄漏锚 + 完整性拦截（commit 7550d642） |
| W3 install 吃包 | ✅ | 契约 4/4 + registry 双格式补账 459 passed（commit a6b4a031） |
| W4 三轮验收 | ✅ 3/3 | 本报告；CLI 接线 bug 抓到并修复 |

## R117 收官判定

**阶段 2 本地技术验收半场：收官 ✅**（W1~W4 全过）。
「1 个真实小团队用 3 周有反馈」为外部依赖半场，移交 owner 安排真人试用。
