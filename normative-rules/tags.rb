require 'cgi'
require 'json'

# This is an Asciidoctor backend that extracts the AsciiDoc source of
# tagged snippets of text.
#
# A tag's text is its AsciiDoc source with these changes, so that a tool
# can render it outside the tagged document:
#
#  * Attribute references (e.g. `{ge}`) are resolved.
#  * Anchors are removed, so the text does not define IDs.
#  * A cross reference without text (`<<foo>>`) gets the text that the
#    tagged document shows for it (e.g. "Section 2.3").
#
# Cross references keep their targets, which are in the tagged document.
# The external_xrefs.rb extension links them to that document.
class TagsConverter
  include Asciidoctor::Converter
  register_for("tags")

  # Delimiter lines of delimited blocks.
  DELIMITER_RX = /\A(?:[|!,:]={3,}|-{4,}|\.{4,}|={4,}|\*{4,}|_{4,}|\+{4,}|\/{4,}|--|`{3,}.*)\z/

  # A block attribute line, such as `[cols="1,2"]` or `[[foo]]`.
  ATTRIBUTE_LINE_RX = /\A\[.*\]\z/

  # A block title line, such as `.Table title`.
  TITLE_LINE_RX = /\A\.[^.\s]/

  # The end of the attribute list of an inline span, and its delimiters and
  # text, such as `.role]#text#`. A constrained span ends at a "#" that does not
  # start a word, so that it does not end at an entity such as `&#60;`.
  INLINE_SPAN_RX = /(?<role>[.%][^\]]*)?\](?:(?<d1>##|\+\+)(?<c1>.*?)\k<d1>|(?<d2>#|\+)(?<c2>\S|\S.*?\S)\k<d2>(?!\w))/m

  # Text in a verbatim block is not AsciiDoc.
  VERBATIM_CONTEXTS = [:listing, :literal, :pass]

  def initialize(backend, opts = {})
    super
    document = opts[:document]
    # Pass `-a tags-output-suffix=.foo` to set suffix of generated output JSON file to ".foo"
    outfilesuffix(document.attributes.fetch("tags-output-suffix", ".tags.json"))
    # Pass `-a tags-match-prefix=foo` to only include tags starting with `foo`.
    @prefix = document.attributes.fetch("tags-match-prefix", "")
    # The source location of each block gives the source of tagged blocks.
    document.sourcemap = true
  end

  # node: AbstractNode
  # returns: String
  def convert(node, transform = node.node_name, opts = nil)
    if transform == "document" then
      # This is the top level node. First clear the outputs.
      # Hash{String => String} - map from tag ID to its source.
      @tag_map = {}
      # Hash{String => Array<String>} - cache of source file lines.
      @file_lines = {}
      # The stack of currently open sections in the section tree.
      # Each section contains
      #
      #  * title: String            - Section title source.
      #  * id: String               - Generated ID for the title which can be used for HTML links.
      #  * level: Integer           - Section level (0 for a part of a book, 1 for a chapter, ...).
      #  * children: Array<Section> - Child sections.
      #  * tags: Array<String>      - List of tags in this section directly (not in children).
      #
      # This always starts with a root section with an empty title and id.
      @section_stack = [{
        "title" => "",
        "id" => "",
        "children" => [],
        "tags" => [],
      }]

      # Visit every node. Inline nodes, such as inline tags, only exist
      # once the text that contains them is converted.
      node.content

      # We must always add and remove an equal number of sections from the stack
      # and we started with one so should end with one.
      fail "Tags backend section logic error" if @section_stack.length != 1

      # Emit a trailing newline. `JSON.pretty_generate` does not add one, but
      # every consumer that commits this output needs it (pre-commit's
      # end-of-file-fixer requires it), so produce it here rather than making
      # each consumer append it downstream.
      JSON.pretty_generate({
        "tags": @tag_map,
        "sections": @section_stack.first,
      }) + "\n"
    else
      # If it's a section add it to the section tree.
      if transform == "section" then
        section = {
          "title" => resolve(node, node.instance_variable_get(:@title).to_s),
          "id" => node.id,
          "level" => node.level,
          "children" => [],
          "tags" => [],
        }

        @section_stack.last["children"] << section
        @section_stack << section
      end

      # Capture the source in the tag map and section tree if
      # this node is tagged appropriately.
      if !node.id.nil? && node.id.start_with?(@prefix)
        node.document.logger.error "Duplicate tag name '#{node.id}'" unless @tag_map[node.id].nil?
        node.document.logger.error "Tag '#{node.id}' is in an admonition, which is non-normative" if in_admonition?(node)

        @tag_map[node.id] = tag_source(node)
        @section_stack.last["tags"] << node.id
      end

      visit(node)

      # If it's a section, we've recursed through it (via `node.content`)
      # so pop it from the stack.
      if transform == "section" then
        @section_stack.pop()
      end

      # Asciidoctor uses the converted text of inline nodes in titles, for
      # example in the text of cross references.
      node.inline? ? node.text.to_s : ""
    end
  end

  private

  # Convert the text and children of a node, so that the converter sees
  # every node in it. Adapted from `text-converter.rb` in the docs:
  # https://docs.asciidoctor.org/asciidoctor/latest/convert/custom/
  #
  # node: AbstractNode
  def visit(node)
    case node.node_name
    when "section"
      node.title
      node.content
    when "ulist", "olist", "colist"
      node.items.each do |item|
        item.text
        item.content if item.blocks?
      end
    when "dlist"
      node.items.each do |terms, dd|
        terms.each(&:text)
        dd.text if dd&.text?
        dd.content if dd&.blocks?
      end
    when "table"
      node.rows.to_h.each do |tsec, rows|
        rows.each do |row|
          row.each do |cell|
            tsec == :head || cell.style == :literal ? cell.text : cell.content
          end
        end
      end
    else
      node.content unless node.inline?
    end
  end

  # Return true if the node is an admonition (e.g. a tag on the line above
  # `[NOTE]`) or is inside one. Inline nodes reach their block via `parent`.
  #
  # node: AbstractNode
  # returns: Boolean
  def in_admonition?(node)
    until node.nil? || node.context == :document
      return true if node.context == :admonition
      node = node.parent
    end
    false
  end

  # Return the source of a tagged node.
  #
  # node: AbstractNode
  # returns: String
  def tag_source(node)
    if node.inline?
      source = inline_source(node)
    elsif node.context == :paragraph
      source = node.lines.join("\n")
    else
      source = block_source(node)
    end
    source = resolve(node, source) unless VERBATIM_CONTEXTS.include?(node.context) && !node.subs.include?(:attributes)
    source.strip
  end

  # Return the source of a tagged inline node: the text between the
  # delimiters of `[#tag]#text#`. An inline anchor (`[[tag]]`) has no text.
  #
  # node: Inline
  # returns: String
  def inline_source(node)
    return "" if node.node_name == "inline_anchor"

    text = raw_text(node.parent)
    match = text&.match(/\[##{Regexp.escape(node.id)}#{INLINE_SPAN_RX}/)
    if match.nil?
      node.document.logger.error "Cannot find the source of tag '#{node.id}'"
      return ""
    end
    role, delimiter, content = match[:role], match[:d1] || match[:d2], match[:c1] || match[:c2]
    if delimiter.start_with?("+")
      # The text of a passthrough is not AsciiDoc, so keep its delimiters.
      content = "#{delimiter}#{content}#{delimiter}"
    elsif !role.nil?
      content = "[#{role}]#{delimiter}#{content}#{delimiter}"
    end
    # Tagged text is part of a paragraph, so its lines are one line.
    content.gsub(/\s*\n\s*/, " ")
  end

  # Return the unsubstituted text of the node that contains an inline node.
  #
  # node: AbstractNode
  # returns: String or nil
  def raw_text(node)
    case node
    when Asciidoctor::Section
      node.instance_variable_get(:@title)
    when Asciidoctor::ListItem, Asciidoctor::Table::Cell
      node.instance_variable_get(:@text)
    when Asciidoctor::Block
      node.lines.join("\n")
    end
  end

  # Return the source of a tagged block from its source file, with its
  # attribute lines but without its title.
  #
  # node: Block
  # returns: String
  def block_source(node)
    location = node.source_location
    lines = location&.file && (@file_lines[location.file] ||= File.readlines(location.file, chomp: true))
    if lines.nil?
      node.document.logger.error "Cannot find the source of tag '#{node.id}'"
      return ""
    end

    start = location.lineno - 1
    # The attribute lines and title above a block can have blank lines between them.
    first = start
    loop do
      above = first - 1
      above -= 1 while above >= 0 && lines[above].strip.empty?
      break unless above >= 0 && lines[above].match?(Regexp.union(ATTRIBUTE_LINE_RX, TITLE_LINE_RX))
      first = above
    end
    attribute_lines = lines[first...start].reject { |line| line.strip.empty? }.map { |line| strip_block_anchor(line) }.compact
    (attribute_lines + lines[start..block_end(node, lines, start)]).join("\n")
  end

  # Return a block attribute line without its ID, or nil if it has only
  # an ID or it is a block title.
  #
  # line: String
  # returns: String or nil
  def strip_block_anchor(line)
    return nil if line.match?(TITLE_LINE_RX) || line.match?(/\A\[\[[^\]]*\]\]\z|\A\[#[^\],.%]*\]\z/)
    line.sub(/\A\[#[^\],.%]*,?/, "[")
  end

  # Return the index of the last source line of a block that starts at
  # index `first`.
  #
  # node: AbstractBlock
  # lines: Array<String>
  # first: Integer
  # returns: Integer
  def block_end(node, lines, first)
    delimiter = lines[first]
    if delimiter.match?(DELIMITER_RX)
      last = (first + 1...lines.length).find { |i| lines[i] == delimiter }
      return last.nil? ? lines.length - 1 : last
    end

    return text_end(lines, first) unless node.is_a?(Asciidoctor::List)

    # A list ends with the end of its last item, or of the last block in that item.
    item = node.items.last
    if item.is_a?(Array)
      # A description list item is [terms, description]. A term is one line.
      terms, item = item
      return terms.last.source_location.lineno - 1 if item.nil?
    end
    child = item.blocks? ? item.blocks.last : item
    location = child.source_location
    return text_end(lines, first) unless location&.file == node.source_location.file
    child == item ? text_end(lines, location.lineno - 1) : block_end(child, lines, location.lineno - 1)
  end

  # Return the index of the last line of text that starts at index `first`:
  # the line before a blank line, a block attribute line, a delimiter line
  # or a list continuation.
  #
  # lines: Array<String>
  # first: Integer
  # returns: Integer
  def text_end(lines, first)
    last = first
    while last + 1 < lines.length
      line = lines[last + 1]
      break if line.strip.empty? || line == "+" || line.match?(ATTRIBUTE_LINE_RX) || line.match?(DELIMITER_RX)
      last += 1
    end
    last
  end

  # Prepare AsciiDoc source for use outside its document.
  #
  # node: AbstractNode
  # source: String
  # returns: String
  def resolve(node, source)
    # Remove anchors: lines such as `[[foo]]` and `[#foo]`, the ID of lines
    # such as `[#foo,cols="1,2"]`, and inline anchors such as `[[foo]]` and
    # `[#foo]#text#`.
    source = source.lines.map { |line| line.chomp.match?(ATTRIBUTE_LINE_RX) ? strip_block_anchor(line.chomp)&.+("\n") : line }.join
                   .gsub(/\[\[[^\[\]]*\]\]|anchor:[^\[\s]+\[[^\]]*\]/, "")
                   .gsub(/\[#[^\]\s.%,]+#{INLINE_SPAN_RX}/) do
                     role, delimiter, content = $~[:role], $~[:d1] || $~[:d2], $~[:c1] || $~[:c2]
                     if delimiter.start_with?("+")
                       "#{delimiter}#{content}#{delimiter}"
                     elsif role.nil?
                       content
                     else
                       "[#{role}]#{delimiter}#{content}#{delimiter}"
                     end
                   end
    # A table in a nested document, such as an AsciiDoc table cell, uses "!" to
    # separate cells by default. Give each table its separator, so that it does
    # not depend on where the source is.
    tables = []
    source = source.split("\n", -1).each_with_object([]) do |line, out|
      if line.match?(/\A[|!]={3,}\z/) && tables.last != line
        tables << line
        if out.last.to_s.match?(/\A\[[^\[]*\]\z/)
          out[-1] = "#{out.last.chomp("]")},separator=#{line[0]}]" unless out.last.include?("separator=")
        else
          out << "[separator=#{line[0]}]"
        end
      elsif tables.last == line
        tables.pop
      end
      out << line
    end.join("\n")
    # Resolve the attributes of the document. Every document has the
    # intrinsic attributes, such as `{empty}`, so keep them.
    document = node.document
    source = source.gsub(/(?<!\\)\{(\w[\w-]*)\}/) do
      name = $1.downcase
      if Asciidoctor::INTRINSIC_ATTRIBUTES.key?(name) || !document.attributes.key?(name)
        $&
      else
        # Header attribute values have special characters replaced.
        CGI.unescapeHTML(document.attributes[name].to_s)
      end
    end
    # Give cross references without text the text that the document shows.
    source.gsub(/<<#?([\w:{][^\s,>]*)>>/) do
      text = document.catalog[:refs][$1]&.xreftext(document.attr("xrefstyle"))
      text.nil? ? $& : "<<#{$1},#{text}>>"
    end
  end
end
