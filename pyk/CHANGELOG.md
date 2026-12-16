# Changelog — vools-pyk

本文件记录 `vools-pyk` 的变更。版本号遵循语义化版本。

> **统一版本线**：vools 生态（`vools` / `vools-bridges` / `vools-actus` /
> `vools-rhop` / `vools-rx` / `vools-dll32` / `vools-pyk` / `vools-xl`）
> 自 0.9.0 起**版本号对齐**，同一版本号代表互相兼容的一组。

## [0.9.1] - 2026-12-15

> 生态线补丁版（`VERSIONING.md`）。0.9.1 在 2026-11-30 已构建但**从未发布**
> （wheel 的 `Author-email` 仍为保留域 `maintainers@vools.invalid`，PyPI 会直接
> 400 拒收）。
>
> **订正（2026-12-16）**：本段此前写「2026-12-15 发版时重打并修正作者邮箱」，
> 与实测不符 —— 12-15 那次并未重打，`dist/vools_pyk-0.9.1-*.whl` 的 mtime 一直是
> 11-30，METADATA 里仍是 `.invalid`；PyPI 也始终只有 0.9.0。2026-12-16 才真正
> 重打（源码 vs 旧 wheel：18 个 `.py` 逐字节一致、仅 `pyproject.toml` 作者邮箱修正），
> 重打后 `twine check` 两件 PASSED。
> **2026-12-16 已发布**：`twine upload` 两件上传成功
> （`https://pypi.org/project/vools-pyk/0.9.1/`）；PyPI JSON 回读版本 0.9.1、
> `Author-email: Victor <victortop921129@gmail.com>`、wheel/tar.gz 两件
> sha256 与远端 MATCH（`7856a91016ef3937` / `6cd9d20c6522ea93`）。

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

- **2026-12-16 实测复验**（验收方独立重跑）：`pyk/vools/**/*.py` 18 个文件 vs
  `dist/vools_pyk-0.9.1-py3-none-any.whl` 内 18 个 `.py`，MD5 **逐一致**、
  `only wheel` / `only src` / `content diff` 三者**全空** ⇒ 内容等价。
- 重打后 METADATA 实读：`Version: 0.9.1` / `Requires-Python: >=3.6` /
  `Requires-Dist: vools>=0.9.0` / `Author-email: Victor <victortop921129@gmail.com>`
  （全文无 `.invalid`）；`twine check` 两件 PASSED。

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
