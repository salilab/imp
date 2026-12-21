FIND_PACKAGE(SWIG 1.3.40 REQUIRED)
INCLUDE(${SWIG_USE_FILE})

if(NOT "${RMF_PY_LIMITED_API}" STREQUAL "")
  if (SWIG_VERSION VERSION_LESS 4.2)
    message(FATAL_ERROR "Python limited API requires SWIG 4.2 or later")
  endif()

  if(RMF_PY_LIMITED_API MATCHES "^([0-9]+)\\.([0-9]+)$")
    math(EXPR LIMITED_HEX "((${CMAKE_MATCH_1} << 24) + (${CMAKE_MATCH_2} << 16))"
	 OUTPUT_FORMAT HEXADECIMAL)
    add_compile_definitions("Py_LIMITED_API=${LIMITED_HEX}")
  else()
    message(FATAL_ERROR "Cannot parse Python limited API (\"${RMF_PY_LIMITED_API}\") as an X.Y version number")
  endif()
endif()

add_definitions(-DRMF_SWIG_WRAPPER)

set(CMAKE_SWIG_OUTDIR "${PROJECT_BINARY_DIR}")
include_directories(BEFORE "${PROJECT_SOURCE_DIR}/swig")
include_directories(${HDF5_INCLUDE_DIRS})

INCLUDE_DIRECTORIES(${PYTHON_INCLUDE_DIRS})

if(${PYTHON_NUMPY_FOUND})
  include_directories(${PYTHON_NUMPY_INCLUDE_DIR})
endif()

FILE(GLOB rmf_headers "${PROJECT_SOURCE_DIR}/include/RMF/*.h" "${PROJECT_BINARY_DIR}/include/RMF/*.h" "${PROJECT_BINARY_DIR}/include/RMF/decorator/*.h")
FILE(GLOB SWIG_INCLUDES "${PROJECT_SOURCE_DIR}/swig/RMF.*.i")

SET_SOURCE_FILES_PROPERTIES(RMF.i PROPERTIES CPLUSPLUS ON)

# Have SWIG write a depfile of the files it reads, rather than using
# IMPLICIT_DEPENDS. Otherwise, for Makefile generators UseSWIG makes the
# SWIG command output only a timestamp file, with the generated sources and
# Python wrapper (e.g. RMF.py) as mere byproducts. CMake then warns that
# install rules for the wrapper cannot build it, as it is not the unique
# output of a single target. This is ignored by CMake older than 3.20.
set(SWIG_USE_SWIG_DEPENDENCIES ON)


SET(SWIG_MODULE__RMF_EXTRA_DEPS ${rmf_headers} ${SWIG_INCLUDES} RMF-decorators
  )

set(CMAKE_SWIG_OUTDIR ${CMAKE_BINARY_DIR}/lib CACHE INTERNAL "" FORCE)
SET(CMAKE_SWIG_FLAGS "-castmode" "-naturalvar" "-Wextra" "-fvirtual"
  "-DPySwigIterator=RMF_PySwigIterator" "-c++"
  "-DSwigPyIterator=RMF_SwigPyIterator"
  "-DRMFEXPORT")

# Name the target _RMF (rather than RMF, which would clash with the
# top-level RMF target) and drop the "_" prefix UseSWIG adds, so that
# the extension is still called _RMF
SWIG_ADD_LIBRARY(_RMF LANGUAGE python TYPE MODULE SOURCES RMF.i)
set_target_properties(_RMF PROPERTIES PREFIX "")

set_property(TARGET "${SWIG_MODULE__RMF_REAL_NAME}" PROPERTY FOLDER "RMF")
if(APPLE)
  set_target_properties("${SWIG_MODULE__RMF_REAL_NAME}" PROPERTIES LINK_FLAGS "-undefined dynamic_lookup")
endif(APPLE)
set_target_properties("${SWIG_MODULE__RMF_REAL_NAME}" PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/lib")

# Don't link in libpython (that prevents the extension from being used in
# later compatible versions of Python), except on Windows where all DLL
# symbols must be defined
IF(WIN32)
  target_link_libraries(_RMF ${PYTHON_LIBRARIES} RMF-lib)
ELSE(WIN32)
  target_link_libraries(_RMF RMF-lib)
ENDIF(WIN32)

INSTALL(TARGETS ${SWIG_MODULE__RMF_REAL_NAME} DESTINATION ${CMAKE_INSTALL_PYTHONDIR})
INSTALL(FILES "${CMAKE_BINARY_DIR}/lib/RMF.py" DESTINATION ${CMAKE_INSTALL_PYTHONDIR})


if(RMF_DEPRECATED_BACKENDS)
FILE(GLOB hdf5_headers "${PROJECT_SOURCE_DIR}/include/RMF/HDF5/*.h" "${PROJECT_BINARY_DIR}/include/RMF/HDF5/*.h")


SET_SOURCE_FILES_PROPERTIES(RMF_HDF5.i PROPERTIES CPLUSPLUS ON)
SET(SWIG_MODULE__RMF_HDF5_EXTRA_DEPS ${headers}  ${hdf5_headers} ${SWIG_INCLUDES}
  )

set(CMAKE_SWIG_OUTDIR ${CMAKE_BINARY_DIR}/lib CACHE INTERNAL "" FORCE)
SET(CMAKE_SWIG_FLAGS "-castmode" "-naturalvar" "-Wextra" "-fvirtual"
  "-DPySwigIterator=RMF_HDF5_PySwigIterator" "-c++"
  "-DSwigPyIterator=RMF_HDF5_SwigPyIterator"
  "-DRMFEXPORT")

# Name the target _RMF_HDF5 for consistency with _RMF above
SWIG_ADD_LIBRARY(_RMF_HDF5 LANGUAGE python TYPE MODULE SOURCES RMF_HDF5.i)
set_target_properties(_RMF_HDF5 PROPERTIES PREFIX "")

set_property(TARGET "${SWIG_MODULE__RMF_HDF5_REAL_NAME}" PROPERTY FOLDER "RMF")
if(APPLE)
  set_target_properties("${SWIG_MODULE__RMF_HDF5_REAL_NAME}" PROPERTIES LINK_FLAGS "-undefined dynamic_lookup")
endif(APPLE)
set_target_properties("${SWIG_MODULE__RMF_HDF5_REAL_NAME}" PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/lib")

set(RMF_SWIG _RMF CACHE INTERNAL "" FORCE)


INSTALL(FILES "RMF.i" ${SWIG_INCLUDES} DESTINATION "${CMAKE_INSTALL_SWIGDIR}")


# Don't link in libpython (that prevents the extension from being used in
# later compatible versions of Python), except on Windows where all DLL
# symbols must be defined
IF(WIN32)
  target_link_libraries(_RMF_HDF5 ${PYTHON_LIBRARIES} RMF-lib)
ELSE(WIN32)
  target_link_libraries(_RMF_HDF5 RMF-lib)
ENDIF(WIN32)
# Apple linkers complain by default if there are undefined symbols
IF(APPLE)
  SET(CMAKE_SHARED_MODULE_CREATE_CXX_FLAGS
    "${CMAKE_SHARED_MODULE_CREATE_CXX_FLAGS} -undefined dynamic_lookup")
ENDIF(APPLE)

if(NOT "${RMF_PY_LIMITED_API}" STREQUAL "" AND (NOT WIN32 OR CYGWIN))
  set_target_properties(${SWIG_MODULE__RMF_REAL_NAME} PROPERTIES SUFFIX
                        ".abi3.so")
  set_target_properties(${SWIG_MODULE__RMF_HDF5_REAL_NAME} PROPERTIES SUFFIX
                        ".abi3.so")
endif()

INSTALL(TARGETS ${SWIG_MODULE__RMF_HDF5_REAL_NAME} DESTINATION ${CMAKE_INSTALL_PYTHONDIR})
INSTALL(FILES "${CMAKE_BINARY_DIR}/lib/RMF_HDF5.py" DESTINATION ${CMAKE_INSTALL_PYTHONDIR})

set(RMF_SWIG _RMF _RMF_HDF5 CACHE INTERNAL "" FORCE)
INSTALL(FILES "RMF_HDF5.i" DESTINATION "${CMAKE_INSTALL_SWIGDIR}")

endif()
