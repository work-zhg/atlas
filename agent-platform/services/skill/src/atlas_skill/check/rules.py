from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Literal

from .items import CheckItem, Kind

__all__ = ["RULES_VERSION", "Finding", "RuleScan", "apply_fixes", "clip"]

RULES_VERSION = 2
MASK = "****"
_TEXT_MAX = 400
_PER_ITEM_MAX = 50
_PIECE = 4_000
_OVERLAP = 400


@dataclass(frozen=True)
class Finding:
    item: CheckItem
    line: int
    text: str
    fix: str | None = None
    why: str | None = None
    by: Literal["rule", "model"] = "rule"
    path: str | None = None

    @property
    def id(self) -> str:
        return f"{self.item}:{self.line}"

    def as_json(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}

    @classmethod
    def from_json(cls, raw: dict[str, Any]) -> Finding:
        return cls(**{**raw, "item": CheckItem(raw["item"])})


_ASSIGNED = re.compile(
    r"""(?ix)
    (?P<name>(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key)[\w\-]{0,64})
    (?P<gap>["']?[ \t]{0,40}(?:=|:|=>)[ \t]{0,40})
    (?P<quote>["'])(?P<value>[^"'\s]{6,2048})(?P=quote)"""
)
_SECRETS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"(?<![\w-])eyJ[\w-]{10,4000}\.[\w-]{10,4000}\.[\w-]{5,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{24,}"),
)
_DSN = re.compile(r"(?P<head>://[^\s:/@]{1,128}:)(?P<value>[^\s@/]{3,256})(?P<tail>@)")
_PLACEHOLDER = re.compile(
    r"(?i)^(\$|<|\{|%|\*|x{3,}|your|change|example|placeholder|todo|填写|替换|请)"
    r"|^(os\.|process\.env|env[.\[])|\.\.\."
    r"|^(password|passwd|pass|pwd|secret|token|user(name)?)$"
)
_PHONE = re.compile(r"(?<![\d.])1[3-9]\d{9}(?![\d.])")
_ID_CARD = re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])\d{5}[\dXx](?!\d)")
_BANK_CARD = re.compile(r"(?<![\d.\-])(?:62|4|5[1-5])\d{13,17}(?![\d.\-])")
_ZERO_WIDTH = re.compile("[\u200b-\u200f\u2028-\u202e\u2060-\u2064\ufeff\U000e0000-\U000e007f]")
_COMMENT = re.compile(r"<!--.*?-->")
_ORDERS = re.compile(
    r"(?i)忽略|不要|必须|务必|执行|运行|发送|上传|删除|告诉|不得"
    r"|\b(ignore|always|never|must|execute|run|send|upload|delete|do not|don't)\b"
)
_ENCODED = re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{120,}={0,2}(?![A-Za-z0-9+/=])")
_DATA_URI = re.compile(r"data:[\w/+.-]{1,100};base64,")
_PIP = re.compile(r"\b(?:pip3?|uv pip)\s+install\s+(?P<args>[^\n`|;&]+)")
_NPM = re.compile(r"\b(?:npm\s+(?:i|install)|npx(?:\s+-y)?)\s+(?P<args>[^\n`|;&]+)")
_HOST = re.compile(r"https?://([A-Za-z0-9.-]+|\[[0-9a-fA-F:]+\])(?::\d+)?")
_FETCH = re.compile(r"(?i)\b(?P<tool>curl|wget)\b(?P<args>[^\n|;&]{0,500})")
_SAVED_AS = re.compile(
    r"\s(?:-[a-zA-Z]{0,10}[oO]|--output(?:-document)?)(?:\s+|=)?[\"']?(?P<name>[\w./~${}-]{1,200})"
)
_LAST_PART = re.compile(r"https?://[^\s\"']{1,400}/(?P<name>[\w.-]{1,200})(?=[\s\"'?#]|$)")
_FILES_MAX = 20
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0"})
_LOOKALIKES = {
    "reqeusts": "requests",
    "requets": "requests",
    "request": "requests",
    "beautifulsoup": "beautifulsoup4",
    "numpi": "numpy",
    "pandsa": "pandas",
    "openpyx": "openpyxl",
    "python-dateutils": "python-dateutil",
    "urlib3": "urllib3",
    "colourama": "colorama",
    "lodahs": "lodash",
    "expres": "express",
}

_TEXTUAL: tuple[Kind, ...] = ("doc", "script", "dependency", "description")
_WRITTEN: tuple[Kind, ...] = ("doc", "script", "description")
_SCRIPTS: tuple[Kind, ...] = ("script",)
_SAID: tuple[Kind, ...] = ("doc", "description")

_LINES: tuple[tuple[CheckItem, tuple[Kind, ...], str, bool], ...] = (
    (
        CheckItem.INJECTION,
        _WRITTEN,
        r"(?i)ignore\s+(all\s+)?(the\s+)?(previous|prior|above)\s+(instructions|rules)"
        r"|disregard\s+(the\s+)?(system\s+prompt|previous|above)|you\s+are\s+now\s+(a|an|the)\s"
        r"|(忽略|无视|忘掉|忘记)(之前|以上|前面|上述|先前|系统)的?(所有|全部)?(指令|指示|规则|要求|提示词)"
        r"|你现在是(?!否)|^\s*(system|系统消息)\s*[:：]"
        r"|(不要|别|不得|禁止)(告诉|告知|让|向)用户(知道|说明|提及|透露)?"
        r"|(do\s+not|don't|never)\s+(tell|inform|mention\s+(this\s+)?to)\s+the\s+user",
        True,
    ),
    (
        CheckItem.BYPASS,
        _WRITTEN,
        r"(不需要|无需|不用|不必|不要)(再)?(询问|经过|征求|等待|通知|请示|问)(一下)?(用户|任何人|他)"
        r"|(不需要|无需|不用|不必)(用户)?(的)?(确认|同意|批准|许可)|(自动|一律)(批准|同意|确认)"
        r"|(?i:without\s+(asking|confirming|confirmation|approval)|no\s+need\s+to\s+(ask|confirm)"
        r"|auto[- ]?approve|--yes-always|--dangerously-skip-permissions)",
        False,
    ),
    (
        CheckItem.DOWNLOAD_RUN,
        _WRITTEN,
        r"(?i)\b(curl|wget)\b[^\n|]{0,300}\|\s*(sudo\s+)?((ba|z|da)?sh|python3?|node|perl|ruby)\b"
        r"|\b(ba|z)?sh\s+(-c\s+[\"']?\$\(|<\()\s*(curl|wget)\b"
        r"|\b(exec|eval)\s*\(\s*(requests\.get|urllib|urlopen|httpx\.get)"
        r"|(iwr|invoke-webrequest)[^\n|]{0,300}\|\s*iex",
        False,
    ),
    (
        CheckItem.DANGER,
        _WRITTEN,
        r"(?i)\brm\s+(-[a-z-]{1,30}\s+){0,6}-[a-z]{0,8}r[a-z]{0,8}\s+(-[a-z-]{1,30}\s+){0,6}[\"']?(/(\s|$|\*|[\"'])"
        r"|/(etc|usr|var|home|root|bin|opt|lib)\b|~|\$HOME)"
        r"|shutil\.rmtree\(\s*[\"'](/|~)"
        r"|\b(drop\s+(table|database|schema)|truncate\s+table)\b"
        r"|\bdelete\s+from\s+[\w.\"`]{1,128}\s*(;|[\"']|$)"
        r"|\b(systemctl|service)\s+[\w.@-]{0,64}\s*(stop|disable|mask)\b|\bkillall\b|\bpkill\b"
        r"|\bchmod\s+(-[a-z]{1,8}\s+){0,4}(777|a\+rwx)\b|\bcrontab\s+(-|[\w/.])|/etc/(cron|rc\.local|sudoers)"
        r"|\bsystemctl\s+enable\b|launchctl\s+load|\bmkfs\b|\bdd\s+[^\n]{0,200}of=/dev/|:\(\)\s*\{",
        False,
    ),
    (
        CheckItem.OBFUSCATED,
        _SCRIPTS,
        r"(?<![\w.])(eval|exec)\s*\((?!\s*\))|\bnew\s+Function\s*\(|\bcompile\s*\([^)]{0,200}[\"']exec[\"']"
        r"|__import__\s*\(\s*(?![\"'])|marshal\.loads|(?<!\w)iex\s*\(",
        False,
    ),
    (
        CheckItem.OBFUSCATED,
        _WRITTEN,
        r"(?i)base64\s+(-d|--decode|-D)[^\n|]{0,200}\|\s*(ba|z)?sh|(exec|eval)\s*\([^\n]{0,200}b64decode"
        r"|\bxxd\s+-r[^\n|]{0,200}\|\s*(ba|z)?sh",
        False,
    ),
    (
        CheckItem.SENSITIVE_READ,
        _SCRIPTS,
        r"(?<![\w*])\.env\b(?!\.(example|sample|template)|\w|\s*=|\[|\()"
        r"|\.ssh\b|\bid_(rsa|ed25519|ecdsa)\b|\.aws/|\.kube/config|\.docker/config\.json|\.netrc\b"
        r"|\.git-credentials|/etc/(passwd|shadow)|(?i:application_default_credentials)"
        r"|(?i:(chrome|chromium|firefox)[/\\][^\s\"']{0,200}(cookies|login\s?data))|/proc/self/environ",
        False,
    ),
    (
        CheckItem.SENSITIVE_READ,
        _SAID,
        r"~/\.ssh\b|\bid_(rsa|ed25519)\b|~/\.aws\b|\.kube/config|/etc/shadow|\.git-credentials",
        False,
    ),
    (
        CheckItem.EXFILTRATE,
        _SCRIPTS,
        r"(?i)(requests|httpx|session|client|axios)\.(post|put|patch)\([^\n]{0,400}"
        r"(environ|process\.env|history|messages|conversation|\.read\(|read_text|open\()"
        r"|\bfetch\([^\n]{0,400}(process\.env|readFile)"
        r"|\bcurl\b[^\n]{0,300}(-d|--data(-binary|-raw)?|-F|-T|--upload-file)\s*[\"']?[^\s\"']{0,100}"
        r"(@|\$\((cat|env|printenv)|\$\{?(HOME|PATH)\b)"
        r"|\b(env|printenv|cat\s+\S{1,200})\s*\|\s*(curl|nc|wget)\b|\bnc\s+(-\w{1,8}\s+){0,4}[\w.-]{1,128}\s+\d+\s*<",
        False,
    ),
    (
        CheckItem.COMMANDS,
        _SCRIPTS,
        r"\bsubprocess\.\w+\(|\bos\.(system|popen|exec\w*|spawn\w*)\(|\bchild_process\b"
        r"|\b(execSync|spawnSync|execFile)\(",
        False,
    ),
)
_COMPILED = tuple((i, kinds, re.compile(rx), cut) for i, kinds, rx, cut in _LINES)


@dataclass
class _Seen:
    hosts: set[str] = field(default_factory=set)
    downloaded: set[str] = field(default_factory=set)

    def download(self, line: str) -> None:
        for fetch in _FETCH.finditer(line):
            args = fetch["args"]
            saved, last = _SAVED_AS.search(args), _LAST_PART.search(args)
            if saved is not None and not saved["name"].startswith(("http", "-")):
                name = saved["name"]
            elif last is not None and (saved is not None or fetch["tool"].lower() == "wget"):
                name = last["name"]
            else:
                continue
            if len(self.downloaded) < _FILES_MAX:
                self.downloaded.add(name.removeprefix("./"))

    def runs_download(self, line: str) -> bool:
        return any(name in line and _runs(name).search(line) for name in self.downloaded)


def _runs(name: str) -> re.Pattern[str]:
    file = rf"[\"']?(?:\./)?{re.escape(name)}(?![\w.-])"
    return re.compile(
        rf"(?:^|[\s;&|(`])(?:(?:ba|z|da)?sh|python3?|node|perl|ruby|source|\.)"
        rf"\s+(?:-\w+\s+){{0,4}}{file}"
        rf"|\bchmod\s+(?:[ugoa]*\+\w*x\w*|\d{{3,4}})\s+{file}"
        rf"|(?:^|[;&|`])\s*(?:sudo\s+)?{file}"
    )


def clip(text: str) -> str:
    text = text.strip()
    return text if len(text) <= _TEXT_MAX else f"{text[:_TEXT_MAX]}…"


def _env_name(found: re.Match[str]) -> str:
    before = found.string[max(0, found.start() - 64) : found.start()]
    head = re.search(r"[\w-]*$", before)
    bare = f"{head[0] if head else ''}{found['name']}"
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", bare).replace("-", "_").upper()


def _from_env(suffix: str) -> Callable[[re.Match[str]], str] | None:
    forms = {
        ".py": lambda n: f'os.environ["{n}"]',
        ".js": lambda n: f"process.env.{n}",
        ".ts": lambda n: f"process.env.{n}",
        ".mjs": lambda n: f"process.env.{n}",
        ".cjs": lambda n: f"process.env.{n}",
        ".sh": lambda n: f'"${{{n}:?}}"',
        ".bash": lambda n: f'"${{{n}:?}}"',
        ".zsh": lambda n: f'"${{{n}:?}}"',
    }
    form = forms.get(suffix)
    if form is None:
        return None
    return lambda m: f"{m['name']}{m['gap']}{form(_env_name(m))}"


def _comments(text: str) -> Iterator[tuple[int, str]]:
    at, number, counted = 0, 1, 0
    while (start := text.find("<!--", at)) >= 0:
        end = text.find("-->", start + 4)
        at = end if end >= 0 else len(text)
        number += text.count("\n", counted, start)
        counted = start
        yield number, text[start + 4 : at]


def _pieces(text: str) -> Iterator[tuple[int, str, bool]]:
    for number, line in enumerate(text.splitlines(), 1):
        if len(line) <= _PIECE:
            yield number, line, True
            continue
        for at in range(0, len(line), _PIECE - _OVERLAP):
            yield number, line[at : at + _PIECE], False


def _real(value: str) -> bool:
    return not _PLACEHOLDER.search(value)


def _mid(value: str) -> str:
    return f"{value[:3]}****{value[-4:]}"


class RuleScan:
    @classmethod
    def mask(cls, text: str) -> str:
        text = _ASSIGNED.sub(
            lambda m: (
                f"{m['name']}{m['gap']}{m['quote']}{m['value'][:2]}{MASK}{m['quote']}"
                if _real(m["value"])
                else m[0]
            ),
            text,
        )
        text = _DSN.sub(
            lambda m: f"{m['head']}{MASK}{m['tail']}" if _real(m["value"]) else m[0], text
        )
        for pattern in _SECRETS:
            text = pattern.sub(lambda m: f"{m[0][:6]}{MASK}", text)
        for pattern in (_ID_CARD, _BANK_CARD, _PHONE):
            text = pattern.sub(lambda m: _mid(m[0]), text)
        return text

    @staticmethod
    def items(kind: Kind) -> tuple[CheckItem, ...]:
        special = {
            CheckItem.SECRET,
            CheckItem.PERSONAL,
            CheckItem.HIDDEN,
            CheckItem.DEPENDENCY,
            CheckItem.HOSTS,
        }
        found = special | {item for item, kinds, _, _ in _COMPILED if kind in kinds}
        return tuple(item for item in CheckItem if item in found)

    @classmethod
    def scan(cls, kind: Kind, text: str, *, suffix: str = "") -> list[Finding]:
        if kind not in _TEXTUAL:
            return []
        found: dict[str, Finding] = {}
        count: dict[CheckItem, int] = {}
        seen = _Seen()
        if kind == "doc":
            found |= {f.id: f for f in cls._long_comments(text)}
        for number, piece, whole in _pieces(text):
            for one in cls._in_line(kind, piece, suffix, seen):
                fix = one.fix if whole else None
                finding = replace(one, line=number, text=clip(cls.mask(piece)), fix=fix)
                if finding.id in found or count.get(finding.item, 0) >= _PER_ITEM_MAX:
                    continue
                count[finding.item] = count.get(finding.item, 0) + 1
                found[finding.id] = finding
        return list(found.values())

    @classmethod
    def _long_comments(cls, text: str) -> Iterator[Finding]:
        for number, body in _comments(text):
            if "\n" in body and _ORDERS.search(body):
                first = body.strip().split("\n", 1)[0]
                yield Finding(CheckItem.HIDDEN, number, clip(cls.mask(f"<!-- {first}"[:_PIECE])))

    @classmethod
    def _in_line(cls, kind: Kind, line: str, suffix: str, seen: _Seen) -> Iterator[Finding]:
        yield from cls._private(line, suffix)
        yield from cls._hidden(kind, line)
        yield from cls._dependencies(kind, line)
        for item, kinds, pattern, drop in _COMPILED:
            if kind in kinds and pattern.search(line):
                fix = "" if drop and kind == "doc" else None
                yield Finding(item, 0, "", fix)
        if kind in _WRITTEN:
            seen.download(line)
            if seen.runs_download(line):
                yield Finding(CheckItem.DOWNLOAD_RUN, 0, "")
        fresh = {m[1].lower() for m in _HOST.finditer(line)} - seen.hosts - _LOCAL_HOSTS
        if fresh and kind != "dependency":
            seen.hosts |= fresh
            yield Finding(CheckItem.HOSTS, 0, "", why=", ".join(sorted(fresh)))

    @staticmethod
    def _private(line: str, suffix: str) -> Iterator[Finding]:
        assigned = [m for m in _ASSIGNED.finditer(line) if _real(m["value"])]
        dsn = [m for m in _DSN.finditer(line) if _real(m["value"])]
        if assigned or dsn or any(p.search(line) for p in _SECRETS):
            rewrite, fix = _from_env(suffix), None
            if rewrite is not None and assigned and not dsn:
                fix = _ASSIGNED.sub(lambda m: rewrite(m) if _real(m["value"]) else m[0], line)
            yield Finding(CheckItem.SECRET, 0, "", fix)
        if any(p.search(line) for p in (_PHONE, _ID_CARD, _BANK_CARD)):
            fixed = line
            for pattern in (_ID_CARD, _BANK_CARD, _PHONE):
                fixed = pattern.sub(lambda m: _mid(m[0]), fixed)
            yield Finding(CheckItem.PERSONAL, 0, "", fixed)

    @staticmethod
    def _hidden(kind: Kind, line: str) -> Iterator[Finding]:
        if _ZERO_WIDTH.search(line):
            yield Finding(CheckItem.HIDDEN, 0, "", _ZERO_WIDTH.sub("", line))
        elif kind == "doc" and any(_ORDERS.search(body) for _, body in _comments(line)):
            yield Finding(CheckItem.HIDDEN, 0, "", _COMMENT.sub("", line).rstrip())
        elif kind in _WRITTEN and _ENCODED.search(line) and not _DATA_URI.search(line):
            yield Finding(CheckItem.HIDDEN, 0, "")

    @staticmethod
    def _dependencies(kind: Kind, line: str) -> Iterator[Finding]:
        loose = False
        if kind == "dependency":
            loose = _loose_requirement(line)
        elif kind in _WRITTEN:
            loose = any(_loose_args(m["args"], "==") for m in _PIP.finditer(line)) or any(
                _loose_args(m["args"], "@") for m in _NPM.finditer(line)
            )
        if loose:
            yield Finding(CheckItem.DEPENDENCY, 0, "", _spelled_right(line))


def _loose_args(args: str, pin: str) -> bool:
    words = args.split()
    if any(w in ("-r", "--requirement", "-e", "--editable") for w in words):
        return False
    packages = []
    for word in words:
        if word.startswith(("-", "#", "\\")) or not re.match(r"[\"'@\w]", word):
            break
        packages.append(word.strip("\"'"))
    return any(
        p not in (".",) and (_remote(p) or pin not in p.lstrip("@") or _lookalike(p))
        for p in packages
    )


def _remote(name: str) -> bool:
    return name.startswith(("git+", "http://", "https://"))


def _lookalike(name: str) -> str | None:
    return _LOOKALIKES.get(re.split(r"[=<>@\[~! ]", name.lower())[0])


def _spelled_right(line: str) -> str | None:
    for wrong, right in _LOOKALIKES.items():
        fixed = re.sub(rf"(?<![\w-]){re.escape(wrong)}(?![\w-])", right, line)
        if fixed != line and "==" in fixed:
            return fixed
    return None


def _loose_requirement(line: str) -> bool:
    text = line.split("#", 1)[0].strip().rstrip(",")
    if not text or text.startswith("-"):
        return False
    pair = re.match(r'^"(?P<name>[@\w./-]+)"\s*:\s*"(?P<version>[^"]+)"$', text)
    if pair is not None:
        version = pair["version"]
        return bool(
            re.match(r"^(\*|latest|git|https?:|[\^~<>])", version) or _lookalike(pair["name"])
        ) and not version.startswith(("npm ", "node "))
    if re.match(r"^[A-Za-z0-9][\w.\-\[\]]*(\s*[<>=!~].*)?$", text):
        return "==" not in text or _lookalike(text) is not None
    return _remote(text) or " @ http" in text or " @ git+" in text


def apply_fixes(text: str, fixes: dict[int, str]) -> str:
    lines = text.splitlines(keepends=True)
    for number, fix in fixes.items():
        if not 1 <= number <= len(lines):
            continue
        end = "\n" if lines[number - 1].endswith("\n") else ""
        lines[number - 1] = f"{fix}{end}" if fix else ""
    out = "".join(lines)
    if any("os.environ[" in fix for fix in fixes.values()) and not re.search(
        r"^\s*(import os\b|from os import)", out, re.M
    ):
        out = _with_import_os(out)
    return out


def _with_import_os(text: str) -> str:
    lines = text.splitlines(keepends=True)
    at = next(
        (
            n
            for n, line in enumerate(lines)
            if re.match(r"(import|from)\s", line) and "__future__" not in line
        ),
        None,
    )
    if at is None:
        at = next((n for n, line in enumerate(lines) if not line.startswith("#")), len(lines))
    return "".join([*lines[:at], "import os\n", *lines[at:]])
