avrocpp
=======

This is a copy of the C++ library from
[Apache Avro](https://avro.apache.org/) 1.11.5
(`avro-cpp-1.11.5.tar.gz` from the Apache archive), bundled with RMF.
See `README` for the upstream documentation.

The following changes were made to the upstream source:

- Everything is in the `internal_avro` namespace rather than `avro`, so
  that RMF can be used alongside an external Avro installation without
  symbol conflicts. avrogencpp also generates code in this namespace.
  To reproduce this, run on a fresh copy of the upstream source:

      grep -rlE "\bavro::|namespace avro\b" . | xargs sed -i -E \
          's/\bavro::/internal_avro::/g; s/namespace avro\b/namespace internal_avro/g'

- On Windows, files are opened for reading in shared-read mode
  (`FILE_SHARE_READ` in `impl/FileStream.cc`), so that the same RMF file
  can be opened more than once, as on other platforms.

- The `ssize_t` type is renamed to `avro_ssize_t` to avoid conflicting with
  HDF5's redefinition of `ssize_t` on Windows systems.

- Tabs and trailing whitespace were removed.

Earlier versions of RMF bundled a patched fork of Avro 1.7.5
(https://github.com/salilab/avrocpp) to add seeking in data files and writing
data files to arbitrary output streams. Avro 1.11 supports both natively
(`DataFileReader::seek()`, `DataFileReader::previousSync()`,
`SeekableInputStream`, and `DataFileWriter` constructors that take an
`OutputStream`), so the fork is no longer needed.

Only the `api` and `impl` directories are compiled into RMF (see
`src/CMakeLists.txt`); `avrogencpp.cc` is excluded. The upstream
`CMakeLists.txt` can be used to build this directory standalone and run
the upstream test suite.
