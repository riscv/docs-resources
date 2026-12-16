# How to Tag Normative Rules in RISC-V International Standards

## What is a Normative Rule?

Normative rules specify the behaviors an implementation must meet in order to be compliant with the standard. Each normative rule can be thought of as a complete architecturally-visible behavior. In some cases, a normative rule allows multiple acceptable implementation behaviors. These are called "implementation-defined behaviors" and can be thought of as a special case of a normative rule.

### Examples of Normative Rules:
| ISA Manual Text |
| --------------- |
| "For RV32I, the 32 `x` registers are each 32 bits wide, i.e., `XLEN=32`." |
| "Register `x0` is hardwired with all bits equal to 0." |
| "ADDI adds the sign-extended 12-bit immediate to register _rs1_." |
| "M-mode code can access all CSRs at lower privilege levels." |

### Examples of Implementation-Defined Behaviors:

| ISA Manual Text | Type | Allowed Values |
| --------------- | ---- | -------------- |
| "The EEI will define whether the memory system is little-endian or big-endian." | Enum | little or big |
| "The `misa` register must be readable in any implementation, but a value of zero can be returned to indicate the `misa` register has not been implemented." | Boolean | true/false |
| "If `misa` is nonzero, the MXL field indicates the effective XLEN in M-mode, a constant termed _MXLEN_." | Integer | 32 or 64 |

## Extracting Normative Rules

RISC-V International standards are written in an open-source markup language known as [AsciiDoc](https://docs.asciidoctor.org/asciidoc/latest). If normative rules are not explicitly listed in the visible content of a standard (usually in tables with a unique ID for each normative rule), the AsciiDoc anchor facility is used to "tag" normative text. This latter case is the focus of the remainder of this document.

Each tag (tag = anchored section of normative text) is one normative rule, and the rule's name is the tag's anchor name without the `norm:` prefix. There is no separate definition of normative rules and no mapping between normative rules and tags, so one normative rule never spans several tags and one tag never holds several normative rules. When a sentence states several behaviors at once, tag it once and name the tag for all of them. For example, one tag named `norm:andi_ori_xori_op` covers:<br>
`ANDI, ORI, XORI are logical operations that perform bitwise AND, OR, and XOR on register rs1 and the sign-extended 12-bit immediate and place the result in rd.`

## Tools

This directory contains the tools that make the normative rules of a standard:

1. The `tags.rb` Asciidoctor backend writes a tag file (JSON) for a document. The text of each tag is its AsciiDoc source, with these changes so that it can be shown outside the document:
   - Attribute references, such as `{ge}`, are resolved. The intrinsic attributes of Asciidoctor, such as `{empty}`, are kept.
   - Anchors are removed, so the text does not define IDs.
   - A cross reference without text, such as `<<foo>>`, gets the text that the document shows for it, such as "Section 2.3".
   - Each table gets its cell separator, so that it does not change in an AsciiDoc table cell.

   The text of a row tag is a table with the attribute lines and header row of its table, and its row (see [Tagging table rows](#tagging-table-rows)).
2. `create_normative_rules.py` reads the tag files and writes the normative rules as JSON (`-j`, the default) or as AsciiDoc (`--adoc`). The JSON output conforms to `norm-rules-schema.json`. The AsciiDoc output follows the section structure of the documents, with one table of rules for each section. With `--pdf`, the AsciiDoc output is for Asciidoctor PDF, which cannot break a table cell across pages: a rule with a table taller than a page is shown in several rows of the rule table (the later rows are named "<rule> (continued)"), and each part of a split table keeps the header row of the table. `--adoc` and `-j` are not affected.
3. Asciidoctor converts the AsciiDoc output to HTML. Use the `external_xrefs.rb` extension, so that the cross references in the rule text link to the standards document. Also use the extensions of the standards document, such as its inline macros.

Other tools can show the rule text in the same way. For example, they can put the text in an AsciiDoc table cell that sets the `external-xrefs-url` attribute.

Usage, from a standard that has docs-resources as a submodule:
```bash
asciidoctor --backend tags -r ./docs-resources/normative-rules/tags.rb -a tags-match-prefix=norm: -a tags-output-suffix=-norm-tags.json -D build spec.adoc
python3 docs-resources/normative-rules/create_normative_rules.py -t build/spec-norm-tags.json -tag2url build/spec-norm-tags.json spec.html build/norm-rules.json
python3 docs-resources/normative-rules/create_normative_rules.py --adoc -t build/spec-norm-tags.json -tag2url build/spec-norm-tags.json spec.html build/norm-rules.adoc
asciidoctor -r ./docs-resources/normative-rules/external_xrefs.rb build/norm-rules.adoc
```

`make test` tests these tools. `make update-expected` updates the expected outputs in `tests/expected`.

## AsciiDoc Anchor Background

AsciiDoc provides facilities to create invisible anchors associated with an entire paragraph or portions of a paragraph. These anchors are only visible in raw AsciiDoc files and are invisible in the PDF and GitHub AsciiDoc previewer. Each "tag" added to an AsciiDoc file to identify normative text is one normative rule and has an associated anchor name. These anchor names must be unique across all the AsciiDoc files used by a particular standard but aren't required to be unique across standards. Each RISC-V standard defines the naming convention of these anchor names but the anchor names must start with the prefix of "norm:" so they can be readily located by tools.

AsciiDoc supports several styles of anchors:
* _inline anchor_ such as:<br>
    `We must [#goal]#free the world#.`<br>
    OR<br>
    `This text [#fix]+contains a # symbox+ so use plus to mark beginning & end of anchored text`

* _paragraph anchor_ such as:

    > `[[foo]]`<br>
    > `This is an anchor for the entire paragraph.`
    >
    > `This isn't part of the above anchor since it is the next paragraph.`
    >
    > `[#bar]`<br>
    > `This is an alternative paragraph anchor syntax equivalent to [[]]`

* You must use the _inline anchor_ for table cells, unordered/ordered list items, description list items.
* An anchor such as `[[foo]]` in the first cell of a table row tags the whole row.

Naming restrictions:
* Start anchor names with a letter and use `:` to separate fields in the anchor name. No spaces allowed in name.
* Use underscores to separate lists of items between colons (e.g., `:insts:add_sub`) since RISC-V
uses hyphens in some names (e.g., `R-type`).
* Replace `.` in items with a hyphen (e.g., `fence.tso` becomes `fence-tso`) so all anchors types used
work properly (see https://docs.asciidoctor.org/asciidoc/latest/attributes/id/#block-assignment for details).

If you'd like to get more detailed AsciiDoc information on anchors, please read:
* How to make cross-references: https://docs.asciidoctor.org/asciidoc/latest/macros/xref/
* How to create anchors: https://docs.asciidoctor.org/asciidoc/latest/attributes/id/

If you'd like to see detailed AsciiDoc examples of tagging cases, see [tests/test-ch1.adoc](tests/test-ch1.adoc).

## Using AsciiDoc Anchors to Tag Normative Rules
1. Tagging entire paragraph, entire table, entire unordered/ordered/description list

    > Syntax:     `[[<anchor-name]]`<br>
    >
    > Example:<br>
    >> `[[norm:zort]]`<br>
    >> `Here is an example of anchoring a whole paragraph.`<br>
    >> Tagged text: Entire paragraph<br>
    >
    > Example:<br>
    >> `My favorite fruits:`<br><br>
    >> `[[norm:favorite-fruits]]`<br>
    >> `* mango`<br>
    >> `* banana`<br>
    >> `* apple`<br>
    >> Tagged text: Entire list<br>
    >
    > Example:<br>
    >> `[[norm:fruit-colors]]`<br>
    >> `Apples::`<br>
    >> `Typically be red, yellow, or green.`<br>
    >> <br>
    >> `Oranges:: Generally orange in color`<br>
    >> <br>
    >> `Bananas::`<br>
    >> `Typically yellow`<br>
    >> Tagged text: Entire description list
    >
    > Limitations:
    > * Only one paragraph tag per paragraph. Only the last tag is detected so you can't do:
    >>> `[norm:abc]`<br>
    >>> `[xyz]`<br>
    >>> `Here's my paragraph with 2 tags but we only get an anchor for xyz. However since it doesn't start with norm: we won't see any tag for this paragraph.`

2. Tagging part of a paragraph, table cells, unordered list items (AKA bullet list), or ordered list items (AKA numbered list)

    > Syntax:      `[#<anchor-name>]# ... #`<br>
    > Alternate:   `[#<anchor-name>]+ ... +` if tagged text contains a # symbol.<br>
    >
    > Example:
    >> `Here is an example of [#norm:foo]#anchoring part# of a paragraph
    >>  and can have [#norm:bar]#multiple anchors# if needed.`<br>
    >> Tagged text: `anchoring part` and `multiple anchors`<br>
    >
    > Example:<br>
    >> `| Alan Turing | [#norm:Alan_Turing_Birthday]#June 23, 1912# | London`<br>
    >> Tagged text: `June 23, 1912`<br>
    >
    > Example:<br>
    >> `My favorite fruits:`<br><br>
    >> `* [#norm:fruit1]#mango#`<br>
    >> `* banana`<br>
    >> `* [#norm:fruit3]#apple#`<br>
    >> Tagged text: `mango` and `apple`<br>
    >
    > Limitations:
    > * Can't anchor text across multiple AsciiDoc blocks (any text separated by blank line) such as paragraphs.
        This also includes text followed by a list (ordered, unordered, description) since there has to be
        a blank line between the text the list.
    > * Must have text next to the 2nd hash symbol (i.e., can't have newline after `[#<anchor-name]#`).
    > * Can't put inside admonitions such as [NOTE] (see #5 below).
    > * Can't have `.` in anchor-name (replace with hyphen)

3. Tagging description lists
  * For description list terms (e.g., `Apples`, `Oranges`), put the anchor immediately after the term on its own line as follows:
    > `Apples::`<br>
    > `[[norm:apple-colors]]`<br>
    > `Typically be red, yellow, or green.`<br>
    > <br>
    > `Oranges:: Generally orange in color`<br>
    > <br>
    > `Bananas::`<br>
    > `[[norm:banana-color]]`<br>
    > `Generally yellow in color`
    * These won't work
    > * `Bananas:: [[norm:banana-color]] Generally yellow in color`<br>
    > * `[[norm:banana-color]] Bananas:: Generally yellow in color`
    > * `[[norm:banana-color]]`<br>
    > `Bananas::`<br>
    > `Generally yellow in color`

4. <a id="tagging-table-rows"></a>Tagging table rows

    > Syntax:      `[[<anchor-name>]]` in the first cell of the row<br>
    >
    > Example:<br>
    >> `[cols="1,3,1,1",options="header"]`<br>
    >> `|===`<br>
    >> `|Field |Description |Access |Reset`<br>
    >> `|[[norm:mycsr_en_acc_rst]]en |If 1, the feature is enabled. |WARL |0`<br>
    >> `|===`<br>
    >> Tagged text: a table with the header row and the `en` row<br>
    >
    > Use a row tag when the cells of a row are fragments that only have a meaning together, such as the access type and reset value of a register field.
    > Tags in the other cells of the row, such as on sentences in the description, are separate rules.
    >
    > Limitations:
    > * The anchor must be in the first cell of the row.
    > * Each row of the table must start on a new line.
    > * The row can't have a row span, and a row span from an earlier row can't cover it.

5. Admonitions (e.g. `[NOTE]`, `NOTE:`, `[WARNING]`) are non-normative, so they can't contain normative rules:
* The tags backend reports an error for a tag inside an admonition, or on the line just above one (which tags the admonition itself).
* If the admonition is the only place a requirement is stated, move that text out of the admonition and tag it there. Otherwise, remove the tag.
