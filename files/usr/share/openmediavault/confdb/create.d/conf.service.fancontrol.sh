#!/bin/sh
#
# Copyright (C) 2026 openmediavault-fancontrol contributors
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

set -e

. /usr/share/openmediavault/scripts/helper-functions

if ! omv_config_exists "/config/services/fancontrol"; then
    omv_config_add_node "/config/services" "fancontrol"
fi

# Add a key to the new configuration node when it is missing. For upgrades
# from the old openmediavault-fanctl plugin, reuse the existing value.
add_key_with_migration() {
    key="$1"
    default="$2"
    if omv_config_exists "/config/services/fancontrol/${key}"; then
        return 0
    fi
    value="${default}"
    if omv_config_exists "/config/services/fanctl/${key}"; then
        value="$(omv_config_get "/config/services/fanctl/${key}")"
    fi
    omv_config_add_key "/config/services/fancontrol" "${key}" "${value}"
}

add_key_with_migration "mode" "auto"
add_key_with_migration "percent" "50"
add_key_with_migration "fan" "auto"
add_key_with_migration "temp_source" "auto"
add_key_with_migration "temp_low" "50"
add_key_with_migration "temp_high" "80"
add_key_with_migration "speed_low" "30"
add_key_with_migration "speed_high" "100"
add_key_with_migration "interval" "5"

exit 0
