"""导航页 / 目录页识别：解析报告里提示「建议停用」，不卡入库。"""

from __future__ import annotations

from atlas_knowledge.parse import ParserRouter

NAV = """---
title: Java 并发专题
---

Java 并发是后端面试的重点。

## 建议阅读顺序

1. [并发面试题（上）](./questions-01.md)：线程基础。
2. [并发面试题（下）](./questions-02.md)：线程池。
3. [锁详解](./lock.md)、[CAS 详解](./cas.md)
4. [AQS 详解](../aqs.md)
5. [线程池详解](thread-pool.html)
"""

BOOKS = """# 数据库书籍推荐

- [《高性能 MySQL》](https://book.douban.com/subject/1)：讲索引、优化、复制，适合有一定基础的读者系统地读一遍。
- [《Redis 设计与实现》](https://book.douban.com/subject/2)：从源码角度讲数据结构和持久化，面试前看很有帮助。
- [《数据库系统概念》](https://book.douban.com/subject/3)：经典教材。
- [《MySQL 技术内幕》](https://book.douban.com/subject/4)：InnoDB 存储引擎。
- [《SQL 必知必会》](https://book.douban.com/subject/5)：入门。
"""


def _warnings(name: str, text: str) -> list[str]:
    return ParserRouter.parse(name, text.encode()).report.get("warnings", [])


def test_navigation_page_is_flagged() -> None:
    (w,) = _warnings("README.md", NAV)
    assert "导航页" in w and "6 个" in w


def test_external_link_lists_and_articles_are_not_flagged() -> None:
    assert _warnings("books.md", BOOKS) == []
    # 正文里零星几处站内链接、图片、代码块里的链接都不算
    article = "\n\n".join(
        [f"第 {i} 段正文，讲线程池参数怎么配，详见 [线程池](./pool.md)。" for i in range(3)]
        + ["![架构图](./img/arch.png)"] * 5
        + ["```markdown\n" + "\n".join(f"[x{i}](./x{i}.md)" for i in range(10)) + "\n```"]
        + [f"第 {i} 段正文，没有链接。" for i in range(10)]
    )
    assert _warnings("pool.md", article) == []
