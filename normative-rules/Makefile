# Makefile for the tests of the normative rules tools.
#
# This work is licensed under the Creative Commons Attribution-ShareAlike 4.0
# International License. To view a copy of this license, visit
# http://creativecommons.org/licenses/by-sa/4.0/ or send a letter to
# Creative Commons, PO Box 1866, Mountain View, CA 94042, USA.
#
# SPDX-License-Identifier: CC-BY-SA-4.0
#
# This Makefile is designed to automate the process of running tests.
# Running with a preinstalled docker container is strongly recommended.
# Install by running:
#   docker pull ghcr.io/riscv/riscv-docs-base-container-image:latest
#
# make test             Build the test outputs and compare them with tests/expected.
# make update-expected  Copy the built outputs to tests/expected.

BUILD_DIR := build
TESTS_DIR := tests
EXPECTED_DIR := $(TESTS_DIR)/expected

TAGS_BACKEND := tags.rb
EXTERNAL_XREFS := external_xrefs.rb
CREATE_NORM_RULE_TOOL := create_normative_rules.py

# Test standards documents.
DOCS := test-ch1 test-ch2
DOCS_NORM_TAGS := $(DOCS:%=$(BUILD_DIR)/%-norm-tags.json)
NORM_RULES_JSON := $(BUILD_DIR)/test-norm-rules.json
NORM_RULES_ADOC := $(BUILD_DIR)/test-norm-rules.adoc
NORM_RULES_HTML := $(BUILD_DIR)/test-norm-rules.html
# Test of --pdf, which splits the tall tables of the rules.
TALL_NORM_TAGS := $(BUILD_DIR)/tall-table-norm-tags.json
TALL_NORM_RULES_PDF_ADOC := $(BUILD_DIR)/tall-table-norm-rules-pdf.adoc
TALL_NORM_RULES_PDF := $(BUILD_DIR)/tall-table-norm-rules-pdf.pdf
# Outputs that must match the expected outputs.
COMPARED := $(DOCS_NORM_TAGS) $(NORM_RULES_JSON) $(NORM_RULES_ADOC) $(TALL_NORM_TAGS) $(TALL_NORM_RULES_PDF_ADOC)

NORM_RULE_ARGS := $(foreach doc,$(DOCS),-t $(BUILD_DIR)/$(doc)-norm-tags.json -tag2url $(BUILD_DIR)/$(doc)-norm-tags.json $(doc).html)

# Docker stuff
DOCKER_BIN ?= docker
SKIP_DOCKER ?= $(shell if command -v ${DOCKER_BIN}  >/dev/null 2>&1 ; then echo false; else echo true; fi)
DOCKER_IMG := ghcr.io/riscv/riscv-docs-base-container-image:latest
ifneq ($(SKIP_DOCKER),true)
    DOCKER_IS_PODMAN = \
        $(shell ! ${DOCKER_BIN}  -v | grep podman >/dev/null ; echo $$?)
    ifeq "$(DOCKER_IS_PODMAN)" "1"
        # Modify the SELinux label for the host directory to indicate
        # that it can be shared with multiple containers. This is apparently
        # only required for Podman, though it is also supported by Docker.
        DOCKER_VOL_SUFFIX = :z
    else
        DOCKER_IS_ROOTLESS = \
            $(shell ! ${DOCKER_BIN} info -f '{{println .SecurityOptions}}' | grep rootless >/dev/null ; echo $$?)
        ifneq "$(DOCKER_IS_ROOTLESS)" "1"
            # Rooted Docker needs this flag so that the files it creates are
            # owned by the current user instead of root. Rootless docker does not
            # require it, and Podman doesn't either since it is always rootless.
            DOCKER_USER_ARG := --user $(shell id -u)
        endif
    endif

    RUN := ${DOCKER_BIN} run --rm -v ${CURDIR}:/build${DOCKER_VOL_SUFFIX} -w /build $(DOCKER_USER_ARG) ${DOCKER_IMG}
else
    RUN :=
endif

ASCIIDOCTOR := $(RUN) env LANG=C.utf8 asciidoctor --trace --failure-level=WARN
ASCIIDOCTOR_TAGS := $(ASCIIDOCTOR) -D $(BUILD_DIR) --backend tags --require=./$(TAGS_BACKEND)

.PHONY: all test compare update-expected docker-pull-latest clean
all: test

test: compare $(NORM_RULES_HTML) $(TALL_NORM_RULES_PDF) $(BUILD_DIR)/duplicate.ok $(BUILD_DIR)/admonition.ok $(BUILD_DIR)/row-tags.ok

compare: $(COMPARED)
	@for f in $(notdir $(COMPARED)); do \
	    diff $(EXPECTED_DIR)/$$f $(BUILD_DIR)/$$f || { echo "$(BUILD_DIR)/$$f differs from $(EXPECTED_DIR)/$$f"; exit 1; }; \
	done
	@echo "The built outputs match the expected outputs"

update-expected: $(COMPARED)
	cp -f $^ $(EXPECTED_DIR)

$(BUILD_DIR)/%-norm-tags.json: $(TESTS_DIR)/%.adoc $(TAGS_BACKEND)
	$(ASCIIDOCTOR_TAGS) -a tags-match-prefix='norm:' -a tags-output-suffix='-norm-tags.json' $<

$(NORM_RULES_JSON): $(DOCS_NORM_TAGS) $(CREATE_NORM_RULE_TOOL)
	$(RUN) python3 $(CREATE_NORM_RULE_TOOL) -j $(NORM_RULE_ARGS) $@

$(NORM_RULES_ADOC): $(DOCS_NORM_TAGS) $(CREATE_NORM_RULE_TOOL)
	$(RUN) python3 $(CREATE_NORM_RULE_TOOL) --adoc $(NORM_RULE_ARGS) $@

$(TALL_NORM_RULES_PDF_ADOC): $(TALL_NORM_TAGS) $(CREATE_NORM_RULE_TOOL)
	$(RUN) python3 $(CREATE_NORM_RULE_TOOL) --pdf -t $(TALL_NORM_TAGS) -tag2url $(TALL_NORM_TAGS) tall-table.html $@

# The split tables must convert to PDF without warnings (a table cell taller than a page is truncated with an error).
# The estimate of the height of a table is fitted to the RISC-V PDF theme, so the test uses it (the container is mounted at normative-rules).
$(TALL_NORM_RULES_PDF): $(TALL_NORM_RULES_PDF_ADOC) $(EXTERNAL_XREFS) $(wildcard ../themes/* ../fonts/*)
	rm -rf $(BUILD_DIR)/themes $(BUILD_DIR)/fonts
	cp -r ../themes ../fonts $(BUILD_DIR)
	$(RUN) env LANG=C.utf8 asciidoctor-pdf --trace --failure-level=WARN -a pdf-theme=$(BUILD_DIR)/themes/riscv-pdf.yml -a pdf-fontsdir=$(BUILD_DIR)/fonts -r ./$(EXTERNAL_XREFS) $<

# The normative rules must convert to HTML without warnings.
$(NORM_RULES_HTML): $(NORM_RULES_ADOC) $(EXTERNAL_XREFS)
	$(ASCIIDOCTOR) -r ./$(EXTERNAL_XREFS) $<

# A duplicate tag is an error.
$(BUILD_DIR)/duplicate.ok: $(TESTS_DIR)/duplicate.adoc $(TAGS_BACKEND)
	mkdir -p $(@D)
	! $(ASCIIDOCTOR_TAGS) -a tags-match-prefix='duplicate:' $< 2> $(BUILD_DIR)/duplicate-errors.txt
	grep -q "^asciidoctor: ERROR: Duplicate tag name 'duplicate:bad'" $(BUILD_DIR)/duplicate-errors.txt
	touch $@

# Tags in or on an admonition are errors, so Asciidoctor must fail and report each "bad" tag.
$(BUILD_DIR)/admonition.ok: $(TESTS_DIR)/admonition.adoc $(TAGS_BACKEND)
	mkdir -p $(@D)
	! $(ASCIIDOCTOR_TAGS) -a tags-match-prefix='admonition:' $< 2> $(BUILD_DIR)/admonition-errors.txt
	test "$$(grep -c "^asciidoctor: ERROR: Tag 'admonition:bad-.*' is in an admonition" $(BUILD_DIR)/admonition-errors.txt)" -eq 5
	! grep -q "admonition:ok-" $(BUILD_DIR)/admonition-errors.txt
	touch $@

# Update docker image to latest
$(BUILD_DIR)/row-tags.ok: $(TESTS_DIR)/row-tags.adoc $(TAGS_BACKEND)
	mkdir -p $(@D)
	! $(ASCIIDOCTOR_TAGS) -a tags-match-prefix='row:' $< 2> $(BUILD_DIR)/row-tags-errors.txt
	test "$$(grep -c "^asciidoctor: ERROR: Cannot find the source of tag 'row:bad-" $(BUILD_DIR)/row-tags-errors.txt)" -eq 4
	! grep -q "row:ok" $(BUILD_DIR)/row-tags-errors.txt
	touch $@

docker-pull-latest:
	${DOCKER_BIN} pull ${DOCKER_IMG}

clean:
	rm -rf $(BUILD_DIR)
