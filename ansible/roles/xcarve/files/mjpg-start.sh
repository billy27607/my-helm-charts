#!/bin/sh
# Runs in the mjpg-streamer container (host /dev is mounted live): wait for
# the camera's stable link, then stream from the node it points to.
until [ -c "$(readlink -f "$CAMERA_LINK")" ]; do
  echo "Waiting for camera $CAMERA_LINK"
  sleep 5
done
export ENV_CAMERA="$(readlink -f "$CAMERA_LINK")"
echo "Using camera $CAMERA_LINK -> $ENV_CAMERA"
cd /mjpg-streamer/mjpg-streamer-experimental
exec ./docker-start.sh
