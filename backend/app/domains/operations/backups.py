"""Whether the backups work.

The db-backup service writes what it finds to `backup_status` after every round (infrastructure/backup/backup.sh).
The MQTT ingestor imports this too, so it must not depend on the web layer; the e-mails are in services/backup_watch.py.
"""

from datetime import datetime, timedelta
import enum

from app.domains.operations.models import BackupStatus, now_utc
from app.domains.operations.relay_reports import ensure_utc

STATUS_ROW = 1
# A round that fails is tried again every five minutes. The first one after a power cut may find no database yet.
FAILING_FOR = timedelta(minutes=15)
# The service reports about every five minutes; a round that also tests a backup takes longer.
SILENT_FOR = timedelta(hours=1)
STARTED_AT = now_utc()


class BackupState(str, enum.Enum):
    OK = "OK"
    WAITING = "WAITING"  # not known yet, for example just after the computer was switched on
    FAILING = "FAILING"
    SILENT = "SILENT"


def backup_state(status: BackupStatus | None, now: datetime, running_since: datetime = STARTED_AT) -> BackupState:
    """`running_since`: while the computer was off nothing could report, and that is no fault of the backups."""
    checked_at = status.checked_at if status else None
    if checked_at is None or now - ensure_utc(checked_at) > SILENT_FOR:
        return BackupState.SILENT if now - running_since > SILENT_FOR else BackupState.WAITING
    if status.failing_since and now - ensure_utc(status.failing_since) >= FAILING_FOR:
        return BackupState.FAILING
    return BackupState.OK
