#!/bin/sh
# Container entrypoint: migrate the database, then run the given command.
set -eu
"$(dirname "$0")/migrate.sh"
exec "$@"
