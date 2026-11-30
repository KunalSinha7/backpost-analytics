#!/usr/bin/env bash
# Arguments are passed straight to pytest (e.g. `-x`, a test file, `-k name`);
# with none, the whole tests/ directory runs. The HTML report title comes from
# COVERAGE_TITLE, which CI sets.

set -e
set -x

if [ "$#" -eq 0 ]; then
    set -- tests/
fi

coverage run -m pytest "$@"
coverage report
coverage html --title "${COVERAGE_TITLE:-coverage}"
