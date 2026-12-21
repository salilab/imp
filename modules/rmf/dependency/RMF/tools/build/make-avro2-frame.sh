#!/bin/bash

# Regenerate the C++ headers that are generated from Avro schemas.
# Run from the top-level RMF directory.
#
# Use the avrogencpp built from RMF's bundled copy of Avro (src/avrocpp),
# which generates code in the internal_avro namespace. It should be built
# with a C++ standard older than C++17 (e.g. with -DCMAKE_CXX_STANDARD=14),
# so that the generated code uses boost::any rather than std::any, keeping
# it compatible with C++11. If an upstream avrogencpp is used instead,
# the sed below moves the generated code into the internal_avro namespace.
#
# Set AVROGENCPP to the avrogencpp binary to use (default: avrogencpp).

set -e
export LANG=C
AVROGENCPP=${AVROGENCPP:-avrogencpp}

gen() {
  "${AVROGENCPP}" -p avrocpp/api/ -n "$1" -i "$2" -o "$3"
  sed -i -E 's/\bnamespace avro\b/namespace internal_avro/g; s/\bavro::/internal_avro::/g' "$3"
}

gen rmf_raw_avro2 src/backend/avro/Frame.json src/backend/avro/raw_frame.h
gen RMF_avro_backend src/backend/deprecated_avro/All.json \
    src/backend/deprecated_avro/AllJSON.h
gen RMF_avro_backend src/backend/deprecated_avro/Frame.json \
    src/backend/deprecated_avro/FrameJSON.h
