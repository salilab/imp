#!/usr/bin/env python3

"""Check that doxygen added graphs to the documentation.

   Doxygen first writes each HTML page with a placeholder for every graph,
   then runs dot, and finally replaces the placeholders with the graphs.
   If dot fails for any one graph, the placeholders are not replaced on *any*
   page, but doxygen still exits successfully.

   Call this script with one or more arguments - the directories containing
   the documentation HTML files. It fails if any placeholders remain.
"""

import re
import os
import glob
import sys

placeholder = re.compile(r'<!-- SVG \d+ -->')

# Maximum number of affected pages to list
max_pages = 10


def has_placeholder(fname):
    with open(fname, encoding='utf-8', errors='replace') as fh:
        return any(placeholder.search(line) for line in fh)


def main():
    bad = [f for d in sys.argv[1:]
           for f in sorted(glob.glob(os.path.join(d, '*.html')))
           if has_placeholder(f)]
    if not bad:
        return
    print("ERROR: doxygen did not add graphs to %d page(s):" % len(bad),
          file=sys.stderr)
    for f in bad[:max_pages]:
        print("  " + f, file=sys.stderr)
    if len(bad) > max_pages:
        print("  ... and %d more" % (len(bad) - max_pages), file=sys.stderr)
    print("This usually means that dot failed for at least one graph; see the "
          "doxygen\nwarnings above. This can happen if the documentation is "
          "built on a\ncase-insensitive file system.", file=sys.stderr)
    sys.exit(1)


if __name__ == '__main__':
    main()
