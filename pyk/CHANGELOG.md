# Changelog — vools-pyk

本文件记录 `vools-pyk` 的变更。版本号遵循语义化版本。

> **统一版本线**：vools 生态（`vools` / `vools-bridges` / `vools-actus` /
> `vools-rhop` / `vools-rx` / `vools-dll32` / `vools-pyk` / `vools-xl`）
> 自 0.9.0 起**版本号对齐**，同一版本号代表互相兼容的一组。

## [0.9.1] - 2026-12-15

> 生态线补丁版（`VERSIONING.md`）。0.9.1 在 2026-11-30 已构建但**从未发布**
> （wheel 的 `Author-email` 仍为保留域 `maintainers@vools.invalid`，PyPI 会直接
> 400 拒收；2026-12-15 发版时重打并修正作者邮箱）。

### 新增（自 0.9.0 以来）

- **Quinn 22 个 API 并入**（py3.6 兼容、零新依赖）。
- **`json_udfs`** 融入并复用 `vools.spark.udf` 注册中心；`_SUBMODULES` 补注册
  `json_udfs` / `tb_meta` / `vkit`。
- **`tb_meta`** 四张表名常量配置化。
- **`vkit`** 日期函数改调 `vools.datetime`；`register_plain` 补 `decos_dir`。
- **`tprobe`** 表探针、**`pack_adapters`** Spark DF 适配（clip-api-dispatch T0.3.x）。

### 修复

- `ast.NamedExpr` 用 `getattr` 守卫，真正 py3.6 下 Quinn 测试可跑。
- 依赖声明对齐 p3 + 凭据分离（A7.5）。

### 验证

- 本仓 `pyk/` 源码与 11-30 wheel 逐文件比对：**无晚于 wheel 的源码变更**
  （仅 `pyproject.toml` 作者邮箱修正），故内容等价、只重打。
- 重打后 `Requires-Dist: vools>=0.9.0`、`Author-email:` 为合法域名（见 §6 实测）。

## [0.9.0] - 2026-10-27

vools-pyk 统一并入 0.9.0 版本线。

### 🔧 变更

- **版本对齐**：本包版本号对齐到 0.9.0（此前为 0.1.1），与 vools 生态其余包一致。
- **依赖下限抬齐**：`vools` 依赖下限由 `vools>=0.7.8` 提升到 `vools>=0.9.0`，
  确保安装时拿到与本版配套的核心实现，而不是更早的 0.7.x/0.8.x。

### ✅ 验证

- wheel `twine check` 通过
- 干净目录 `pip install` 后导入正常、CLI（若有）可用
- vools 核心同版本 0.9.0 全量测试 691 passed（本包自身用例见其 tests/）
