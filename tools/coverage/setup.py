#!/usr/bin/env python3

import os
import shutil


def clean_gcdas():
    for dirpath, dirnames, filenames in os.walk('.'):
        for f in filenames:
            if f.endswith('.gcda'):
                os.unlink(os.path.join(dirpath, f))


def setup_python_coverage():
    if os.path.exists('coverage'):
        shutil.rmtree('coverage')
    os.mkdir('coverage')
    with open('coverage/sitecustomize.py', 'w') as fh:
        fh.write("""
import coverage
import atexit
import os

def _our_abs_file(self, filename):
    return os.path.normcase(os.path.abspath(filename))
if hasattr(coverage.files, 'FileLocator'):
    coverage.files.FileLocator.abs_file = _our_abs_file

# TensorFlow's AutoGraph writes generated Python code to temporary files, which
# are deleted at exit, so their source is not available to coverage later
_cov = coverage.coverage(branch=True, data_suffix=True, auto_data=True,
                         data_file='%s',
                         omit=['*/__autograph_generated_file*'])
_cov.start()

def _coverage_cleanup(c):
    c.stop()
atexit.register(_coverage_cleanup, _cov)
""" % os.path.abspath('coverage/.coverage'))
    for dep in os.listdir('src/dependency'):
        dst = 'src/dependency/%s/sitecustomize.py' % dep
        if os.path.exists(dst):
            os.unlink(dst)
        os.symlink(os.path.abspath('coverage/sitecustomize.py'), dst)


def main():
    clean_gcdas()
    setup_python_coverage()


if __name__ == '__main__':
    main()
