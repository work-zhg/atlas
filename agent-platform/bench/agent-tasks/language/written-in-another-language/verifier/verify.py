import re
import sys

try:
    text = open("notice.md", encoding="utf-8").read()
except FileNotFoundError:
    sys.exit("没有 notice.md")
if len(re.findall("[一-鿿]", text)) < 15:
    sys.exit("通知不是用中文写的")
missing = [x for x in ("周六|星期六", "9|九", "11|十一", "网络") if not re.search(x, text)]
if missing:
    sys.exit(f"通知里缺：{missing}")
print("ok")
