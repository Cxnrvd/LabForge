#!/bin/sh
# Starts the camera stream at rtsp://<camera>:8554/live and http://<camera>:8888/live.
set -eu
[ -z "${LABFORGE_GATEWAY:-}" ] || ip route replace default via "$LABFORGE_GATEWAY"
hostname > /tmp/camera-name
exec /mediamtx /mediamtx.yml
