/**
 *  \file file.cpp
 *  \brief Handling of file input/output.
 *
 *  Copyright 2007-2026 IMP Inventors. All rights reserved.
 *
 */

#include <IMP/file.h>
#include <IMP/internal/ifile.h>
#include <IMP/internal/directories.h>
#include <cstdlib>
//#include <unistd.h>
#include <boost/version.hpp>
#if defined(BOOST_FILESYSTEM_VERSION)
#define BOOST_FILESYSTEM_VERSION 3
#endif
#include <boost/scoped_array.hpp>
#include <boost/filesystem/path.hpp>
#include <boost/filesystem/operations.hpp>
#ifdef _MSC_VER
#include <windows.h>
#endif

IMPKERNEL_BEGIN_NAMESPACE
namespace {
template <class BaseStream, class FileStream>
struct LazyFileStorage : public internal::IOStorage<BaseStream> {
  typedef internal::IOStorage<BaseStream> P;
  bool open_;
  std::ios_base::openmode openmode_;
  bool binary_;
  FileStream stream_;
  LazyFileStorage(std::string name, std::ios_base::openmode openmode)
      : P(name), open_(false), openmode_(openmode), binary_(false) {}
  BaseStream &get_stream() override {
    if (!open_) {
      std::ios_base::openmode om = openmode_;
      if (binary_) {
        om |= std::ios_base::binary;
      }
      stream_.open(P::get_name().c_str(), om);
      if (!stream_) {
        IMP_THROW("Unable to open file " << P::get_name()
                  << (openmode_ & std::ios_base::out ? " for writing" : "")
                  << ": " << strerror(errno), IOException);
      }
      open_ = true;
    }
    return stream_;
  }

  void set_binary_open_mode(bool binary) override {
    if (open_) {
      IMP_THROW("Cannot set open mode; file is already open "
                << P::get_name(), IOException);
    }
    binary_ = binary;
  }
};

template <class BaseStream, class FileStream>
struct FileStorage : public internal::IOStorage<BaseStream> {
  typedef internal::IOStorage<BaseStream> P;
  FileStream stream_;
  FileStorage(std::string name) : P(name), stream_(name.c_str()) {
    if (!stream_) {
      IMP_THROW("Unable to open file " << name, IOException);
    }
  }
  BaseStream &get_stream() { return stream_; }
};

template <class BaseStream>
struct StreamStorage : public internal::IOStorage<BaseStream> {
  typedef internal::IOStorage<BaseStream> P;
  BaseStream &stream_;
  StreamStorage(BaseStream &stream, std::string name)
      : P(name), stream_(stream) {}
  BaseStream &get_stream() override { return stream_; }
};

template <class BaseStream>
struct OwnedStreamStorage : public internal::IOStorage<BaseStream> {
  typedef internal::IOStorage<BaseStream> P;
  BaseStream &stream_;
  PointerMember<Object> ref_;
  OwnedStreamStorage(BaseStream &stream, Object *o)
      : P("python stream"), stream_(stream), ref_(o) {}
  BaseStream &get_stream() override { return stream_; }
};
}

TextOutput::TextOutput(const char *c, bool append)
    : out_(new LazyFileStorage<std::ostream, std::ofstream>(
                     c, append ? std::ios_base::app : std::ios_base::out)) {}
TextOutput::TextOutput(std::string c, bool append)
    : out_(new LazyFileStorage<std::ostream, std::ofstream>(
                     c, append ? std::ios_base::app : std::ios_base::out)) {}
TextOutput::TextOutput(std::ostream &in, std::string name)
    : out_(new StreamStorage<std::ostream>(in, name)) {}
TextOutput::TextOutput(TextProxy<std::ostream> out)
    : out_(new OwnedStreamStorage<std::ostream>(*out.str_, out.ptr_)) {}
TextOutput::TextOutput(int) { IMP_THROW("Wrong argument type", IOException); }
TextOutput::TextOutput(double) {
  IMP_THROW("Wrong argument type", IOException);
}

TextInput::TextInput(const char *c)
    : in_(new LazyFileStorage<std::istream,
                              std::ifstream>(c, std::ios_base::in)) {}
TextInput::TextInput(std::string c)
    : in_(new LazyFileStorage<std::istream,
                              std::ifstream>(c, std::ios_base::in)) {}
TextInput::TextInput(std::istream &in, std::string name)
    : in_(new StreamStorage<std::istream>(in, name)) {}
TextInput::TextInput(TextProxy<std::istream> out)
    : in_(new OwnedStreamStorage<std::istream>(*out.str_, out.ptr_)) {}
TextInput::TextInput(int) { IMP_THROW("Wrong argument type", IOException); }
TextInput::TextInput(double) { IMP_THROW("Wrong argument type", IOException); }

namespace {
#ifndef __clang__
void testf(TextInput) {}
/* Simple test function to make sure that different implicit conversions to
   TextInput work at compile time */
void testcall() IMP_UNUSED_FUNCTION;
void testcall() {
  testf(std::string("filename"));

  std::ifstream inf("infile");
  testf(inf);
}
#endif
}

TextOutput create_temporary_file(std::string prefix, std::string suffix) {
  return TextOutput(create_temporary_file_name(prefix, suffix));
}

std::string create_temporary_file_name(std::string prefix, std::string suffix) {
  char *env = getenv("IMP_BUILD_ROOT");
  std::string imp_tmp;
  if (env) {
    imp_tmp = internal::get_concatenated_path(env, "build/tmp");
  }
#if defined _MSC_VER
  std::string tpathstr;
  if (imp_tmp.empty()) {
    TCHAR tpath[MAX_PATH];
    DWORD dwRetVal = GetTempPath(MAX_PATH, tpath);
    if (dwRetVal > MAX_PATH || (dwRetVal == 0)) {
      IMP_THROW("Unable to find temporary path", IOException);
    }
    tpathstr = tpath;
  } else {
    tpathstr = imp_tmp;
  }
  char filename[MAX_PATH];
  if (GetTempFileName(tpathstr.c_str(), prefix.c_str(), 0, filename) == 0) {
    IMP_THROW("Unable to create temp file in " << tpathstr, IOException);
  }
  return std::string(filename) + suffix;
#else
  std::string pathprefix;
  if (imp_tmp.empty()) {
    pathprefix = "/tmp";
  } else {
    pathprefix = imp_tmp;
  }
  std::string templ =
      internal::get_concatenated_path(pathprefix, prefix + ".XXXXXX");
  boost::scoped_array<char> filename;
  filename.reset(new char[templ.size() + suffix.size() + 1]);
  std::copy(templ.begin(), templ.end(), filename.get());
#ifdef __APPLE__
  std::copy(suffix.begin(), suffix.end(), filename.get() + templ.size());
  filename[templ.size() + suffix.size()] = '\0';
  int fd = mkstemps(filename.get(), suffix.size());
  if (fd == -1) {
    IMP_THROW("Unable to create temporary file: " << filename.get(),
              IOException);
  }
  close(fd);
#else
  filename[templ.size()] = '\0';
  int fd = mkstemp(filename.get());
  if (fd == -1) {
    IMP_THROW("Unable to create temporary file: " << filename.get(),
              IOException);
  }
  close(fd);
  std::copy(suffix.begin(), suffix.end(), filename.get() + templ.size());
  filename[templ.size() + suffix.size()] = '\0';
#endif
  return std::string(filename.get());
#endif
}

std::string get_relative_path(std::string base, std::string relative) {
  std::string dir = internal::get_directory_path(base);
  return internal::get_concatenated_path(dir, relative);
}

std::string get_absolute_path(std::string file) {
#ifdef _MSC_VER
  // No implementation for Windows right now
  return file;
#else
  if (file[0] == '/') {
    return file;
  } else {
    boost::filesystem::path p = boost::filesystem::current_path()
                                       / boost::filesystem::path(file);
    return p.string();
  }
#endif
}

IMPKERNEL_END_NAMESPACE
