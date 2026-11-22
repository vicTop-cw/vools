# `.actus.schema.md` 硬性约定格式规范

> **状态**: v2.0 — 与分类体系 v2.0 / contracts/action.schema.json 对齐  
> **配套规范**: `docs/03-动作规范.md`（三层边界 / 分类体系 / 生态层 / 协议统一）
> **机器校验真源**: `contracts/action.schema.json`（JSON Schema draft-07；
>   front-matter 字段表是本规范的人读投影，改字段必须三处同步）
> **替代目标**: `#!cfg` 内联元数据块、`#!entry` 等文件级指令（旧格式 `.actus.md` 仍向后兼容）
> **核心原则**: 单一 `.md` 文件 = 完全自包含的动作定义，**无 JSON 文件、无外部 schema 引用**

---

### ⚠️ front-matter 双层约定（区域 0 可省略）

Actus 采用"两个连续的 YAML front-matter 区段"设计：

```
---          ← 区域 0 开始（AIGC 合规留痕）
aigc: true
...
---          ← 区域 0 结束（区域 1 的 --- 必须紧跟，不能插空行）
---          ← 区域 1 开始（动作语义元数据）
id: ...
...
---          ← 区域 1 结束
```

**所有通用 Markdown front-matter 工具（mkdocs / mdformat / pyyaml）只认识文件开头一段
`---...---`**，Actus 双层设计是私有发明。影响范围：
- `strip_frontmatter()` 剥区域 0 → `parse_action_metadata()` 剥区域 1 → 依次处理
- 通用 front-matter 工具加载 `.actus.schema.md` 时会把两段拼起来得到坏掉的 YAML
- 若需要同时被通用工具解析，可将区域 0 改为 HTML 注释 `<!-- aigc: ... -->`

**区域 0 可省略**（无 AIGC 合规声明时）：`strip_frontmatter()` 按内容判别
（块内含 `AIGC:` / `generated-by:` 键才是区域 0），只剥合规块；元数据块
（含 `id`/`name` 等动作字段）原样保留给 `parse_action_metadata()`。
`vools/actus/actions/basics/` 下 4 个种子动作即单层形态（2026-10-19 修复：
旧实现无差别剥首个块，单层文件的唯一元数据会被剥掉导致解析失败）。

---

## 1. 文件命名与位置

```
actions/
  convert-file-to-markdown.actus.schema.md
  send-email.actus.schema.md
  scrape-webpage.actus.schema.md
```

- 后缀固定为 `.actus.schema.md`
- 放置在 `actions/` 子目录中（按平台/功能可再分子目录）
- 文件名本身不参与动作标识，`id` 字段由 front-matter 定义

---

## 2. 文件结构总览（顺序不可调换）

一个合法的 `.actus.schema.md` 文件**必须**按以下顺序组成：

````
┌─────────────────────────────────────────────┐
│ 区域 0: AIGC 合规 front-matter (YAML)        │  ← strip_frontmatter 剥离
├─────────────────────────────────────────────┤
│ 区域 1: 动作元数据 (YAML front-matter)        │  ← 替代 #!cfg JSON
├─────────────────────────────────────────────┤
│ 区域 2: 描述文档 (Markdown 正文)              │  ← 人类可读说明
├─────────────────────────────────────────────┤
│ 区域 3: 输入契约 (JSON Schema 代码块)         │  ← 替代 args JSON
├─────────────────────────────────────────────┤
│ 区域 4: 依赖声明 (YAML 代码块)                │  ← pip 依赖 / 系统依赖
├─────────────────────────────────────────────┤
│ 区域 5: 触发器声明 (YAML 代码块)              │  ← cron/watch/webhook/hotkey
├─────────────────────────────────────────────┤
│ 区域 6: 权限声明 (YAML 代码块)                │  ← 所需权限白名单
├─────────────────────────────────────────────┤
│ 区域 7: 实现代码 (带 tag 的代码块)            │  ← 替代 #!entry 指向的块
└─────────────────────────────────────────────┘
````

---

## 3. 区域 0: AIGC 合规 front-matter

`````markdown
---
aigc: true
generated-by: atomcode
generated-at: 2026-09-15T10:30:00Z
---
```

**规则**:
- 必须位于文件**第一行**
- 以 `---` 开始、`---` 结束
- 由 `strip_frontmatter()` 剥离，**不参与动作解析**
- 仅作合规留痕，不影响动作语义

---

## 4. 区域 1: 动作元数据 (YAML front-matter)

`````markdown
---
id: convert-file-to-markdown
name: Convert File to Markdown
version: 1.0.0
trust: sandbox
entry: main
description: Convert PDF/Word/PPT/Excel/image/audio files to Markdown via MarkItDown
author: vools
platform: desktop
tags: [convert, markdown, ocr, document]
max_instances: 1
deprecated: false
---
```

**规则**:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `id` | string | ✅ | 全局唯一动作标识，kebab-case |
| `name` | string | ✅ | 人类可读名称 |
| `version` | string | ✅ | semver 格式 |
| `trust` | enum | ✅ | `audit` / `trusted` / `sandbox` |
| `entry` | string | ✅ | 实现代码块的 tag 名 |
| `description` | string | ✅ | 一句话描述 |
| `author` | string | ❌ | 作者标识 |
| `platform` | enum | ❌ | `desktop` / `web` / `macos` / `harmonyos` / `linux` / `windows` / `wsl` / `android` |
| `tags` | list | ❌ | 分类标签 |
| `max_instances` | int | ❌ | 最大并发实例数，0=无上限 |
| `deprecated` | bool | ❌ | 是否已弃用 |

> 注：上表为**最小必要字段**。完整字段清单（51 项）以
> `contracts/action.schema.json` 为机器校验真源，人读总表见
> `docs/03-动作规范.md` §3「元数据字段总表」。三处（schema / spec /
> 文档）字段一致性由 `scripts/spec_diff.py --check-consistency` 校验。

**硬性约束**:
- 此 front-matter 是**唯一权威元数据来源**，不再读取 `#!cfg` JSON 块
- `entry` 值必须匹配区域 7 中某个代码块的 `tag`
- `trust` 取值必须在 `('audit', 'trusted', 'sandbox')` 中

---

## 5. 区域 2: 描述文档 (Markdown 正文)

`````markdown
# Convert File to Markdown

Convert any supported file format to Markdown using Microsoft's MarkItDown library.

## Supported Formats

- PDF (.pdf)
- Word (.docx)
- PowerPoint (.pptx)
- Excel (.xlsx)
- Images (.jpg, .png, .gif) — with OCR
- Audio (.mp3, .wav) — with transcription
- HTML, CSV, JSON, XML, EPub

## Usage

```python
result = convert_file_to_markdown("report.pdf", enable_ocr=True)
print(result)
```

## Notes

- Requires `pip install markitdown[all]`
- OCR requires additional system dependencies (tesseract)
- Audio transcription requires whisper
```

**规则**:
- 自由格式 Markdown，人类可读
- 由 `vools.md` 解析器处理
- 不参与机器校验，但建议包含 Supported Formats / Usage / Notes 段

---

## 6. 区域 3: 输入契约 (JSON Schema 代码块)

``````markdown
## Input Schema

````json
{
  "type": "object",
  "properties": {
    "file_path": {
      "type": "string",
      "description": "输入文件路径（绝对或相对路径）"
    },
    "enable_ocr": {
      "type": "boolean",
      "default": false,
      "description": "是否启用 OCR 识别图片中的文字"
    },
    "output_path": {
      "type": "string",
      "description": "输出 Markdown 文件路径（可选，默认返回字符串）"
    }
  },
  "required": ["file_path"]
}
````
``````

**规则**:
- 代码块语言标记为 `json`
- 代码块指令为 `#!args`（或 `#!input`）
- 内容必须是合法的 JSON Schema (Draft-7)
- 由 `check_args_schema()` 校验
- 运行时由 executor 用于参数校验和 UI 表单生成

---

## 7. 区域 4: 依赖声明 (YAML 代码块)

`````markdown
## Dependencies

````yaml #!deps
pip:
  - markitdown[all]>=0.0.1
system:
  - tesseract-ocr  # 可选，OCR 时需要
  - ffmpeg         # 可选，音频转写时需要
env:
  - MARKITDOWN_CACHE_DIR=/tmp/markitdown
````
````

**规则**:
- 代码块语言标记为 `yaml`
- 代码块指令为 `#!deps` 或 `#!dependencies`（写在 fence 行里，如 ` ```yaml #!deps `）
- `pip`: pip 包列表（支持版本约束）
- `system`: 系统包名（仅作声明，不自动安装）
- `env`: 环境变量声明
- 由 `dependency.py` 解析

---

## 8. 区域 5: 触发器声明 (YAML 代码块)

`````markdown
## Triggers

````yaml #!triggers
- type: watch
  path: ./inbox/
  pattern: "*.pdf"
  debounce_ms: 1000

- type: cron
  expr: "0 9 * * 1-5"
  timezone: Asia/Shanghai

- type: webhook
  path: "/hooks/convert"
  secret_header: "X-Actus-Secret"
````
````

**规则**:
- 代码块语言标记为 `yaml`
- 代码块指令为 `#!triggers`（写在 fence 行里）
- 每个触发器必须是合法对象：
  - `cron`: 5 字段 cron 表达式
  - `watch`: 有效路径字符串
  - `webhook`: 可选 `secret_header`
  - `hotkey`: 非空 `key`
  - `on_startup`: 无额外字段
- 由 `check_triggers()` 校验

---

## 9. 区域 6: 权限声明 (YAML 代码块)

`````markdown
## Permissions

````yaml #!permissions
permissions:
  - files:read
  - files:write
  - process:spawn
````
````

**规则**:
- 代码块语言标记为 `yaml`
- 代码块指令为 `#!permissions`（写在 fence 行里）
- 每个权限必须在 `PERMISSIONS` 白名单中
- 由 `check_secrets()` / `check_permissions()` 校验

---

## 10. 区域 7: 实现代码 (带 tag 的代码块)

`````markdown
## Implementation

````python tag=main
from markitdown import MarkItDown
from pathlib import Path

def convert_file_to_markdown(file_path: str, enable_ocr: bool = False, output_path: str = None) -> str:
    """Convert a file to Markdown."""
    md = MarkItDown(enable_plugins=enable_ocr)
    result = md.convert(file_path)
    
    if output_path:
        Path(output_path).write_text(result.markdown, encoding='utf-8')
    
    return result.markdown
````

````python
# tag: helper
def _validate_file(path: str) -> bool:
    """Validate file exists and is supported."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"File not found: {path}")
    return True
```
```

**规则**:
- 代码块语言标记为实际语言（`python` / `javascript` / `bash` 等）
- **tag 写法钉死**：在 fence 行里写 `tag=<name>`（vools.bridge.md `parse_block_directives` 解析）
  - ✅ ` ```python tag=main `
  - ✅ 多 tag：` ```python tag=main,helper `
  - ❌ 禁止在代码块内容里写 `# tag: main`（规范前例的写法是旧格式迁移期，新规范不支持）
  - 详见 `vools/bridge/md/parser.py` + `vools/bridge/md/directives.py`
- `entry` 字段值必须匹配某个代码块的 tag
- 由 `check_entry_block()` 校验
- 支持多代码块，通过 tag 区分入口和辅助函数

---

## 11. 完整示例

`````markdown
---
aigc: true
generated-by: atomcode
generated-at: 2026-09-15T10:30:00Z
---

---
id: convert-file-to-markdown
name: Convert File to Markdown
version: 1.0.0
trust: sandbox
entry: main
description: Convert PDF/Word/PPT/Excel/image/audio files to Markdown via MarkItDown
author: vools
platform: desktop
tags: [convert, markdown, ocr, document]
max_instances: 1
deprecated: false
---

# Convert File to Markdown

Convert any supported file format to Markdown using Microsoft's MarkItDown library.

## Supported Formats

- PDF, Word, PowerPoint, Excel
- Images (with OCR)
- Audio (with transcription)
- HTML, CSV, JSON, XML, EPub

## Usage

```python
result = convert_file_to_markdown("report.pdf", enable_ocr=True)
print(result)
```

## Input Schema

```json
{
  "type": "object",
  "properties": {
    "file_path": {
      "type": "string",
      "description": "输入文件路径"
    },
    "enable_ocr": {
      "type": "boolean",
      "default": false,
      "description": "是否启用 OCR"
    },
    "output_path": {
      "type": "string",
      "description": "输出 Markdown 文件路径（可选）"
    }
  },
  "required": ["file_path"]
}
```

## Dependencies

```yaml
pip:
  - markitdown[all]>=0.0.1
system:
  - tesseract-ocr
env:
  - MARKITDOWN_CACHE_DIR=/tmp/markitdown
```

## Triggers

```yaml
- type: watch
  path: ./inbox/
  pattern: "*.pdf"
  debounce_ms: 1000
```

## Permissions

```yaml
permissions:
  - files:read
  - files:write
  - process:spawn
```

## Implementation

```python
# tag: main
from markitdown import MarkItDown
from pathlib import Path

def convert_file_to_markdown(file_path: str, enable_ocr: bool = False, output_path: str = None) -> str:
    """Convert a file to Markdown."""
    md = MarkItDown(enable_plugins=enable_ocr)
    result = md.convert(file_path)
    
    if output_path:
        Path(output_path).write_text(result.markdown, encoding='utf-8')
    
    return result.markdown
```

```python
# tag: helper
def _validate_file(path: str) -> bool:
    """Validate file exists and is supported."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"File not found: {path}")
    return True
```
```

---

## 12. 校验流水线适配

现有 7 步校验流水线需适配新格式：

| 步骤 | 原逻辑 | 新逻辑 |
|------|--------|--------|
| 1. parse_cfg | 解析 `#!cfg` JSON 块 | 解析 YAML front-matter |
| 2. schema_validate | 对照 `action.schema.json` | 对照内置 YAML schema 校验 |
| 3. entry_block | 检查 `#!entry` 与 tag 一致 | 检查 `entry` 字段与 tag 一致 |
| 4. args_schema | 校验 args JSON Schema | 校验 `Input Schema` 代码块 |
| 5. graph_validate | 依赖图无环 | 依赖图无环（不变） |
| 6. dry_run | 展示将要执行的块 | 展示将要执行的块（不变） |
| 7. sandbox_trial | 沙箱试跑 | 沙箱试跑（不变） |

---

## 13. 迁移路径

1. **新动作**: 直接按本规范编写 `.actus.schema.md`
2. **旧动作**: 提供迁移脚本 `migrate_actus_format.py`
   - 读取 `#!cfg` JSON → 提取为 YAML front-matter
   - 读取 `#!entry` → 写入 `entry` 字段
   - 读取 `args` JSON → 写入 `## Input Schema` 代码块
   - 保留原文件作为 `.bak`
3. **兼容性**: 过渡期同时支持 `#!cfg` 和 front-matter，优先 front-matter

---

## 13.5 枚举值清单（单一真源 = `constants.py`）

作者写新动作时**直接参考此表**，未知值会被校验器警告（`kind` 则打回）。

### kind（执行类型，必填、打回级）

| 值 | 含义 | 典型场景 |
|---|---|---|
| `exec` | 写临时文件 + 子进程执行实现块 | 普通 python/js/bash 动作 |
| `link` | 外部链接（URI / URL） | 直接跳转的动作 |
| `demo` | 演示/样例动作 | 模板或演示 |
| `template` | 动作模板（预填参数的脚手架） | 快速生成新动作 |
| `alias` | 别名（复用另一个动作的实现） | 同义动作 |
| `bundle` | 动作打包（多动作一起发布） | 工具包 |
| `doc` | 纯文档动作（无实现） | 知识类动作 |

### purpose（用途，可选，默认 `[utility]`，警告级）

| 值 | 含义 |
|---|---|
| `source` | 数据源（读取外部信息） |
| `sink` | 数据汇（写入外部） |
| `transform` | 转换（数据变形） |
| `orchestrator` | 编排（协调多个子步骤） |
| `notify` | 通知（发消息） |
| `control` | 控制（自动化执行） |
| `monitor` | 监控（持续观察） |
| `compute` | 计算（算法/数值处理） |
| `ai` | AI 辅助（LLM/ML 驱动） |
| `data-store` | 数据存储 |
| `security` | 安全（扫描/加密/审计） |
| `utility` | 通用工具 |

### industry（行业，可选，默认 `[general]`，警告级）

`devops` / `finance` / `healthcare` / `hr` / `sales` / `marketing` / `customer-support` / `education` / `legal` / `general`

### trigger 声明（可选，默认 `[manual]`，警告级）

`manual` / `cron` / `watch` / `webhook` / `hotkey` / `on_startup` / `signal` / `dataset`

### license（可选，默认 `mit`）

`mit` / `apache-2.0` / `gpl-3.0` / `cc0` / `proprietary` / `custom`

### pricing（可选，默认 `free`）

`free` / `paid` / `subscription`

### declared_features（可选，作者自声明）

`network-access` / `file-write` / `state-persist` / `third-party-api` / `ui-automation`

> 注：`context_applies`（适用上下文）不预设闭集——自由字符串，未知值警告。

---

## 14. 硬性约束清单

| # | 约束 | 校验位置 |
|---|------|----------|
| C01 | 文件后缀必须为 `.actus.schema.md` | 文件扫描器 |
| C02 | 区域 0 front-matter 必须存在 | `strip_frontmatter()` |
| C03 | 区域 1 front-matter 必须存在且合法 | `parse_cfg()` |
| C04 | `id` 必填、全局唯一 | `validate_action()` |
| C05 | `trust` ∈ {audit, trusted, sandbox} | `validate_action()` |
| C06 | `entry` 值必须匹配某个代码块的 tag | `check_entry_block()` |
| C07 | `## Input Schema` 代码块必须是合法 JSON Schema | `check_args_schema()` |
| C08 | `## Dependencies` 代码块必须是合法 YAML | `check_dependencies()` |
| C09 | `## Triggers` 代码块中每个触发器必须合法 | `check_triggers()` |
| C10 | `## Permissions` 代码块中每个权限必须在白名单 | `check_permissions()` |
| C11 | 区域 7 必须存在至少一个代码块 | `check_entry_block()` |
| C12 | 代码块 tag 必须唯一 | `validate_action()` |

---

## 15. 与现有系统的关系

```
┌─────────────────────────────────────────────────────────────┐
│  旧系统                                                      │
│  ┌──────────────┐    ┌────────────────┐    ┌──────────────┐ │
│  │ #!cfg JSON   │    │ action.schema  │    │ #!entry      │ │
│  │ (内联元数据)  │    │ .json (外部)   │    │ (文件级指令) │ │
│  └──────────────┘    └────────────────┘    └──────────────┘ │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼ 迁移
┌─────────────────────────────────────────────────────────────┐
│  新系统                                                      │
│  ┌──────────────────────────────────────────────────────────┐│
│  │ .actus.schema.md (单一文件)                               ││
│  │  ├── YAML front-matter (元数据)                          ││
│  │  ├── ## Input Schema (JSON Schema 代码块)                ││
│  │  ├── ## Dependencies (YAML 代码块)                       ││
│  │  ├── ## Triggers (YAML 代码块)                           ││
│  │  ├── ## Permissions (YAML 代码块)                        ││
│  │  └── ## Implementation (带 tag 的代码块)                 ││
│  └──────────────────────────────────────────────────────────┘│
└─────────────────────────────────────────────────────────────┘
```

---

## 16. 常见问题

**Q: 为什么不用 JSON 文件？**  
A: JSON 无法内联注释，无法承载 Markdown 文档，无法自描述。`.actus.schema.md` 是单一来源，diff 友好，PR review 友好。

**Q: 为什么不用纯 YAML？**  
A: YAML 无法承载代码块语法高亮，无法直接嵌入 JSON Schema。Markdown 是超集。

**Q: 区域 0 和区域 1 都是 front-matter，为什么分开？**  
A: 区域 0 是 AIGC 合规留痕（机器生成标记），区域 1 是动作语义元数据。剥离区域 0 后，区域 1 成为正文的第一个 front-matter，由 `parse_cfg()` 处理。

**Q: 旧动作需要手动迁移吗？**  
A: 提供迁移脚本 `migrate_actus_format.py`，一键转换。过渡期双格式兼容。
