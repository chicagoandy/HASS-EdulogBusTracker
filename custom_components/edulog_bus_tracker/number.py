"""Slider entities that set each student's geofence radii."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import EdulogConfigEntry
from .const import (
    CONF_DISPLAY_FENCE_RADIUS,
    CONF_POLLING_FENCE_RADIUS,
    DOMAIN,
    FENCE_RADIUS_MAX,
    FENCE_RADIUS_MIN,
    FENCE_RADIUS_STEP,
)
from .coordinator import EdulogCoordinator

_RADIUS_OPTIONS = (
    (CONF_POLLING_FENCE_RADIUS, "mdi:map-marker-radius"),
    (CONF_DISPLAY_FENCE_RADIUS, "mdi:map-marker-radius-outline"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EdulogConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the two radius sliders on each student's device."""
    coordinator = entry.runtime_data
    added_student_ids: set[str] = set()

    def add_new_students() -> None:
        students = {
            tracker["student_id"]: tracker["name"]
            for tracker in coordinator.data.values()
            if tracker["student_id"] not in added_student_ids
        }
        if not students:
            return
        added_student_ids.update(students)
        async_add_entities(
            EdulogFenceRadiusNumber(coordinator, entry, student_id, name, option, icon)
            for student_id, name in students.items()
            for option, icon in _RADIUS_OPTIONS
        )

    entry.async_on_unload(coordinator.async_add_listener(add_new_students))
    add_new_students()


class EdulogFenceRadiusNumber(CoordinatorEntity[EdulogCoordinator], NumberEntity):
    """Set the radius of one of a student's geofences, in miles."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = FENCE_RADIUS_MIN
    _attr_native_max_value = FENCE_RADIUS_MAX
    _attr_native_step = FENCE_RADIUS_STEP
    _attr_native_unit_of_measurement = UnitOfLength.MILES

    def __init__(
        self,
        coordinator: EdulogCoordinator,
        entry: EdulogConfigEntry,
        student_id: str,
        student_name: str,
        option: str,
        icon: str,
    ) -> None:
        super().__init__(coordinator)
        self.student_id = student_id
        self.option = option
        self._attr_icon = icon
        self._attr_translation_key = option
        self._attr_unique_id = f"{entry.entry_id}_{student_id}_{option}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_{student_id}")},
            name=student_name,
            manufacturer="Edulog",
            model="Student bus tracking",
        )

    @property
    def available(self) -> bool:
        """Only report while the student remains approved."""
        return super().available and any(
            tracker["student_id"] == self.student_id
            for tracker in self.coordinator.data.values()
        )

    @property
    def native_value(self) -> float:
        """Return this student's radius, or the account-wide default."""
        return self.coordinator.fence_radius(self.student_id, self.option)

    async def async_set_native_value(self, value: float) -> None:
        """Store the radius and re-evaluate the fences right away."""
        self.coordinator.async_set_fence_radius(self.student_id, self.option, value)
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()
