export function withEffectiveAvailability(resources, availableResources) {
  const availabilityKnown = Array.isArray(availableResources);
  const availableIds = new Set((availableResources || []).map((resource) => resource.id));
  return resources.map((resource) => ({
    ...resource,
    effectiveAvailability: availabilityKnown
      ? availableIds.has(resource.id)
      : null,
  }));
}
