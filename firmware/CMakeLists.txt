cmake_minimum_required(VERSION 3.16)

# Which hardware to build for: a folder in boards/. Normally set by flash.sh.
set(BOARD "devkit-esp32" CACHE STRING "Folder name in boards/")
if(NOT EXISTS "${CMAKE_CURRENT_LIST_DIR}/boards/${BOARD}/bsp.c")
    message(FATAL_ERROR "Unknown BOARD '${BOARD}'. See the folders in firmware/boards/.")
endif()
set(SDKCONFIG_DEFAULTS "${CMAKE_CURRENT_LIST_DIR}/sdkconfig.defaults"
                       "${CMAKE_CURRENT_LIST_DIR}/boards/${BOARD}/sdkconfig.defaults")

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(motion-${BOARD})   # boards refuse updates built for a different name
