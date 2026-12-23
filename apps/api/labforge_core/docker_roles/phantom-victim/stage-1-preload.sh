#!/bin/sh
# Stage 1 instructor helper. The entrypoint runs this automatically when
# LABFORGE_STAGE>=1; re-running it by hand is how you move a lab onto stage 1
# without a rebuild. See entrypoint.sh for the full stage body.
exec /labforge-entrypoint.sh --replant 1
