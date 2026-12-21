#!/usr/bin/env python3

""" Create the SWIG wrapper files from setup.i-in files.
"""

import os.path
import datetime
import tools
import re
from argparse import ArgumentParser


def write_module_cpp(m, contents):
    if m.name == 'kernel':
        contents.append("""%{
#include "IMP.h"
#include "IMP/kernel_config.h"
%}
""")
    else:
        contents.append("""%%{
#include "IMP/%(module)s.h"
#include "IMP/%(module)s/%(module)s_config.h"
%%}
""" % {"module": m.name})
    for macro in m.configured.swig_wrapper_includes:
        contents.append("""%%{
#include <%s>
%%}""" % (macro))


def write_module_swig(m, contents, skip_import=False):
    if m.name == 'kernel':
        contents.append("""%%include "IMP/%s_config.h" """ % m.name)
    else:
        contents.append("""%%include "IMP/%s/%s_config.h" """
                        % (m.name, m.name))
    for macro in m.configured.swig_includes:
        contents.append("%%include \"%s\"" % (macro))
    if not skip_import:
        contents.append("%%import \"IMP_%(module)s.i\"" % {"module": m.name})


def build_wrapper(module, finder, sorted, target, source, limapi):
    if not module.configured.ok or module.python_only:
        return []
    contents = []
    swig_module_name = "IMP" if module.name == 'kernel' \
        else "IMP." + module.name

    year = datetime.datetime.now().year
    contents.append(
        """%%module(directors="1", allprotected="1", moduleimport="import $module") "%s"
%%feature("autodoc", 1);

%%pythonbegin %%{
# This wrapper is part of IMP,
# Copyright 2007-%d IMP Inventors. All rights reserved.

%%}
""" % (swig_module_name, year))  # noqa: E501

    if limapi:
        contents.append("/* Work with any Python version >= %d.%d */"
                        % limapi)
        contents.append("%%begin %%{\n"
                        "#define Py_LIMITED_API 0x%02x%02x0000\n%%}"
                        % limapi)

    contents.append("""
/* '#' formats in parsing or building Python values
   (e.g. in PyObject_CallFunction) use Py_ssize_t, not int, for lengths
   in Python >= 2.5 */
%begin %{
#define PY_SSIZE_T_CLEAN
%}

// Warning 314: 'lambda' is a python keyword, renaming to '_lambda'
%warnfilter(321,302,314);

%{
#include <boost/version.hpp>
#include <boost/exception/all.hpp>

#include <type_traits>
#include <exception>
// for serialization/pickle support
#include <cereal/archives/binary.hpp>

#ifdef __cplusplus
extern "C"
#endif

// suppress warning
SWIGEXPORT
PyObject* SWIG_init();
%}
""")  # noqa: E501
    # some of the typemap code ends up before this is swig sees the
    # typemaps first
    all_deps = [x for x in finder.get_dependent_modules([module])
                if x != module]
    for m in reversed(all_deps):
        if not m.python_only:
            write_module_cpp(m, contents)

    write_module_cpp(module, contents)
    contents.append("""
%implicitconv;
%include "std_vector.i"
%include "std_string.i"
%include "std_pair.i"

// Help SWIG with cereal macros
#define CEREAL_CLASS_VERSION(x, y)

%pythoncode %{
_value_types=[]
_object_types=[]
_raii_types=[]
_plural_types=[]
%}

%include "typemaps.i"

#ifdef NDEBUG
#error "The python wrappers must not be built with NDEBUG"
#endif

""")

    for m in reversed(all_deps):
        if not m.python_only:
            write_module_swig(m, contents)

    write_module_swig(module, contents, True)

    contents.append("%%include \"IMP_%s.impl.i\"" % module.name)

    contents.append("""
namespace IMP { %s
const std::string get_module_name();
const std::string get_module_version();
std::string get_example_path(std::string fname);
std::string get_data_path(std::string fname);
%s }
""" % ('' if module.name == 'kernel' else 'namespace %s {' % module.name,
       '' if module.name == 'kernel' else '}'))
    contents.append("""%pythoncode %{
from . import _version_check
_version_check.check_version(get_module_version())
__version__ = get_module_version()
%}
""")
    g = tools.SWIGFileGenerator()
    g.write(target, "\n".join(contents))
    return [module] + all_deps


def write_depfile(depfile, target, modules):
    """Write a Makefile-style file listing the files the SWIG interface
       for the given modules depends on (their build_info files)"""
    def _escape(fname):
        return fname.replace(' ', '\\ ').replace('#', '\\#')
    deps = [os.path.abspath(m.configured.build_info_file) for m in modules]
    deps.append(os.path.abspath(os.path.join("build_info", "sorted_modules")))
    with open(depfile, 'w') as fh:
        fh.write("%s: \\\n" % _escape(os.path.abspath(target)))
        fh.write(" \\\n".join("  " + _escape(d) for d in deps))
        fh.write("\n")


parser = ArgumentParser()
parser.add_argument("--build_dir", help="IMP build directory", default=None)
parser.add_argument("-d", "--datapath",
                    dest="datapath", default="", help="Extra data path.")
parser.add_argument("-s", "--source",
                    dest="source", help="Where to find IMP source.")
parser.add_argument("-m", "--module",
                    dest="module", default="", help="Only run on one module.")
parser.add_argument(
    "--py_limited_api", dest="limapi", default="",
    help="If set, build Python extension modules using the Python limited API "
         "at given version (e.g. '3.10').")
parser.add_argument("--depfile", default=None,
                    help="If given, write a Makefile-style file listing the "
                         "dependencies of the SWIG interface to this path")


def main():
    args = parser.parse_args()
    if args.limapi:
        pyver = re.match(r'(\d+)\.(\d+)$', args.limapi)
        if not pyver:
            raise ValueError("Cannot parse Python limited API (%r) as "
                             "an X.Y version number" % args.limapi)
        limapi = (int(pyver.group(1)), int(pyver.group(2)))
    else:
        limapi = None
    sorted_order = tools.get_sorted_order()

    if args.module != "":
        mf = tools.ModulesFinder(source_dir=args.source,
                                 external_dir=args.build_dir,
                                 module_name=args.module)
        module = mf[args.module]
        target = os.path.join("swig", "IMP_" + module.name + ".i")
        modules = build_wrapper(module, mf, sorted_order, target,
                                args.source, limapi)
        if args.depfile:
            write_depfile(args.depfile, target, modules)


if __name__ == '__main__':
    main()
