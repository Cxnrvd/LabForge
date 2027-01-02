#!/bin/bash
# Runs the OpenPLC web server and starts the lab's own program (PLC_PROGRAM: boiler, conveyor or substation).
set -euo pipefail

program="${PLC_PROGRAM:-boiler}"
[ -z "${LABFORGE_GATEWAY:-}" ] || ip route replace default via "$LABFORGE_GATEWAY"

cd /workdir/webserver
[ -x "core/openplc-$program" ] || { echo "no program called $program" >&2; exit 1; }
cp "core/openplc-$program" core/openplc
printf '%s.st\n' "$program" > active_program
sqlite3 openplc.db <<SQL
UPDATE Settings SET Value = 'true' WHERE Key = 'Start_run_mode';
UPDATE Settings SET Value = 'disabled' WHERE Key = 'Enip_port';
UPDATE Settings SET Value = 'false' WHERE Key = 'snap7';
DELETE FROM Programs WHERE File = '$program.st';
INSERT INTO Programs (Name, Description, File, Date_upload)
  VALUES ('$program', 'The program this plant runs', '$program.st', strftime('%s', 'now'));
SQL
exec ../.venv/bin/python3 -u webserver.py
