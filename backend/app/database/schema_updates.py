from sqlalchemy import Engine, inspect, text

from app.data_classification import DATA_CLASSIFICATION_VALUES
from app.database.models import (
    Assignment,
    AssignmentDecision,
    AuditLog,
    IncidentDuplicateMatch,
    ReplanHistory,
    User,
)

CLASSIFIED_TABLES = ("incidents", "resources", "ingested_events")
EXTERNAL_SOURCES = ("usgs", "gdacs", "nasa_firms", "nasa_eonet")


def upgrade_database_schema(engine: Engine) -> None:
    """Apply additive, repeatable schema updates without replacing existing tables."""
    allowed_values = ", ".join(f"'{value}'" for value in DATA_CLASSIFICATION_VALUES)
    with engine.begin() as connection:
        User.__table__.create(connection, checkfirst=True)
        AuditLog.__table__.create(connection, checkfirst=True)
        IncidentDuplicateMatch.__table__.create(connection, checkfirst=True)
        Assignment.__table__.create(connection, checkfirst=True)
        AssignmentDecision.__table__.create(connection, checkfirst=True)
        ReplanHistory.__table__.create(connection, checkfirst=True)
        inspector = inspect(connection)
        for table in CLASSIFIED_TABLES:
            if table not in inspector.get_table_names():
                raise RuntimeError(
                    f"Cannot add data classification: required table {table!r} is missing."
                )
            columns = {column["name"] for column in inspector.get_columns(table)}
            if "data_classification" in columns:
                continue
            check = (
                f" CHECK (data_classification IN ({allowed_values}))"
                if engine.dialect.name == "sqlite"
                else ""
            )
            quoted_table = connection.dialect.identifier_preparer.quote(table)
            connection.exec_driver_sql(
                f"ALTER TABLE {quoted_table} ADD COLUMN data_classification "
                f"VARCHAR(20) NOT NULL DEFAULT 'UNKNOWN'{check}"
            )

        source_values = ", ".join(f"'{source}'" for source in EXTERNAL_SOURCES)
        connection.execute(
            text(
                "UPDATE ingested_events "
                "SET data_classification = 'REAL_API' "
                f"WHERE source IN ({source_values}) "
                "AND data_classification = 'UNKNOWN'"
            )
        )
        connection.execute(
            text(
                "UPDATE incidents "
                "SET data_classification = 'REAL_API' "
                "WHERE id IN ("
                "SELECT incident_id FROM ingested_events "
                "WHERE data_classification = 'REAL_API'"
                ") AND data_classification = 'UNKNOWN'"
            )
        )
        connection.execute(
            text(
                "UPDATE incidents "
                "SET data_classification = 'SIMULATED' "
                "WHERE title LIKE 'Demo % report _' "
                "AND description LIKE 'Fictional %' "
                "AND data_classification = 'UNKNOWN'"
            )
        )
        connection.execute(
            text(
                "UPDATE resources "
                "SET data_classification = 'SIMULATED' "
                "WHERE name LIKE 'Demo % Unit __' "
                "AND data_classification = 'UNKNOWN'"
            )
        )
