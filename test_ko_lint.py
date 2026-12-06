#!/usr/bin/env python3
"""Tests for ko_lint.py.

Run: python3 test_ko_lint.py
They are written against behaviour a user can observe (findings, rules, exit
codes), not internals, so refactors are free as long as the tool still works.
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ko_lint  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "ko_lint.py")

fails = []


def check(name, cond, detail=""):
    if cond:
        print(f"ok   {name}")
    else:
        print(f"FAIL {name}  {detail}")
        fails.append(name)


def rules(findings, level=None):
    return [f["rule"] for f in findings if level is None or f["level"] == level]


# 1. Clean formal copy produces no error-level finding.
clean = "주문이 완료되었습니다.\n결제가 처리되었습니다.\n영수증을 이메일로 보내드립니다.\n"
f = ko_lint.lint(clean)
check("clean text has no errors", not rules(f, ko_lint.ERROR), rules(f, ko_lint.ERROR))

# 2. Translationese is flagged, with a line number that points at it.
text = "첫 줄은 괜찮습니다.\n주문에 대해 문의하실 수 있습니다.\n"
f = ko_lint.lint(text)
hit = [x for x in f if x["rule"] == "translationese"]
check("translationese flagged", len(hit) == 1, hit)
check("translationese line number", hit and hit[0]["line"] == 2, hit and hit[0]["line"])

# 3. Each of the bureaucratic words is caught (regression: '당신' was missing once).
for word in ["귀하", "당신", "제공합니다", "여러분"]:
    f = ko_lint.lint(f"{word} 확인 부탁드립니다.\n")
    check(f"translationese: {word}", "translationese" in rules(f), rules(f))

# 4. A particle glued to a variable is an error, in every placeholder syntax.
for s in ["{name}은 선택되었습니다.", "${user}를 삭제합니다.", "%s가 추가되었습니다.", "[item]을 저장합니다."]:
    f = ko_lint.lint(s)
    check(f"variable-josa: {s}", "variable-josa" in rules(f, ko_lint.ERROR), rules(f))

# ...and a normal sentence with a particle is not.
f = ko_lint.lint("이름은 선택되었습니다.\n")
check("no false variable-josa", "variable-josa" not in rules(f), rules(f))

# 5. Unambiguous spacing errors are errors, not notes.
f = ko_lint.lint("다시 시도할수있습니다.\n")
check("spacing: 할수있", "spacing" in rules(f, ko_lint.ERROR), rules(f))
f = ko_lint.lint("설정을 변경할때 주의하세요.\n")
check("spacing: 할때", "spacing" in rules(f, ko_lint.ERROR), rules(f))

# 6. Register mixing is detected when both registers are genuinely present.
mixed = ("주문이 완료되었습니다.\n결제가 처리되었습니다.\n"
         "배송이 시작되었습니다.\n영수증을 보내드립니다.\n"
         "잠시만 기다려 주세요.\n도움이 필요하세요?\n"
         "여기에서 확인하세요.\n다시 시도해 주세요.\n")
f = ko_lint.lint(mixed)
check("register mix flagged", "register-mix" in rules(f), rules(f))
check("register mix is an error when large", any(
    x["rule"] == "register-mix" and x["level"] == ko_lint.ERROR for x in f), f)

# 7. Greetings are register-neutral and must not invent a split.
greetings = "안녕하세요.\n" * 8
f = ko_lint.lint(greetings)
check("greetings do not create register-mix", "register-mix" not in rules(f), rules(f))

# 8. --register expectation works in both directions.
f = ko_lint.lint("잠시만 기다려 주세요.\n여기에서 확인하세요.\n다시 시도해 주세요.\n",
                 expected_register="합니다체")
check("expected 합니다체 warns on 해요체", "register-expected" in rules(f), rules(f))
f = ko_lint.lint("주문이 완료되었습니다.\n결제가 처리되었습니다.\n배송이 시작되었습니다.\n",
                 expected_register="해요체")
check("expected 해요체 warns on 합니다체", "register-expected" in rules(f), rules(f))

# 9. Unbalanced curly quotes are an error.
f = ko_lint.lint("\u201c설정을 저장했습니다.\n")
check("unbalanced quotes", "quotes" in rules(f, ko_lint.ERROR), rules(f))
f = ko_lint.lint("\u201c설정을 저장했습니다.\u201d\n")
check("balanced quotes are clean", "quotes" not in rules(f), rules(f))

# 10. Exit codes: 1 with an error-level finding, 0 without — also with --json.
def run(args, stdin_text=None):
    return subprocess.run([sys.executable, SCRIPT] + args, input=stdin_text,
                          capture_output=True, text=True)

r = run(["-"], "다시 시도할수있습니다.\n")
check("exit 1 on error", r.returncode == 1, r.returncode)
r = run(["-"], "주문이 완료되었습니다.\n")
check("exit 0 on clean", r.returncode == 0, r.returncode)

with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as t:
    t.write("다시 시도할수있습니다.\n")
    bad_path = t.name
try:
    r = run(["--json", bad_path])
    check("--json exit 1 on error", r.returncode == 1, r.returncode)
    try:
        data = json.loads(r.stdout)
        ok = isinstance(data, dict) and bad_path in data
    except Exception:
        ok = False
    check("--json is valid JSON keyed by file", ok, r.stdout[:120])
finally:
    os.unlink(bad_path)

# 11. Every finding carries the fields the printer relies on.
f = ko_lint.lint("귀하의 계정을 통해 로그인하십시오.\n")
check("findings have required fields", all(
    {"level", "rule", "line", "excerpt", "message"} <= set(x) for x in f), f)

# 12. CLI behaviour: --help, unknown flags, unreadable input, directories.
r = run(["--help"])
check("--help exits 0", r.returncode == 0, r.returncode)
check("--help prints usage", "usage:" in r.stdout.lower(), r.stdout[:60])

r = run(["--bogus", "-"])
check("unknown flag exits 2", r.returncode == 2, r.returncode)
check("unknown flag explains itself", "unrecognized" in r.stderr, r.stderr[-80:])

r = run(["--register"])
check("--register without value exits 2", r.returncode == 2, r.returncode)

r = run(["no-such-file-ko-lint.md"])
check("missing file exits 2", r.returncode == 2, r.returncode)
check("missing file is named", "no-such-file-ko-lint.md" in r.stderr, r.stderr)

r = run([])
check("no arguments exits 2 with help", r.returncode == 2 and "usage:" in r.stdout.lower(),
      (r.returncode, r.stdout[:40]))

# 13. Directories: *.md and *.txt recursively, other files ignored.
import shutil
d = tempfile.mkdtemp()
try:
    os.makedirs(os.path.join(d, "sub", "deeper"))
    with open(os.path.join(d, "a.md"), "w", encoding="utf-8") as fh:
        fh.write("다시 시도할수있습니다.\n")
    with open(os.path.join(d, "sub", "b.txt"), "w", encoding="utf-8") as fh:
        fh.write("주문이 완료되었습니다.\n")
    with open(os.path.join(d, "sub", "deeper", "c.md"), "w", encoding="utf-8") as fh:
        fh.write("\uc548녕\n")
    with open(os.path.join(d, "skip.py"), "w", encoding="utf-8") as fh:
        fh.write("print('hi')\n")
    r = run(["--json", d])
    try:
        data = json.loads(r.stdout)
    except Exception:
        data = {}
    keys = sorted(os.path.relpath(k, d) for k in data)
    check("directory finds md+txt recursively", keys == ["a.md", os.path.join("sub", "b.txt"),
                                                         os.path.join("sub", "deeper", "c.md")], keys)
    check("directory exit 1 when a file has an error", r.returncode == 1, r.returncode)

    empty = tempfile.mkdtemp()
    try:
        r = run([empty])
        check("empty directory exits 2, not 0", r.returncode == 2, r.returncode)
    finally:
        shutil.rmtree(empty)
finally:
    shutil.rmtree(d)

# 14. --register actually changes the verdict.
r = run(["--register", "합니다체", "-"], "이 기능은 정말 좋아요. 이것도 좋아요. 저것도 좋아요.\n")
check("--register 합니다체 flags 해요체 text", "register-expected" in r.stdout, r.stdout[:200])

print()
if fails:
    print(f"{len(fails)} FAILED: {', '.join(fails)}")
    sys.exit(1)
print("all tests passed")

# 15. Short text: one sentence in the other register must fail --register. The
#     heuristic needs volume before it speaks, but a human naming the register
#     does not. This is the exact shape a reader reported: three sentences,
#     one of them 해요체, and the old code said nothing.
MIXED = "결제가 완료되었습니다. 영수증은 이메일로 보내 드립니다. 다시 시도해 주세요.\n"
r = run(["--register", "합니다체", "-"], MIXED)
check("3-sentence file with one 해요체 ending is flagged",
      "register-expected" in r.stdout, r.stdout[:200])
check("...and exits 1", r.returncode == 1, r.returncode)

# 16. Without --register the heuristic stays quiet on that short file: documented,
#     not a bug. If this starts firing, the README note is wrong.
r = run(["-"], MIXED)
check("heuristic stays quiet on short files without --register",
      "register-mix" not in r.stdout, r.stdout[:200])
