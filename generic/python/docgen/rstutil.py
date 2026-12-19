# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""RST emission helpers — deterministic (sorted inputs, no timestamps,
no random tokens).  Every generator function returns a list of lines;
the page assembler concatenates and writes once.  The helpers use only
stock docutils constructs (titles, ``list-table``, ``note``, literal
blocks, comments) so ``docs/conf.py`` needs no change."""

TODO_PROSE = "TODO(prose)"


def title(text, char="=", indent=""):
    """A RST title/section overline+underline of ``text``."""
    n = max(len(text), 3)
    return [indent + char * n, indent + text, indent + char * n, ""]


def section(text, char="=", indent=""):
    """Alias of :func:`title` — reads better at call sites."""
    return title(text, char, indent)


def para(text, indent=""):
    """A paragraph (``\\n``-separated lines kept as written)."""
    out = []
    for ln in text.split("\n"):
        out.append(indent + ln)
    out.append("")
    return out


def todo_prose(prompt, indent=""):
    """A prose slot the maintainer fills.  Marked with a literal
    ``TODO(prose)`` comment so a docs gate can count them and the G6
    prose-budget check can require the count to shrink (or hit zero)
    per chapter.  Generated sections never contain prose the generator
    invented: every explanatory paragraph is either generated from
    data with a cited source or one of these slots."""
    return [indent + ".. %s: %s" % (TODO_PROSE, prompt), ""]


def literal_block(lines, indent=""):
    """A ``::`` literal block (content indented past the marker;
    docutils strips the common indent again at render time)."""
    out = ["::", ""]
    for ln in lines:
        out.append(indent + "  " + ln)
    out.append("")
    return out


def note(text, indent=""):
    """A ``note`` directive body (multi-line: ``\\n``-separated lines,
    each indented under the directive; wrap at the call site if the
    text is a paragraph)."""
    out = [".. note::"]
    for ln in text.split("\n"):
        out.append(indent + "   " + ln)
    out.append("")
    return out


def list_table(header, rows, widths=None, indent=""):
    """A ``list-table`` directive; rows: list of list-of-str.  The
    caller sorts (determinism) — this helper adds no ordering."""
    out = [".. list-table::", indent + "   :header-rows: 1"]
    if widths:
        out.append(indent + "   :widths: %s"
                   % " ".join(str(x) for x in widths))
    out.append("")

    def row(cells):
        line = indent + "   * - " + str(cells[0])
        for c in cells[1:]:
            line += "\n" + indent + "     - " + str(c)
        out.append(line)

    row(header)
    for r in rows:
        row(r)
    out.append("")
    return out


def bullet(items, indent=""):
    """A bullet list."""
    out = []
    for it in items:
        out.append(indent + "- " + it)
    out.append("")
    return out


def definition_block(items, indent=""):
    """items: [(term, definition)] -> RST definition list."""
    out = []
    for term, dfn in items:
        out.append(indent + term)
        out.append(indent + "    " + dfn)
        out.append("")
    return out