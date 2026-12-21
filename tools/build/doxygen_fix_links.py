#!/usr/bin/env python3

"""Fix some broken links in the documentation that result from doxygen bugs:

   - when doxygen (as of 1.18.0) highlights Python code, it links any name that
     matches a namespace (Python module) that it knows about, without first
     checking that the namespace has a page. This includes unrelated functions
     or variables that happen to have the same name as a Python file, see
       https://bugzilla.gnome.org/show_bug.cgi?id=709779
     Pages are not generated for modules that have no documentation, or for
     modules outside of IMP (which doxygen only knows about because an IMP
     class derives from one of their classes). Similarly, functions in an
     undocumented module are linked to the (nonexistent) page for the file that
     contains them. No doxygen option turns this off without also generating
     pages for every undocumented module, so this script removes the links.
     Only pages that are known to be affected are listed here (in
     `missing_pages`), so that any new broken links are still reported by the
     link checker.
   - doxygen doesn't handle inline image markdown of the form
     ![alt text](img url)
     This script replaces this with an img tag.

   Call this script with a single argument - the
   directory containing the documentation HTML files.
"""

import re
import os
import glob
import sys

# Pages that doxygen links to but does not generate
missing_pages = [
    # Undocumented modules
    'namespacecustom__hierarchy',
    'namespacesetup',
    'namespacelog',
    'namespacemodeling',
    'namespaceIMP_1_1bayesianem_1_1restraint',
    'namespaceIMP_1_1bff_1_1spectroscopy_1_1kappa2',
    'namespaceIMP_1_1isd_1_1Replica',
    'namespaceIMP_1_1nestor',
    'nestor_2____init_____8py',
    'namespacereplica__exchange',
    # Modules that are not part of IMP
    'namespaceihm_1_1metadata',
    'namespacemodeller_1_1terms',
    'namespacetf']

# Don't remove links to any page that does now exist (e.g. because
# documentation was added to the module)
missing_pages = [p for p in missing_pages
                 if not os.path.exists('%s/%s.html' % (sys.argv[1], p))]

r1 = re.compile(r'<a [^>]*href="(?:%s)\.html(?:#[^"]*)?">([^<]*)</a>'
                % '|'.join(re.escape(p) for p in missing_pages))
r2 = re.compile(r"!\[([^]]+)\]\(([^)]+)\)", re.VERBOSE)

for f in glob.glob('%s/*.html' % sys.argv[1]):
    outf = open(f + '.out', 'w')
    for line in open(f):
        out = r1.sub(r'\1', line) if missing_pages else line
        out = r2.sub(r'<img src="\2" alt="\1">', out)
        # setup_module.py replaced */ with *\/ so that doxygen didn't think
        # */ in Markdown terminated the page (which was wrapped in a C++
        # comment). Revert that replacement here so that the HTML output
        # looks as intended.
        out = out.replace(r'*\/', '*/')
        outf.write(out)
    outf.close()
    os.rename(f + '.out', f)
