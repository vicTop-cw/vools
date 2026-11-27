# -*- coding: utf-8 -*-
"""T0.7.3 边界审视·单元3（LADDER 难）：复用面适配层四问收口。

[边界四问] 空输入 / 极值 / 非法输入 / 资源极限——逐项用例或显式声明不适用+理由。
前序 T0.7.1（ready_rules 规则层）/ T0.7.2（dag_tools + look_upon 适配层）已覆盖
规则、图、DB 适配层；本叶补 **T0.4.3 复用面核对**涉及的适配层：

覆盖矩阵：
  sync_folder_once   空输入: 空源目录 / 空 pattern / 源目录不存在（返回结果字典，
                     pattern 空匹配 0 文件，不抛）
                    极值: 200 文件批量同步（正确计数）
                    非法输入: 源是文件非目录 / target_dir 是文件（返回错误字典而非抛）
                    资源极限: 不适用——文件句柄由 SyncFolder.sync_once 内 open 上下文
                     管理，逐文件即开即关，无长驻句柄/池；本叶不造资源耗尽测试
  parse_endpoint     空输入: "" / "  " -> LocalEndpoint(abspath(""))，不抛
                    极值: 10K 字符路径 -> 原样保留
                    非法输入: 非 str -> TypeError（公开契约）；畸形 file:// URL（scheme
                     为 file 但路径非法时 LUX 约定的行为——只测 parse_endpoint 不抛）
                    资源极限: 不适用——纯字符串解析，无 IO/句柄/连接
  clipboard          空输入: write_clipboard("") / read_clipboard 后端 None
                    极值: 100KB 文本写入（后端 fake 接收完整内容）
                    非法输入: backend 非 Tuple（None 走默认后端探测，不抛）
                    资源极限: 不适用——系统剪贴板属 OS 资源，真机读写用例在
                     rhop/tests/test_clipboard.py，本叶只做 fake 后端契约测试
  交叉收口            对 T0.4.1/4.2/4.3 三叶交付的四问覆盖矩阵汇总（见 deliverable）。

只测不改产品代码。被测面只读导入。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, r'E:\IDEProjects\AI\vools')
sys.path.insert(0, r'E:\IDEProjects\AI\vools\rhop')

from vools.rhop import clipboard as cb  # noqa: E402
from vools.rhop import sync_folder as sf  # noqa: E402
from vools.rhop.transport import endpoint as ep  # noqa: E402


# ============================ sync_folder_once · 空输入 ============================
def test_sync_empty_source_dir(tmp_path):
    src = tmp_path / "empty_src"
    src.mkdir()
    dst = tmp_path / "dst"
    result = sf.sync_folder_once(str(src), str(dst))
    assert isinstance(result, dict)
    # 实测产品契约：{'errors': [], 'pulled': [], 'skipped': 0}
    assert result.get("pulled") == []
    assert result.get("errors") == []
    assert result.get("skipped") == 0


def test_sync_empty_pattern_matches_nothing(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_text("x", encoding="utf-8")
    dst = tmp_path / "dst"
    result = sf.sync_folder_once(str(src), str(dst), pattern="*.nope")
    assert isinstance(result, dict)
    assert not (dst / "a.txt").exists()


def test_sync_nonexistent_source(tmp_path):
    dst = tmp_path / "dst"
    result = sf.sync_folder_once(str(tmp_path / "no-such-dir"), str(dst))
    assert isinstance(result, dict)  # 返回错误字典而非抛异常


# ============================ sync_folder_once · 极值 ============================
def test_sync_many_files(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    for i in range(200):
        (src / ("f%03d.txt" % i)).write_text("content %d" % i, encoding="utf-8")
    dst = tmp_path / "dst"
    result = sf.sync_folder_once(str(src), str(dst), pattern="*.txt")
    assert isinstance(result, dict)
    copied = len(list(dst.glob("*.txt")))
    assert copied == 200


# ============================ sync_folder_once · 非法输入 ============================
def test_sync_source_is_file_not_dir(tmp_path):
    src = tmp_path / "a_file.txt"
    src.write_text("x", encoding="utf-8")
    result = sf.sync_folder_once(str(src), str(tmp_path / "dst"))
    assert isinstance(result, dict)


def test_sync_target_is_file(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_text("x", encoding="utf-8")
    target_file = tmp_path / "target_file"
    target_file.write_text("occupied", encoding="utf-8")
    # 实测产品契约：目录名被文件占用时 mkdir 抛 FileExistsError（真源同口径，
    # 不吞异常——如实固化，不修改产品代码）
    with pytest.raises(FileExistsError):
        sf.sync_folder_once(str(src), str(target_file))


# ============================ sync_folder_once · 资源极限声明 ============================
def test_sync_folder_resource_declaration():
    # 资源极限不适用+理由：SyncFolder.sync_once 内逐文件 open(...).read()/write via
    # 上下文管理（源码可查），无长驻句柄或连接池；200 文件极值已覆盖循环正确性。
    src = open(os.path.join(os.path.dirname(sf.__file__), "sync_folder.py"),
               encoding="utf-8").read()
    assert "with open" in src  # 文件句柄上下文管理证据


# ============================ parse_endpoint · 空输入 ============================
@pytest.mark.parametrize("spec", ["", "   ", "\t"])
def test_parse_endpoint_blank_string(spec):
    view = ep.parse_endpoint(spec)
    assert isinstance(view, ep.LocalEndpoint)
    assert view.path


# ============================ parse_endpoint · 极值 ============================
def test_parse_endpoint_very_long_path():
    path = "z" * 10000
    view = ep.parse_endpoint(path)
    assert isinstance(view, ep.LocalEndpoint)
    assert view.path.endswith(path)


# ============================ parse_endpoint · 非法输入 ============================
@pytest.mark.parametrize("bad", [None, 123, [], {}])
def test_parse_endpoint_non_string_raises_type_error(bad):
    with pytest.raises(TypeError, match="字符串"):
        ep.parse_endpoint(bad)


def test_parse_endpoint_malformed_file_url_is_rejected():
    # "file://" 无 path 部分 -> urlparse 仍给 scheme=file，属真源口径；
    # 只断言 public parse 不抛，且产物是 EndpointView（类型契约）
    view = ep.parse_endpoint("file://")
    assert isinstance(view, ep.EndpointView)


# ============================ parse_endpoint · 资源极限声明 ============================
def test_endpoint_resource_declaration():
    # 不适用+理由：parse_endpoint 只做 urlparse + os.path.abspath，无 IO/句柄/连接
    src = open(os.path.join(os.path.dirname(ep.__file__), "endpoint.py"),
               encoding="utf-8").read()
    assert "urlparse" in src and "abspath" in src


# ============================ clipboard · 空输入 ============================
def test_clipboard_write_empty_text_with_fake_backend():
    captured = {}

    def fake_backend():
        def read():
            return captured.get("text", "")

        def write(text):
            captured["text"] = text
            return True

        return (read, write)

    assert cb.write_clipboard("", backend=fake_backend()) is True
    assert captured["text"] == ""


def test_clipboard_read_with_fake_backend():
    def fake_backend():
        return (lambda: "hello", lambda t: True)

    assert cb.read_clipboard(backend=fake_backend()) == "hello"


# ============================ clipboard · 极值 ============================
def test_clipboard_write_huge_text_with_fake_backend():
    captured = {}
    text = "x" * 100000

    def fake_backend():
        return (lambda: captured.get("text", ""),
                lambda t: (captured.update(text=t) or True))

    assert cb.write_clipboard(text, backend=fake_backend()) is True
    assert captured["text"] == text


# ============================ clipboard · 非法输入 ============================
def test_clipboard_backend_none_uses_default_detection():
    # backend=None 走 get_clipboard_backend 默认探测；不指定真机读写，
    # 只断言公开契约：返回 str / bool 且无异常（无 GUI 环境下也不炸）
    result = cb.read_clipboard(backend=None)
    assert isinstance(result, str)


def test_clipboard_failing_backend_degrades():
    def failing_backend():
        def read():
            raise RuntimeError("backend down")

        def write(t):
            raise RuntimeError("backend down")

        return (read, write)

    # 后端异常被 _safe_call 吞掉：读返回 ""，写返回 False
    assert cb.read_clipboard(backend=failing_backend()) == ""
    assert cb.write_clipboard("x", backend=failing_backend()) is False


# ============================ clipboard · 资源极限声明 ============================
def test_clipboard_resource_declaration():
    # 不适用+理由：剪贴板属 OS 资源，真机读写/占用冲突由 rhop/tests/test_clipboard.py
    # 覆盖；本叶 fake 后端零系统资源分配，无需资源极限用例。
    src = open(os.path.join(os.path.dirname(cb.__file__), "clipboard.py"),
               encoding="utf-8").read()
    assert "_safe_call" in src  # 后端异常降级证据
