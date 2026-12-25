set(board_dir "${CMAKE_CURRENT_LIST_DIR}/../boards")
idf_component_register(SRCS "motion_node.c" "device.c" "light_control.c" "thermal_guard.c" "board.c"
                            "settings.c" "schedule.c"
                            "${board_dir}/${BOARD}/bsp.c"
                       INCLUDE_DIRS "." "${board_dir}/common"
                       PRIV_REQUIRES esp_wifi esp_netif esp_event esp_timer nvs_flash lwip app_update mbedtls
                                     esp_app_format esp_driver_gpio esp_driver_tsens esp_adc)
target_compile_definitions(${COMPONENT_LIB} PRIVATE BOARD_NAME="${BOARD}")
