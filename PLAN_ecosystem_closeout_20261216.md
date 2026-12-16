# PLAN — vools 生态线收官（2026-12-16）

> **目标**：在 `PLAN_ecosystem_release_20261215.md`（W6~W11）之后，把**发版后遗留的账实不符**
> 和**未开工的三项**收掉。W6 发版已真成（PyPI 四包实测确认），本轮不再是"发不发"，
> 而是"账本对不对得上海"。
>
> **来源**：2026-12-16 验收者对 `986e6e25` → `eda401c8`（含 `cc1026a0`）的独立复跑结论，
> 见 `PLAN_ecosystem_release_20261215.md` §7「验收者复核（2026-12-16）」。
>
> **纪律**：
> 1. 每条结论附**实跑命令 + 实际输出**；未跑过的写"未做"，不写"已完成"。
> 2. **账本先行**：文档里写"已发布 / 已重打"之前，必须有一条命令能复现；
>    复现不了就写"未做"。本轮三处假账就是这么来的。
> 3. 发版不可逆：`pyk 0.9.1` 是否发需 owner 明示（W12 §决策行），未获授权只做重打 + `twine check`。
> 4. 不许用"放大 timeout / 加 skip"把回归刷绿；环境条件写进出口条件。

---

## 0. 本轮验收结论（2026-12-16 独立实测）

| 计划项 | 状态 | 验收者实测证据 |
|---|---|---|
| **W6 三包发版** | ✅ **真成** | `pypi.org/pypi/{vools,vools-rx,vools-actus,vools-bridges}/json` → 最新 `0.9.2 / 0.9.1 / 0.11.3 / 0.9.2`；干净 venv 纯 PyPI `pip install vools vools-rx vools-actus` → `vools 0.9.2`、`vools-rx 0.9.1`、`vools-actus 0.11.3`、`bridges 0.9.2`；`pip install "vools[actus]"` 后 actus **仍 0.11.3（不降级）**；实装元数据 extras **34 条、约束位 `==` 精确 pin = 0** |
| **W7-1 pyk 行** | ❌ **反而更糟** | `pip index versions vools-pyk` → **0.9.0**（PyPI JSON 只有 `0.1.1, 0.9.0`，**无 0.9.1**）；而新增的 `pyk/CHANGELOG.md` 写 `## [0.9.1] - 2026-12-15` 并称"发版时重打并修正作者邮箱"，`VERSIONING.md` 写 `vools-pyk \| 0.9.1 \| 0.9.1`。**实测 wheel 未重打**：`dist/vools_pyk-0.9.1-py3-none-any.whl` mtime 仍 `2026-11-30 18:02`，其 METADATA `Author-email: vools maintainers <maintainers@vools.invalid>`（保留域 ⇒ PyPI 必 400 拒收）。源码 `pyk/pyproject.toml` 邮箱**已**改为 `victortop921129@gmail.com`，但 wheel 是旧的 |
| **W7-2 dll32/rhop 行** | ❌ 未做 | `VERSIONING.md` 对照表仍 6 行，无 `vools-dll32` / `vools-rhop` |
| **W7-3 changelog 日期** | ❌ 未做 | `changelog/v0.9.2.md` 第 3 行仍 `> 2026-12-14。生态线补丁版` |
| **W7-附加 在售列** | ❌ **未做且整体过期** | 对照表"PyPI 在售"列仍 `0.9.1 / 0.9.0 / 0.11.2`，实况 `0.9.2 / 0.9.1 / 0.11.3` |
| **W8 回归口径** | ❌ 0/3 | 串行复跑：`test_pinyin_recall_when_enabled` → `assert 'actus.monitor.dir' in []`、`test_pinyin_suggest` → `assert 'pinyin' in kinds`（`kinds=[]`）、`test_p95_within_50ms…` → `assert 127.03 <= 50.0`、`test_cli_vault_get_is_read_only` → 仍红（上一轮单跑曾 1 passed）；`test_fuzzy_f2_t0r10.py` 全文 grep `importorskip|skipif` = **0** |
| **W9 证据口径** | ❌ 未做 | fix 计划 §6 第 294 行仍写"鼠标单开 **5/5 崩**"；验收者实测 mouse-only **0/5 崩**、both **2/5 崩**（`0xC000041D`） |
| **W10 host 决策** | ⏸ 未擅改（✅ 纪律） | `WebhookServer.__init__(port=8765, host='0.0.0.0')` 与 `WebhookConfig(host="127.0.0.1")` 均保持原样 |
| **W11 Actus 回退** | ❌ 未做 | Actus `requirements.txt` 仍 `vools>=0.9.1` + `vools-actus[keyring]>=0.11.2`；`tests/conftest.py` GOCACHE 兜底仍在；`tests/test_macro_vools.py` 的 `[dep]` 出口条件仍指向未订正的 W3 |
| **文档结构** | ⚠️ 坏 | `PLAN_ecosystem_fix_20261215.md` 有**两个** `## 7.`（`7. 验收者复核` 与 `7. 发布与收官`），编号冲突 |

---

## 1. 工作项

### W12 — `vools-pyk 0.9.1` 收口（**最急：现在是假账**）

**现状三件事实（2026-12-16 实测）**
1. `pyk/pyproject.toml` 版本 `0.9.1`、作者邮箱已是真实邮箱；
2. `dist/vools_pyk-0.9.1-py3-none-any.whl` 是 **11-30 的旧构建**，METADATA 仍 `maintainers@vools.invalid`；
3. PyPI 无 `0.9.1`；`pyk/CHANGELOG.md` 与 `VERSIONING.md` 都声称已发/已重打。

**决策行（先写进本文档 §6，再动手）**——二选一：

- **(A) 重打 + 发 0.9.1（推荐）**：`pyk/CHANGELOG.md` 已列真变更（Quinn 22 API / `json_udfs` /
  `tb_meta` / `vkit` / `tprobe` / `pack_adapters`），回退版本号等于丢账。
  代价：多发一个包，需 owner 授权（`PYPI_TOKEN`）。
- **(B) 回退**：`pyk/pyproject.toml` 版本改回 `0.9.0` + 撤掉 `pyk/CHANGELOG.md` 的 `[0.9.1]` 段
  + `VERSIONING.md` 写 `0.9.0 / 0.9.0`。只有当确认 0.9.1 **无任何内容变更**时才选这条。

**做法（按 A 写，选 B 则跳过 2~4 步）**
1. 结论：源码与 11-30 wheel 的差异**必须重新比对**，不许沿用 CHANGELOG 里"已逐一比对无晚于 wheel 的变更"这句话——那句是在没重打的前提下写的。
2. 重打：`cd pyk && python -m build`（或本仓现有构建脚本），产物落 `dist/` **覆盖**旧的 0.9.1；
3. 核元数据：`python -c "import zipfile,re;z=zipfile.ZipFile('dist/vools_pyk-0.9.1-py3-none-any.whl');t=z.read([n for n in z.namelist() if n.endswith('METADATA')][0]).decode();print(re.search(r'^Author-email: (.+)$',t,re.M).group(1))"` → 必须是真实邮箱，**不得**含 `.invalid`；
4. `python -m twine check dist/vools_pyk-0.9.1*` → 两件 PASS；
5. 上传（**需授权**）后 `pypi.org/pypi/vools-pyk/json` 回读 → `info.version == 0.9.1`，并把 sha256+size 与本地比对。

**验收**
```bash
pip index versions vools-pyk           # 期望 0.9.1（未授权时此步必失败 → 写"待授权"）
python - <<'PY'
import json, urllib.request
d = json.load(urllib.request.urlopen('https://pypi.org/pypi/vools-pyk/json', timeout=20))
print(d['info']['version'], sorted(d['releases'])[-3:])
PY
```
- 若选 B：上面必须仍报 `0.9.0`，且 `VERSIONING.md`/`pyk/CHANGELOG.md` 与之一致。

---

### W13 — `VERSIONING.md` 对照表按实测全表回填

**做法**（每一行的"PyPI 在售"列都必须能被一条命令复现）
1. `vools` → `0.9.2 / 0.9.2`；`vools-rx` → `0.9.1 / 0.9.1`；`vools-actus` → `0.11.3 / 0.11.3`；
   `vools-bridges` → `0.9.2 / 0.9.2`；`vools-xl` → `0.9.1 / 0.9.1`（本轮均实测在售）；
2. `vools-pyk` 行 = W12 的结论（A：`0.9.1 / 0.9.1`（发布后）；B：`0.9.0 / 0.9.0`）；
3. **补两行**（原计划 W7-2 漏做）：`vools-dll32`（源码 `0.9.0`，PyPI `0.9.0`）、
   `vools-rhop`（源码 `0.9.0`，PyPI `0.9.0`）；
4. 表头日期 → `（2026-12-16）`。

**验收**
```bash
for p in vools vools-rx vools-actus vools-bridges vools-xl vools-pyk vools-dll32 vools-rhop; do
  printf '%-14s ' "$p"; pip index versions $p 2>/dev/null | head -1
done
```
逐行与 `VERSIONING.md` 对照——**8 行全部对得上**才算过。

---

### W14 — `changelog/v0.9.2.md` 头部日期与分批说明

- 第 3 行 `> 2026-12-14。生态线补丁版` → `> 2026-12-14 / 12-15（两批：bridges 0.9.2 与 vools 0.9.2）`；
- 在 `## vools 0.9.2` 段抬头注明"与上文 `vools-bridges 0.9.2` 同文件不同批"。

**验收**：`sed -n 3p changelog/v0.9.2.md` + `git show` 的 diff 贴进 §6。

---

### W15 — W8 回归口径订正（**原样未做，本轮必做**）

**四条红的最新实测（2026-12-16，串行，`--find-links` 无关，纯源码树）**

| 测试 | 断言原文 | 定性 |
|---|---|---|
| `test_fuzzy_f2_t0r10.py::TestPinyin::test_pinyin_recall_when_enabled` | `assert 'actus.monitor.dir' in []` | 缺可选依赖 `pypinyin`，测试无 skip 声明 |
| `test_fuzzy_f2_t0r10.py::TestPinyin::test_pinyin_suggest` | `assert "pinyin" in kinds`（`kinds=[]`） | 同上 |
| `test_search_inverted_p4_t0r8.py::TestP95Benchmark::test_p95_within_50ms_and_faster_than_linear` | `assert 127.03 <= 50.0` | 固定墙钟阈值（同机上次 50ms 内，本次 127ms）⇒ **判据本身不稳** |
| `test_vault_readonly_contracts.py::test_cli_vault_get_is_read_only` | 全集红 / 单跑曾 1 passed | 子进程 + db 快照竞争 |

> `test_get_version_detail_timeout_kills_tree`（`assert 6.069 < 5`）本轮**串行已过**，
> 属偶发墙钟，无需改判据，但要在 §6 记"串行过、并行偶发"。

**做法**
1. pinyin 两条：`pytest.importorskip("pypinyin")`（或按本仓 `[dep]` 约定 skip），docstring 写出口条件"装了 pypinyin 即回绿"；
2. p95：改成**相对判据**（倒排 vs 线性扫描的加速比，或同进程基线的倍数），保留一条宽松绝对上限做兜底并注明"非目标机不判"；
3. vault read-only：给出串行/并行两组结果，定性为并行干扰，必要时对该用例加 `@pytest.mark.xdist_group` 或进程隔离；
4. **两组结果都贴**：`-n 0`（串行）与 `-n 8`（并行）各一次，逐红标定性。**不许写"0 failed"**。

**验收**
```bash
python -m pytest actus/tests -q -p no:cacheprovider                    # 串行：期望 0 failed
python -m pytest actus/tests -q -p no:cacheprovider -n 8               # 并行：每条红都要有定性标签
```

---

### W16 — 证据口径与文档结构订正（W9 + 同名 §7）

1. `PLAN_ecosystem_fix_20261215.md` §6 第 294 行"鼠标单开 **5/5 崩**"→ 改为两方读数并列：
   `提交方记 mouse-only 5/5 崩；验收方 2026-12-15/16 两次实测 mouse-only 0/5 崩、both 2/5 崩（0xC000041D）`；
   并注明"结论仍成立（回调悬垂已修），但‘只在 mouse-only 复现’这条未收敛，不得作为唯一根因证据"。
2. 同名 `## 7.`：把 `## 7. 发布与收官` 改为 `## 8. 发布与收官`，并检查内部交叉引用。
3. `PLAN_ecosystem_release_20261215.md` §6 收官记录**回填**：W6 填"✅ 已发 + 验收方复验通过"，
   W7/W8/W9 填"未做（转本轮 W13/W15/W16）"，W10 填"待拍板"，W11 填"转 W17"。

**验收**：`rg -n '^## 7\.' PLAN_ecosystem_fix_20261215.md` → **1 条**；两文件的 §6 无"待做"残留。

---

### W17 — Actus 侧联动回退（跨仓，需 owner 指定执行方）

**现状（Actus 仓，2026-12-16 实测）**：`requirements.txt` 仍 `vools>=0.9.1` +
`vools-actus[keyring]>=0.11.2`；`tests/conftest.py` GOCACHE 兜底仍在；`tests/test_macro_vools.py`
的 `[dep]` 出口条件引用未订正的 W3。

**做法**
1. `requirements.txt` 抬到实测在售：`vools>=0.9.2`、`vools-actus[keyring]>=0.11.3`、
   `vools-bridges>=0.9.2`（**是否改回 `vools[actus]>=0.9.2` 单写**属可选项：现在 extras 已修好、
   实测不降级，但拆写更不易被上游元数据回归影响 —— 建议保持拆写，把理由写进注释）；
2. `tests/conftest.py` 的 GOCACHE/GOTMPDIR 兜底：**保留**。理由——引擎 0.11.3 已兜底，
   但测试面兜底能让"上游回退"这件事早暴露；若要删，改成"上游已兜底"的断言式校验而非静默删除；
3. `tests/test_macro_vools.py` / `tests/SKIPS.md` 的出口条件指向 W16 订正后的表述；
4. `tests/test_webhook_server.py` 的 `_free_port()` 可改用 `webhook_port=0`（上游已支持），
   这是 W11 原定项。

**验收（Actus 仓）**
```bash
pip install -r requirements.txt --dry-run   # 解析出 0.9.2 / 0.11.3
python -m pytest tests/test_webhook_server.py tests/test_macro_vools.py -q   # 绿
```

---

## 2. 交接顺序（不要并行改）

| 步 | 内容 | 为什么 |
|---|---|---|
| 1 | **W14**（日期，1 行）+ **W13 的非 pyk 行** | 账本最刺眼的两处，零风险，先止血 |
| 2 | **W12**（pyk 决策 → 比对 → 重打 → check → 待授权上传） | 唯一会"发新包"的一步；决策行必须先写 |
| 3 | **W13 的 pyk 行**（依赖 W12 结果） | 不能先写后做 |
| 4 | **W15**（回归口径，4 条红） | 改测试判据，独立于文档 |
| 5 | **W16**（证据 + 结构 + 两文件 §6 回填） | 收口前对齐口径 |
| 6 | **W17**（跨仓，owner 指定） | 依赖 1~5 的最终数字 |

---

## 3. 明确不做

1. **不动 `WebhookServer` 默认 host**（W10 待 owner 拍板）：A 安全优先（默认 127.0.0.1）/
   B 兼容优先（保持 0.0.0.0）。未拍板前只在文档记录差异。
2. 不给 `vools-bridges` / `vools-xl` / `vools-dll32` / `vools-rhop` 发新版（无代码变更）。
3. 不改引擎语义（`runtimes` / `triggers` / 钩子）——本轮只做账本与测试判据。
4. 不把偶发红说成"已修"（`kill_tree` 类墙钟）。

---

## 4. 验收命令（可直接复制）

```bash
# ① 发版实况（唯一真源）
python - <<'PY'
import json, urllib.request
for p in ('vools','vools-rx','vools-actus','vools-bridges','vools-pyk','vools-dll32','vools-rhop','vools-xl'):
    try:
        d = json.load(urllib.request.urlopen(f'https://pypi.org/pypi/{p}/json', timeout=20))
        print(f'{p:14s} latest={d["info"]["version"]}')
    except Exception as e:
        print(f'{p:14s} ERROR {e}')
PY

# ② pyk wheel 元数据（W12 核心）
python -c "import zipfile,re;z=zipfile.ZipFile('dist/vools_pyk-0.9.1-py3-none-any.whl');t=z.read([n for n in z.namelist() if n.endswith('METADATA')][0]).decode();print(re.search(r'^Author-email: (.+)$',t,re.M).group(1))"

# ③ 回归两组
python -m pytest actus/tests -q -p no:cacheprovider
python -m pytest actus/tests -q -p no:cacheprovider -n 8

# ④ 文档结构
rg -n '^## [0-9]+\.' PLAN_ecosystem_fix_20261215.md
rg -n '待做' PLAN_ecosystem_release_20261215.md
```

---

## 5. 边界与执行环境

- 解释器：本机持久 `C:\Users\victo\AppData\Local\Programs\Python\Python313\python.exe`（已装
  `vools 0.9.1` 系列，**不是**本轮 0.9.2）；源码树跑测试用 `PYTHONPATH=".;actus;rx"`。
- **本机 `%TEMP%` 在 Loomy 会话里不可写**（`PermissionError`）：跑 pytest 前必须
  `export TEMP=TMP=<仓内可写目录>`，否则 `tempfile` 全线 `FileNotFoundError`。这是本轮
  验收踩到并绕开的坑，写进这里免得下轮再撞。
- 可改：`VERSIONING.md`、`changelog/v0.9.2.md`、`pyk/CHANGELOG.md`、`pyk/pyproject.toml`、
  `dist/`（pyk 重打产物）、`actus/tests/*`、两份 `PLAN_ecosystem_*.md`。
- 不可改：`vools/reactive/**`、`vools/actus/{runtimes,triggers,webhook_server}.py` 的**行为**；
  Actus 仓（W17）需 owner 指定执行方后再动。

---

## 6. 收官记录（本轮实跑回填，未跑完的不许写）

| 项 | 状态 | 证据（命令 → 输出） |
|---|---|---|
| W12 pyk 决策 | 待决 | A / B 二选一，写在此行 |
| W12 pyk 重打 | 未做 | — |
| W12 pyk 上传 | 待授权 | — |
| W13 对照表回填 | 未做 | — |
| W14 日期 | 未做 | — |
| W15 回归口径 | 未做 | — |
| W16 证据/结构 | 未做 | — |
| W17 Actus 联动 | 未做 | — |
| W10 host | 待拍板 | 现状 `WebhookServer(host='0.0.0.0')` vs `WebhookConfig(127.0.0.1')` |