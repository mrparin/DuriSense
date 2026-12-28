#!/bin/sh
# Runs the broker, and makes it reload when mqtt-access has written new accounts, permissions or certificates.
version_file=/mosquitto/access/version

loaded=$(cat "$version_file")
mosquitto -c /mosquitto/config/mosquitto.conf &
broker=$!
trap 'kill -TERM "$broker"' TERM INT

while kill -0 "$broker" 2>/dev/null; do
  current=$(cat "$version_file")
  if [ "$current" != "$loaded" ]; then
    kill -HUP "$broker"
    loaded=$current
  fi
  sleep 1 &
  wait $!
done
wait "$broker"
