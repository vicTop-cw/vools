# Changelog — vools-xl

本文件记录 `vools-xl` 的变更。版本号遵循语义化版本。

> **统一版本线**：vools 生态（`vools` / `vools-bridges` / `vools-actus` /
> `vools-rhop` / `vools-rx` / `vools-dll32` / `vools-pyk` / `vools-xl`）
> 自 0.9.0 起**版本号对齐**，同一版本号代表互相兼容的一组。

> **统一版本线**：vools 生态（`vools` / `vools-bridges` / `vools-actus` /
> `vools-rhop` / `vools-rx` / `vools-dll32` / `vools-pyk` / `vools-xl`）
> 自 0.9.0 起**版本号对齐**，同一版本号代表互相兼容的一组。

## [Unreleased]

### ✅ 2026-12-11：R118 二批 — AI 高频操作 API（写侧分发/追加/查找/复制/快捷格式）

- **Sheet.write_cell(row, col, value, fmt=None)**：按 Python 类型自动分发
  （bool 优先于 int 判断；datetime 自动 date_pack 成日期数值）——写侧对称
  read_cell。
- **Sheet.append_rows(data, start_row=None, start_col=0)**：追加多行——
  start_row 缺省 = exclusive last_row（正好是"下一行"，空表从 0 开始）。
- **Sheet.find(value)**：已用区域值定位 → (row, col) 或 None（精确匹配，
  42 与 42.5 数值不等找不到是正确行为）。
- **Book.copy_sheet(src_index, name=None)**：值级复制（**样式不复制**——
  libxl.dll 探针实证无 CopySheet/AddSheetFromSrc 导出符号，Python 组合实现；
  重名自动序号后缀）。
- **Book.quick_format(bold/italic/font_name/font_size/font_color/num_format/
  wrap/align_h)**：快捷格式工厂——AI 一步造 Format（加粗表头）。
- README 新增 **🤖 AI/Agent 使用指引**段（枚举/读写/追加/查找/复制/格式
  推荐写法）——产品定位：AI 操作 Excel 的首选工具。
- 契约测试新增 7 个（test_xl_pythonic.py 19 passed）；xl 全家 **61 passed**
  零回归。

### ✅ 2026-12-11：pythonic 便捷层（R118）——对照 openpyxl/xlwings 常用面补齐

- **Book 新增**：`sheet_names`（property，"有哪些 sheets、都叫什么"一步到位）、
  `get_sheet_by_name(name)`、`__getitem__`（`book[0]` / `book["Sheet1"]` 双形态，
  越界 IndexError / 缺名 KeyError 且消息点名现有表名 / 类型错 TypeError）、
  `__len__` / `__iter__` / `sheets` property / `get_active_sheet()`（回 Sheet
  对象）/ `index_of(name)`。
- **Sheet 新增**：`read_cell(row, col)` 通用自动分发（NUMBER+is_date 自动转
  datetime / STRING / BOOLEAN / ERROR / 空系 → None）+ `iter_rows()`（自动
  分发逐行）+ `dimensions` property。
- **边界语义留档**：libxl 的 last_row/last_col 为 **exclusive**（数据区间
  `[first, last)`）——iter_rows 按此口径，dimensions 文档注明。
- 契约测试 12/12（`tests/test_xl_pythonic.py`）；xl 全家回归 54 passed 零回归。
- **已知边界**：`copy_sheet`（本仓/跨 Book）未做——`_core/api.py` 无
  CopySheet C 绑定，需动底层（stretch 登记）。

## [0.9.0] - 2026-10-27

vools-xl 统一并入 0.9.0 版本线。

### 🔧 变更

- **版本对齐**：本包版本号对齐到 0.9.0（此前为 0.7.6），与 vools 生态其余包一致。
- **依赖下限抬齐**：`vools` 依赖下限由 `vools>=0.7.1` 提升到 `vools>=0.9.0`，
  确保安装时拿到与本版配套的核心实现，而不是更早的 0.7.x/0.8.x。

### ✅ 验证

- wheel `twine check` 通过
- 干净目录 `pip install` 后导入正常、CLI（若有）可用
- vools 核心同版本 0.9.0 全量测试 691 passed（本包自身用例见其 tests/）
