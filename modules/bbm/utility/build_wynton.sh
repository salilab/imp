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

eval "$($CONDA_BINARY shell hook -s bash)"
$CONDA_BINARY activate $IMP_CONDA_ENV

IMP_DIR=$CONDA_PREFIX/lib/cmake/IMP
SRC_DIR=$(realpath ..)
mkdir -p $BUILD_DIR ; cd $BUILD_DIR

cmake $SRC_DIR \
    -DCMAKE_CXX_FLAGS="-g" \
    -DIMP_DIR=$IMP_DIR \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_PREFIX_PATH=$CONDA_PREFIX \
    -DCMAKE_INCLUDE_PATH=$CONDA_PREFIX/include \
    -DCMAKE_LIBRARY_PATH=$CONDA_PREFIX/lib \
    -DCMAKE_INSTALL_PREFIX=$CONDA_PREFIX

make -j 4

