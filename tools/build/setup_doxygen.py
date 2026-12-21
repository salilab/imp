#!/usr/bin/env python3

"""
Set up the things so doyxgen can be run:
- make output directories

No repository directories are changed.
"""

import os
import os.path
import tools
from argparse import ArgumentParser


def make_doc_dirs():
    for subdir in ("ref", "manual"):
        target = os.path.join("doxygen", subdir)
        tools.mkdir(target)
        # Make output directory, and remove any links to images made by older
        # versions of this script (doxygen now copies images here itself, and
        # won't overwrite a link)
        tools.mkdir(os.path.join("doc", subdir))


parser = ArgumentParser()
parser.add_argument("-s", "--source", dest="source",
                    help="IMP source directory.")


def main():
    parser.parse_args()

    make_doc_dirs()


if __name__ == '__main__':
    main()
