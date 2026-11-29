from sqlalchemy import select

from app.data_classification import DataClassification
from app.agents import estimate_distance_km
from app.database.connection import create_database_engine, create_session_factory
from app.database.models import Base, Resource
from app.database.models import Incident
from seed import INCIDENTS, RESOURCES, seed_incidents, seed_resources


def test_seed_updates_only_known_demo_resource_coordinates():
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    session_factory = create_session_factory(engine)
    demo_name = RESOURCES[0][0]
    with session_factory() as session:
        demo_resource = Resource(
            name=demo_name,
            resource_type="rescue_team",
            latitude=12.0,
            longitude=24.0,
            capacity=8,
            availability=True,
            capability="Urban search and rescue",
        )
        user_resource = Resource(
            name="Community-owned rescue unit",
            resource_type="rescue_team",
            latitude=28.0,
            longitude=79.0,
            capacity=3,
            availability=True,
            capability="Local response",
        )
        session.add_all([demo_resource, user_resource])
        session.flush()

        seed_resources(session)
        seed_incidents(session)
        session.flush()

        updated_demo = session.scalar(select(Resource).where(Resource.name == demo_name))
        untouched_user = session.scalar(
            select(Resource).where(Resource.name == "Community-owned rescue unit")
        )
        assert (updated_demo.latitude, updated_demo.longitude) == (27.796, 78.8337)
        assert updated_demo.data_classification == DataClassification.SIMULATED.value
        assert (untouched_user.latitude, untouched_user.longitude) == (28.0, 79.0)
        assert (
            untouched_user.data_classification == DataClassification.UNKNOWN.value
        )

        for data in RESOURCES:
            _, _, latitude, longitude, _, _, _ = data
            assert estimate_distance_km(27.796, 78.8337, latitude, longitude) < 200
            resource = session.scalar(
                select(Resource).where(Resource.name == data[0])
            )
            assert (
                resource.data_classification == DataClassification.SIMULATED.value
            )

        assert session.query(Incident).count() == len(INCIDENTS)
        assert all(
            incident.data_classification == DataClassification.SIMULATED.value
            for incident in session.scalars(select(Incident)).all()
        )
    engine.dispose()
