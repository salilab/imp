# Installing IMP.bbm with IMP 2.24 on macOS

These instructions describe a tested conda-based setup for building `IMP.bbm` against `IMP=2.24` on macOS, including Apple Silicon machines.

## 1. Create the conda environment

```bash
conda create -n bbm-imp24 -c conda-forge \
  python=3.11 \
  imp=2.24 \
  numpy=1.26.4 \
  cmake ninja make swig \
  cxx-compiler c-compiler llvm-openmp \
  libboost-devel libboost-headers cereal eigen \
  scikit-learn matplotlib tqdm pip
```

Activate the environment:

```bash
conda activate bbm-imp24
```

## 2. Install TensorFlow dependencies

`IMP.bbm` uses TensorFlow and TensorFlow Probability for mixture-model parameterization.

```bash
python -m pip install --upgrade pip
python -m pip install \
  "tensorflow==2.18.*" \
  "tf-keras==2.18.*" \
  "tensorflow-probability==0.25.0"
```

## 3. Get the BBM source code

If you have not cloned the repository yet:

```bash
git clone git@github.com:salilab/bbm.git
cd bbm
```

If you are already inside the repository, skip this step.

## 4. Locate IMP's CMake configuration

```bash
IMP_CMAKE_DIR=$(dirname "$(find "$CONDA_PREFIX" -name IMPConfig.cmake -print -quit)")
echo "$IMP_CMAKE_DIR"
```

This should print a directory inside the active conda environment.

## 5. Configure and build BBM

```bash
cmake -S . -B build -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DIMP_DIR="$IMP_CMAKE_DIR" \
  -DCMAKE_PREFIX_PATH="$CONDA_PREFIX" \
  -DCMAKE_FIND_ROOT_PATH="$CONDA_PREFIX" \
  -DCMAKE_FIND_ROOT_PATH_MODE_PACKAGE=ONLY \
  -DCMAKE_FIND_ROOT_PATH_MODE_LIBRARY=ONLY \
  -DCMAKE_FIND_ROOT_PATH_MODE_INCLUDE=ONLY \
  -DPython3_EXECUTABLE="$(which python)" \
  -DCMAKE_CXX_STANDARD=17 \
  -DCMAKE_CXX_FLAGS="-I$(python -c 'import numpy as np; print(np.get_include())')"
```

Build:

```bash
cmake --build build -j
```

A successful build should end with something like:

```text
Linking CXX shared module lib/_IMP_bbm.so
```

## 6. Make the build available to Python

For a one-time test, run from the repository root:

```bash
export PYTHONPATH="$PWD/build/lib:$PYTHONPATH"
export DYLD_FALLBACK_LIBRARY_PATH="$PWD/build/lib:$CONDA_PREFIX/lib:${DYLD_FALLBACK_LIBRARY_PATH:-}"
```

To avoid setting these variables manually every time, add conda activation hooks:

```bash
mkdir -p "$CONDA_PREFIX/etc/conda/activate.d"
mkdir -p "$CONDA_PREFIX/etc/conda/deactivate.d"

cat > "$CONDA_PREFIX/etc/conda/activate.d/bbm.sh" <<EOF
#!/bin/sh

export BBM_ROOT="$(pwd)"

export _OLD_BBM_PYTHONPATH="\${PYTHONPATH:-}"
export _OLD_BBM_DYLD_FALLBACK_LIBRARY_PATH="\${DYLD_FALLBACK_LIBRARY_PATH:-}"

export PYTHONPATH="\$BBM_ROOT/build/lib:\${PYTHONPATH:-}"
export DYLD_FALLBACK_LIBRARY_PATH="\$BBM_ROOT/build/lib:\$CONDA_PREFIX/lib:\${DYLD_FALLBACK_LIBRARY_PATH:-}"
EOF

cat > "$CONDA_PREFIX/etc/conda/deactivate.d/bbm.sh" <<'EOF'
#!/bin/sh

export PYTHONPATH="${_OLD_BBM_PYTHONPATH:-}"
export DYLD_FALLBACK_LIBRARY_PATH="${_OLD_BBM_DYLD_FALLBACK_LIBRARY_PATH:-}"

unset _OLD_BBM_PYTHONPATH
unset _OLD_BBM_DYLD_FALLBACK_LIBRARY_PATH
unset BBM_ROOT
EOF
```

Reactivate the environment:

```bash
conda deactivate
conda activate bbm-imp24
```

## 7. Test the installation

```bash
python - <<'PY'
import IMP
import IMP.bbm

print("IMP:", IMP.__file__)
print("IMP.bbm import OK")
print("Has RigidInterface:", hasattr(IMP.bbm, "RigidInterface"))
print("Has GaussianVMFMixturePairRestraint:",
      hasattr(IMP.bbm, "GaussianVMFMixturePairRestraint"))
PY
```

Also test the Python parameterization modules:

```bash
python - <<'PY'
from IMP.bbm import parameterize
from IMP.bbm.restraints import GaussianVMFMixtureParameters

print("parameterize import OK")
print("GaussianVMFMixtureParameters import OK")
PY
```

## Notes

* `libboost-devel`, `libboost-headers`, and `cereal` are required because IMP headers include Boost and cereal headers during BBM compilation.
* `DYLD_FALLBACK_LIBRARY_PATH` is mainly needed on macOS so Python can locate the compiled BBM shared library and conda libraries.
* These instructions were tested with `IMP=2.24`, `Python=3.11`, `NumPy=1.26.4`, `TensorFlow=2.18.*`, and `tensorflow-probability=0.25.0`.
