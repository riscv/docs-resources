#!/usr/bin/env python3
"""Create the normative rules of standards documents from their tag files.

Every normative tag (an AsciiDoc anchor whose name starts with "norm:") is one normative rule.
The rule's name is the tag's name without the "norm:" prefix. The tags.rb Asciidoctor backend
writes the tag files. The text of a rule is the AsciiDoc source of its tag.

The JSON output lists the rules (see norm-rules-schema.json). The AsciiDoc output shows
them in the section structure of the documents, with one table for each section. Convert it with
Asciidoctor, the external_xrefs.rb extension, and the extensions of the standards documents, such
as their inline macros.
"""

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from functools import partial

NORM_PREFIX = "norm:"

# AsciiDoc section level of a chapter. Level 0 sections are parts (e.g., the volumes of a book).
CHAPTER_LEVEL = 1

# The AsciiDoc output has a heading for each section down to this level. It shows the rules of
# deeper sections in the table of their section at this level.
TABLE_LEVEL = 2


@dataclass(frozen=True)
class Section:
    # Unique key for the section (titles such as "Introduction" can repeat).
    key: str
    level: int
    title: str
    # Document order.
    order: int


@dataclass(frozen=True)
class Rule:
    name: str
    text: str
    chapter_name: str
    # The sections of the rule, from the outermost down to TABLE_LEVEL.
    sections: tuple[Section, ...]
    tag_filename: str
    url: str


def fail(msg: str):
    sys.exit(f"create_normative_rules.py: ERROR: {msg}")


# Asciidoctor PDF cannot break the content of a table cell across pages. A rule that has a table taller than a page would be
# cut off in the PDF. With --pdf, the text of such a rule is split into parts, each in a row of the rule table. The
# tables inside the text are split by rows, and each part keeps the header row of its table.
#
# The tool does not render the text, so it estimates the height of a part in points: a row of a table is as tall as its
# tallest cell (a line of text is LINE_HEIGHT points, and long text wraps to more lines) plus the padding of the row.
# The constants are fitted to the heights of 65 tables and parts of tables of the ISA manual that Asciidoctor PDF rendered
# with the RISC-V PDF theme. The estimate is within about 15% of the rendered height, except that it is lower for some tables
# with cells that span rows.
# Asciidoctor PDF cuts off a cell that is taller than a page. With the RISC-V PDF theme, the ISA manual builds with no cut
# off cell for a MAX_CELL_HEIGHT up to 760 and has one for 800. MAX_CELL_HEIGHT leaves a margin for the error of the estimate.
MAX_CELL_HEIGHT = 680.0
LINE_HEIGHT = 12.0
ROW_PADDING = 7.0
# Tables with cells that span rows are up to 30% taller than the estimate of their rows.
SPAN_FACTOR = 1.3
# Estimated characters in a line of a table (all columns) in the text column of the rule table, and in a paragraph.
TABLE_LINE_CHARS = 100
TEXT_LINE_CHARS = 100
# A table with this number of lines or fewer is kept in whole when the tool cannot analyze it.
UNPARSED_TABLE_LINES = 20

_SPAN = re.compile(r"(?:(?P<col>\d+)?(?:\.(?P<row>\d+))?\+|(?P<dup>\d+)\*)?[<^>]?(?:\.[<^>])?[a-z]?$")
_COLS_ATTR = re.compile(r'\bcols=(?:"([^"]*)"|([^,\]]*))')
_SEP_ATTR = re.compile(r'\bseparator=(?:"([^"]*)"|([^,\]]*))')
_HEADER_ATTR = re.compile(r'options="?[^"\]]*header|%header')


class _TableError(Exception):
    """A table that the tool cannot analyze to split it."""


@dataclass
class _Cell:
    cols: int
    rows: int
    column: int  # Estimated first column.
    text: list[str]


def _separators(line: str, sep: str) -> list[tuple[int, int, int, int]]:
    """Return (specifier start, separator start, column span, row span) of each cell separator in a table line."""
    found = []
    start = 0
    while (i := line.find(sep, start)) != -1:
        start = i + len(sep)
        if i > 0 and line[i - 1] == "\\":
            continue
        # The specifier is the text just before the separator, back to the start of the line or a space.
        # Text that is not a specifier is the end of the cell content.
        before = line[:i]
        spec = "" if not before or before[-1].isspace() else before.rsplit(None, 1)[-1]
        m = _SPAN.match(spec)
        if m is None:
            found.append((i, i, 1, 1))
            continue
        if m["dup"]:
            raise _TableError(f"unsupported cell duplication in table line {line!r}")
        found.append((i - len(spec), i, int(m["col"] or 1), int(m["row"] or 1)))
    return found


def _cells(line: str, sep: str) -> list[tuple[int, int]]:
    """Return the column span and row span of each cell that starts in an AsciiDoc table line."""
    return [(c, r) for _, _, c, r in _separators(line, sep)]


_MACRO = re.compile(r"\b[A-Za-z][\w-]*:(?:[\w.:/-]*)\[([^\]]*)\]")
_XREF = re.compile(r"<<[^,>]*,?([^>]*)>>")
_MARKUP = re.compile(r"[*_`#+^~\\]|\{[^}]*\}")


def _rendered_length(line: str) -> int:
    """Return the estimated number of characters that a line of AsciiDoc source shows.

    An inline macro (e.g., insn:addi[]) shows its name, and the markup of the formatting shows nothing.
    """
    line = _XREF.sub(lambda m: m[1] or "xxxx", line)
    line = _MACRO.sub(lambda m: m[0].split(":", 1)[1].split("[", 1)[0] + m[1], line)
    return len(_MARKUP.sub("", line).strip())


def _wrapped(text: list[str], chars: float) -> float:
    """Return the estimated number of lines of the text of a cell, with each line wrapped to chars characters."""
    lines = 0.0
    blank = False
    for ln in text:
        if not ln.strip():
            blank = True
            continue
        lines += (0.5 if blank and lines else 0) + max(1, -(-_rendered_length(ln) // max(1, int(chars))))
        blank = False
    return lines


def _row_cells(row: list[str], sep: str, filled: int) -> list[_Cell]:
    """Return the cells that start in the lines of a table row (filled is the number of columns that earlier rows fill)."""
    cells: list[_Cell] = []
    for ln in row:
        seps = _separators(ln, sep)
        # Text before the first separator of a line continues the cell of the previous line.
        head = ln[:seps[0][0]] if seps else ln
        if cells:
            cells[-1].text.append(head)
        for k, (spec_start, sep_start, cs, rs) in enumerate(seps):
            end = seps[k + 1][0] if k + 1 < len(seps) else len(ln)
            cells.append(_Cell(cs, rs, filled, [ln[sep_start + len(sep):end]]))
            filled += cs
    return cells


def _column_weights(attr: str, ncols: int) -> list[float]:
    """Return the relative width of each column of a table, from its cols attribute (equal widths if not numbers)."""
    m = _COLS_ATTR.search(attr)
    weights: list[float] = []
    if m:
        for col in (m[1] or m[2]).split(","):
            col = col.strip()
            mult = re.match(r"(\d+)\*(.*)$", col)
            count, col = (int(mult[1]), mult[2]) if mult else (1, col)
            num = re.search(r"\d+", col)
            weights += [float(num[0]) if num else 1.0] * count
    if len(weights) != ncols or not all(w > 0 for w in weights):
        weights = [1.0] * ncols
    return weights


def _group_height(rows: list[list[str]], sep: str, weights: list[float]) -> float:
    """Return the estimated height of rows that a table cannot break apart."""
    total = sum(weights)
    height = 0.0
    span_height = 0.0
    filled = 0
    for row in rows:
        cells = _row_cells(row, sep, 0)
        row_height = 1.0
        for cell in cells:
            width = sum(weights[cell.column:cell.column + cell.cols]) or weights[-1]
            cell_height = _wrapped(cell.text, TABLE_LINE_CHARS * width / total)
            if cell.rows > 1:
                span_height = max(span_height, cell_height * LINE_HEIGHT + ROW_PADDING * cell.rows)
            else:
                row_height = max(row_height, cell_height)
        height += row_height * LINE_HEIGHT + ROW_PADDING
    return max(height, span_height) * (SPAN_FACTOR if span_height else 1)


def split_tall_tables(name: str, text: str) -> list[str]:
    """Split the text of a rule into parts to put in separate cells.

    A table is split (by rows) only if the estimated height of the text is more than MAX_CELL_HEIGHT.
    The rest of the text stays in whole.
    """
    lines = text.splitlines()
    segments: list[tuple[list[str], str, list[str]]] = []  # (text lines, table attributes, table body)
    rest: list[str] = []
    i = 0
    while i < len(lines):
        if lines[i] != "|===":
            rest.append(lines[i])
            i += 1
            continue
        end = next((j for j in range(i + 1, len(lines)) if lines[j] == "|==="), None)
        if end is None:
            fail(f"rule {name}: unterminated table")
        # The attribute lines of the table are the lines before the delimiter that are in brackets.
        attrs: list[str] = []
        while rest and rest[-1].startswith("[") and rest[-1].endswith("]"):
            attrs.insert(0, rest.pop())
        segments.append((rest, "\n".join(attrs), lines[i + 1:end]))
        rest = []
        i = end + 1
    if not segments:
        return [text]
    segments.append((rest, "", []))
    # Keep the text in whole if it is short enough.
    try:
        height = sum(_wrapped(r, TEXT_LINE_CHARS) * LINE_HEIGHT + (_table_height(a, b) if b else 0) for r, a, b in segments)
    except _TableError:
        height = MAX_CELL_HEIGHT + 1
    if height <= MAX_CELL_HEIGHT:
        return [text]
    parts: list[str] = []
    for before, attr, body in segments:
        if "".join(before).strip():
            parts.append("\n".join(before))
        if body:
            parts += split_table(name, attr, body)
    return parts


def _table_shape(attr: str, body: list[str]) -> tuple[str, int, list[list[str]], list[bool]]:
    """Return the separator, the number of columns, the rows, and whether a table can end after each row.

    A row is the lines of the body from a line that starts a cell, up to the line that completes the columns.
    """
    m = _SEP_ATTR.search(attr)
    sep = (m and (m[1] or m[2])) or "|"
    m = _COLS_ATTR.search(attr)
    if m:
        ncols = 0
        for col in (m[1] or m[2]).split(","):
            mult = re.match(r"(\d+)\*", col.strip())
            ncols += int(mult[1]) if mult else 1
    else:
        ncols = sum(c for c, _ in _cells(next(ln for ln in body if ln.strip()), sep))
    # A cell with a row span occupies columns of the following rows (pending[k] is the number of
    # columns that the cells of earlier rows occupy k rows ahead).
    rows: list[list[str]] = []
    can_end: list[bool] = []
    pending = [0] * 64
    filled = 0
    for ln in body:
        spans = _cells(ln, sep) if ln.strip() else []
        if spans and filled == 0:
            # A row has to start at the beginning of a line, so that its lines can move to another table.
            if not _SPAN.match(ln.split(sep, 1)[0].strip()):
                raise _TableError(f"a table row does not start at the beginning of a line: {ln!r}")
            rows.append([])
            can_end.append(False)
            filled = pending[0]
        if spans:
            for cs, rs in spans:
                filled += cs
                for k in range(1, rs):
                    pending[k] += cs
            if filled > ncols:
                raise _TableError(f"cells of a row exceed the {ncols} columns in {ln!r}")
        if not rows and not ln.strip():
            continue
        if not rows:
            raise _TableError(f"text before the first cell of a table: {ln!r}")
        rows[-1].append(ln)
        if filled == ncols:
            filled = 0
            pending = pending[1:] + [0]
            can_end[-1] = not any(pending)
    if filled:
        raise _TableError("the last table row is incomplete")
    return sep, ncols, rows, can_end


def _table_height(attr: str, body: list[str]) -> float:
    sep, ncols, rows, _ = _table_shape(attr, body)
    return _group_height(rows, sep, _column_weights(attr, ncols))


def split_table(name: str, attr: str, body: list[str]) -> list[str]:
    def table(rows: list[list[str]]) -> str:
        return "\n".join([attr, "|==="] + [ln for r in rows for ln in r] + ["|==="]).lstrip("\n")

    try:
        sep, ncols, rows, can_end = _table_shape(attr, body)
    except _TableError as e:
        # A table that is not analyzed is kept in whole if it is short.
        if sum(1 for ln in body if ln.strip()) <= UNPARSED_TABLE_LINES:
            return [table([body])]
        fail(f"rule {name}: {e}")
    weights = _column_weights(attr, ncols)
    if _group_height(rows, sep, weights) <= MAX_CELL_HEIGHT:
        return [table([body])]
    has_header = bool(_HEADER_ATTR.search(attr)) or (
        len(rows[0]) > 0 and len(body) > len(rows[0]) and not body[len(rows[0])].strip())
    header = rows[0] if has_header else []
    if has_header:
        rows = rows[1:]
        can_end = can_end[1:]
        if not _HEADER_ATTR.search(attr):
            attr = (attr[:-1] + ',options="header"]') if attr else '[options="header"]'
    header_height = _group_height([header], sep, weights) if header else 0.0
    # Pack groups of rows (rows that a row span ties together) into parts of at most MAX_CELL_HEIGHT.
    # A group that is taller than that is a part of its own.
    groups: list[list[list[str]]] = [[]]
    for row, end_ok in zip(rows, can_end):
        groups[-1].append(row)
        if end_ok:
            groups.append([])
    chunks: list[str] = []
    current: list[list[str]] = []
    size = header_height
    for group in filter(None, groups):
        group_height = _group_height(group, sep, weights)
        if current and size + group_height > MAX_CELL_HEIGHT:
            chunks.append(table([header + [""]] + current if header else current))
            current, size = [], header_height
        current += group
        size += group_height
    if current:
        chunks.append(table([header + [""]] + current if header else current))
    return chunks


def tag_sections(tag_fname: str, root: dict) -> dict[str, tuple[str, tuple[Section, ...]]]:
    """Map each tag to its chapter title and its sections down to TABLE_LEVEL.

    The chapter is the nearest enclosing section of level CHAPTER_LEVEL. A tag outside any chapter (e.g., directly in a
    part or in the preamble) uses its nearest enclosing section.
    """
    result: dict[str, tuple[str, tuple[Section, ...]]] = {}
    order = 0

    def walk(section: dict, path: tuple[Section, ...], chapter: str, nearest: str):
        nonlocal order
        if section is not root:
            nearest = section["title"]
            if section["level"] == CHAPTER_LEVEL:
                chapter = section["title"]
            if section["level"] <= TABLE_LEVEL:
                order += 1
                path = (*path, Section(f"{tag_fname}#{section['id']}", section["level"], section["title"], order))
        for tag in section["tags"]:
            result[tag] = (chapter or nearest, path)
        for child in section["children"]:
            walk(child, path, chapter, nearest)

    walk(root, (), "", "")
    return result


def load_rules(tag_fnames: list[str], urls: dict[str, str]) -> list[Rule]:
    """Return the rules of the tag files, in the order of the files and in document order in each file."""
    rules: list[Rule] = []
    tag2fname: dict[str, str] = {}
    for tag_fname in tag_fnames:
        if tag_fname not in urls:
            fail(f"No -tag2url for tag file {tag_fname}")
        with open(tag_fname, encoding="utf-8") as f:
            data = json.load(f)
        sections = tag_sections(tag_fname, data["sections"])
        for tag, text in data["tags"].items():
            if not tag.startswith(NORM_PREFIX):
                fail(f"Tag {tag} in {tag_fname} doesn't start with {NORM_PREFIX!r}")
            if tag in tag2fname:
                fail(f"Tag {tag} in {tag_fname} is also in {tag2fname[tag]}")
            tag2fname[tag] = tag_fname
            chapter_name, path = sections[tag]
            rules.append(Rule(tag.removeprefix(NORM_PREFIX), text, chapter_name, path, tag_fname, urls[tag_fname]))
    return rules


def to_json(rules: list[Rule]) -> str:
    entries = [
        {
            "name": r.name,
            "chapter_name": r.chapter_name,
            "text": r.text,
            "tag_filename": r.tag_filename,
            "stds_doc_url": r.url,
        }
        for r in rules
    ]
    return json.dumps({"normative_rules": entries}, indent=2, ensure_ascii=False) + "\n"


def count(n: int) -> str:
    return f"{n} Normative Rule{'' if n == 1 else 's'}"


def to_adoc(rules: list[Rule], split_tall: bool = False) -> str:
    """Show the rules in the section structure of their documents, with one table for each section.

    With split_tall, a rule with a table taller than a page is shown in several rows (for Asciidoctor PDF).
    """
    files = list(dict.fromkeys(r.tag_filename for r in rules))
    groups: dict[tuple[Section, ...], list[Rule]] = {}
    for r in rules:
        groups.setdefault(r.sections, []).append(r)
    # A section's own rules come before its subsections, also if the document has them after the subsections.
    order = sorted(groups, key=lambda p: (files.index(groups[p][0].tag_filename), p[-1].order if p else 0))
    counts = Counter(s for r in rules for s in r.sections)

    # Rule text can contain tables, so use a table delimiter that is longer than any line
    # of "=" in the text, and a cell separator other than "|".
    longest = max((len(ln) for r in rules for ln in r.text.splitlines() if ln.strip("|!=") == ""), default=0)
    delimiter = "|" + "=" * max(4, longest)

    lines = ["= Normative Rules", ":doctype: book", ":toc: left", f":toclevels: {TABLE_LEVEL}", ":data-uri:",
             ":source-highlighter: rouge", ""]
    # Rule names have no spaces, so let them break anywhere in HTML. Otherwise long names make the name column too wide.
    lines += ["ifdef::backend-html5[]", "++++",
              "<style>table.norm-rules > tbody > tr > td:first-child { overflow-wrap: anywhere; }</style>",
              "++++", "endif::[]", ""]
    lines += [count(len(rules)), ""]
    previous: tuple[Section, ...] = ()
    for path in order:
        # Add the headings of the sections that the previous table is not in.
        same = next((i for i, (a, b) in enumerate(zip(path, previous)) if a != b), min(len(path), len(previous)))
        for section in path[same:]:
            # A level 0 section is a part of the book.
            lines += [f"{'=' * (section.level + 1)} {section.title}", "", count(counts[section]), ""]
        previous = path
        lines += ['[.norm-rules,cols="1,4",options="header",separator=¦]', delimiter, "¦Name ¦Text", ""]
        for r in groups[path]:
            parts = split_tall_tables(r.name, r.text) if split_tall and r.text else [r.text or "(No text available)"]
            for i, part in enumerate(parts):
                # The name links to the rule in the standards document. The rows that continue it have no link or anchor.
                name = f"[[{r.name}]]link:{r.url}#{NORM_PREFIX}{r.name}[{r.name}]" if i == 0 else f"{r.name} (continued)"
                # Cross references in the text link to the standards document.
                lines += [f"¦{name}", f"a¦:external-xrefs-url: {r.url}", "", part, ""]
        lines += [delimiter, ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Create the normative rules of standards documents from their tag files.")
    parser.add_argument("-j", action="store_const", const=to_json, dest="output", default=to_json,
                        help="Write JSON (default)")
    parser.add_argument("--adoc", action="store_const", const=to_adoc, dest="output",
                        help="Write AsciiDoc, to convert to HTML with Asciidoctor")
    parser.add_argument("--pdf", action="store_const", const=partial(to_adoc, split_tall=True), dest="output",
                        help="Write AsciiDoc, to convert to PDF with Asciidoctor PDF (splits tall tables into rows)")
    parser.add_argument("-t", action="append", dest="tag_fnames", metavar="fname", required=True,
                        help="Tag file (JSON) from the tags.rb backend")
    parser.add_argument("-tag2url", action="append", nargs=2, dest="urls", metavar=("tag-fname", "url"), required=True,
                        help="URL of the standards document of a tag file")
    parser.add_argument("output_fname", help="Output filename")
    args = parser.parse_args()

    rules = load_rules(args.tag_fnames, dict(args.urls))
    with open(args.output_fname, "w", encoding="utf-8") as f:
        f.write(args.output(rules))


if __name__ == "__main__":
    main()
