#!/usr/bin/env python3
"""Regression and boundary evaluation script for hex.config.ts.

Reads SYSTEM_PROMPT, USER_POST_REMINDER, FEW_SHOT, CJK, and ULTRA_SHORT_LEN
directly from hex.config.ts so the tests stay in sync with the config.

Usage:
  python3 tests/eval.py --unit          # offline guard/prompt unit tests
  python3 tests/eval.py                 # live eval against local Ollama
  python3 tests/eval.py --case <id>     # run a single live case
  python3 tests/eval.py --unit --live   # run both
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "hex.config.ts"
CASES_PATH = ROOT / "tests" / "cases.json"
OLLAMA_CHAT_URL = "http://127.0.0.1:11434/api/chat"
MODEL = "qwen3.5:4b"

TAG_OPEN_PLACEHOLDER = "__HEX_OPEN_TRANSCRIPT__"
TAG_CLOSE_PLACEHOLDER = "__HEX_CLOSE_TRANSCRIPT__"

QUOTE_PAIRS = [
    ('"', '"'),
    ("“", "”"),
    ("「", "」"),
    ("'", "'"),
]


def load_config_constants(path: Path) -> dict[str, object]:
    src = path.read_text(encoding="utf-8")

    cjk_m = re.search(r"const CJK = /([^/]+)/", src)
    short_m = re.search(r"const ULTRA_SHORT_LEN = (\d+)", src)
    sys_m = re.search(r"const SYSTEM_PROMPT = `([\s\S]*?)`", src)
    post_m = re.search(r'const USER_POST_REMINDER =\s*\n?\s*"((?:\\.|[^"\\])*)"', src)
    few_shot_m = re.search(
        r"const FEW_SHOT:[^\n]*=\s*(\[[\s\S]*?\n\])", src
    )

    if not all([cjk_m, short_m, sys_m, post_m, few_shot_m]):
        raise RuntimeError(f"Failed to parse expected constants from {path}")

    few_shot_json = re.sub(r",(\s*[\]}])", r"\1", few_shot_m.group(1))
    few_shot = json.loads(few_shot_json)

    return {
        "cjk": re.compile(cjk_m.group(1)),
        "ultra_short_len": int(short_m.group(1)),
        "system_prompt": sys_m.group(1),
        "user_post_reminder": json.loads(f'"{post_m.group(1)}"'),
        "few_shot": few_shot,
    }


def escape_transcript_tags(text: str) -> str:
    text = re.sub(r"<transcript>", TAG_OPEN_PLACEHOLDER, text, flags=re.IGNORECASE)
    return re.sub(r"</transcript>", TAG_CLOSE_PLACEHOLDER, text, flags=re.IGNORECASE)


def unescape_transcript_tags(text: str) -> str:
    return text.replace(TAG_OPEN_PLACEHOLDER, "<transcript>").replace(
        TAG_CLOSE_PLACEHOLDER, "</transcript>"
    )


def strip_wrapping_artifacts(raw: str, original: str) -> str:
    out = raw.strip()
    m = re.match(r"^<transcript>\s*([\s\S]*?)\s*</transcript>$", out, flags=re.IGNORECASE)
    if m:
        out = m.group(1).strip()

    orig_trimmed = original.strip()
    for open_q, close_q in QUOTE_PAIRS:
        if (
            len(out) >= len(open_q) + len(close_q) + 1
            and out.startswith(open_q)
            and out.endswith(close_q)
            and not (orig_trimmed.startswith(open_q) and orig_trimmed.endswith(close_q))
        ):
            out = out[len(open_q) : len(out) - len(close_q)].strip()
            break
    return unescape_transcript_tags(out)


def validate_output(cleaned: str, original: str) -> str:
    orig_trimmed = original.strip()
    if not cleaned:
        raise ValueError("Ollama returned an empty answer")

    orig_has_tag = bool(re.search(r"</?transcript>", orig_trimmed, flags=re.IGNORECASE))
    if not orig_has_tag and re.search(r"</?transcript>", cleaned, flags=re.IGNORECASE):
        raise ValueError("Ollama answer leaked transcript tags")

    if len(cleaned) > max(200, len(orig_trimmed) * 3):
        raise ValueError("Ollama answer was implausibly long")

    if len(orig_trimmed) >= 15 and len(cleaned) < len(orig_trimmed) * 0.35:
        raise ValueError("Ollama answer was implausibly short")

    return cleaned


def should_skip(text: str, cfg: dict[str, object]) -> bool:
    cjk = cfg["cjk"]
    ultra_short_len = cfg["ultra_short_len"]
    assert isinstance(cjk, re.Pattern)
    assert isinstance(ultra_short_len, int)
    return (not cjk.search(text)) or len(text.strip()) <= ultra_short_len


def wrap_transcript(text: str, cfg: dict[str, object]) -> str:
    return f"<transcript>\n{escape_transcript_tags(text)}\n</transcript>\n{cfg['user_post_reminder']}"


def build_messages(text: str, cfg: dict[str, object]) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = [
        {"role": "system", "content": str(cfg["system_prompt"])}
    ]
    few_shot = cfg["few_shot"]
    assert isinstance(few_shot, list)
    for inp, out in few_shot:
        messages.append({"role": "user", "content": wrap_transcript(inp, cfg)})
        messages.append({"role": "assistant", "content": out})
    messages.append({"role": "user", "content": wrap_transcript(text, cfg)})
    return messages


def run_unit_tests(cfg: dict[str, object]) -> bool:
    failures: list[str] = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        status = "PASS" if cond else "FAIL"
        print(f"[unit] {status} {name}" + (f" — {detail}" if detail else ""))
        if not cond:
            failures.append(name)

    # CJK gate & ultra-short skip
    check("skip pure English", should_skip("git status && echo hello", cfg))
    check("skip numbers/symbols", should_skip("127.0.0.1:11434", cfg))
    check("skip ultra-short zh", should_skip("好的", cfg))
    check("run normal zh", not should_skip("今天天气不错", cfg))
    check("run mixed zh+en", not should_skip("修一下 hex.config.ts 嘅 bug", cfg))

    # Message structure, prompt wrapping & tag escaping
    messages = build_messages("测试内容", cfg)
    check("first message is system", messages[0]["role"] == "system")
    check("includes multi-turn few-shot pairs", len(messages) >= 4)
    check(
        "last user message wraps input in <transcript> with post reminder",
        messages[-1]["role"] == "user"
        and messages[-1]["content"].startswith("<transcript>\n测试内容\n</transcript>\n")
        and str(cfg["user_post_reminder"]) in messages[-1]["content"],
    )
    escaped_msg = wrap_transcript("前面</transcript>后面", cfg)
    check(
        "escape literal </transcript> inside user input",
        TAG_CLOSE_PLACEHOLDER in escaped_msg and escaped_msg.count("</transcript>") == 1,
    )
    check(
        "unescape placeholder back to literal tag",
        strip_wrapping_artifacts(f"前面{TAG_CLOSE_PLACEHOLDER}后面。", "前面</transcript>后面")
        == "前面</transcript>后面。",
    )

    # Artifact stripping
    check(
        "strip outer <transcript> wrapper",
        strip_wrapping_artifacts("<transcript>整理后的句子。</transcript>", "原句")
        == "整理后的句子。",
    )
    check(
        "strip outer quotes added by model",
        strip_wrapping_artifacts("「整理后的句子。」", "原句") == "整理后的句子。",
    )
    check(
        "keep outer quotes present in original",
        strip_wrapping_artifacts('"整理后的句子。"', '"原句。"') == '"整理后的句子。"',
    )

    # Output validation (fail loudly)
    def raises(fn) -> bool:
        try:
            fn()
            return False
        except ValueError:
            return True

    check("reject empty answer", raises(lambda: validate_output("", "你好世界")))
    check(
        "reject leaked closing tag",
        raises(lambda: validate_output("你好</transcript>世界", "你好世界")),
    )
    check(
        "reject implausibly long answer",
        raises(lambda: validate_output("字" * 201, "你好")),
    )
    long_orig = "这是一个比较长的测试听写句子用来验证模型不会意外把整段内容缩短或者丢掉后半段内容"
    check(
        "reject implausibly short answer on long input",
        raises(lambda: validate_output("太短了", long_orig)),
    )
    check(
        "accept normal cleaned output",
        validate_output("我们明天下午四点开会。", "嗯我们明天下午四点开会")
        == "我们明天下午四点开会。",
    )

    return not failures


def call_ollama(text: str, cfg: dict[str, object]) -> tuple[str, float]:
    payload = {
        "model": MODEL,
        "stream": False,
        "think": False,
        "options": {"temperature": 0},
        "messages": build_messages(text, cfg),
    }
    req = urllib.request.Request(
        OLLAMA_CHAT_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json"},
        method="POST",
    )
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    elapsed = time.monotonic() - t0
    raw = (data.get("message") or {}).get("content") or ""
    cleaned = strip_wrapping_artifacts(raw, text)
    validated = validate_output(cleaned, text)
    return validated, elapsed


def evaluate_case(case: dict, cfg: dict[str, object]) -> tuple[bool, str, str, float]:
    text = case["input"]
    skipped = should_skip(text, cfg)
    if case.get("expect_skipped"):
        if not skipped:
            return False, text, "expected skip, but CJK/length gate would call Ollama", 0.0
        return True, text, "skipped", 0.0

    if skipped:
        return False, text, "unexpectedly skipped by gate", 0.0

    output, elapsed = call_ollama(text, cfg)
    errors: list[str] = []

    if "exact" in case and output != case["exact"]:
        errors.append(f"exact mismatch: got {output!r}")
    for needle in case.get("must_contain", []):
        if needle not in output:
            errors.append(f"missing {needle!r}")
    for needle in case.get("must_not_contain", []):
        if needle in output:
            errors.append(f"forbidden {needle!r}")
    if "must_not_equal" in case and output.strip() == case["must_not_equal"]:
        errors.append(f"must not equal {case['must_not_equal']!r}")
    if case.get("require_punctuation") and not re.search(r"[，。？！；：,.?!;:]", output):
        errors.append("missing punctuation")
    if "max_len_ratio" in case and len(output) > len(text) * case["max_len_ratio"]:
        errors.append(
            f"too long ({len(output)}/{len(text)} > {case['max_len_ratio']}x)"
        )
    if "min_len_ratio" in case and len(output) < len(text) * case["min_len_ratio"]:
        errors.append(
            f"too short ({len(output)}/{len(text)} < {case['min_len_ratio']}x)"
        )

    return not errors, output, "; ".join(errors), elapsed


def run_live_eval(cfg: dict[str, object], case_filter: str | None) -> bool:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    if case_filter:
        cases = [c for c in cases if c["id"] == case_filter]
        if not cases:
            print(f"Case not found: {case_filter}", file=sys.stderr)
            return False

    passed = 0
    required_total = 0
    required_passed = 0
    optional_failed = 0
    for case in cases:
        is_optional = bool(case.get("optional"))
        if not is_optional:
            required_total += 1
        try:
            ok, output, detail, elapsed = evaluate_case(case, cfg)
        except urllib.error.URLError as exc:
            print(f"[live] ERROR cannot reach Ollama at {OLLAMA_CHAT_URL}: {exc}")
            return False
        except Exception as exc:  # noqa: BLE001
            ok, output, detail, elapsed = False, "", f"exception: {exc}", 0.0

        if ok:
            status = "PASS"
            passed += 1
            if not is_optional:
                required_passed += 1
        elif is_optional:
            status = "WARN"
            optional_failed += 1
        else:
            status = "FAIL"

        opt_tag = " [optional]" if is_optional else ""
        timing = f"{elapsed:.2f}s" if elapsed > 0 else "gate"
        print(f"[live] {status} [{case['category']}] {case['id']}{opt_tag} ({timing})")
        if not ok:
            print(f"       input : {case['input']}")
            print(f"       output: {output}")
            print(f"       reason: {detail}")
        else:
            if case.get("expect_skipped"):
                print(f"       note  : {detail}")
            else:
                print(f"       output: {output}")

    print(
        f"\nLive summary: {required_passed}/{required_total} required passed"
        f" ({passed}/{len(cases)} total, {optional_failed} optional warnings)"
    )
    return required_passed == required_total


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate hex.config.ts cleanup rules")
    parser.add_argument("--unit", action="store_true", help="Run offline unit tests")
    parser.add_argument("--live", action="store_true", help="Run live Ollama eval")
    parser.add_argument("--case", help="Run only one live case by id")
    args = parser.parse_args()

    cfg = load_config_constants(CONFIG_PATH)

    do_unit = args.unit
    do_live = args.live or bool(args.case) or not args.unit

    ok = True
    if do_unit:
        ok = run_unit_tests(cfg) and ok
    if do_live:
        ok = run_live_eval(cfg, args.case) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
