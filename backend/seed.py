from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data_classification import DataClassification
from app.database.connection import create_database_engine, create_session_factory
from app.database.models import Base, Incident, Resource
from app.database.schema_updates import upgrade_database_schema


INCIDENTS = [
    ("Demo flood report A", "Fictional riverside water-level alert.", "flood", 5, 5, 4, 12.1, 24.2, 180),
    ("Demo storm report B", "Fictional wind-damage assessment.", "storm", 4, 4, 3, 13.4, 25.8, 92),
    ("Demo landslide report C", "Fictional hillside access disruption.", "landslide", 5, 5, 5, 14.7, 27.3, 64),
    ("Demo wildfire report D", "Fictional remote-area smoke report.", "wildfire", 3, 4, 2, 16.2, 28.1, 37),
    ("Demo heat report E", "Fictional community cooling request.", "heatwave", 3, 3, 5, 17.5, 29.6, 210),
    ("Demo quake report F", "Fictional structural inspection request.", "earthquake", 4, 5, 4, 18.8, 31.0, 115),
    ("Demo flood report G", "Fictional low-lying road obstruction.", "flood", 2, 3, 3, 20.3, 32.4, 48),
    ("Demo storm report H", "Fictional communications outage.", "storm", 3, 4, 2, 21.6, 33.9, 73),
    ("Demo wildfire report I", "Fictional evacuation assistance request.", "wildfire", 5, 5, 4, 23.0, 35.1, 130),
    ("Demo cold report J", "Fictional temporary shelter requirement.", "cold_wave", 2, 2, 5, 24.5, 36.7, 55),
]

RESOURCES = [
    ("Demo Rescue Unit 01", "rescue_team", 27.7960, 78.8337, 8, True, "Urban search and rescue"),
    ("Demo Medical Unit 02", "medical_team", 27.8080, 78.6450, 5, True, "First aid and triage"),
    ("Demo Water Unit 03", "water_tanker", 27.5580, 78.6640, 1200, True, "Potable water delivery"),
    ("Demo Air Unit 04", "helicopter", 27.8970, 78.0880, 12, False, "Aerial reconnaissance"),
    ("Demo Shelter Unit 05", "shelter", 27.1767, 78.0081, 150, True, "Temporary shelter"),
    ("Demo Fire Unit 06", "fire_engine", 27.6056, 78.0538, 6, True, "Wildfire suppression"),
    ("Demo Transport Unit 07", "bus", 27.1591, 78.3957, 40, False, "Passenger evacuation"),
    ("Demo Supply Unit 08", "supply_truck", 27.4924, 77.6737, 80, True, "Food and supply delivery"),
    ("Demo Comms Unit 09", "communications", 28.0337, 79.1205, 15, True, "Portable radio network"),
    ("Demo Rescue Unit 10", "rescue_team", 27.8650, 78.7500, 10, False, "Water rescue"),
    ("Demo Medical Unit 11", "medical_team", 27.2285, 79.0249, 7, True, "Mobile clinic"),
    ("Demo Generator Unit 12", "generator", 27.3907, 79.5800, 20, True, "Emergency power"),
    ("Demo Earthmoving Unit 13", "earthmover", 27.2000, 77.9800, 3, False, "Debris clearance"),
    ("Demo Shelter Unit 14", "shelter", 27.8800, 78.1000, 100, True, "Cold-weather shelter"),
    ("Demo Water Unit 15", "boat", 27.8120, 78.6400, 12, True, "Floodwater transport"),
]


def seed_resources(session: Session) -> None:
    for data in RESOURCES:
        name, resource_type, latitude, longitude, capacity, availability, capability = data
        resource = session.scalar(select(Resource).where(Resource.name == name))
        if resource is None:
            session.add(
                Resource(
                    name=name,
                    resource_type=resource_type,
                    latitude=latitude,
                    longitude=longitude,
                    capacity=capacity,
                    availability=availability,
                    capability=capability,
                    data_classification=DataClassification.SIMULATED.value,
                )
            )
        else:
            resource.latitude = latitude
            resource.longitude = longitude
            resource.data_classification = DataClassification.SIMULATED.value


def seed_incidents(session: Session) -> None:
    for data in INCIDENTS:
        title = data[0]
        incident = session.scalar(select(Incident).where(Incident.title == title))
        if incident is None:
            (
                title,
                description,
                disaster_type,
                severity,
                urgency,
                vulnerability,
                latitude,
                longitude,
                people_affected,
            ) = data
            incident = Incident(
                title=title,
                description=description,
                disaster_type=disaster_type,
                severity=severity,
                urgency=urgency,
                vulnerability=vulnerability,
                latitude=latitude,
                longitude=longitude,
                people_affected=people_affected,
            )
            session.add(incident)
        incident.data_classification = DataClassification.SIMULATED.value


def seed() -> None:
    engine = create_database_engine()
    Base.metadata.create_all(bind=engine)
    upgrade_database_schema(engine)
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        seed_incidents(session)
        seed_resources(session)
        session.commit()
    engine.dispose()
    print("Seed complete: demo records inserted where missing.")


if __name__ == "__main__":
    seed()
