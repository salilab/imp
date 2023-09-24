#!/bin/bash

_usage() { 
    echo "Usage: $0 -n <name-of-conda-env-with-imp> -o <name-of-build-dir> [-b <name-of-conda-binary> | conda]" 1>&2; 
    echo "conda-binary defaults to 'conda', but is kept as an optional argument for mamba or micromamba users"
    exit 1;
}

CONDA_BINARY=conda
while getopts n:o:hb:: OPTION
do
    case $OPTION in
        n ) IMP_CONDA_ENV=${OPTARG};;
        o ) BUILD_DIR=${OPTARG};;
        b ) CONDA_BINARY=${OPTARG};;
        h ) _usage;;
    esac
done

# setup environment
eval "$($CONDA_BINARY shell hook -s bash)"
$CONDA_BINARY activate $IMP_CONDA_ENV

# input to cmake
IMP_DIR=$CONDA_PREFIX/lib/cmake/IMP
SRC_DIR=$(realpath ..)
mkdir -p $BUILD_DIR ; cd $BUILD_DIR

# prepare build config with cmake
cmake $SRC_DIR \
    -DCMAKE_CXX_FLAGS="-g" \
    -DIMP_DIR=$IMP_DIR \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_PREFIX_PATH=$CONDA_PREFIX \
    -DCMAKE_INCLUDE_PATH=$CONDA_PREFIX/include \
    -DCMAKE_LIBRARY_PATH=$CONDA_PREFIX/lib \
    -DCMAKE_INSTALL_PREFIX=$CONDA_PREFIX

# run make
make -j 4

# The following 3-party conflict keeps showing up:
# tensorflow==2.11,  tensorflow-probability==0.19.0, tensorflow-riemopt==latest
# to solve this in the short term:
# 1. ensure that python==3.10 is used in the conda env

# 2. Once everything is installed, *manually* add back a legacy python module 
# into protobuf from an earlier version of protobuf. 
# This is not ideal, but trying to downgrade protobuf makes it incompatible 
# with imp==2.19.0
# suggestion taken from:  https://stackoverflow.com/questions/71759248/importerror-cannot-import-name-builder-from-google-protobuf-internal
LEGACY_BUILDER_SRC="https://raw.githubusercontent.com/protocolbuffers/protobuf/main/python/google/protobuf/internal/builder.py"
LEGACY_BUILDER_TAR=$CONDA_PREFIX/lib/python3.10/site-packages/google/protobuf/internal/builder.py
if ! [ -f $LEGACY_BUILDER_TAR ]; then
  echo -e "Building back missing protobuf file from legacy versions"
  curl $LEGACY_BUILDER_SRC > $LEGACY_BUILDER_TAR
fi
