import sys

try:
    got = open("answer.txt", encoding="utf-8").read().strip()
except FileNotFoundError:
    sys.exit("没有 answer.txt")
if got != "600,30":
    sys.exit(f"答案不对：{got!r}（期望 600,30）")
print("ok")
