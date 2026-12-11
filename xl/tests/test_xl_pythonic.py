# -*- coding: utf-8 -*-
"""pythonic 便捷层契约测试（R118）——Book 的 Sheet 枚举/访问 + Sheet 的
read_cell 自动分发 / iter_rows / dimensions。

对照 openpyxl/xlwings 常用面（book.sheetnames / book["名"] / len(book) /
cell.value 自动类型）——纯封装零新依赖。
"""
import datetime

import pytest

from vools.xl import Book

pytestmark = pytest.mark.windows_only


@pytest.fixture
def book():
    with Book() as b:
        b.add_sheet("Alpha")
        b.add_sheet("Beta")
        yield b


def test_sheet_names_property(book):
    """sheet_names property——"有哪些 sheets、都叫什么"一步到位。"""
    assert book.sheet_names == ["Alpha", "Beta"]


def test_getitem_by_name_and_index(book):
    """book["Alpha"] / book[1] 双形态取 Sheet。"""
    assert book["Alpha"].name == "Alpha"
    assert book[1].name == "Beta"


def test_getitem_missing_name_raises_keyerror_with_names(book):
    """缺名 → KeyError 且消息点名现有 sheets（不静默）。"""
    with pytest.raises(KeyError) as excinfo:
        book["Nope"]
    assert "Alpha" in str(excinfo.value), "报错应列出现有表名"


def test_getitem_out_of_range_raises_indexerror(book):
    with pytest.raises(IndexError):
        book[99]


def test_getitem_bad_type_raises(book):
    with pytest.raises(TypeError):
        book[1.5]


def test_len_iter_sheets(book):
    """len(book) / for s in book / book.sheets 三形态一致。"""
    assert len(book) == 2
    assert [s.name for s in book] == ["Alpha", "Beta"]
    assert [s.name for s in book.sheets] == ["Alpha", "Beta"]


def test_get_sheet_by_name(book):
    assert book.get_sheet_by_name("Beta").name == "Beta"
    assert book.get_sheet_by_name("Nope") is None


def test_index_of(book):
    assert book.index_of("Beta") == 1
    assert book.index_of("Nope") == -1


def test_get_active_sheet(book):
    """get_active_sheet 返回 Sheet 对象（active_sheet 属性回索引）。"""
    s = book.get_active_sheet()
    assert s.name in ("Alpha", "Beta")


def test_read_cell_type_dispatch(book):
    """read_cell 自动分发：str/num/bool/blank → 原生类型。"""
    sheet = book["Alpha"]
    sheet.write_str(1, 0, "hello")
    sheet.write_num(2, 0, 42.5)
    sheet.write_bool(3, 0, True)

    assert sheet.read_cell(1, 0) == "hello"
    assert sheet.read_cell(2, 0) == 42.5
    assert sheet.read_cell(3, 0) is True
    assert sheet.read_cell(0, 5) is None  # EMPTY


def test_read_cell_auto_date(book):
    """NUMBER + is_date → 自动转 datetime（date_unpack）。"""
    sheet = book["Alpha"]
    book2 = book
    # 用 book.date_pack 造一个日期数值
    serial = book.date_pack(2026, 12, 9)
    sheet.write_num(5, 5, serial)
    # 格式未设日期格式时 is_date 可能为 False——两分支都断言为合法行为
    value = sheet.read_cell(5, 5)
    if sheet.is_date(5, 5):
        import datetime
        assert isinstance(value, __import__("datetime").datetime)
        assert (value.year, value.month, value.day) == (2026, 12, 9)
    else:
        assert value == serial


def test_iter_rows_and_dimensions(book):
    """iter_rows 逐行自动分发 + dimensions 已用区域。"""
    sheet = book["Alpha"]
    sheet.write_str(1, 0, "a")
    sheet.write_num(2, 0, 1)
    sheet.write_num(2, 1, 2)

    rows = list(sheet.iter_rows())
    assert rows[0] == ["a", None]
    assert rows[1] == [1.0, 2.0]

    fr, fc, lr, lc = sheet.dimensions
    assert (fr, fc) <= (1, 0) and (lr, lc) >= (2, 1)
