#!/bin/sh
set -eu
umask 077
LC_ALL=C
export LC_ALL

require_var() {
  var_name="$1"
  eval "var_val=\${$var_name:-}"
  if [ -z "$var_val" ]; then
    printf 'broker: brak zmiennej %s\n' "$var_name" >&2
    exit 2
  fi
}

validate_account() {
  var_name="$1"
  var_val="$2"
  case "$var_val" in
    ''|-*|*[!a-z0-9-]*)
      printf 'broker: niepoprawna nazwa konta %s (dozwolone [a-z0-9-], bez "-" na poczatku)\n' "$var_name" >&2
      exit 2
      ;;
  esac
  if [ "$var_val" = "admin" ]; then
    printf 'broker: nazwa konta %s nie moze byc "admin"\n' "$var_name" >&2
    exit 2
  fi
}

require_var MQTT_ADMIN_PASSWORD
require_var MQTT_PASSWORD
require_var SIM_MQTT_PASSWORD
require_var MQTT_USERNAME
require_var DEVICE_ID

validate_account MQTT_USERNAME "$MQTT_USERNAME"
validate_account DEVICE_ID "$DEVICE_ID"

if [ "$MQTT_USERNAME" = "$DEVICE_ID" ]; then
  printf 'broker: MQTT_USERNAME i DEVICE_ID musza byc rozne\n' >&2
  exit 2
fi

PASSWD_FILE="/run/broker/passwd"
ACL_FILE="/run/broker/acl"

mosquitto_passwd -c -b "$PASSWD_FILE" admin "$MQTT_ADMIN_PASSWORD"
mosquitto_passwd -b "$PASSWD_FILE" "$MQTT_USERNAME" "$MQTT_PASSWORD"
mosquitto_passwd -b "$PASSWD_FILE" "$DEVICE_ID" "$SIM_MQTT_PASSWORD"

cat > "$ACL_FILE" <<EOF
user admin
topic readwrite #

user $MQTT_USERNAME
topic readwrite iot/#

pattern readwrite iot/%u/#
EOF

exec mosquitto -c /mosquitto/config/mosquitto.conf
