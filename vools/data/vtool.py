# -*- coding: utf-8 -*-
"""vools.data.vtool —— 本地表格文件只读查看器（Clip 真源 ``common/vtool.py`` core 落位）。

支持：.csv/.tsv（标准库）、.xlsx/.xlsm（openpyxl 优先，缺失时标准库 zipfile+ElementTree）、
.parquet（pyarrow 优先，缺失时 pandas，二者都没有则给安装提示）。

约定（与真源一致）：
- 第一行当表头；空表头补 colN，重名补 _2；
- 第三方依赖全部**函数内惰性导入**，import 本模块零第三方依赖；
- CLI（main/build_parser/run/渲染/过滤）不在 core 落位范围，不搬。
"""
import csv
import os
import re
import zipfile
import xml.etree.ElementTree as ET

__all__ = [
    "VToolError",
    "read_delimited", "read_xlsx", "read_parquet", "read_file", "compute_stats",
]

XLSX_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


class VToolError(Exception):
    """可预期的用户错误（文件不存在、缺依赖、参数不合法等）。"""


# ---------------------------------------------------------------- 通用工具

def _detect_encoding(path):
    with open(path, "rb") as f:
        raw = f.read(65536)
    if not raw:
        return "utf-8-sig"
    probe = raw[:-4] if len(raw) > 8 else raw
    for enc in ("utf-8-sig", "gb18030"):
        try:
            probe.decode(enc)
            return enc
        except UnicodeDecodeError:
            continue
    return "utf-8"


def _cell_text(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _to_float(s):
    t = str(s).strip().replace(",", "")
    if not t:
        return None
    try:
        return float(t)
    except ValueError:
        return None


def _normalize(headers, rows):
    """补空表头、去重表头、按表头宽度补齐行。"""
    headers = [str(h).strip() for h in headers]
    seen = {}
    fixed = []
    for i, h in enumerate(headers):
        h = h or ("col%d" % (i + 1))
        if h in seen:
            seen[h] += 1
            h = "%s_%d" % (h, seen[h])
        else:
            seen[h] = 1
        fixed.append(h)
    width = len(fixed)
    for r in rows:
        width = max(width, len(r))
    if width > len(fixed):
        fixed += ["col%d" % (i + 1) for i in range(len(fixed), width)]
    out = []
    for r in rows:
        r = ["" if c is None else str(c).strip() for c in r]
        out.append(r + [""] * (width - len(r)))
    return fixed, out


# ---------------------------------------------------------------- 读取器

def read_delimited(path):
    ext = os.path.splitext(path)[1].lower()
    enc = _detect_encoding(path)
    if ext == ".tsv":
        delim = "\t"
    else:
        with open(path, "r", encoding=enc, errors="replace", newline="") as f:
            sample = f.readline()
        counts = dict((d, sample.count(d)) for d in (",", ";", "\t", "|"))
        best = max(counts, key=counts.get)
        delim = best if counts[best] > 0 else ","
    with open(path, "r", encoding=enc, errors="replace", newline="") as f:
        reader = csv.reader(f, delimiter=delim)
        raw = [r for r in reader if any((c or "").strip() for c in r)]
    if not raw:
        return {"fmt": ext.lstrip("."), "engine": "标准库 csv", "sheets": None,
                "sheet": None, "headers": [], "rows": [], "notes": ["文件为空"]}
    headers, rows = _normalize(raw[0], raw[1:])
    notes = ["编码 %s，分隔符 %r" % (enc, delim)]
    return {"fmt": ext.lstrip("."), "engine": "标准库 csv", "sheets": None,
            "sheet": None, "headers": headers, "rows": rows, "notes": notes}


def _resolve_sheet(sheets, want):
    if not sheets:
        raise VToolError("工作簿里没有 sheet")
    if want is None:
        return 0
    w = str(want).strip()
    if w in sheets:
        return sheets.index(w)
    if w.isdigit():
        i = int(w) - 1
        if 0 <= i < len(sheets):
            return i
    raise VToolError("找不到 sheet %r；可用: %s" % (want, ", ".join(sheets)))


def _xlsx_openpyxl(path, want):
    try:
        import openpyxl
    except ImportError:
        return None
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        sheets = list(wb.sheetnames)
        idx = _resolve_sheet(sheets, want)
        ws = wb[sheets[idx]]
        raw = []
        for row in ws.iter_rows(values_only=True):
            cells = [_cell_text(v) for v in row]
            while cells and cells[-1] == "":
                cells.pop()
            if cells:
                raw.append(cells)
    finally:
        wb.close()
    if not raw:
        return {"fmt": "xlsx", "engine": "openpyxl", "sheets": sheets,
                "sheet": sheets[idx], "headers": [], "rows": [], "notes": ["sheet 为空"]}
    headers, rows = _normalize(raw[0], raw[1:])
    return {"fmt": "xlsx", "engine": "openpyxl", "sheets": sheets,
            "sheet": sheets[idx], "headers": headers, "rows": rows, "notes": []}


def _col_index(ref):
    m = re.match(r"([A-Za-z]+)", ref or "")
    n = 0
    for ch in (m.group(1).upper() if m else ""):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _xlsx_stdlib(path, want):
    """标准库解析 xlsx：只取单元格值，日期会显示成 Excel 序列号。"""
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall(XLSX_NS + "si"):
                shared.append("".join(t.text or "" for t in si.iter(XLSX_NS + "t")))

        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            rr = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            for r in rr:
                rels[r.get("Id")] = r.get("Target") or ""
        sheets, targets = [], []
        node = wb.find(XLSX_NS + "sheets")
        if node is None:
            raise VToolError("xlsx 结构异常：workbook.xml 里没有 <sheets>")
        for s in node:
            tgt = (rels.get(s.get(REL_NS + "id"), "") or "").lstrip("/")
            if tgt and not tgt.startswith("xl/"):
                tgt = "xl/" + tgt
            sheets.append(s.get("name"))
            targets.append(tgt)

        idx = _resolve_sheet(sheets, want)
        if targets[idx] not in names:
            raise VToolError("sheet %r 的数据文件缺失（%s）" % (sheets[idx], targets[idx]))
        root = ET.fromstring(z.read(targets[idx]))

        raw_maps = []
        width = 0
        for row in root.iter(XLSX_NS + "row"):
            vals = {}
            for c in row.findall(XLSX_NS + "c"):
                i = _col_index(c.get("r"))
                t = c.get("t")
                v = c.find(XLSX_NS + "v")
                if t == "s" and v is not None:
                    try:
                        s = shared[int(v.text)]
                    except (ValueError, IndexError, TypeError):
                        s = v.text or ""
                elif t == "inlineStr":
                    s = "".join(x.text or "" for x in c.iter(XLSX_NS + "t"))
                elif t == "b" and v is not None:
                    s = "TRUE" if (v.text or "").strip() == "1" else "FALSE"
                else:
                    s = v.text if v is not None else ""
                vals[i] = s
                width = max(width, i + 1)
            if vals:
                raw_maps.append(vals)
    raw = [[m.get(i, "") for i in range(width)] for m in raw_maps]
    if not raw:
        return {"fmt": "xlsx", "engine": "标准库 zip+xml", "sheets": sheets,
                "sheet": sheets[idx], "headers": [], "rows": [], "notes": ["sheet 为空"]}
    headers, rows = _normalize(raw[0], raw[1:])
    notes = ["未装 openpyxl，走标准库解析：日期单元格显示为 Excel 序列号",
             "安装：python -m pip install openpyxl"]
    return {"fmt": "xlsx", "engine": "标准库 zip+xml", "sheets": sheets,
            "sheet": sheets[idx], "headers": headers, "rows": rows, "notes": notes}


def read_xlsx(path, want):
    got, openpyxl_err = None, None
    try:
        got = _xlsx_openpyxl(path, want)
    except VToolError:
        raise
    except Exception as e:
        openpyxl_err = e
    if got is not None:
        return got
    # 这里可能是没装 openpyxl，也可能是 openpyxl 解析失败；先试标准库
    try:
        return _xlsx_stdlib(path, want)
    except VToolError:
        raise
    except Exception as e2:
        hint = ""
        if openpyxl_err is not None:
            hint = "（openpyxl 错误：%s: %s）" % (type(openpyxl_err).__name__, openpyxl_err)
        raise VToolError("xlsx 读取失败：%s: %s%s\n安装 openpyxl 可提升兼容性："
                         "python -m pip install openpyxl" % (type(e2).__name__, e2, hint))


def read_parquet(path):
    try:
        import pyarrow.parquet as pq
    except ImportError:
        pq = None
    if pq is not None:
        tbl = pq.read_table(path)
        headers = list(tbl.column_names)
        rows = [[_cell_text(rec.get(h)) for h in headers] for rec in tbl.to_pylist()]
        return {"fmt": "parquet", "engine": "pyarrow", "sheets": None, "sheet": None,
                "headers": headers, "rows": rows, "notes": []}

    try:
        import pandas as pd
    except ImportError:
        raise VToolError("parquet 需要 pyarrow：python -m pip install pyarrow")
    try:
        df = pd.read_parquet(path)
    except Exception as e:
        raise VToolError("parquet 读取失败，需要 pyarrow（推荐）或 fastparquet：\n"
                         "  python -m pip install pyarrow\n"
                         "原始错误：%s: %s" % (type(e).__name__, e))
    headers = [str(c) for c in df.columns]
    rows = [[_cell_text(v) for v in rec] for rec in df.itertuples(index=False, name=None)]
    return {"fmt": "parquet", "engine": "pandas", "sheets": None, "sheet": None,
            "headers": headers, "rows": rows, "notes": []}


def read_file(path, sheet=None):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".tsv"):
        return read_delimited(path)
    if ext in (".xlsx", ".xlsm"):
        return read_xlsx(path, sheet)
    if ext == ".parquet":
        return read_parquet(path)
    raise VToolError("不支持的文件格式 %r（当前支持 .csv/.tsv/.xlsx/.xlsm/.parquet，"
                     "可按需扩展）" % (ext or os.path.basename(path)))


# ---------------------------------------------------------------- 过滤 / 统计

def compute_stats(headers, rows):
    stats = []
    for i, h in enumerate(headers):
        values = [str(r[i]).strip() for r in rows if i < len(r) and str(r[i]).strip() != ""]
        nums = [_to_float(v) for v in values]
        numeric = bool(values) and all(n is not None for n in nums)
        item = {"col": h, "non_null": len(values), "unique": len(set(values)),
                "type": "numeric" if numeric else "text"}
        if numeric:
            item["min"] = min(nums)
            item["max"] = max(nums)
            item["mean"] = sum(nums) / len(nums)
        stats.append(item)
    return stats
