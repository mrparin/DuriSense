"""The alert rules that a farm starts with. Its people can switch them off or delete them like any other."""

from uuid import UUID

from app.domains.alerts.models import AlertMetricType, AlertOperator, AlertRule, AlertSeverity
from app.domains.registry.models import Farm

# Stations report every 10 minutes. Two lost reports are no reason to go and look, three are.
SILENT_SECONDS = 30 * 60


def silent_station_rule(farm: Farm, created_by: UUID | None = None) -> AlertRule:
    """Nothing else tells people that a station has stopped. `farm` has been flushed."""
    return AlertRule(
        tenant_id=farm.tenant_id, farm_id=farm.id, name="สถานีขาดการติดต่อ", metric_type=AlertMetricType.OFFLINE_TIMEOUT.value,
        operator=AlertOperator.OFFLINE_TIMEOUT.value, duration_seconds=SILENT_SECONDS, severity=AlertSeverity.WARNING,
        notify_channels=["IN_APP", "EMAIL"], created_by_id=created_by,
    )
