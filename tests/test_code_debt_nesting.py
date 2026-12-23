"""Regression tests for control-flow nesting heuristics."""

from __future__ import annotations

from pathlib import Path

from repoman.config import ScannerConfig
from repoman.scanners.code_debt import CodeDebtScanner
from repoman.utils.file_utils import strip_comments
from repoman.utils.metrics import calculate_nesting_depth


def test_calculate_nesting_depth_jsx_prose_does_not_pair_with_inline_objects() -> None:
    """Prose control words in JSX text must not pair with later object braces."""
    lines = [
        "export function RetryNotice({ job }) {\n",
        "  return (\n",
        '    <div className="notice">\n',
        "      <p>If the job fails, retry: for now, while busy, do nothing.</p>\n",
        '      <div style={{display: {grid: {area: {name: "notice"}}}}}>{job.id}</div>\n',
        "      <p>try again</p>\n",
        "    </div>\n",
        "  );\n",
        "}\n",
    ]

    assert calculate_nesting_depth(lines, "typescript") == 0


def test_calculate_nesting_depth_counts_allman_blocks() -> None:
    """A block on its own line still belongs to the control statement above it."""
    lines = [
        "if (a)\n",
        "{\n",
        "  while (b)\n",
        "  { if (c) {\n",
        "    run();\n",
        "  } }\n",
        "}\n",
    ]

    assert calculate_nesting_depth(lines, "typescript") == 3


def test_calculate_nesting_depth_literals_do_not_close_control_blocks() -> None:
    """Objects and JSX expressions closed on one line leave the depth alone."""
    lines = [
        "if (a) {\n",
        "  log({ a: { b: 1 } });\n",
        "  const view = <p style={{ color }}>{a}</p>;\n",
        "  for (const x of a) {\n",
        "    log({ x });\n",
        "  }\n",
        "}\n",
        "while (b) {\n",
        "}\n",
    ]

    assert calculate_nesting_depth(lines, "typescript") == 2


def test_calculate_nesting_depth_ignores_braces_inside_strings() -> None:
    lines = [
        'if (a) { console.log("{"); }\n',
        "if (b) { log('{', `{`, \"if {\"); }\n",
        "if (c) {\n",
        "}\n",
    ]

    assert calculate_nesting_depth(lines, "typescript") == 1


def test_calculate_nesting_depth_remembers_multiline_literals() -> None:
    lines = [
        "if (a) {\n",
        "  const options = {\n",
        "    retry: true,\n",
        "  };\n",
        "  if (b) {\n",
        "  }\n",
        "}\n",
    ]

    assert calculate_nesting_depth(lines, "typescript") == 2


def test_calculate_nesting_depth_keeps_braces_between_rust_lifetimes() -> None:
    lines = [
        "if a { let v = Wrapper::<'a> { inner: &'a x };\n",
        "  if b {\n",
        "  }\n",
        "}\n",
    ]

    assert calculate_nesting_depth(lines, "rust") == 2


def test_calculate_nesting_depth_ignores_tsx_layout_indentation() -> None:
    lines = [
        "export function Page() {\n",
        "  return (\n",
        "    <Layout>\n",
        "      <Section>\n",
        "        <Card>\n",
        "          <Button>Save</Button>\n",
        "        </Card>\n",
        "      </Section>\n",
        "    </Layout>\n",
        "  );\n",
        "}\n",
    ]

    assert calculate_nesting_depth(lines, "typescript") == 0


def test_calculate_nesting_depth_counts_python_control_flow() -> None:
    lines = [
        "def process(items):\n",
        "    for item in items:\n",
        "        if item.ready:\n",
        "            while item.has_more():\n",
        "                if item.should_emit():\n",
        "                    emit(item)\n",
    ]

    assert calculate_nesting_depth(lines, "python") == 4


def test_calculate_nesting_depth_counts_allman_brace_control_flow() -> None:
    lines = [
        "if (isReady)\n",
        "{\n",
        "  while (hasMore)\n",
        "  {\n",
        "    process();\n",
        "  }\n",
        "}\n",
    ]

    assert calculate_nesting_depth(lines, "typescript") == 2


def test_calculate_nesting_depth_counts_ruby_control_flow() -> None:
    lines = [
        "def process(items)\n",
        "  if items.any?\n",
        "    items.each do |item|\n",
        "      if item.valid?\n",
        "        puts item\n",
        "      end\n",
        "    end\n",
        "  end\n",
        "end\n",
    ]

    assert calculate_nesting_depth(lines, "ruby") == 3


def test_calculate_nesting_depth_ignores_single_line_control_without_block() -> None:
    lines = [
        "if (ready) doWork();\n",
        "const obj = { key: 1 };\n",
        "function x() {\n",
        "  return 1;\n",
        "}\n",
    ]

    assert calculate_nesting_depth(lines, "typescript") == 0


def test_calculate_nesting_depth_does_not_inflate_python_match_case() -> None:
    """case arms inside match should not count as independent nesting levels."""
    lines = [
        "match command:\n",
        "    case 'quit':\n",
        "        if should_confirm:\n",
        "            for item in pending:\n",
        "                cleanup(item)\n",
        "    case 'run':\n",
        "        execute()\n",
    ]

    # match=1, if=2, for=3 — 'case' arms are NOT additional nesting
    assert calculate_nesting_depth(lines, "python") == 3


def test_code_debt_scanner_does_not_flag_tsx_markup_as_deep_nesting(
    tmp_path: Path,
) -> None:
    file_path = tmp_path / "src" / "page.tsx"
    file_path.parent.mkdir(parents=True)
    file_path.write_text(
        "\n".join(
            [
                "export function Page() {",
                "  return (",
                "    <Layout>",
                "      <Section>",
                "        <Card>",
                "          <Button>Save</Button>",
                "        </Card>",
                "      </Section>",
                "    </Layout>",
                "  );",
                "}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src"],
        include_extensions=[".tsx"],
    )

    findings = CodeDebtScanner(cfg).scan([file_path])

    assert all(f.rule != "deep-nesting" for f in findings)


def test_calculate_nesting_depth_unknown_language_returns_zero() -> None:
    """Unsupported language silently returns 0 (no nesting detected)."""
    lines = [
        "if condition {\n",
        "    for item in list {\n",
        "        process(item)\n",
        "    }\n",
        "}\n",
    ]
    assert calculate_nesting_depth(lines, "brainfuck") == 0


def test_strip_comments_skips_marker_inside_string_literal() -> None:
    """Comment marker inside a string should not cause stripping of that line."""
    lines = [
        'const msg = "if you try // seriously";\n',
        "if (x) { // real comment\n",
    ]
    result = strip_comments(lines, "typescript")
    assert result[0].strip() == 'const msg = "if you try // seriously";'
    assert result[1].strip() == "if (x) {"


def test_calculate_nesting_depth_ruby_block_comments_not_counted() -> None:
    """Content inside =begin/=end Ruby block comments must not affect depth."""
    lines = [
        "=begin\n",
        "if this_is_a_comment:\n",
        "  for x in y:\n",
        "=end\n",
        "def real_method\n",
        "  if condition\n",
        "    puts 'hi'\n",
        "  end\n",
        "end\n",
    ]
    assert calculate_nesting_depth(lines, "ruby") == 1


def test_calculate_nesting_depth_switch_case_not_double_counted() -> None:
    """case labels inside switch should not inflate nesting depth."""
    lines = [
        "switch (cmd) {\n",
        "  case 'quit':\n",
        "    if (confirm) {\n",
        "      cleanup();\n",
        "    }\n",
        "    break;\n",
        "  case 'run':\n",
        "    execute();\n",
        "    break;\n",
        "}\n",
    ]
    # switch=1, if=2 — case labels are NOT extra nesting
    assert calculate_nesting_depth(lines, "typescript") == 2


def test_calculate_nesting_depth_jsx_prose_before_an_expression_line() -> None:
    """A JSX expression on its own line is not the block of the prose above it."""
    lines = [
        "function List({ items }) {\n",
        "  return (\n",
        "    <div>\n",
        "      for now, while busy, do nothing, try again when done\n",
        "      {items.map((item) => <p style={{display: {grid: {area: 1}}}}>{item}</p>)}\n",
        "    </div>\n",
        "  );\n",
        "}\n",
    ]

    assert calculate_nesting_depth(lines, "typescript") == 0


def test_calculate_nesting_depth_jsx_prose_that_looks_like_a_condition() -> None:
    """JSX text can read exactly like a control statement."""
    lines = [
        "<p>\n",
        "  if (ready)\n",
        "  {items.map((item) => <span>{item}</span>)}\n",
        "</p>\n",
    ]

    assert calculate_nesting_depth(lines, "typescript") == 0


def test_calculate_nesting_depth_counts_rust_allman_without_parentheses() -> None:
    """Rust conditions carry no parentheses, on one line or several."""
    lines = [
        "if ready\n",
        "{\n",
        "    while a\n",
        "    {\n",
        "        run();\n",
        "    }\n",
        "}\n",
    ]

    assert calculate_nesting_depth(lines, "rust") == 2


def test_calculate_nesting_depth_counts_allman_else_and_try() -> None:
    """Keywords without a condition still own the block on the next line."""
    lines = [
        "try\n",
        "{\n",
        "  if (a)\n",
        "  {\n",
        "  }\n",
        "  else\n",
        "  {\n",
        "    for (const x of xs)\n",
        "    {\n",
        "    }\n",
        "  }\n",
        "}\n",
        "catch (error)\n",
        "{\n",
        "}\n",
    ]

    assert calculate_nesting_depth(lines, "typescript") == 3


def test_calculate_nesting_depth_ignores_braces_in_regex_literals() -> None:
    """An unmatched brace in a regex must not leave later blocks looking nested."""
    block = [
        "if (part) {\n",
        "  part = part.replace(/{/g, '').split(/[/{]/);\n",
        "}\n",
    ]

    assert calculate_nesting_depth(block * 6, "javascript") == 1

    returned = ["if (part) {\n", "  return /^\\{/.test(part);\n", "}\n"]
    assert calculate_nesting_depth(returned * 4, "javascript") == 1


def test_calculate_nesting_depth_ignores_braces_in_rust_byte_literals() -> None:
    """A parser compares bytes such as `b'{'`, which open nothing."""
    block = ["if peek == b'{' {\n", "    depth += 1;\n", "}\n"]

    assert calculate_nesting_depth(block * 3, "rust") == 1
