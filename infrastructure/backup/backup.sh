#!/usr/bin/env bash
# Back up the database and the certificate authority of the MQTT broker, and prove that a backup can be restored.
#
#   run            make a backup every day and test the newest one every week (what the db-backup service does)
#   now            make a backup straight away
#   list           show all backups
#   test [NAME]    restore a backup into a throwaway database and compare it with what was backed up
#   restore NAME   fill an empty database and an empty certificate store from a backup (db-restore service)
#   healthy        exit code for the container's health check
set -euo pipefail

BACKUPS=${BACKUPS:-/backups}
CA_FILES=${CA_FILES:-/mqtt/ca}
BACKUP_HOUR=${BACKUP_HOUR:-2}
KEEP_DAYS=7
KEEP_WEEKS=4
CHECK_EVERY=${CHECK_EVERY:-300}
# One setting for name and password, as the other services have it. Without it, PGUSER and PGPASSWORD count.
if [[ -n ${DATABASE_LOGIN:-} ]]; then export PGUSER=${DATABASE_LOGIN%%:*} PGPASSWORD=${DATABASE_LOGIN#*:}; fi
# Who the tables belong to. The account above may be one that can only read them.
DATABASE_OWNER=${DATABASE_OWNER:-${PGUSER:-}}
TEST_DATA=/var/lib/postgresql/data/restore-test
FAILED=/tmp/last-round-failed
ROUND_LOG=/tmp/last-round.log
NAME_PATTERN='20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]_[0-9][0-9][0-9][0-9][0-9][0-9]'

log() { echo "$(date '+%F %T') $*"; }
fail() { log "ERROR: $*" >&2; exit 1; }

backups() { find "$BACKUPS" -mindepth 1 -maxdepth 1 -type d -name "$NAME_PATTERN" -exec basename {} \; | sort -r; }
newest_backup() { backups | sed -n 1p; }

# A backup asked for by hand and the daily round use the same folders.
one_at_a_time() { exec 9> /tmp/backup.lock; flock 9; }

backup_dir() {
  local name=${1:-}
  [[ $name == $NAME_PATTERN ]] || fail "'$name' is not the name of a backup"
  [[ -d $BACKUPS/$name ]] || fail "backup $name does not exist"
  echo "$BACKUPS/$name"
}

# Prints "table|rows" for every table, on the connection given by the PG* variables.
COUNT_ROWS="SELECT format('SELECT %L, count(*) FROM %I.%I', tablename, schemaname, tablename)
FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename \\gexec"

make_backup() {
  local name partial
  # A new installation: mqtt-access has not made it yet. The next round will find it.
  [[ -e $CA_FILES/ca.key ]] || fail "the certificate authority of the MQTT broker is missing"
  name=$(date +%F_%H%M%S)
  partial=$BACKUPS/.partial-$name
  # Left by a backup that failed or was cut off, for example by switching the computer off.
  find "$BACKUPS" -mindepth 1 -maxdepth 1 -type d -name '.partial-*' -exec rm -rf {} +
  mkdir "$partial"
  log "Backing up to $name"

  # The row counts come from the same moment as the dump, although new readings keep arriving.
  DUMP=$partial/database.dump psql --no-psqlrc --quiet --tuples-only --no-align --set ON_ERROR_STOP=1 \
    --output "$partial/rows.txt" <<SQL
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT pg_export_snapshot() AS snapshot \\gset
\\setenv SNAPSHOT :snapshot
\\! pg_dump --format=custom --compress=zstd:3 --no-owner --no-privileges --snapshot="\$SNAPSHOT" --file="\$DUMP"
\\if :SHELL_ERROR
  \\warn 'pg_dump failed'
  SELECT 1/0;
\\endif
$COUNT_ROWS
COMMIT;
SQL
  tar -czf "$partial/mqtt-ca.tar.gz" -C "$CA_FILES" .
  (cd "$partial" && sha256sum database.dump rows.txt mqtt-ca.tar.gz > SHA256SUMS)
  sync
  mv "$partial" "$BACKUPS/$name"  # Only a complete backup ever gets its final name.
  log "Backup $name is complete: $(du -sh "$BACKUPS/$name" | cut -f1), $(row_total "$BACKUPS/$name/rows.txt") rows"
}

row_total() { awk -F'|' '{ total += $2 } END { printf "%d", total }' "$1"; }

# Keep everything of the newest KEEP_DAYS days with a backup, then the newest of each of KEEP_WEEKS older weeks.
remove_old() {
  local name day week last_day= last_week= days=0 weeks=0
  while read -r name; do
    day=${name%%_*}
    if [[ $day != "$last_day" ]]; then
      last_day=$day
      days=$((days + 1))
    fi
    (( days <= KEEP_DAYS )) && continue
    week=$(date -d "$day 00:00" +%G-%V)
    if [[ $week != "$last_week" ]] && (( weeks < KEEP_WEEKS )); then
      last_week=$week
      weeks=$((weeks + 1))
      continue
    fi
    log "Removing old backup $name"
    rm -rf "${BACKUPS:?}/${name:?}"
  done < <(backups)
}

fill_database() {
  local restore=(pg_restore --exit-on-error --no-owner --no-privileges --dbname="$PGDATABASE" "$1/database.dump")
  # Backups from before TimescaleDB do not have it in them.
  if ! pg_restore --list "$1/database.dump" | grep ' EXTENSION - timescaledb ' > /dev/null; then
    "${restore[@]}" --jobs=2
    return
  fi
  # Its background jobs have to wait, and its own tables must come in order, so without --jobs.
  run_sql -c "CREATE EXTENSION IF NOT EXISTS timescaledb" -c "SELECT timescaledb_pre_restore()" &&
    "${restore[@]}" &&
    run_sql -c "SELECT timescaledb_post_restore()"
}

run_sql() { psql --no-psqlrc --quiet --set ON_ERROR_STOP=1 "$@" > /dev/null; }

compare_rows() {
  psql --no-psqlrc --quiet --tuples-only --no-align --set ON_ERROR_STOP=1 <<< "$COUNT_ROWS" | diff "$1/rows.txt" -
}

# Runs in a subshell, so that its settings never reach a command for the real database.
test_backup() (
  dir=$(backup_dir "$1")
  started=$SECONDS
  log "Testing backup $1"
  (cd "$dir" && sha256sum -c -s SHA256SUMS) || fail "backup $1 has changed since it was made"
  tar -tzf "$dir/mqtt-ca.tar.gz" | grep 'ca\.key$' > /dev/null || fail "backup $1 has no certificate authority"

  rm -rf "$TEST_DATA"
  mkdir -p "$TEST_DATA/socket"
  chown -R postgres "$TEST_DATA"
  # The same owner as in the real database: the jobs of TimescaleDB belong to it.
  export PGUSER=$DATABASE_OWNER
  gosu postgres initdb --pgdata="$TEST_DATA/data" --username="$PGUSER" --encoding=UTF8 --locale=C --auth=trust \
    > "$TEST_DATA/initdb.log" 2>&1 || { cat "$TEST_DATA/initdb.log"; fail "could not create the test database"; }
  # Reachable through a file inside this container only.
  export PGHOST=$TEST_DATA/socket PGPORT=5432 PGDATABASE=postgres
  unset PGPASSWORD
  trap 'gosu postgres pg_ctl --pgdata="$TEST_DATA/data" --mode=immediate stop > /dev/null 2>&1 || true; rm -rf "$TEST_DATA"' EXIT
  gosu postgres pg_ctl --pgdata="$TEST_DATA/data" --wait --log="$TEST_DATA/log" --options="-c listen_addresses='' \
    -c unix_socket_directories=$TEST_DATA/socket -c fsync=off -c full_page_writes=off -c wal_level=minimal \
    -c max_wal_senders=0 -c shared_preload_libraries=timescaledb -c timescaledb.telemetry_level=off \
    -c max_locks_per_transaction=256 -c max_wal_size=4GB -c maintenance_work_mem=256MB" start > /dev/null || { cat "$TEST_DATA/log"; fail "could not start the test database"; }
  fill_database "$dir" || fail "backup $1 could not be restored"
  compare_rows "$dir" || fail "backup $1 does not contain all rows"
  log "Backup $1 was restored in full: $(wc -l < "$dir/rows.txt") tables, $(row_total "$dir/rows.txt") rows," \
    "$((SECONDS - started)) s" | tee "$dir/restore-test.txt"
)

restore_backup() {
  local dir tables
  dir=$(backup_dir "$1")
  (cd "$dir" && sha256sum -c -s SHA256SUMS) || fail "backup $1 has changed since it was made"
  tables=$(psql --no-psqlrc --tuples-only --no-align -c "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")
  [[ $tables == 0 ]] || fail "the database already contains $tables tables; restore only into an empty one"
  [[ -z $(ls -A "$CA_FILES") ]] || fail "the certificate store is not empty"
  fill_database "$dir"
  compare_rows "$dir" || fail "not all rows were restored"
  tar -xzf "$dir/mqtt-ca.tar.gz" -C "$CA_FILES"
  # So that the first pages are not slow.
  psql --no-psqlrc --quiet -c ANALYZE
  log "Restored backup $1: $(row_total "$dir/rows.txt") rows"
}

daily_round() {
  local today newest
  today=$(date +%F)
  newest=$(newest_backup)
  if [[ ${newest%%_*} != "$today" ]] && (( 10#$(date +%H) >= BACKUP_HOUR )); then
    make_backup
    remove_old
    newest=$(newest_backup)
  fi
  [[ -n $newest ]] || return 0
  if [[ -z $(find "$BACKUPS" -mindepth 2 -maxdepth 2 -name restore-test.txt -mtime -7) ]]; then
    test_backup "$newest"
  fi
}

# For the web page and the e-mails of the API: `report_status [what went wrong]`.
report_status() {
  local newest tested= name
  newest=$(newest_backup)
  if [[ -n $newest ]]; then
    name=${newest#*_}
    newest=$(date -d "${newest%%_*} ${name:0:2}:${name:2:2}:${name:4:2}" +%s)
  fi
  tested=$(find "$BACKUPS" -mindepth 2 -maxdepth 2 -name restore-test.txt -exec stat -c %Y {} + | sort -rn | sed -n 1p)
  PGCONNECT_TIMEOUT=10 psql --no-psqlrc --quiet --set ON_ERROR_STOP=1 \
    --set newest="$newest" --set tested="$tested" --set error="${1:-}" > /dev/null <<'SQL'
INSERT INTO backup_status AS old (id, checked_at, last_backup_at, last_test_at, failing_since, last_error)
VALUES (
  1, now(), to_timestamp(NULLIF(:'newest', '')::double precision), to_timestamp(NULLIF(:'tested', '')::double precision),
  CASE WHEN :'error' <> '' THEN now() END, NULLIF(:'error', '')
)
ON CONFLICT (id) DO UPDATE SET
  checked_at = excluded.checked_at, last_backup_at = excluded.last_backup_at, last_test_at = excluded.last_test_at,
  failing_since = CASE WHEN excluded.failing_since IS NOT NULL THEN COALESCE(old.failing_since, excluded.failing_since) END,
  last_error = excluded.last_error;
SQL
}

# What went wrong in the last round: the first error, or else the last thing that was said.
round_error() {
  local said
  # make_backup divides by zero on purpose, to stop after a failed pg_dump.
  said=$(grep -iE 'error|failed' "$ROUND_LOG" | grep -v 'division by zero' | sed -n 1p) || said=$(tail -n 1 "$ROUND_LOG")
  said=${said:-no message}
  echo "${said:0:300}"
}

run() {
  local error
  trap 'exit 0' TERM INT
  log "Daily backup after $BACKUP_HOUR:00, kept for $KEEP_DAYS days and $KEEP_WEEKS weeks"
  while true; do
    # A process of its own: inside an "if", bash would go on after a command that fails.
    if bash "$0" round 2>&1 | tee "$ROUND_LOG"; then
      rm -f "$FAILED"
      error=
    else
      touch "$FAILED"
      log "ERROR: this round failed, trying again later" >&2
      error=$(round_error)
    fi
    report_status "$error" || log "The status for the web page could not be saved" >&2
    sleep "$CHECK_EVERY" & wait $!
  done
}

healthy() {
  [[ ! -e $FAILED ]] || { echo "the last round failed"; return 1; }
  local newest
  newest=$(newest_backup)
  [[ -n $newest && ! ${newest%%_*} < $(date -d "@$(($(date +%s) - 2 * 86400))" +%F) ]] || { echo "no recent backup"; return 1; }
}

case ${1:-} in
  run) run ;;
  round) one_at_a_time; daily_round ;;
  now) one_at_a_time; make_backup; remove_old ;;
  list)
    while read -r name; do
      echo "$name  $(du -sh "$BACKUPS/$name" | cut -f1)  $(cat "$BACKUPS/$name/restore-test.txt" 2> /dev/null || echo 'not tested')"
    done < <(backups) ;;
  test) one_at_a_time; test_backup "${2:-$(newest_backup)}" ;;
  restore) restore_backup "${2:-}" ;;
  healthy) healthy ;;
  *) sed -n '2,10p' "$0"; exit 2 ;;
esac
