import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.data_classification import DataClassification
from app.ingestion.config import IngestionSettings
from app.ingestion.sources import EonetAdapter, FirmsAdapter, GdacsAdapter, UsgsAdapter
from app.ingestion.types import NormalizedEvent, SourceBatch, SourceFeedError
from app.database.models import Base, Incident, IngestedEvent
from app.ingestion.service import _safe_failure
from app.main import create_app
from tests.auth_helpers import authenticate_client


def settings(*, enabled=True, firms_map_key=None, eonet_recency_days=30):
    return IngestionSettings(
        enabled=enabled,
        timeout_seconds=2,
        firms_map_key=firms_map_key,
        firms_product="VIIRS_SNPP_NRT",
        intervals={
            "usgs": 3600,
            "gdacs": 3600,
            "nasa_firms": 3600,
            "nasa_eonet": 3600,
        },
        eonet_recency_days=eonet_recency_days,
    )


def event(
    source="usgs",
    source_event_id="us123",
    *,
    disaster_type="earthquake",
    latitude=37.5,
    longitude=-122.5,
    event_time=datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc),
    magnitude=5.1,
    title="Magnitude 5.1 earthquake",
    data_classification=DataClassification.UNKNOWN,
):
    return NormalizedEvent(
        source=source,
        source_event_id=source_event_id,
        source_event_url="https://example.test/event",
        source_updated_at=event_time,
        event_time=event_time,
        title=title,
        description="External source report; values are partly estimated.",
        disaster_type=disaster_type,
        severity=4,
        urgency=4,
        vulnerability=3,
        latitude=latitude,
        longitude=longitude,
        people_affected=1,
        immediate_danger=False,
        source_confidence=None,
        alert_level=None,
        data_classification=data_classification,
        metadata={
            "unknown_fields": ["people_affected"],
            "estimated_fields": ["severity", "urgency", "vulnerability"],
        },
        magnitude=magnitude,
    )


class FakeAdapter:
    def __init__(self, events=None, error=None):
        self.events = events or []
        self.error = error

    async def fetch(self, client, source_settings):
        assert not client.is_closed
        assert source_settings.enabled
        if self.error is not None:
            raise self.error
        return SourceBatch(events=list(self.events), fetched_count=len(self.events))


def test_usgs_adapter_parses_geojson_and_skips_malformed_feature():
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "id": "us123",
                "properties": {
                    "title": "M 5.1 - Example location",
                    "place": "Example location",
                    "mag": 5.1,
                    "time": 1767323040000,
                    "updated": 1767326640000,
                    "url": "https://earthquake.usgs.gov/example",
                    "alert": "orange",
                    "tsunami": 0,
                },
                "geometry": {"type": "Point", "coordinates": [-122.5, 37.5, 10]},
            },
            {"id": "broken", "properties": {}, "geometry": {"coordinates": []}},
        ],
    }

    async def run():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json=payload, request=request)
        )
        async with httpx.AsyncClient(transport=transport) as client:
            return await UsgsAdapter().fetch(client, settings())

    batch = asyncio.run(run())
    assert batch.fetched_count == 2
    assert batch.skipped_count == 1
    assert batch.events[0].latitude == 37.5
    assert batch.events[0].longitude == -122.5
    assert batch.events[0].severity == 4
    assert (
        batch.events[0].data_classification == DataClassification.REAL_API
    )
    assert batch.events[0].metadata["people_affected_note"].startswith("1 is")


def test_gdacs_adapter_parses_namespaced_rss_fields():
    xml = """<?xml version="1.0"?>
    <rss xmlns:gdacs="https://www.gdacs.org"
         xmlns:geo="http://www.w3.org/2003/01/geo/wgs84_pos#">
      <channel><item>
        <title>Red earthquake alert</title>
        <description>Earthquake report</description>
        <link>https://example.test/gdacs/1</link>
        <gdacs:eventtype>EQ</gdacs:eventtype>
        <gdacs:eventid>123</gdacs:eventid>
        <gdacs:episodeid>2</gdacs:episodeid>
        <gdacs:iscurrent>true</gdacs:iscurrent>
        <gdacs:alertlevel>Red</gdacs:alertlevel>
        <gdacs:fromdate>Fri, 02 Jan 2026 03:04:00 GMT</gdacs:fromdate>
        <gdacs:datemodified>Fri, 02 Jan 2026 03:10:00 GMT</gdacs:datemodified>
        <gdacs:severity unit="M" value="5.1">Magnitude 5.1</gdacs:severity>
        <gdacs:population value="123">people in area</gdacs:population>
        <geo:Point><geo:lat>37.5</geo:lat><geo:long>-122.5</geo:long></geo:Point>
      </item></channel>
    </rss>"""

    async def run():
        requests = []

        def respond(request):
            requests.append(request)
            return httpx.Response(
                200,
                content=xml.encode("utf-8"),
                headers={"Content-Type": "application/rss+xml; charset=utf-8"},
                request=request,
            )

        transport = httpx.MockTransport(respond)
        async with httpx.AsyncClient(transport=transport) as client:
            batch = await GdacsAdapter().fetch(client, settings())
        return batch, requests

    batch, requests = asyncio.run(run())
    assert batch.fetched_count == 1
    assert batch.events[0].source_event_id == "EQ:123:2"
    assert batch.events[0].disaster_type == "earthquake"
    assert batch.events[0].people_affected == 123
    assert batch.events[0].immediate_danger is True
    assert batch.events[0].magnitude == 5.1
    assert requests[0].headers["accept"].startswith("application/rss+xml")
    assert requests[0].headers["user-agent"] == "DisasterReliefEngine/1.0"
    assert requests[0].extensions["timeout"]["read"] == 2


def test_gdacs_adapter_parses_atom_feed_with_namespaced_fields():
    xml = """<?xml version="1.0"?>
    <feed xmlns="http://www.w3.org/2005/Atom"
          xmlns:gdacs="https://www.gdacs.org"
          xmlns:georss="http://www.georss.org/georss">
      <entry>
        <id>gdacs:EQ:456</id>
        <title>Orange earthquake alert</title>
        <summary>Earthquake report</summary>
        <link href="https://example.test/gdacs/456" rel="alternate" />
        <published>2026-01-02T03:04:00Z</published>
        <updated>2026-01-02T03:10:00Z</updated>
        <gdacs:eventtype>EQ</gdacs:eventtype>
        <gdacs:eventid>456</gdacs:eventid>
        <gdacs:episodeid>3</gdacs:episodeid>
        <gdacs:alertlevel>Orange</gdacs:alertlevel>
        <georss:point>37.5 -122.5</georss:point>
      </entry>
    </feed>"""

    async def run():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                content=xml.encode("utf-8"),
                headers={"Content-Type": "application/atom+xml"},
                request=request,
            )
        )
        async with httpx.AsyncClient(transport=transport) as client:
            return await GdacsAdapter().fetch(client, settings())

    batch = asyncio.run(run())
    assert batch.fetched_count == 1
    assert batch.events[0].source_event_id == "EQ:456:3"
    assert batch.events[0].source_event_url == "https://example.test/gdacs/456"
    assert batch.events[0].description == "Earthquake report"
    assert batch.events[0].latitude == 37.5
    assert batch.events[0].longitude == -122.5


@pytest.mark.parametrize(
    ("status_code", "content_type", "body", "message"),
    [
        (
            200,
            "text/html",
            "<html><body>login page</body></html>",
            "HTML instead of XML (HTTP 200)",
        ),
        (200, "application/rss+xml", "<rss><channel>", "invalid XML"),
        (429, "text/html", "<html>rate limited</html>", "rate limited"),
        (503, "text/html", "<html>private upstream detail</html>", "HTTP 503"),
    ],
)
def test_gdacs_adapter_reports_invalid_or_error_responses_without_body(
    status_code, content_type, body, message
):
    async def run():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                status_code,
                text=body,
                headers={"Content-Type": content_type},
                request=request,
            )
        )
        async with httpx.AsyncClient(transport=transport) as client:
            return await GdacsAdapter().fetch(client, settings())

    with pytest.raises(SourceFeedError) as error:
        asyncio.run(run())
    assert message.lower() in str(error.value).lower()
    assert "private upstream detail" not in str(error.value)


def test_gdacs_html_error_reports_redirects_and_sanitized_preview():
    async def run():
        def respond(request):
            if request.url.host == "www.gdacs.org":
                return httpx.Response(
                    302,
                    headers={
                        "Location": (
                            "https://feed.example.test/rss.xml"
                            "?token=redirect-secret"
                        )
                    },
                    request=request,
                )
            return httpx.Response(
                200,
                text=(
                    "<html><body>Request Rejected "
                    "api_key=preview-secret "
                    "<script>hidden-preview-secret</script></body></html>"
                ),
                headers={"Content-Type": "text/html; charset=utf-8"},
                request=request,
            )

        transport = httpx.MockTransport(respond)
        async with httpx.AsyncClient(
            transport=transport, follow_redirects=True
        ) as client:
            return await GdacsAdapter().fetch(client, settings())

    with pytest.raises(SourceFeedError) as error:
        asyncio.run(run())
    message = str(error.value)
    assert "content-type text/html" in message
    assert "HTTP 302 www.gdacs.org -> feed.example.test" in message
    assert "Request Rejected" in message
    assert "preview-secret" not in message
    assert "redirect-secret" not in message
    assert "hidden-preview-secret" not in message


def test_gdacs_unfollowed_redirect_reports_target_host_without_query():
    async def run():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                302,
                headers={
                    "Location": (
                        "https://feed.example.test/rss.xml"
                        "?token=redirect-secret"
                    )
                },
                request=request,
            )
        )
        async with httpx.AsyncClient(transport=transport) as client:
            return await GdacsAdapter().fetch(client, settings())

    with pytest.raises(SourceFeedError) as error:
        asyncio.run(run())
    message = str(error.value)
    assert "HTTP 302 www.gdacs.org -> feed.example.test" in message
    assert "redirect-secret" not in message


def test_gdacs_adapter_reports_request_timeout():
    async def run():
        def timeout(request):
            raise httpx.ReadTimeout("timed out", request=request)

        transport = httpx.MockTransport(timeout)
        async with httpx.AsyncClient(transport=transport) as client:
            return await GdacsAdapter().fetch(client, settings())

    with pytest.raises(SourceFeedError, match="GDACS request timed out"):
        asyncio.run(run())


def test_gdacs_adapter_reports_network_errors():
    async def run():
        def fail(request):
            raise httpx.ConnectError("connection failed", request=request)

        transport = httpx.MockTransport(fail)
        async with httpx.AsyncClient(transport=transport) as client:
            return await GdacsAdapter().fetch(client, settings())

    with pytest.raises(SourceFeedError, match="check network access"):
        asyncio.run(run())


def test_eonet_uses_point_or_marked_polygon_centroid_and_skips_unknown_category():
    point = EonetAdapter._normalize(
        {
            "id": "EONET_1",
            "title": "Example wildfire",
            "categories": [{"id": "wildfires", "title": "Wildfires"}],
            "geometry": [
                {
                    "date": "2026-01-02T03:04:00Z",
                    "type": "Point",
                    "coordinates": [-122.5, 37.5],
                }
            ],
        }
    )
    polygon = EonetAdapter._normalize(
        {
            "id": "EONET_2",
            "categories": [{"id": "floods", "title": "Floods"}],
            "geometry": [
                {
                    "date": "2026-01-02T03:04:00Z",
                    "type": "Polygon",
                    "coordinates": [[[-123, 37], [-122, 37], [-122, 38], [-123, 37]]],
                }
            ],
        }
    )
    unsupported = EonetAdapter._normalize(
        {
            "id": "EONET_3",
            "categories": [{"id": "volcanoes", "title": "Volcanoes"}],
            "geometry": [],
        }
    )

    assert point is not None and point.latitude == 37.5 and point.longitude == -122.5
    assert point.data_classification == DataClassification.REAL_API
    assert polygon is not None and polygon.disaster_type == "flood"
    assert polygon.metadata["coordinates_are_estimated"] is True
    assert point.metadata["eonet_event_status"] == "open"
    assert unsupported is None


def test_eonet_fetch_filters_closed_stale_and_undated_events():
    now = datetime.now(timezone.utc)
    recent_date = (now - timedelta(days=2)).isoformat()
    stale_date = (now - timedelta(days=8)).isoformat()
    payload = {
        "events": [
            {
                "id": "open-recent",
                "closed": None,
                "categories": [{"title": "Wildfires"}],
                "geometry": [{
                    "type": "Point",
                    "date": recent_date,
                    "coordinates": [-122.5, 37.5],
                }],
            },
            {
                "id": "closed-recent",
                "closed": now.isoformat(),
                "categories": [{"title": "Wildfires"}],
                "geometry": [{
                    "type": "Point",
                    "date": recent_date,
                    "coordinates": [-122.5, 37.5],
                }],
            },
            {
                "id": "open-stale",
                "closed": None,
                "categories": [{"title": "Wildfires"}],
                "geometry": [{
                    "type": "Point",
                    "date": stale_date,
                    "coordinates": [-122.5, 37.5],
                }],
            },
            {
                "id": "open-undated",
                "closed": None,
                "categories": [{"title": "Wildfires"}],
                "geometry": [{
                    "type": "Point",
                    "date": None,
                    "coordinates": [-122.5, 37.5],
                }],
            },
        ]
    }

    async def fetch():
        requests = []

        def respond(request):
            requests.append(request)
            return httpx.Response(200, json=payload, request=request)

        transport = httpx.MockTransport(respond)
        async with httpx.AsyncClient(transport=transport) as client:
            batch = await EonetAdapter().fetch(
                client, settings(eonet_recency_days=7)
            )
        return batch, requests

    batch, requests = asyncio.run(fetch())

    assert batch.fetched_count == 4
    assert batch.skipped_count == 3
    assert [item.source_event_id for item in batch.events] == ["open-recent"]
    assert batch.events[0].event_time is not None
    assert batch.events[0].metadata["eonet_event_status"] == "open"
    assert requests[0].url.params["status"] == "open"
    assert requests[0].url.params["days"] == "7"
    assert requests[0].url.params["limit"] == "500"


def test_firms_connection_error_diagnostic_does_not_expose_request_url():
    request = httpx.Request(
        "GET",
        "https://firms.example.test/secret-test-key/VIIRS_SNPP_NRT/world/1",
    )
    error = httpx.ConnectError(
        "failed to connect to https://firms.example.test/secret-test-key",
        request=request,
    )

    message = _safe_failure("nasa_firms", error)

    assert "connection failed" in message
    assert "DNS" in message
    assert "secret-test-key" not in message


def test_eonet_recency_setting_is_configurable_and_positive(monkeypatch):
    monkeypatch.setenv("NASA_EONET_RECENCY_DAYS", "12")
    assert IngestionSettings.from_environment().eonet_recency_days == 12

    monkeypatch.setenv("NASA_EONET_RECENCY_DAYS", "0")
    with pytest.raises(ValueError, match="NASA_EONET_RECENCY_DAYS"):
        IngestionSettings.from_environment()


def test_firms_requires_key_and_parses_unconfirmed_hotspot():
    async def missing_key():
        async with httpx.AsyncClient() as client:
            return await FirmsAdapter().fetch(client, settings())

    with pytest.raises(SourceFeedError, match="NASA_FIRMS_MAP_KEY"):
        asyncio.run(missing_key())

    csv_text = (
        "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,"
        "instrument,confidence,version,bright_ti5,frp,daynight\n"
        "37.5,-122.5,330.1,0.42,0.38,2026-01-02,0304,N,VIIRS,high,"
        "2.0NRT,290.5,12.4,D\n"
    )

    async def parse():
        requests = []

        def respond(request):
            requests.append(request)
            return httpx.Response(200, text=csv_text, request=request)

        transport = httpx.MockTransport(respond)
        async with httpx.AsyncClient(transport=transport) as client:
            batch = await FirmsAdapter().fetch(
                client, settings(firms_map_key="test-key")
            )
        return batch, requests

    batch, requests = asyncio.run(parse())
    assert batch.fetched_count == 1
    assert requests[0].method == "GET"
    assert requests[0].url.host == "firms.modaps.eosdis.nasa.gov"
    assert requests[0].url.path == (
        "/api/area/csv/test-key/VIIRS_SNPP_NRT/world/1"
    )
    assert requests[0].extensions["timeout"]["read"] == 2
    hotspot = batch.events[0]
    assert hotspot.disaster_type == "wildfire"
    assert hotspot.metadata["unconfirmed_hotspot"] is True
    assert "not proof of a wildfire" in hotspot.description


def test_firms_map_key_is_encoded_as_a_single_url_path_segment():
    async def parse():
        requests = []

        def respond(request):
            requests.append(request)
            return httpx.Response(
                200,
                text="latitude,longitude,acq_date,acq_time\n",
                request=request,
            )

        transport = httpx.MockTransport(respond)
        async with httpx.AsyncClient(transport=transport) as client:
            await FirmsAdapter().fetch(
                client, settings(firms_map_key="test/key")
            )
        return requests

    requests = asyncio.run(parse())
    assert requests[0].url.raw_path == (
        b"/api/area/csv/test%2Fkey/VIIRS_SNPP_NRT/world/1"
    )


def test_firms_header_only_csv_is_a_valid_zero_row_response():
    csv_header = (
        "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,"
        "instrument,confidence,version,bright_ti5,frp,daynight\n"
    )

    async def parse():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, text=csv_header, request=request)
        )
        async with httpx.AsyncClient(transport=transport) as client:
            return await FirmsAdapter().fetch(
                client, settings(firms_map_key="test-key")
            )

    batch = asyncio.run(parse())
    assert batch.fetched_count == 0
    assert batch.skipped_count == 0
    assert batch.events == []


def test_firms_key_is_loaded_from_project_dotenv_independent_of_cwd(
    monkeypatch, tmp_path
):
    env_file = tmp_path / "backend" / ".env"
    env_file.parent.mkdir()
    env_file.write_text("NASA_FIRMS_MAP_KEY=test-map-key\n", encoding="utf-8")
    monkeypatch.setattr(main, "PROJECT_ENV_FILE", env_file)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NASA_FIRMS_MAP_KEY", raising=False)
    monkeypatch.delenv("NASA_FIRMS_PRODUCT", raising=False)

    application = create_app("sqlite://", enable_ingestion=True)
    ingestion_settings = application.state.ingestion_service.settings

    assert ingestion_settings.source_configured("nasa_firms")
    assert ingestion_settings.firms_product == "VIIRS_SNPP_NRT"
    firms_definition = next(
        definition
        for definition in application.state.ingestion_service.source_definitions()
        if definition["source"] == "nasa_firms"
    )
    assert firms_definition["enabled"] is True
    assert firms_definition["configuration_required"] is None


def test_malformed_usgs_payload_is_reported_without_response_contents():
    async def run():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                200, json={"not_features": []}, request=request
            )
        )
        async with httpx.AsyncClient(transport=transport) as client:
            return await UsgsAdapter().fetch(client, settings())

    with pytest.raises(SourceFeedError, match="feature list"):
        asyncio.run(run())


@pytest.mark.parametrize(
    ("time_delta", "magnitude"),
    [(timedelta(minutes=11), 5.1), (timedelta(minutes=1), 5.5)],
)
def test_cross_source_correlation_does_not_merge_nearby_unrelated_earthquakes(
    time_delta, magnitude
):
    application = create_app("sqlite://", enable_ingestion=False)
    Base.metadata.create_all(bind=application.state.engine)
    service = application.state.ingestion_service
    original = event()
    unrelated = event(
        source="gdacs",
        source_event_id="EQ:unrelated",
        event_time=original.event_time + time_delta,
        magnitude=magnitude,
        latitude=original.latitude,
        longitude=original.longitude,
    )
    with application.state.session_factory() as session:
        incident_data = original.incident_data()
        incident_data.pop("immediate_danger")
        incident = Incident(**incident_data)
        session.add(incident)
        session.flush()
        session.add(
            IngestedEvent(
                source=original.source,
                source_event_id=original.source_event_id,
                incident_id=incident.id,
                event_time=original.event_time,
                magnitude=original.magnitude,
                metadata_json="{}",
                analysis_signature="original",
            )
        )
        session.commit()

        assert service._find_correlated_incident(session, unrelated) is None


def test_ingestion_api_is_idempotent_correlates_precise_cross_source_quakes_and_isolates_errors():
    application = create_app("sqlite://", enable_ingestion=False)
    service = application.state.ingestion_service
    usgs_adapter = FakeAdapter(
        [event(data_classification=DataClassification.REAL_API)]
    )
    eonet_adapter = FakeAdapter()
    service.adapters = {
        "usgs": usgs_adapter,
        "gdacs": FakeAdapter(error=SourceFeedError("GDACS returned invalid RSS XML.")),
        "nasa_firms": FakeAdapter(),
        "nasa_eonet": eonet_adapter,
    }
    analysis_calls = []
    analyze = service._analyze_and_save

    def track_analysis(session, ingested, incident_record, source_event):
        analysis_calls.append(source_event.source_event_id)
        return analyze(session, ingested, incident_record, source_event)

    service._analyze_and_save = track_analysis

    with TestClient(application) as client:
        authenticate_client(client)
        service.settings = settings(enabled=True)
        first = client.post("/ingestion/run")
        assert first.status_code == 200
        first_data = first.json()
        assert first_data["status"] == "partial"
        assert first_data["sources"][0]["incidents_created"] == 1
        assert analysis_calls == ["us123"]
        assert first_data["sources"][1]["status"] == "error"
        assert "stack" not in first.text.lower()
        assert first_data["sources"][2]["status"] == "disabled"

        assert client.get("/ingestion/status").status_code == 200
        source_list = client.get("/ingestion/sources").json()
        firms_status = next(item for item in source_list if item["source"] == "nasa_firms")
        assert firms_status["configured"] is False
        assert firms_status["configuration_required"] == "NASA_FIRMS_MAP_KEY"

        eonet_adapter.events = [
            event(
                source="nasa_eonet",
                source_event_id="EONET_1",
                latitude=37.5001,
                longitude=-122.5001,
                title="Corroborating earthquake report",
                data_classification=DataClassification.REAL_API,
            )
        ]
        second = client.post("/ingestion/run")
        assert second.status_code == 200
        assert second.json()["sources"][0]["duplicates_skipped"] == 1
        assert second.json()["sources"][3]["duplicates_skipped"] == 1
        assert analysis_calls == ["us123"]

        usgs_adapter.events = [
            event(
                title="Updated earthquake source report",
                data_classification=DataClassification.REAL_API,
            )
        ]
        third = client.post("/ingestion/run")
        assert third.status_code == 200
        assert third.json()["sources"][0]["incidents_updated"] == 1
        assert analysis_calls == ["us123", "us123"]

        ingested = client.get("/ingestion/incidents")
        assert ingested.status_code == 200
        result = ingested.json()
        assert result["total"] == 1
        incident_item = result["items"][0]
        assert incident_item["incident"]["title"] == "Updated earthquake source report"
        assert (
            incident_item["data_classification"]
            == DataClassification.REAL_API.value
        )
        assert (
            incident_item["incident"]["data_classification"]
            == DataClassification.REAL_API.value
        )
        assert incident_item["incident"]["people_affected"] is None
        assert incident_item["field_confidence"]["severity"] == "estimated"
        assert incident_item["field_confidence"]["people_affected"] == "unknown"
        assert any(
            "people_affected is unknown" in warning
            for warning in incident_item["confidence_warnings"]
        )
        api_incident = client.get("/api/incidents").json()[0]
        assert api_incident["people_affected"] is None
        assert api_incident["field_confidence"]["people_affected"] == "unknown"
        assert len(result["items"][0]["sources"]) == 2
        first_source = incident_item["sources"][0]
        assert first_source["source"] == "usgs"
        assert (
            first_source["data_classification"]
            == DataClassification.REAL_API.value
        )
        assert first_source["source_event_id"] == "us123"
        assert first_source["source_event_url"] == "https://example.test/event"
        assert first_source["event_time"].startswith("2026-01-02T03:04:00")
        assert first_source["analysis_status"] == "complete"
        eonet_source = next(
            source
            for source in incident_item["sources"]
            if source["source"] == "nasa_eonet"
        )
        assert eonet_source["event_status"] == "historical"
        assert (
            eonet_source["data_classification"]
            == DataClassification.REAL_API.value
        )
        assert any(
            "severity is estimated" in warning
            for warning in first_source["analysis"]["validation"]["warnings"]
        )
        assert all(
            source["analysis"]["dispatch_recommendation"]["dispatch_performed"]
            is False
            for source in result["items"][0]["sources"]
        )
        assert client.get("/ingestion/incidents?offset=0&limit=1").json()["total"] == 1
        filtered = client.get(
            "/ingestion/incidents",
            params={
                "disaster_type": "earthquake",
                "severity": 4,
                "source": "usgs",
                "min_latitude": 37,
                "max_latitude": 38,
                "min_longitude": -123,
                "max_longitude": -122,
            },
        )
        assert filtered.status_code == 200
        assert filtered.json()["total"] == 1
        assert (
            client.get("/ingestion/incidents", params={"min_latitude": 37}).status_code
            == 422
        )


def test_ingestion_scheduler_stops_cleanly_after_startup_poll():
    calls = []

    class CountingAdapter:
        async def fetch(self, client, source_settings):
            assert not client.is_closed
            assert source_settings.enabled
            calls.append(1)
            return SourceBatch(events=[], fetched_count=0)

    async def exercise():
        application = create_app("sqlite://", enable_ingestion=False)
        service = application.state.ingestion_service
        service.settings = settings(enabled=True)
        service.adapters = {
            name: CountingAdapter()
            for name in ("usgs", "gdacs", "nasa_firms", "nasa_eonet")
        }
        Base.metadata.create_all(bind=application.state.engine)
        await service.start()
        await service.start()
        assert service.scheduler_running
        for _ in range(100):
            if len(calls) == 3:
                break
            await asyncio.sleep(0.01)
        await service.stop()
        assert not service.scheduler_running

    asyncio.run(exercise())
    assert len(calls) == 3
