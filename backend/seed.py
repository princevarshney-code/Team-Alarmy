from sqlalchemy import select

from app.database.connection import create_database_engine, create_session_factory
from app.database.models import Base, Incident, Resource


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
    ("Demo Rescue Unit 01", "rescue_team", 12.0, 24.0, 8, True, "Urban search and rescue"),
    ("Demo Medical Unit 02", "medical_team", 13.1, 25.2, 5, True, "First aid and triage"),
    ("Demo Water Unit 03", "water_tanker", 14.2, 26.4, 1200, True, "Potable water delivery"),
    ("Demo Air Unit 04", "helicopter", 15.3, 27.6, 12, False, "Aerial reconnaissance"),
    ("Demo Shelter Unit 05", "shelter", 16.4, 28.8, 150, True, "Temporary shelter"),
    ("Demo Fire Unit 06", "fire_engine", 17.5, 30.0, 6, True, "Wildfire suppression"),
    ("Demo Transport Unit 07", "bus", 18.6, 31.2, 40, False, "Passenger evacuation"),
    ("Demo Supply Unit 08", "supply_truck", 19.7, 32.4, 80, True, "Food and supply delivery"),
    ("Demo Comms Unit 09", "communications", 20.8, 33.6, 15, True, "Portable radio network"),
    ("Demo Rescue Unit 10", "rescue_team", 21.9, 34.8, 10, False, "Water rescue"),
    ("Demo Medical Unit 11", "medical_team", 23.0, 36.0, 7, True, "Mobile clinic"),
    ("Demo Generator Unit 12", "generator", 24.1, 37.2, 20, True, "Emergency power"),
    ("Demo Earthmoving Unit 13", "earthmover", 25.2, 38.4, 3, False, "Debris clearance"),
    ("Demo Shelter Unit 14", "shelter", 26.3, 39.6, 100, True, "Cold-weather shelter"),
    ("Demo Water Unit 15", "boat", 27.4, 40.8, 12, True, "Floodwater transport"),
]


def seed() -> None:
    engine = create_database_engine()
    Base.metadata.create_all(bind=engine)
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        for data in INCIDENTS:
            title = data[0]
            exists = session.scalar(select(Incident.id).where(Incident.title == title))
            if exists is None:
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
                session.add(
                    Incident(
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
                )
        for data in RESOURCES:
            name = data[0]
            exists = session.scalar(select(Resource.id).where(Resource.name == name))
            if exists is None:
                name, resource_type, latitude, longitude, capacity, availability, capability = data
                session.add(
                    Resource(
                        name=name,
                        resource_type=resource_type,
                        latitude=latitude,
                        longitude=longitude,
                        capacity=capacity,
                        availability=availability,
                        capability=capability,
                    )
                )
        session.commit()
    engine.dispose()
    print("Seed complete: demo records inserted where missing.")


if __name__ == "__main__":
    seed()
