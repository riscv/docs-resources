# Makefile for the tests in the docs-resources repository.
#
# SPDX-License-Identifier: CC-BY-SA-4.0
#
# make test             Run the tests of the normative rules tools.
# make update-expected  Update the expected outputs of the normative rules tests.

.PHONY: all test update-expected docker-pull-latest clean
all test update-expected docker-pull-latest clean:
	$(MAKE) -C normative-rules $@
