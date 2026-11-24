# -*- coding: utf-8 -*-
"""vools.data.pack — 任意 bytes/文件 -> CSV (xh, content) 行打包协议。

协议核心逻辑直接搬迁自 Clip 真源 D:/work/Clip/Jump/p0/compress_table.py
（2026-11-24 W1 工具链升级，计划 §3-W1；主签名对齐真源见 §8.1-E2 勘误），
三种协议形态与旧包 100% 兼容：

协议（单文件）::
    文件/bytes -> 压缩(algo) -> base64 -> 每 N 字符一行
    xh = 0   : meta 行，k=v 用 ; 分隔（ALGO/ENC/N/ORIG/ORIG_SIZE/COMP_SIZE/ROWS，
               可带 TASK/DS/TS/NOTE/PART）
    xh >= 1  : 数据行，xh 连续 1..ROWS

协议（多文件链式）::
    xh = 0        : 根 meta，多出 FILES=n;NEXTH=<首个文件 meta 行号>;OVERSIZE=0|1
    xh = k        : 文件 meta，"META|ALGO=..;ORIG=..;ORIG_SIZE=..;COMP_SIZE=..;ROWS=r;SHA=<12hex>;NEXTH=<下个>"
    xh = k+1..k+r : 该文件的 base64 切片

协议（大文件分片，2026-11-07）::
    每片一个独立包：xh=0 根 meta 带 SPLIT=i/n;FILESET_ID;SPLIT_TOTAL;SPLIT_INDEX;
    PART_OFFSET;PART_SIZE;B64_SIZE;ALGO;ENC;N;ORIG;ORIG_SIZE;COMP_SIZE;ROWS;SHA，
    xh=1..r 为该片 base64 切片（按 4 字符边界切，拼回即完整 base64）。

本模块剥离了真源的 PG 落表（ensure_table/write_table/mark_sent/connect 等）与
spark 适配（_has_spark/_to_dataframe）；PG/spark 适配按计划归 vools-pyk。

复用说明（计划 §3-W1「复用 vools.encoding」）：
    - 解压方向复用 vools.encoding.decompress（gzip/lzma，缺失时回退标准库）；
    - base64 复用 vools.encoding.b64encode（缺失时回退标准库）；
    - 压缩方向保持与真源逐字节一致的 stdlib 调用（gzip compresslevel=9 /
      lzma preset=9 / zip / bz2）：A1.3 硬断言要求与旧包 meta 逐字段一致
      （含 COMP_SIZE/ROWS），vools.encoding 的 lzma 走默认 preset（非 9）、
      gzip 可能走 Nim bridge，输出字节不保证与真源一致，故压缩方向不改走
      vools.encoding。解压方向对任意合法压缩流均兼容，不受此影响。

Python 3.6 兼容：不用 f-string、不用 walrus（A1.5）。
"""
import base64
import bz2
import csv as _csv
import gzip
import hashlib
import io
import lzma
import math
import os
import re
import time
import zipfile
from urllib.parse import quote, unquote

# vools.encoding 复用（见模块 docstring 的取舍说明）；py3.6 上 vools.encoding
# 自身含 f-string 可能 SyntaxError，故捕获 Exception 回退标准库。
try:
    from vools.encoding import b64encode as _ve_b64encode
    from vools.encoding import decompress as _ve_decompress
except Exception:                                       # noqa: BLE001
    _ve_b64encode = None
    _ve_decompress = None

__all__ = [
    "ALGO_DEFAULT", "N_DEFAULT", "MAX_BYTES_DEFAULT",
    "Batch",
    "pack_bytes", "pack_file", "pack_text", "pack_files",
    "rows_to_csv_text", "unpack_rows", "unpack_to_file",
    "read_meta", "iter_meta_of",
]

# 预估压缩率（compressed / original），与真源一致
_RATIO = {
    "zip": 0.60,
    "gzip": 0.60,
    "bz2": 0.50,
    "lzma": 0.50,
}

# 固定容器头尾开销（字节），与真源一致
_HEAD_OVERHEAD = 512

# 纯 Python 打包默认参数（真源旧 compress_pack 默认值，保持不变）
ALGO_DEFAULT = "lzma"
N_DEFAULT = 1024
MAX_BYTES_DEFAULT = 8 * 1024 * 1024

_FILE_META_PREFIX = "META|"
_ROW_OVERHEAD = 4       # 每行 CSV 的 xh 位数 + 逗号 + 换行，容量估算时保守计入


class Batch(list):
    """一个打包批次。结构等同 [(xh, content), ...]，额外携带 oversize / files / total_bytes。

    oversize=True 表示这批里有一个文件本身超过 max_b64_bytes（不截断，整份塞进本批）。
    与真源 Batch 结构一致（不含分片字段——分片协议本模块只做解包侧）。
    """

    def __init__(self, rows, oversize=False, files=None, total_bytes=0):
        list.__init__(self, rows)
        self.oversize = oversize
        self.files = files or []
        self.total_bytes = total_bytes


# ==================== 压缩 / 解压 ====================

def _compress_bytes(raw, algo, base_name):
    """按 algo 压缩；与真源逐字节一致的 stdlib 调用（zip 的 py<3.7 兼容分支）。"""
    if algo == "zip":
        buf = io.BytesIO()
        try:
            with zipfile.ZipFile(
                buf, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
            ) as zf:
                zf.writestr(base_name, raw)
            return buf.getvalue()
        except TypeError:
            buf = io.BytesIO()
            with zipfile.ZipFile(
                buf, mode="w", compression=zipfile.ZIP_DEFLATED
            ) as zf:
                zf.writestr(base_name, raw)
            return buf.getvalue()
    if algo == "gzip":
        try:
            return gzip.compress(raw, compresslevel=9)
        except TypeError:
            return gzip.compress(raw)
    if algo == "bz2":
        try:
            return bz2.compress(raw, compresslevel=9)
        except TypeError:
            return bz2.compress(raw)
    return lzma.compress(raw, preset=9)


def _decompress_bytes(algo, compressed):
    """按 algo 解压；gzip/lzma 复用 vools.encoding.decompress（缺失回退标准库）；
    异常统一包成 RuntimeError（与真源 restore 的报错语义一致）。"""
    algo = (algo or "lzma").lower()
    try:
        if algo == "zip":
            with zipfile.ZipFile(io.BytesIO(compressed)) as zf:
                names = [n for n in zf.namelist() if not n.endswith("/")]
                if len(names) != 1:
                    raise ValueError(
                        "zip should contain exactly 1 file, got %s" % names
                    )
                return zf.read(names[0])
        if algo == "gzip" and _ve_decompress is not None:
            return _ve_decompress(compressed, method="gzip")
        if algo == "lzma" and _ve_decompress is not None:
            return _ve_decompress(compressed, method="lzma")
        if algo == "gzip":
            return gzip.decompress(compressed)
        if algo == "lzma":
            return lzma.decompress(compressed)
        if algo == "bz2":
            return bz2.decompress(compressed)
        raise ValueError("Unsupported algo: %s" % algo)
    except Exception as e:
        raise RuntimeError("decompress failed (%s): %s" % (algo, e))


def _decode_slices(slices):
    """把 base64 切片拼回压缩字节；兼容 SMTP 网关的 QP 软换行（与真源 restore 一致）。"""
    raw = "".join(slices)
    raw = raw.replace("=\r\n", "").replace("=\n", "").replace("=\r", "")
    b64 = "".join(raw.split())
    try:
        return base64.b64decode(b64, validate=True)
    except Exception:
        core = re.sub(r"[^A-Za-z0-9+/]", "", b64)
        try:
            return base64.b64decode(core + "=" * ((-len(core)) % 4))
        except Exception as e:
            raise ValueError("base64 decode failed: %s" % e)


def _b64_str(data):
    """压缩字节 -> base64 文本；复用 vools.encoding.b64encode（缺失回退标准库）。"""
    if _ve_b64encode is not None:
        return _ve_b64encode(data)
    return base64.b64encode(data).decode("ascii")


# ==================== meta 解析 / 清洗 ====================

def _parse_kv(s):
    """'k1=v1;k2=v2' -> dict。"""
    d = {}
    for kv in str(s).split(";"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            d[k.strip()] = v.strip()
    return d


def read_meta(s):
    """meta 行 'k1=v1;k2=v2;...' -> dict（公开名，与真源一致）。"""
    return _parse_kv(s)


def iter_meta_of(rows):
    """从 [(xh, content), ...] 里取出 xh=0 的 meta dict（多个包时合并）。"""
    packets = rows if _is_packet_list(rows) else [rows]
    root = {}
    for p in packets:
        for row in p:
            try:
                xh = int(str(row[0]).strip())
            except ValueError:
                continue
            if xh == 0:
                root.update(_parse_kv(row[1]))
    return root


def _clean(v):
    """meta 值里不能有 , 和 ;（CSV / k=v 解析会吃掉）。"""
    return str(v).replace(",", "_").replace(";", "_").replace("\n", " ").strip()


def _quote(name):
    return quote(str(name or ""), safe="")


def _unquote(name):
    return unquote(str(name or ""))


def _safe_name(name):
    """只保留文件名本身，挡住 ../ 之类的路径穿越。"""
    name = str(name or "").replace("\\", "/")
    name = os.path.basename(name).strip().strip(".")
    return name or "restored.bin"


def _write_out(out_dir, name, data):
    if out_dir:
        try:
            os.makedirs(out_dir, exist_ok=True)
        except TypeError:                       # python 3.4- 兜底
            if not os.path.isdir(out_dir):
                os.makedirs(out_dir)
    target = os.path.join(out_dir, name) if out_dir else name
    with open(target, "wb") as f:
        f.write(data)
    return target


def _verify_sha(meta, data):
    want = (meta.get("SHA") or "").strip().lower()
    if not want:
        return
    got = hashlib.sha256(data).hexdigest()[:12]
    if got != want:
        raise ValueError("sha mismatch: expect %s, got %s" % (want, got))


# ==================== 打包（协议生产侧） ====================

def _prepare_file(path, N, algo):
    """读文件 -> 压缩 -> base64 -> 切片，顺带算出链式 meta 的固定前缀和估算体积。"""
    name = os.path.basename(path) or "data.bin"
    with open(path, "rb") as f:
        raw = f.read()
    compressed = _compress_bytes(raw, algo, name)
    b64 = _b64_str(compressed)
    chunks = [b64[i:i + N] for i in range(0, len(b64), N)]
    sha = hashlib.sha256(raw).hexdigest()[:12]
    prefix = "ALGO=%s;ORIG=%s;ORIG_SIZE=%d;COMP_SIZE=%d;ROWS=%d;SHA=%s" % (
        algo, quote(name, safe=""), len(raw), len(compressed), len(chunks), sha
    )
    cost = len(prefix) + 16 + len(b64) + len(chunks) * _ROW_OVERHEAD
    return {
        "path": path,
        "name": name,
        "algo": algo,
        "orig_size": len(raw),
        "comp_size": len(compressed),
        "b64": b64,
        "b64_bytes": len(b64),
        "chunks": chunks,
        "rows": len(chunks),
        "sha": sha,
        "prefix": prefix,
        "cost": cost,
    }


def _build_batch(entries, N, oversize=False, task="", ds="", note="", part=""):
    """把若干文件条目按链式协议拼成一个批次 [(xh, content)]（与真源 _build_batch 一致）。"""
    rows = []
    files = []
    pos = 1
    last = len(entries) - 1
    for i, e in enumerate(entries):
        nxt = 0 if i == last else pos + 1 + e["rows"]
        rows.append((pos, "%s%s;NEXTH=%d" % (_FILE_META_PREFIX, e["prefix"], nxt)))
        for k, c in enumerate(e["chunks"]):
            rows.append((pos + 1 + k, c))
        pos = pos + 1 + e["rows"]
        files.append({
            "name": e["name"],
            "orig_size": e["orig_size"],
            "comp_size": e["comp_size"],
            "b64_bytes": e["b64_bytes"],
            "rows": e["rows"],
            "sha": e["sha"],
        })

    meta = [
        "FILES=%d" % len(entries),
        "NEXTH=1",
        "TS=%s" % time.strftime("%Y%m%d%H%M%S"),
        "ENC=base64",
        "N=%d" % N,
        "ALGO=%s" % entries[0]["algo"],
        "OVERSIZE=%d" % (1 if oversize else 0),
    ]
    if task:
        meta.append("TASK=" + _clean(task))
    if ds:
        meta.append("DS=" + _clean(ds))
    if note:
        meta.append("NOTE=" + _clean(note))
    if part:
        meta.append("PART=" + _clean(part))
    rows.insert(0, (0, ";".join(meta)))
    return Batch(
        rows,
        oversize=oversize,
        files=files,
        total_bytes=sum(e["b64_bytes"] for e in entries),
    )


def pack_bytes(raw, name, task="", ds="", note="", part="1/1",
               n=N_DEFAULT, max_bytes=MAX_BYTES_DEFAULT, algo=ALGO_DEFAULT,
               raises=True):
    """二进制 -> [(xh, content)]；meta 行在 xh=0。超限抛 ValueError（raises=False 返回 None）。

    主签名对齐真源 p0/compress_table.pack_bytes（§8.1-E2 勘误）。
    """
    algo = (algo or ALGO_DEFAULT).lower()
    if algo not in _RATIO:
        raise ValueError("Unsupported algo: %s, choose from %s" % (algo, list(_RATIO)))
    base_name = os.path.basename(name) or "data.bin"
    compressed = _compress_bytes(raw, algo, base_name)
    if len(compressed) > max_bytes:
        msg = "compressed %d B > max_bytes %d B" % (len(compressed), max_bytes)
        if raises:
            raise ValueError(msg)
        return None
    b64 = _b64_str(compressed)
    chunks = [b64[i:i + n] for i in range(0, len(b64), n)]
    meta = ";".join([
        "ALGO=%s" % algo,
        "ENC=base64",
        "N=%s" % n,
        "ORIG=%s" % _quote(base_name),
        "ORIG_SIZE=%d" % len(raw),
        "COMP_SIZE=%d" % len(compressed),
        "ROWS=%d" % len(chunks),
    ])
    extra = []
    if task:
        extra.append("TASK=" + _clean(task))
    if ds:
        extra.append("DS=" + _clean(ds))
    extra.append("TS=" + time.strftime("%Y%m%d%H%M%S"))
    if note:
        extra.append("NOTE=" + _clean(note))
    if part:
        extra.append("PART=" + _clean(part))
    rows = [(0, meta + ";" + ";".join(extra))]
    rows.extend([(i + 1, c) for i, c in enumerate(chunks)])
    return rows


def pack_file(path, **kw):
    """文件 -> [(xh, content)]（纯 Python，不需要 pyspark）。"""
    with open(path, "rb") as f:
        raw = f.read()
    kw.setdefault("name", os.path.basename(path))
    return pack_bytes(raw, **kw)


def pack_text(text, name, encoding="utf-8-sig", **kw):
    """文本（如 CSV）直接打包，省一次落盘。"""
    if not isinstance(text, bytes):
        text = text.encode(encoding)
    kw.setdefault("name", name)
    return pack_bytes(text, **kw)


def pack_files(files, n=N_DEFAULT, max_b64_bytes=MAX_BYTES_DEFAULT,
               algo=ALGO_DEFAULT, task="", ds="", note="", raises=False):
    """多文件 -> [Batch, ...]（链式协议），按 max_b64_bytes 自动分批，每批根 meta 补 PART=i/total。

    单文件就超限时：raises=True 抛 ValueError；否则不截断、单独成一批并标记
    batch.oversize=True（与真源 compress_many(不拆片) + pack_files 组合语义一致）。
    分片协议的生产侧（compress_split/_build_split_batches）按计划留真源/pyk，
    本模块只做分片协议的解包侧（unpack_rows 支持收齐分片拼回）。
    """
    if n <= 0:
        raise ValueError("N must be a positive integer")
    if max_b64_bytes <= 0:
        raise ValueError("max_b64_bytes must be a positive integer (bytes)")
    algo = (algo or ALGO_DEFAULT).lower()
    if algo not in _RATIO:
        raise ValueError("Unsupported algo: %s, choose from %s" % (algo, list(_RATIO)))

    if isinstance(files, str):
        files = [files]
    paths = [os.fspath(p) for p in files]
    if not paths:
        raise ValueError("files is empty")

    entries = []
    for path in paths:
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        entries.append(_prepare_file(path, n, algo))

    batches = []
    cur = []
    cur_bytes = 0
    for e in entries:
        if e["cost"] > max_b64_bytes:
            if raises:
                raise ValueError(
                    "file %s alone needs %d B base64 > max_b64_bytes %d B"
                    % (e["name"], e["cost"], max_b64_bytes)
                )
            if cur:
                batches.append(_build_batch(cur, n, False, task, ds, note))
                cur = []
                cur_bytes = 0
            batches.append(_build_batch([e], n, True, task, ds, note))
            continue
        if cur and cur_bytes + e["cost"] > max_b64_bytes:
            batches.append(_build_batch(cur, n, False, task, ds, note))
            cur = []
            cur_bytes = 0
        cur.append(e)
        cur_bytes += e["cost"]
    if cur:
        batches.append(_build_batch(cur, n, False, task, ds, note))

    total = len(batches)
    out = []
    for i, b in enumerate(batches):
        part = "%d/%d" % (i + 1, total)
        rows = [
            (xh, (c + ";PART=" + part) if xh == 0 else c) for xh, c in b
        ]
        out.append(Batch(rows, oversize=b.oversize, files=b.files,
                         total_bytes=b.total_bytes))
    return out


# ==================== 薄封装：CSV 文本 / 解包 ====================

def _is_packet_list(rows):
    """rows 是 [(xh, content), ...]（扁平包）还是 [packet, ...]（多包，如分片收齐）。

    扁包元素是 (xh, content) 二元组（首元素是 int）；多包列表的首元素本身是
    列表/元组（Batch 或 [(xh, content), ...]）。空列表按扁包处理（报错路径统一）。
    """
    if not rows:
        return False
    first = rows[0]
    return (isinstance(first, (list, tuple)) and len(first) >= 1
            and isinstance(first[0], (list, tuple)))


def _as_packets(rows):
    return rows if _is_packet_list(rows) else [rows]


def rows_to_csv_text(rows, header=True):
    """[(xh, content), ...]（或多包列表）-> CSV 文本（首行 'xh,content' 表头）。

    产出可直接被真源 compress_table.iter_xh_rows / unpack_files / restore 消费。
    """
    buf = io.StringIO()
    writer = _csv.writer(buf, lineterminator="\n")
    if header:
        writer.writerow(["xh", "content"])
    for p in _as_packets(rows):
        for row in p:
            writer.writerow([row[0], row[1]])
    return buf.getvalue()


def _parse_packet(rows):
    """一个包 -> (root_meta_dict, {xh: content})；缺 xh=0 直接抛。"""
    root = {}
    data = {}
    found_meta = False
    for row in rows:
        try:
            xh = int(str(row[0]).strip())
        except (ValueError, TypeError):
            continue                        # header 行 / 脏行跳过
        if xh == 0:
            root.update(_parse_kv(row[1]))
            found_meta = True
        else:
            data[xh] = row[1]
    if not found_meta:
        raise ValueError("不是 [xh,content] 结构：缺少 xh=0 的 meta 行")
    return root, data


def _restore_single(root, data, verify_sha):
    """旧单文件格式（根 meta 无 FILES/SPLIT）-> 原始 bytes。"""
    if not data:
        raise ValueError("没有数据行（xh>=1）")
    keys = sorted(data)
    expect = list(range(1, len(keys) + 1))
    if keys != expect:
        raise ValueError(
            "xh not continuous: expected 1..%d, got head=%s, tail=%s"
            % (len(keys), keys[:10], keys[-10:])
        )
    algo = (root.get("ALGO") or "lzma").lower()
    out = _decompress_bytes(algo, _decode_slices([data[k] for k in keys]))
    if verify_sha:
        _verify_sha(root, out)
    return out


def _restore_chain(root, data, verify_sha):
    """多文件链式协议（FILES=n）-> {name: bytes}（沿 NEXTH 逐文件解出）。"""
    try:
        files_n = int(root.get("FILES") or 0)
        cur = int(root.get("NEXTH") or 0)
    except ValueError:
        raise ValueError("bad FILES/NEXTH in root meta: FILES=%s NEXTH=%s"
                         % (root.get("FILES"), root.get("NEXTH")))
    if files_n <= 0:
        raise ValueError("FILES=%d in root meta" % files_n)
    if cur <= 0:
        raise ValueError("FILES=%d but NEXTH=%d" % (files_n, cur))

    out = {}
    visited = set()
    while cur:
        if cur in visited:
            raise ValueError("NEXTH loop at xh=%d" % cur)
        visited.add(cur)
        if cur not in data:
            raise ValueError("file meta row xh=%d missing" % cur)
        head = str(data[cur]).lstrip()
        if not head.startswith(_FILE_META_PREFIX):
            raise ValueError("xh=%d is not a META| row" % cur)
        meta = _parse_kv(head[len(_FILE_META_PREFIX):])
        try:
            nrows = int(meta.get("ROWS") or 0)
        except ValueError:
            raise ValueError("bad ROWS=%s" % meta.get("ROWS"))
        missing = [cur + i for i in range(1, nrows + 1) if (cur + i) not in data]
        if missing:
            raise ValueError("missing %d data row(s), first xh=%d"
                             % (len(missing), missing[0]))
        name = _safe_name(_unquote(meta.get("ORIG", "") or ""))
        algo = (meta.get("ALGO") or "lzma").lower()
        blob = _decompress_bytes(algo, _decode_slices(
            [data[cur + i] for i in range(1, nrows + 1)]))
        if verify_sha:
            _verify_sha(meta, blob)
        key = name
        seq = 2
        while key in out:                   # 重名不互相覆盖
            key = "%s#%d" % (name, seq)
            seq += 1
        out[key] = blob
        try:
            cur = int(meta.get("NEXTH") or 0)
        except ValueError:
            raise ValueError("bad NEXTH=%s" % meta.get("NEXTH"))
    return out


def _split_of(root):
    """从根 meta 取 (index, total)；取不到返回 (0, 0)。"""
    idx = total = 0
    sp = (root.get("SPLIT") or "").strip()
    if "/" in sp:
        a, b = sp.split("/", 1)
        try:
            idx, total = int(a), int(b)
        except ValueError:
            return 0, 0
    return idx, total


def _split_rows_text(root, data):
    """一个分片的 base64 文本（校验 xh 连续，缺行直接抛）。"""
    try:
        nrows = int(root.get("ROWS") or 0)
    except ValueError:
        nrows = 0
    missing = [i for i in range(1, nrows + 1) if i not in data]
    if missing:
        raise ValueError("分片 %s/%s 缺 %d 行（首个 xh=%d）"
                         % (root.get("SPLIT_INDEX") or root.get("SPLIT"),
                            root.get("SPLIT_TOTAL"), len(missing), missing[0]))
    return "".join(data[i] for i in range(1, nrows + 1))


def _assemble_split(pkts, verify_sha):
    """同一 FILESET_ID 的若干分片 -> 拼回原始 bytes（缺片/重复冲突明确报错）。

    pkts: [(root_meta, data_dict), ...]，与真源 _assemble_split 逻辑一致。
    """
    first = None
    total = 0
    for root, data in pkts:
        t = _split_of(root)[1]
        if t > 0:
            first, total = root, t
            break
    fid = ((first or pkts[0][0]).get("FILESET_ID") or "").strip()
    name = _safe_name(_unquote((first or pkts[0][0]).get("ORIG") or ""))
    if first is None or total <= 0:
        raise ValueError("FILESET_ID=%s 分片总数非法（SPLIT=%s）"
                         % (fid, pkts[0][0].get("SPLIT")))

    for root, data in pkts:
        t = _split_of(root)[1]
        if t != total:
            raise ValueError("FILESET_ID=%s 分片总数不一致：%d vs %d"
                             % (fid, t, total))

    by_index = {}
    for root, data in pkts:
        i = _split_of(root)[0]
        if i < 1 or i > total:
            raise ValueError("FILESET_ID=%s 非法分片序号 %d/%d" % (fid, i, total))
        if i in by_index:
            old = _split_rows_text(by_index[i][0], by_index[i][1])
            new = _split_rows_text(root, data)
            if old != new:
                raise ValueError("FILESET_ID=%s 分片 %d 重复且内容不一致" % (fid, i))
            continue
        by_index[i] = (root, data)

    missing = [i for i in range(1, total + 1) if i not in by_index]
    if missing:
        raise ValueError("缺片 %s/%d（已收 %d 片）"
                         % (",".join(str(i) for i in missing), total, len(by_index)))

    try:
        b64_size = int(first.get("B64_SIZE") or 0)
    except ValueError:
        b64_size = 0
    algo = (first.get("ALGO") or "lzma").lower()

    segs = []
    offset = 0
    for i in range(1, total + 1):
        root, data = by_index[i]
        try:
            off = int(root.get("PART_OFFSET") or 0)
            size = int(root.get("PART_SIZE") or 0)
        except ValueError:
            raise ValueError("FILESET_ID=%s 分片 %d 的 PART_OFFSET/PART_SIZE 非法"
                             % (fid, i))
        text = _split_rows_text(root, data)
        if len(text) != size:
            raise ValueError("FILESET_ID=%s 分片 %d 长度不符：meta=%d 实际=%d"
                             % (fid, i, size, len(text)))
        if off != offset:
            raise ValueError("FILESET_ID=%s 分片 %d 偏移不连续：期望 %d，meta=%d"
                             % (fid, i, offset, off))
        segs.append(text)
        offset += size

    b64 = "".join(segs)
    if b64_size and b64_size != len(b64):
        raise ValueError("FILESET_ID=%s 拼回长度不符：meta=%d 实际=%d"
                         % (fid, b64_size, len(b64)))

    out = _decompress_bytes(algo, _decode_slices([b64]))
    if verify_sha:
        _verify_sha(first, out)
    return out


def unpack_rows(rows, verify_sha=True):
    """把打包行还原成原始数据。

    Args:
        rows       : [(xh, content), ...] 单包；或 [packet, ...] 多包
                     （分片协议收齐后传入；packet 是 [(xh, content), ...]）。
        verify_sha : 有 SHA 字段时是否校验（sha256 前 12 位）。

    Returns:
        单文件 / 分片协议 -> bytes；
        多文件链式协议（FILES=n）-> {name: bytes}。

    失败一律抛异常（ValueError / RuntimeError），与真源 restore 语义一致。
    """
    packets = _as_packets(rows)
    parsed = [_parse_packet(p) for p in packets]
    split_pkts = [(r, d) for (r, d) in parsed
                  if "SPLIT" in r or "FILESET_ID" in r]
    if split_pkts:
        return _assemble_split(split_pkts, verify_sha)
    if len(parsed) != 1:
        raise ValueError(
            "收到 %d 个非分片包；多包请逐包调用 unpack_rows" % len(parsed))
    root, data = parsed[0]
    if "FILES" in root:
        return _restore_chain(root, data, verify_sha)
    return _restore_single(root, data, verify_sha)


def unpack_to_file(rows, target, verify_sha=True):
    """unpack_rows 的落盘版。

    单文件 / 分片协议：target 为文件路径，返回 target；
    链式多文件协议：target 为目录（不存在自动创建），每个文件写入
    <target>/<name>，返回落盘路径列表。
    """
    data = unpack_rows(rows, verify_sha=verify_sha)
    if isinstance(data, dict):
        written = []
        for name, blob in sorted(data.items()):
            written.append(_write_out(target, name, blob))
        return written
    d = os.path.dirname(os.path.abspath(target))
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with open(target, "wb") as f:
        f.write(data)
    return target
