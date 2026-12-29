from __future__ import annotations

from atlas_gitdoc import LinkRewriter


def moved(text: str, old: str, new: str, *, at: str = "a.md") -> str:
    return LinkRewriter.moved({at: text}, old, new).get(at, text)


def removed(text: str, path: str, *, at: str = "a.md") -> str:
    return LinkRewriter.removed({at: text}, path).get(at, text)


def test_link_forms_follow_the_new_path() -> None:
    text = (
        '[导出](产品/订单导出.md) 和 [锚点](./产品/订单导出.md#上限 "标题")\n'
        "[编码](%E4%BA%A7%E5%93%81/%E8%AE%A2%E5%8D%95%E5%AF%BC%E5%87%BA.md) <!-- -->\n"
        "[根](/产品/订单导出.md) ![图](<产品/订单导出.md>)\n"
        "[引用][x]\n\n[x]: 产品/订单导出.md '说明'\n"
    )
    out = moved(text, "产品/订单导出.md", "产品/导出 上限.md")
    assert "[导出](产品/导出%20上限.md)" in out
    assert '[锚点](./产品/导出%20上限.md#上限 "标题")' in out
    assert "[编码](%E4%BA%A7%E5%93%81/%E5%AF%BC%E5%87%BA%20%E4%B8%8A%E9%99%90.md)" in out
    assert "[根](/产品/导出%20上限.md) ![图](<产品/导出 上限.md>)" in out
    assert "[x]: 产品/导出%20上限.md '说明'" in out


def test_code_other_files_and_addresses_stay() -> None:
    text = (
        "`[a](b.md)` [外](https://x.com/b.md) [别的](c.md) [页内](#b.md) [信](mailto:b.md)\n"
        "```md\n[a](b.md)\n```\n~~~\n[a](b.md)\n~~~\n"
    )
    assert moved(text, "b.md", "z.md") == text
    assert removed(text, "b.md") == text


def test_links_in_other_folders_are_relative_to_their_own_folder() -> None:
    files = {"x/y/a.md": "[b](../../b.md)", "x/b.md": "[同名](b.md)", "c.md": "[b](b.md)"}
    assert LinkRewriter.moved(files, "b.md", "x/新.md") == {
        "x/y/a.md": "[b](../新.md)",
        "c.md": "[b](x/新.md)",
    }


def test_a_file_that_changes_folder_keeps_its_own_links_working() -> None:
    files = {"a.md": "[b](b.md) [自己](a.md) [图](img/1.png) [外](https://x.com)"}
    assert LinkRewriter.moved(files, "a.md", "文档/a.md") == {
        "a.md": "[b](../b.md) [自己](a.md) [图](../img/1.png) [外](https://x.com)"
    }


def test_image_inside_a_link() -> None:
    text = "[![图](1.png)](b.md)"
    assert moved(text, "1.png", "2.png") == "[![图](2.png)](b.md)"
    assert moved(text, "b.md", "c.md") == "[![图](1.png)](c.md)"
    assert removed(text, "b.md") == "![图](1.png)"
    assert removed(text, "1.png") == "[图](b.md)"


def test_removing_keeps_the_words() -> None:
    text = '看 [导出](b.md#x "t")、[退款][r]、[r]、[别的][q]\n\n[r]: b.md\n[q]: c.md\n'
    assert removed(text, "b.md") == "看 导出、退款、r、[别的][q]\n\n[q]: c.md\n"


def test_targets_with_brackets_and_plain_brackets() -> None:
    assert moved("[a](文件(1).md) [x] [y]()", "文件(1).md", "b.md") == "[a](b.md) [x] [y]()"
    assert moved("[a](b.md)", "b.md", "文件(1).md") == "[a](文件%281%29.md)"


def test_long_text_with_unclosed_brackets_is_quick() -> None:
    text = "[" * 3000 + "a](b.md) " + "`" * 3000 + "\n" + "[a" * 3000
    moved(text, "b.md", "c.md")
