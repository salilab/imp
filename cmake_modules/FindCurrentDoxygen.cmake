imp_get_process_exit_code(ElementTree has_element_tree ${CMAKE_BINARY_DIR} COMMAND python -c "import xml.etree.ElementTree")

if(${has_element_tree})
message(STATUS "Python xml.etree not found, docs disabled.")
    set(IMP_DOXYGEN_FOUND False CACHE INTERNAL "")
    set(IMP_DOXYGEN_EXECUTABLE "${DOXYGEN_EXECUTABLE}" CACHE INTERNAL "")
else()
find_package(Doxygen QUIET)
set(needed_doxygen_version "1.18.0")
if(DOXYGEN_FOUND)
  imp_get_process_output("Doxygen version" doxygen_version ${CMAKE_BINARY_DIR} COMMAND ${DOXYGEN_EXECUTABLE} --version)
  if("${doxygen_version}" VERSION_GREATER_EQUAL "${needed_doxygen_version}")
    message(STATUS "Doxygen is ${DOXYGEN_EXECUTABLE}, version ${doxygen_version}")
    set(IMP_DOXYGEN_FOUND True CACHE INTERNAL "")
    set(IMP_DOXYGEN_EXECUTABLE ${DOXYGEN_EXECUTABLE} CACHE INTERNAL "")

    # Some documentation files have names that differ only in case (e.g. those
    # for IMP/atom.h and IMP/atom/Atom.h) so will overwrite each other on a
    # case-insensitive file system
    file(WRITE "${CMAKE_BINARY_DIR}/doc/imp_case_check.tmp" "")
    if(EXISTS "${CMAKE_BINARY_DIR}/doc/IMP_CASE_CHECK.tmp")
      message(WARNING "${CMAKE_BINARY_DIR}/doc is on a case-insensitive file system. If the documentation is built here, some pages will be missing, and graphs will not be shown. To build the documentation, use a build directory on a case-sensitive file system.")
    endif()
    file(REMOVE "${CMAKE_BINARY_DIR}/doc/imp_case_check.tmp")
  else()
    message(STATUS "Doxygen at ${DOXYGEN_EXECUTABLE} is too old. Found ${doxygen_version}, but needed ${needed_doxygen_version} or later")
    set(IMP_DOXYGEN_FOUND False CACHE INTERNAL "")
    set(IMP_DOXYGEN_EXECUTABLE "not-found" CACHE INTERNAL "")
  endif()
else()
  message(STATUS "Doxygen not found")
endif(DOXYGEN_FOUND)

endif(${has_element_tree})
