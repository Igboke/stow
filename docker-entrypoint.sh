#!/bin/sh
set -eu

uid="${STOW_UID:-1000}"
gid="${STOW_GID:-1000}"

# Bind-mounted folders may be created by the Docker daemon as root before the
# first start. Fix ownership once, then drop privileges for the app process.
mkdir -p /data /downloads
chown -R "$uid:$gid" /data /downloads

exec su-exec "$uid:$gid" "$@"
