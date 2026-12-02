from sqlalchemy import inspect, text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateIndex

from app.data_classification import DataClassification
from app.database.connection import create_database_engine
from app.database.models import Assignment
from app.database.schema_updates import upgrade_database_schema


def test_assignment_unique_index_is_partial_for_sqlite_and_postgresql():
    index = next(
        index
        for index in Assignment.__table__.indexes
        if index.name == "uq_assignment_committed_resource"
    )
    expected_predicate = "WHERE status IN ('APPROVED', 'ACTIVE')"

    sqlite_ddl = str(CreateIndex(index).compile(dialect=sqlite.dialect()))
    postgresql_ddl = str(CreateIndex(index).compile(dialect=postgresql.dialect()))

    assert "CREATE UNIQUE INDEX" in sqlite_ddl
    assert expected_predicate in sqlite_ddl
    assert "CREATE UNIQUE INDEX" in postgresql_ddl
    assert expected_predicate in postgresql_ddl


def test_classification_migration_is_additive_and_idempotent():
    engine = create_database_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE incidents ("
                "id INTEGER PRIMARY KEY, title VARCHAR(200) NOT NULL, "
                "description TEXT NOT NULL)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE resources (id INTEGER PRIMARY KEY, name VARCHAR(200) NOT NULL)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE ingested_events ("
                "id INTEGER PRIMARY KEY, source VARCHAR(40) NOT NULL, "
                "incident_id INTEGER NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO incidents (id, title, description) VALUES "
                "(1, 'Demo flood report A', 'Fictional riverside water-level alert.'), "
                "(2, 'USGS earthquake', 'External event.'), "
                "(3, 'EONET event', 'External event.'), "
                "(4, 'User incident', 'Manually entered.')"
            )
            connection.exec_driver_sql(
                "INSERT INTO resources (id, name) VALUES "
                "(1, 'Demo Rescue Unit 01'), (2, 'Community rescue unit')"
            )
            connection.exec_driver_sql(
                "INSERT INTO ingested_events (id, source, incident_id) VALUES "
                "(1, 'usgs', 2), (2, 'nasa_eonet', 3)"
            )

        upgrade_database_schema(engine)
        upgrade_database_schema(engine)

        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT COUNT(*) FROM incidents")
            ).scalar_one() == 4
            assert connection.execute(
                text("SELECT COUNT(*) FROM resources")
            ).scalar_one() == 2
            assert connection.execute(
                text("SELECT COUNT(*) FROM ingested_events")
            ).scalar_one() == 2
            assert connection.execute(
                text(
                    "SELECT data_classification FROM incidents "
                    "WHERE id = 1"
                )
            ).scalar_one() == DataClassification.SIMULATED.value
            assert connection.execute(
                text(
                    "SELECT data_classification FROM incidents "
                    "WHERE id = 2"
                )
            ).scalar_one() == DataClassification.REAL_API.value
            assert connection.execute(
                text(
                    "SELECT data_classification FROM incidents "
                    "WHERE id = 3"
                )
            ).scalar_one() == DataClassification.REAL_API.value
            assert connection.execute(
                text(
                    "SELECT data_classification FROM incidents "
                    "WHERE id = 4"
                )
            ).scalar_one() == DataClassification.UNKNOWN.value
            assert connection.execute(
                text("SELECT title, description FROM incidents WHERE id = 4")
            ).one() == ("User incident", "Manually entered.")
            assert connection.execute(
                text(
                    "SELECT data_classification FROM resources "
                    "WHERE id = 1"
                )
            ).scalar_one() == DataClassification.SIMULATED.value
            assert connection.execute(
                text(
                    "SELECT data_classification FROM resources "
                    "WHERE id = 2"
                )
            ).scalar_one() == DataClassification.UNKNOWN.value
            event_classes = connection.execute(
                text(
                    "SELECT data_classification FROM ingested_events "
                    "ORDER BY id"
                )
            ).scalars().all()
            assert event_classes == [
                DataClassification.REAL_API.value,
                DataClassification.REAL_API.value,
            ]
    finally:
        engine.dispose()


def test_simulated_backfill_preserves_existing_non_unknown_classifications():
    engine = create_database_engine("sqlite://")
    classifications = [item.value for item in DataClassification]
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE incidents ("
                "id INTEGER PRIMARY KEY, title VARCHAR(200) NOT NULL, "
                "description TEXT NOT NULL, data_classification VARCHAR(20) NOT NULL)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE resources ("
                "id INTEGER PRIMARY KEY, name VARCHAR(200) NOT NULL, "
                "data_classification VARCHAR(20) NOT NULL)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE ingested_events ("
                "id INTEGER PRIMARY KEY, source VARCHAR(40) NOT NULL, "
                "incident_id INTEGER NOT NULL, data_classification VARCHAR(20) NOT NULL)"
            )
            for record_id, classification in enumerate(classifications, start=1):
                connection.execute(
                    text(
                        "INSERT INTO incidents "
                        "(id, title, description, data_classification) "
                        "VALUES (:id, 'Demo flood report A', "
                        "'Fictional riverside water-level alert.', :classification)"
                    ),
                    {"id": record_id, "classification": classification},
                )
                connection.execute(
                    text(
                        "INSERT INTO resources (id, name, data_classification) "
                        "VALUES (:id, 'Demo Rescue Unit 01', :classification)"
                    ),
                    {"id": record_id, "classification": classification},
                )

        upgrade_database_schema(engine)

        with engine.connect() as connection:
            incident_classes = connection.execute(
                text("SELECT data_classification FROM incidents ORDER BY id")
            ).scalars().all()
            resource_classes = connection.execute(
                text("SELECT data_classification FROM resources ORDER BY id")
            ).scalars().all()
        expected = [
            DataClassification.SIMULATED.value
            if classification == DataClassification.UNKNOWN.value
            else classification
            for classification in classifications
        ]
        assert incident_classes == expected
        assert resource_classes == expected
    finally:
        engine.dispose()


def test_auth_migration_is_additive_and_idempotent():
    engine = create_database_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE incidents (id INTEGER PRIMARY KEY, title VARCHAR(200) NOT NULL, "
                "description TEXT NOT NULL)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE resources (id INTEGER PRIMARY KEY, name VARCHAR(200) NOT NULL)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE ingested_events (id INTEGER PRIMARY KEY, source VARCHAR(40) NOT NULL, "
                "incident_id INTEGER NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO incidents (id, title, description) VALUES "
                "(12, 'Existing incident', 'Must remain unchanged.')"
            )

        upgrade_database_schema(engine)
        upgrade_database_schema(engine)

        with engine.connect() as connection:
            tables = set(inspect(connection).get_table_names())
            assert {
                "users",
                "audit_logs",
                "incident_duplicate_matches",
                "assignments",
                "assignment_decisions",
                "replan_history",
            } <= tables
            assert connection.execute(
                text("SELECT id, title, description FROM incidents")
            ).one() == (12, "Existing incident", "Must remain unchanged.")
    finally:
        engine.dispose()
