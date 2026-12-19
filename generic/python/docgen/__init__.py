# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""docgen — programmatically-generated primitive documentation.

Reads the prjuray databases (read-only) and renders per-primitive RST
pages for the Sphinx tree (``docs/primitives/``).  Generated pages are
committed artifacts: ``run_docgen.py`` regenerates them from the DB
tree, and the G6-docs gate core (``gates.py``) diffs the regenerated
pages against the committed ones (the CI drift gate).  See
``README.md`` in this directory for the regeneration recipe and the
gate contract.
"""

DOCGEN_VERSION = "1.0"