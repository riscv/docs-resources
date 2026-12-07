# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: CC-BY-SA-4.0

require 'asciidoctor'
require 'asciidoctor/extensions'

# Asciidoctor extension that links cross references to another document.
# Use it to show text from the tags backend (tags.rb) outside the tagged
# document.
#
# Set the `external-xrefs-url` attribute to the URL of the other document.
# Then each cross reference to an ID, such as `<<foo>>`, links to URL#foo.
# Set the attribute in an AsciiDoc table cell to change only the cross
# references in that cell. The HTML and PDF converters both use this.
module ExternalXrefs
  def convert_inline_anchor(node)
    url = node.document.attr("external-xrefs-url")
    if url && node.type == :xref && !node.attributes["path"]
      refid = node.attributes["refid"] || node.target.delete_prefix("#")
      node = Asciidoctor::Inline.new(node.parent, :anchor, node.text || "[#{refid}]",
                                     type: :link, target: "#{url}##{refid}")
    end
    super
  end
end

Asciidoctor::Extensions.register do
  tree_processor do
    process do |document|
      converter = document.converter.class
      converter.prepend(ExternalXrefs) unless converter < ExternalXrefs
      nil
    end
  end
end
