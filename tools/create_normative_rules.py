#!/usr/bin/env python3
"""Create the normative rules of standards documents from their tag files.

Every normative tag (an AsciiDoc anchor whose name starts with "norm:") is one normative rule.
The rule's name is the tag's name without the "norm:" prefix. The tags.rb Asciidoctor backend
writes the tag files. The text of a rule is the AsciiDoc source of its tag.

The JSON output lists the rules (see schemas/norm-rules-schema.json). The AsciiDoc output shows
them in one table for each chapter. Convert it with Asciidoctor, the external_xrefs.rb extension,
and the extensions of the standards documents, such as their inline macros.
"""

import argparse
import json
import sys
from dataclasses import dataclass

NORM_PREFIX = "norm:"

# AsciiDoc section level of a chapter. Level 0 sections are parts (e.g., the volumes of a book).
CHAPTER_LEVEL = 1

# IDs of the chapter sections in the AsciiDoc output.
CHAPTER_ID_PREFIX = "table-norm-rules-ch-"


@dataclass(frozen=True)
class Rule:
    name: str
    text: str
    chapter_name: str
    # Unique key for the chapter (chapter titles such as "Introduction" can repeat).
    chapter_key: str
    tag_filename: str
    url: str


def fail(msg: str):
    sys.exit(f"create_normative_rules.py: ERROR: {msg}")


def tag_chapters(tag_fname: str, root: dict) -> dict[str, tuple[str, str]]:
    """Map each tag to the (title, key) of its chapter: its nearest enclosing section of level CHAPTER_LEVEL.

    A tag outside any chapter (e.g., directly in a part or in the preamble) uses its nearest enclosing section.
    """
    chapters: dict[str, tuple[str, str]] = {}

    def walk(section: dict, chapter: dict | None, nearest: dict | None):
        if section is not root:
            nearest = section
            if section["level"] == CHAPTER_LEVEL:
                chapter = section
        owner = chapter or nearest
        for tag in section["tags"]:
            chapters[tag] = ("", f"{tag_fname}#") if owner is None else (owner["title"], f"{tag_fname}#{owner['id']}")
        for child in section["children"]:
            walk(child, chapter, nearest)

    walk(root, None, None)
    return chapters


def load_rules(tag_fnames: list[str], urls: dict[str, str]) -> list[Rule]:
    """Return the rules of the tag files, in the order of the files and in document order in each file."""
    rules: list[Rule] = []
    tag2fname: dict[str, str] = {}
    for tag_fname in tag_fnames:
        if tag_fname not in urls:
            fail(f"No -tag2url for tag file {tag_fname}")
        with open(tag_fname, encoding="utf-8") as f:
            data = json.load(f)
        chapters = tag_chapters(tag_fname, data["sections"])
        for tag, text in data["tags"].items():
            if not tag.startswith(NORM_PREFIX):
                fail(f"Tag {tag} in {tag_fname} doesn't start with {NORM_PREFIX!r}")
            if tag in tag2fname:
                fail(f"Tag {tag} in {tag_fname} is also in {tag2fname[tag]}")
            tag2fname[tag] = tag_fname
            chapter_name, chapter_key = chapters[tag]
            rules.append(Rule(tag.removeprefix(NORM_PREFIX), text, chapter_name, chapter_key, tag_fname, urls[tag_fname]))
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


def count(rules: list[Rule]) -> str:
    return f"{len(rules)} Normative Rule{'' if len(rules) == 1 else 's'}"


def to_adoc(rules: list[Rule]) -> str:
    chapters: dict[str, list[Rule]] = {}
    for r in rules:
        chapters.setdefault(r.chapter_key, []).append(r)

    # Rule text can contain tables, so use a table delimiter that is longer than any line
    # of "=" in the text, and a cell separator other than "|".
    longest = max((len(ln) for r in rules for ln in r.text.splitlines() if ln.strip("|!=") == ""), default=0)
    delimiter = "|" + "=" * max(4, longest)

    lines = ["= Normative Rules", ":toc: left", ":toclevels: 1", ":data-uri:", ":source-highlighter: rouge", "", count(rules), ""]
    for num, chapter in enumerate(chapters.values(), start=1):
        lines += [
            f"[#{CHAPTER_ID_PREFIX}{num}]",
            f"== {chapter[0].chapter_name}",
            "",
            count(chapter),
            "",
            '[cols="2,6,2",options="header",separator=¦]',
            delimiter,
            "¦Name ¦Text ¦Location",
            "",
        ]
        for r in chapter:
            lines += [
                f"¦[[{r.name}]]{r.name}",
                # Cross references in the text link to the standards document.
                f"a¦:external-xrefs-url: {r.url}",
                "",
                r.text or "(No text available)",
                f"¦link:{r.url}#{NORM_PREFIX}{r.name}[{NORM_PREFIX}{r.name}]",
                "",
            ]
        lines += [delimiter, ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Create the normative rules of standards documents from their tag files.")
    parser.add_argument("-j", action="store_const", const=to_json, dest="output", default=to_json,
                        help="Write JSON (default)")
    parser.add_argument("--adoc", action="store_const", const=to_adoc, dest="output",
                        help="Write AsciiDoc, to convert to HTML with Asciidoctor")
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
