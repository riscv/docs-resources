# Tools Directory

This directory contains the command-line tools of the docs-resources build flow.

## Normative Rules

Three pieces make the normative rules of a standards document:

1. The `converters/tags.rb` Asciidoctor backend writes a tag file (JSON) for a document. The text of each tag is its AsciiDoc source, with these changes so that it can be shown outside the document:
   - Attribute references, such as `{ge}`, are resolved. The intrinsic attributes of Asciidoctor, such as `{empty}`, are kept.
   - Anchors are removed, so the text does not define IDs.
   - A cross reference without text, such as `<<foo>>`, gets the text that the document shows for it, such as "Section 2.3".
   - Each table gets its cell separator, so that it does not change in an AsciiDoc table cell.
2. `create_normative_rules.py` reads the tag files and writes the normative rules as JSON (`-j`, the default) or as AsciiDoc (`--adoc`). Every tag is one normative rule. The rule name is the tag name without the `norm:` prefix. The JSON output conforms to `schemas/norm-rules-schema.json`. The AsciiDoc output follows the section structure of the documents, with one table of rules for each section.
3. Asciidoctor converts the AsciiDoc output to HTML. Use the `converters/external_xrefs.rb` extension, so that the cross references in the rule text link to the standards document. Also use the extensions of the standards document, such as its inline macros.

Other tools can show the rule text in the same way. For example, they can put the text in an AsciiDoc table cell that sets the `external-xrefs-url` attribute.

Usage:
```bash
python3 tools/create_normative_rules.py -j -t build/test-ch1-norm-tags.json -tag2url build/test-ch1-norm-tags.json test-ch1.html build/test-norm-rules.json
python3 tools/create_normative_rules.py --adoc -t build/test-ch1-norm-tags.json -tag2url build/test-ch1-norm-tags.json test-ch1.html build/test-norm-rules.adoc
asciidoctor -r ./converters/external_xrefs.rb build/test-norm-rules.adoc
```

## wavedrom_a11y.py

Adds accessibility descriptions to WaveDrom and bytefield diagrams.

## Tests

`make test` in the top-level directory tests these tools. `make update-expected` updates the expected outputs in `tests/norm-rule/expected`.
