find_package(PkgConfig)

PKG_CHECK_MODULES(PC_GR_OVERHEAD gnuradio-overhead)

FIND_PATH(
    GR_OVERHEAD_INCLUDE_DIRS
    NAMES gnuradio/overhead/api.h
    HINTS $ENV{OVERHEAD_DIR}/include
        ${PC_OVERHEAD_INCLUDEDIR}
    PATHS ${CMAKE_INSTALL_PREFIX}/include
          /usr/local/include
          /usr/include
)

FIND_LIBRARY(
    GR_OVERHEAD_LIBRARIES
    NAMES gnuradio-overhead
    HINTS $ENV{OVERHEAD_DIR}/lib
        ${PC_OVERHEAD_LIBDIR}
    PATHS ${CMAKE_INSTALL_PREFIX}/lib
          ${CMAKE_INSTALL_PREFIX}/lib64
          /usr/local/lib
          /usr/local/lib64
          /usr/lib
          /usr/lib64
          )

include("${CMAKE_CURRENT_LIST_DIR}/gnuradio-overheadTarget.cmake")

INCLUDE(FindPackageHandleStandardArgs)
FIND_PACKAGE_HANDLE_STANDARD_ARGS(GR_OVERHEAD DEFAULT_MSG GR_OVERHEAD_LIBRARIES GR_OVERHEAD_INCLUDE_DIRS)
MARK_AS_ADVANCED(GR_OVERHEAD_LIBRARIES GR_OVERHEAD_INCLUDE_DIRS)
