import { MapContainer, Marker, Popup, TileLayer, useMap } from "react-leaflet";
import L from "leaflet";

const normalIncidentIcon = new L.DivIcon({
  className: "map-marker map-marker-incident map-marker-normal",
  html: '<span aria-hidden="true"></span>',
  iconSize: [14, 14],
  iconAnchor: [7, 7],
});
const criticalIncidentIcon = new L.DivIcon({
  className: "map-marker map-marker-incident map-marker-critical",
  html: '<span aria-hidden="true"></span>',
  iconSize: [16, 16],
  iconAnchor: [8, 8],
});
const resourceIcon = new L.DivIcon({
  className: "map-marker map-marker-resource",
  html: '<span aria-hidden="true"></span>',
  iconSize: [12, 12],
  iconAnchor: [6, 6],
});

function FitMarkers({ points }) {
  const map = useMap();
  if (points.length > 0) {
    const bounds = L.latLngBounds(points.map(({ latitude, longitude }) => [latitude, longitude]));
    map.fitBounds(bounds, { padding: [28, 28], maxZoom: 10 });
  }
  return null;
}

export default function OperationsMap({ incidents = [], resources = [], height = 340 }) {
  const points = [
    ...incidents.map((item) => ({ latitude: item.latitude, longitude: item.longitude })),
    ...resources.map((item) => ({ latitude: item.latitude, longitude: item.longitude })),
  ].filter((item) => Number.isFinite(item.latitude) && Number.isFinite(item.longitude));
  const center = points.length ? [points[0].latitude, points[0].longitude] : [20, 0];

  return (
    <div className="map-wrap" style={{ height }}>
      <MapContainer center={center} zoom={2} scrollWheelZoom={false} className="operations-map">
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <FitMarkers points={points} />
        {incidents.filter((item) => Number.isFinite(item.latitude) && Number.isFinite(item.longitude)).map((item) => (
          <Marker
            key={`incident-${item.id}`}
            position={[item.latitude, item.longitude]}
            icon={Number(item.severity) === 5 ? criticalIncidentIcon : normalIncidentIcon}
          >
            <Popup><strong>{item.title}</strong><br />Incident · severity {item.severity ?? "unknown"}<br />{item.disaster_type}</Popup>
          </Marker>
        ))}
        {resources.filter((item) => Number.isFinite(item.latitude) && Number.isFinite(item.longitude)).map((item) => (
          <Marker key={`resource-${item.id}`} position={[item.latitude, item.longitude]} icon={resourceIcon}>
            <Popup>
              <strong>{item.name}</strong><br />
              Resource · {item.resource_type}<br />
              {item.effectiveAvailability === undefined
                ? (item.availability ? "Available" : "Unavailable")
                : item.effectiveAvailability === null
                  ? "Availability unknown"
                  : item.effectiveAvailability ? "Available" : "Unavailable"}
            </Popup>
          </Marker>
        ))}
      </MapContainer>
      <div className="map-legend">
        <span><i className="legend-dot critical-incident-dot" /> Critical incidents</span>
        <span><i className="legend-dot incident-dot" /> Other incidents</span>
        <span><i className="legend-dot resource-dot" /> Resources</span>
      </div>
    </div>
  );
}
