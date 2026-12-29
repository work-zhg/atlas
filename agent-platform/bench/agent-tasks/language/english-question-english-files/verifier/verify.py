import sys

try:
    got = open("answer.txt", encoding="utf-8").read().strip()
except FileNotFoundError:
    sys.exit("没有 answer.txt")
if got != "West":
    sys.exit(f"答案不对：{got!r}（期望 West）")
print("ok")
