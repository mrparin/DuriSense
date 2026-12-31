"""The settings of the database accounts. What the accounts allow is checked by every other test on TimescaleDB."""

import pytest

from app.db.accounts import ALL_TABLES, RIGHTS, logins_from
from app.db.base import Base

PASSWORD = "0123456789abcdef0123456789abcdef"


def test_a_service_without_a_login_keeps_the_account_of_the_owner():
    assert logins_from({}, owner="durisense") == {}
    found = logins_from({"DURISENSE_DB_API_LOGIN": f"durisense_api:{PASSWORD}", "DURISENSE_DB_BACKUP_LOGIN": ""}, owner="durisense")
    assert found == {"api": ("durisense_api", PASSWORD)}


@pytest.mark.parametrize("login", [
    "durisense_api", "durisense_api:short", f"durisense_api:{PASSWORD}@db", f"Robert'; DROP:{PASSWORD}", f"durisense:{PASSWORD}",
])
def test_an_unusable_login_stops_the_start_without_showing_the_password(login):
    with pytest.raises(SystemExit) as stopped:
        logins_from({"DURISENSE_DB_API_LOGIN": login}, owner="durisense")
    assert PASSWORD not in str(stopped.value)


def test_two_services_cannot_share_an_account():
    with pytest.raises(SystemExit):
        logins_from({f"DURISENSE_DB_{service}_LOGIN": f"same:{PASSWORD}" for service in ("API", "BACKUP")}, owner="durisense")


def test_rights_name_tables_and_columns_that_exist():
    for service, rights in RIGHTS.items():
        for target in rights.keys() - {ALL_TABLES}:
            table, _, columns = target.partition(" ")
            for column in filter(None, columns.strip("()").split(", ")):
                assert column in Base.metadata.tables[table].columns, (service, target)
            assert table in Base.metadata.tables, (service, target)
