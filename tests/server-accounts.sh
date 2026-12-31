#!/usr/bin/env bash
# Starts a new, throwaway installation from infrastructure/server with made-up values, and checks that every service
# works with its own database account and cannot do more than it should. Needs Docker; removes everything it made.
#
#   bash tests/server-accounts.sh
set -euo pipefail
cd "$(dirname "$0")/.."
# So that Git Bash on Windows leaves the paths inside containers alone.
export MSYS_NO_PATHCONV=1

work=$(mktemp -d)
home=$PWD
[[ $(uname -s) != MINGW* ]] || { home=$(pwd -W); work=$(cygpath -m "$work"); }
cp infrastructure/server/{setup.sh,env.example} "$work/"
bash "$work/setup.sh" new farm.example.ac.th
mkdir -p "$work/backups"
cat >> "$work/.env" <<SETTINGS
DURISENSE_SMTP_HOST=smtp.invalid
DURISENSE_SMTP_FROM_EMAIL=noreply@farm.example.ac.th
DURISENSE_NETWORK=10.213.77
DURISENSE_BACKUP_DIR=$work/backups
DURISENSE_BACKUP_HOUR=24
COMPOSE_PROFILES=simulator
SETTINGS
# Names of its own, so that it never touches an installation on the same computer.
cat > "$work/test.yml" <<OVERRIDE
services:
  migrate: { image: durisense-accounts-test-api }
  api: { image: durisense-accounts-test-api }
  mqtt-access: { image: durisense-accounts-test-mqtt-access }
  mqtt-ingestor: { image: durisense-accounts-test-mqtt-ingestor }
  simulator: { image: durisense-accounts-test-simulator, environment: { DURISENSE_SIMULATOR_INTERVAL: 5 } }
  mosquitto: { ports: !reset [] }
OVERRIDE
dc() {
  docker compose --project-name durisense-accounts-test --env-file "$work/.env" \
    -f "$home/infrastructure/server/compose.yml" -f "$work/test.yml" "$@"
}
finish() {
  local result=$?
  (( result == 0 )) || { dc ps -a; dc logs --tail 40; } 2>&1 | tail -n 200
  # The files that the backup made belong to root.
  dc run --rm --no-deps --entrypoint sh db-backup -c 'rm -rf /backups/*' > /dev/null 2>&1 < /dev/null || true
  dc --profile simulator --profile restore down --volumes --rmi local > /dev/null 2>&1 || true
  rm -rf "$work"
  (( result == 0 )) && echo "PASSED" || echo "FAILED"
}
trap finish EXIT

login() { sed -n "s/^DURISENSE_DB_$1_LOGIN=//p" "$work/.env"; }
# sql ACCOUNT STATEMENT, as the owner or as a service.
sql() {
  local as=durisense: account=$1
  [[ $account == owner ]] || as=$(login "$account")
  dc exec -T -e PGPASSWORD="${as#*:}" db psql -h "$([[ $account == owner ]] && echo /var/run/postgresql || echo db)" \
    -U "${as%%:*}" -d durisense -v ON_ERROR_STOP=1 -Atc "$2" < /dev/null
}
refused() {
  local said
  if said=$(sql "$1" "$2" 2>&1); then echo "$1 was allowed to: $2"; return 1; fi
  grep -Eq 'permission denied|must be owner' <<< "$said" || { echo "$1: $2: $said"; return 1; }
}
# wait_for SECONDS WHAT COMMAND...
wait_for() {
  local until=$((SECONDS + $1)) what=$2; shift 2
  until "$@" > /dev/null 2>&1; do (( SECONDS < until )) || { echo "gave up waiting for: $what"; return 1; }; sleep 2; done
  echo "ok: $what"
}
counted() { [[ $(sql owner "$1") -gt 0 ]]; }

dc up -d --build api mqtt-access mosquitto mqtt-ingestor simulator
dc up -d --no-deps db-backup

# The API's own account: an owner with a farm.
dc exec -T api python - <<'PYTHON'
import asyncio
from app.db.session import SessionLocal
from app.domains.identity.models import AuditLog, Tenant, User
from app.domains.registry.models import Farm, Plot

async def main():
    async with SessionLocal() as db:
        tenant = Tenant(name="Test")
        db.add_all([tenant, User(email="owner@example.com", full_name="Owner", password_hash="-")])
        await db.flush()
        farm = Farm(tenant_id=tenant.id, name="Test")
        db.add(farm)
        await db.flush()
        db.add(Plot(tenant_id=tenant.id, farm_id=farm.id, name="A", area_rai=1))
        await db.commit()

asyncio.run(main())
PYTHON
wait_for 120 "the simulator made stations" counted "SELECT count(*) FROM devices"
wait_for 120 "the broker lets the station in and the ingestor stores its values" counted "SELECT count(*) FROM sensor_readings"
wait_for 60 "the values are summed up" counted "SELECT count(*) FROM reading_summaries"

connected=$(sql owner "SELECT string_agg(DISTINCT usename::text, ' ' ORDER BY usename::text) FROM pg_stat_activity WHERE client_addr IS NOT NULL")
[[ $connected == "durisense_api durisense_ingestor durisense_mqtt_access durisense_simulator" ]] || { echo "connected: $connected"; exit 1; }
echo "ok: every service is connected with its own account"

dc exec -T db-backup bash /backup.sh now < /dev/null
dc exec -T db-backup bash /backup.sh test < /dev/null
wait_for 60 "the backup reports to the web page" counted "SELECT count(*) FROM backup_status"

sleep 35  # The rounds of the ingestor run every 10 and 30 seconds, and its first watering advice straight away.
if dc logs --no-log-prefix api mqtt-access mqtt-ingestor simulator db-backup db 2>&1 | grep -E "permission denied|must be owner"; then
  echo "a service missed a right"; exit 1
fi
echo "ok: no service missed a right"

refused API "DROP TABLE farms"
refused API "UPDATE audit_logs SET action = 'x'"
refused API "DELETE FROM audit_logs"
refused INGESTOR "SELECT email FROM users"
refused INGESTOR "SELECT secret_hash FROM device_credentials"
refused INGESTOR "DELETE FROM sensor_readings"
refused MQTT_ACCESS "SELECT count(*) FROM sensor_readings"
refused SIMULATOR "SELECT email FROM users"
refused SIMULATOR "INSERT INTO relay_commands (id) VALUES (gen_random_uuid())"
refused BACKUP "DELETE FROM farms"
echo "ok: no service can do more than it should"

# An installation from before the accounts has no logins in .env, and has to keep working.
sed -i '/^DURISENSE_DB_/d' "$work/.env"
dc up -d api mqtt-access mqtt-ingestor simulator
before=$(sql owner "SELECT count(*) FROM sensor_readings")
wait_for 120 "without accounts of their own, the services use the owner's" counted "SELECT count(*) - $before FROM sensor_readings"
