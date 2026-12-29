from __future__ import annotations

import io

import docx
import openpyxl
import pytest
from atlas_doctext import (
    Section,
    decode_text,
    extract_csv,
    extract_docx,
    extract_html,
    extract_pdf,
    extract_pptx,
    extract_text,
    extract_xlsx,
)
from pptx import Presentation
from pptx.util import Inches


def _saved(document: object) -> bytes:
    out = io.BytesIO()
    document.save(out)  # type: ignore[attr-defined]
    return out.getvalue()


def _pdf(*pages: str) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>"]
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, text in enumerate(pages):
        body = f"BT /F1 12 Tf 72 700 Td ({text}) Tj ET".encode()
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % (5 + 2 * i)
        )
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body))
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, o in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, o)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (
        len(objects) + 1,
        start,
    )
    return bytes(out)


@pytest.mark.parametrize(
    "data",
    [
        "订单导出的上限".encode(),
        b"\xef\xbb\xbf" + "订单导出的上限".encode(),
        ("订单导出的上限是五万行，超过以后分成几个文件，放在同一个压缩包里。" * 5).encode(
            "gb18030"
        ),
    ],
)
def test_text_in_common_chinese_encodings(data: bytes) -> None:
    assert decode_text(data).startswith("订单导出的上限")
    assert extract_text(data)[0].text.startswith("订单导出的上限")


def test_word_keeps_headings_and_tables_in_order() -> None:
    document = docx.Document()
    document.add_heading("订单导出", 1)
    document.add_paragraph("最多五万行")
    table = document.add_table(rows=2, cols=2)
    for cell, text in zip(
        [c for row in table.rows for c in row.cells], ["字段", "说明", "a|b", "金额"], strict=True
    ):
        cell.text = text
    document.add_paragraph("结束")
    [section] = extract_docx(_saved(document))
    assert section.text == (
        "# 订单导出\n\n最多五万行\n\n| 字段 | 说明 |\n| --- | --- |\n| a\\|b | 金额 |\n\n结束"
    )


def test_slides_with_tables_groups_and_notes() -> None:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "季度总结"
    group = slide.shapes.add_group_shape()
    box = group.shapes.add_textbox(Inches(1), Inches(1), Inches(1), Inches(1))
    box.text_frame.text = "组里的字"
    table = slide.shapes.add_table(1, 2, Inches(1), Inches(2), Inches(3), Inches(1)).table
    table.cell(0, 0).text, table.cell(0, 1).text = "收入", "成本"
    slide.notes_slide.notes_text_frame.text = "讲慢一点"
    deck.slides.add_slide(deck.slide_layouts[6])
    [section] = extract_pptx(_saved(deck))
    assert section.page == 1
    for text in ("季度总结", "组里的字", "| 收入 | 成本 |", "备注：讲慢一点"):
        assert text in section.text


def test_each_sheet_is_its_own_section() -> None:
    book = openpyxl.Workbook()
    book.active.title = "价格"
    book.active.append(["名称", None])
    book.active.append(["苹果", 3])
    book.active.append([None, None])
    book.create_sheet("空的")
    assert extract_xlsx(_saved(book)) == [Section('"名称":"苹果";"列2":"3"', sheet="价格")]


def test_csv() -> None:
    assert extract_csv("名称,价格\n苹果,3\n".encode()) == [Section('"名称":"苹果";"价格":"3"')]
    assert extract_csv(b"") == []


def test_pdf_has_one_section_per_page() -> None:
    first, second = extract_pdf(_pdf("Order export", "Refund"))
    assert (first.page, first.text.strip()) == (1, "Order export")
    assert (second.page, second.text.strip()) == (2, "Refund")


def test_web_page_without_scripts_and_menus() -> None:
    page = (
        "<html><head><style>x</style></head><body><nav>菜单</nav><h2>退款</h2>"
        "<div><p>七天<b>无理由</b></p><ul><li>一</li><li>二</li></ul></div>"
        "<table><tr><th>名</th></tr><tr><td>值</td></tr></table>"
        "<pre>a\n  b</pre><script>bad()</script></body></html>"
    )
    [section] = extract_html(page.encode())
    assert section.text == (
        "## 退款\n\n七天无理由\n\n- 一\n- 二\n\n| 名 |\n| --- |\n| 值 |\n\n```\na\n  b\n```"
    )
