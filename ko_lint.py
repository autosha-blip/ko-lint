#!/usr/bin/env python3
"""ko_lint.py — mechanical checks for Korean text produced by translation.

No dependencies. Flags the things a machine can decide, so a human (or a
stronger pass) only has to judge the things a machine cannot.

Usage:
  python3 ko_lint.py FILE [FILE ...]          # human-readable report
  python3 ko_lint.py DIR [DIR ...]            # all *.md and *.txt under DIR, recursively
  python3 ko_lint.py --json FILE              # machine-readable
  python3 ko_lint.py --register 합니다체 FILE  # expected register, to catch mixing
  echo "text" | python3 ko_lint.py -

Exit codes:
  0  no error-level findings
  1  at least one error-level finding
  2  usage problem (unknown flag, unreadable file, nothing to check)
"""
import argparse
import json
import os
import re
import sys

ERROR = "error"
WARN = "warn"
NOTE = "note"

# Whole-file register markers. 합니다체 = formal polite; 해요체 = informal polite.
FORMAL = [r"니다", r"하십시오", r"하십시요"]  # every 합니다체 ending ends in -니다
INFORMAL = [r"해요", r"예요", r"이에요", r"세요", r"네요", r"죠", r"거예요", r"할게요",
            r"[어아]요", r"나요", r"가요"]

# Phrases that are grammatical but read as translated-from-English.
TRANSLATIONESE = [
    (r"에\s*대해(서)?", "'~에 대해(서)' — usually a literal 'about/regarding'. Try '~을/를' or restructure."),
    (r"를\s*통해(서)?", "'~를 통해' — literal 'through'. Often '~로' or a plain verb is more natural."),
    (r"의\s*경우(에)?", "'~의 경우' — literal 'in the case of'. Usually '~면/~라면' or just the topic particle."),
    (r"에\s*있어서", "'~에 있어서' — literal 'in terms of'. Almost always cuttable."),
    (r"그것(은|을|이)", "'그것' — English 'it' made explicit. Korean usually drops the subject."),
    (r"(하는|되는)\s*것이\s*가능", "'~하는 것이 가능합니다' — wordy. Use '~할 수 있습니다' or the direct verb."),
    (r"여러분", "'여러분' — fine in speech/ads, wrong in UI or docs. Check the context."),
    (r"제공(합니다|해\s*드립니다|됩니다)", "'제공합니다' is a common crutch. Name the action instead ('보여 줍니다', '받을 수 있습니다')."),
    (r"귀하", "'귀하' — bureaucratic. Consumer copy uses '고객님' or nothing."),
    (r"당신", "'당신' — Korean almost never addresses the reader this way; drop it or use a role noun."),
    (r"우리는", "'우리는' — often '저희는' in customer-facing copy (lowering the speaker)."),
]

# Spacing errors that are unambiguous (no context needed).
SPACING = [
    (r"수\s*없", None),          # handled below: correct form is '수 없'
    (r"할\s*수\s*있", None),
]

SPACING_BAD = [
    (r"수있", "'수있' → '수 있'"),
    (r"할때", "'할때' → '할 때'"),
    (r"그렇지않", "'그렇지않' → '그렇지 않'"),
    (r"안됩니다", "'안됩니다' → '안 됩니다'"),
    (r"못합니다", "'못합니다' → '못 합니다'"),
    (r"할수록", "'할수록' → '할 수록'"),
    (r"된것", "'된것' → '된 것'"),
    (r"할것", "'할것' → '할 것'"),
    (r" \.", "' .' → '.'"),
    (r" ,", "' ,' → ','"),
    (r"[가-힣]  +[가-힣]", "double space between Korean words"),
]

# A variable glued straight to a particle: the particle depends on the final
# consonant of the value, which the template cannot know.
JOSA_VAR = re.compile(r"(\{[^}]+\}|\$\{[^}]+\}|%[sd]|\[[^\]]+\])\s*(은|는|이|가|을|를|과|와|으로|로)\b")

PLACEHOLDER = re.compile(r"(\{[^}]+\}|\$\{[^}]+\}|%[sd]|\[[^\]]+\])")


def split_lines(text):
    return text.splitlines() or [text]


def count_markers(text, pats):
    return sum(len(re.findall(p, text)) for p in pats)


def lint(text, expected_register=None):
    findings = []

    def add(level, rule, lineno, line, msg):
        findings.append({
            "level": level,
            "rule": rule,
            "line": lineno,
            "excerpt": line.strip()[:120],
            "message": msg,
        })

    lines = split_lines(text)

    # 1. register mixing.
    #   Greetings are register-neutral: 안녕하세요 is used in both 합니다체 and 해요체,
    #   so counting it as 해요체 invents a false split. Strip before counting.
    counted = text.replace("안녕하세요", "").replace("안녕하십니까", "")
    n_formal = count_markers(counted, FORMAL)
    n_informal = count_markers(counted, INFORMAL)
    if n_formal and n_informal:
        total = n_formal + n_informal
        minority = min(n_formal, n_informal)
        share = minority / total
        # Short files cannot be judged: one stray marker in eight lines is noise.
        if total >= 6 and minority >= 3 and share > 0.15:
            level = ERROR if share > 0.35 else WARN
            add(level, "register-mix", 0, "",
                f"both registers present (합니다체 {n_formal} / 해요체 {n_informal}, "
                f"{share:.0%} minority). Pick one per surface: product page = 합니다체, "
                f"in-product and support = 해요체.")

    #   With an explicit --register the contract is strict: one sentence in the
    #   other register is a finding, because the file is meant to be uniform. The
    #   heuristic above needs volume before it speaks; a human who names the
    #   register has already done that part, so it must not go quiet on short text.
    if expected_register == "합니다체" and n_informal:
        add(ERROR, "register-expected", 0, "",
            f"expected 합니다체 but found {n_informal} 해요체 marker(s). One is enough "
            f"to fail: the whole file is meant to be 합니다체. If you quote speech in "
            f"the other register, check that file without --register.")
    if expected_register == "해요체" and n_formal:
        add(ERROR, "register-expected", 0, "",
            f"expected 해요체 but found {n_formal} 합니다체 marker(s). One is enough "
            f"to fail: the whole file is meant to be 해요체. If you quote speech in "
            f"the other register, check that file without --register.")

    # 2. translationese
    for i, line in enumerate(lines, 1):
        for pat, msg in TRANSLATIONESE:
            if re.search(pat, line):
                add(WARN, "translationese", i, line, msg)

    # 3. spacing
    for i, line in enumerate(lines, 1):
        for pat, msg in SPACING_BAD:
            if re.search(pat, line):
                add(ERROR, "spacing", i, line, msg)

    # 4. particles glued to variables
    for i, line in enumerate(lines, 1):
        for m in JOSA_VAR.finditer(line):
            add(ERROR, "variable-josa", i, line,
                f"'{m.group(0)}' — the particle depends on the final consonant of the value "
                f"({m.group(2)}). Use a noun-final label ('{m.group(1)} 선택') or pick the "
                f"particle at render time from (code % 28).")

    # 5. untranslated placeholder / markup leftovers
    for i, line in enumerate(lines, 1):
        for m in PLACEHOLDER.finditer(line):
            add(NOTE, "placeholder", i, line,
                f"placeholder {m.group(0)} — check it survives translation and sits on a "
                f"noun, not inside a particle.")

    # 6. punctuation style
    if "\u2014" in text and re.search(r"\S\u2014\S", text):
        add(NOTE, "punctuation", 0, "",
            "em dash glued to text — Korean normally spaces it or restructures the sentence.")
    if re.search(r"[가-힣]!", text):
        add(NOTE, "punctuation", 0, "",
            "'!' straight after Korean — exclamation marks read stronger in Korean than in "
            "English marketing copy. Check it earns its place.")
    q_open, q_close = text.count("\u201c"), text.count("\u201d")
    if q_open != q_close:
        add(ERROR, "quotes", 0, "", f"unbalanced curly quotes ({q_open} open / {q_close} close).")

    # 7. length (Korean is usually 10-25% SHORTER in characters, but 15-30% longer
    #    in bytes and can be longer than English for noun stacks)
    add(NOTE, "length", 0, "", f"{len(text)} characters, {len(text.encode('utf-8'))} bytes — "
                               f"check UI strings against the box, not the English source.")

    return findings


SKIP_DIRS = {".git", ".hg", ".svn", "__pycache__", "node_modules", ".venv", "venv", "dist", "build"}
TEXT_EXTS = (".md", ".txt")


def _die(msg):
    print(msg, file=sys.stderr)
    sys.exit(2)


def expand_paths(paths):
    """Turn a mix of files, directories and '-' into a file list.

    Directories are searched recursively for *.md and *.txt. Raises
    SystemExit(2) if something named cannot be read or nothing was found,
    because silently linting zero files in CI is worse than failing.
    """
    files, seen_stdin = [], False
    for p in paths:
        if p == "-":
            if not seen_stdin:
                files.append("-")
                seen_stdin = True
            continue
        if os.path.isdir(p):
            found = []
            for root, dirs, names in os.walk(p):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
                found.extend(os.path.join(root, n) for n in sorted(names)
                             if n.lower().endswith(TEXT_EXTS))
            if not found:
                _die(f"ko_lint.py: no {'/'.join(TEXT_EXTS)} files under {p!r}")
            files.extend(found)
        elif os.path.exists(p):
            files.append(p)
        else:
            _die(f"ko_lint.py: cannot read {p!r}: no such file or directory")
    if not files:
        _die("ko_lint.py: nothing to check (pass a file, a directory, or - for stdin)")
    return files


def main(argv):
    ap = argparse.ArgumentParser(
        prog="ko_lint.py",
        description="Mechanical checks for Korean text produced by translation.",
        epilog="Exit codes: 0 = clean, 1 = error-level findings, 2 = usage problem. "
               "Directories are searched recursively for *.md and *.txt.",
    )
    ap.add_argument("paths", nargs="*", metavar="PATH",
                    help="files, directories, or - for stdin")
    ap.add_argument("--json", action="store_true", help="machine-readable JSON output")
    ap.add_argument("--register", choices=["합니다체", "해요체"], metavar="합니다체|해요체",
                    help="expected register; flags text that mixes in the other one")
    args = ap.parse_args(argv)
    if not args.paths:
        ap.print_help()
        return 2

    results = {}
    stdin_text = None
    for f in expand_paths(args.paths):
        try:
            if f == "-":
                if stdin_text is None:
                    stdin_text = sys.stdin.read()
                text = stdin_text
            else:
                with open(f, encoding="utf-8") as fh:
                    text = fh.read()
        except (OSError, UnicodeDecodeError) as e:
            _die(f"ko_lint.py: cannot read {f!r}: {e}")
        results[f] = lint(text, args.register)

    has_error = any(fd["level"] == ERROR for fs in results.values() for fd in fs)

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for f, findings in results.items():
            print(f"\n== {f}")
            if not findings:
                print("   no mechanical findings")
                continue
            for fd in sorted(findings, key=lambda x: (x["level"] != ERROR, x["level"] != WARN)):
                loc = f"L{fd['line']}" if fd["line"] else "file"
                print(f"   [{fd['level']:<5}] {fd['rule']:<15} {loc:<6} {fd['message']}")
                if fd["excerpt"]:
                    print(f"           > {fd['excerpt']}")
        print("\nMechanical checks only. Register, rhythm and whether a Korean would actually "
              "say it still need a reader.")
    return 1 if has_error else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
