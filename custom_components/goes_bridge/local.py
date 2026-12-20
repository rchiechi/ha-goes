"""Reading the user's own outdoor sensors."""

from __future__ import annotations

from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfPressure,
    UnitOfSpeed,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import (
    PressureConverter,
    SpeedConverter,
    TemperatureConverter,
)

from .const import (
    CONF_APPARENT_TEMPERATURE,
    CONF_DEW_POINT,
    CONF_PRESSURE,
    CONF_TEMPERATURE,
    CONF_WIND_GUST,
    CONF_WIND_SPEED,
    LOCAL_MAX_AGE,
)

_CONVERTERS = {
    CONF_TEMPERATURE: (TemperatureConverter, UnitOfTemperature.FAHRENHEIT),
    CONF_DEW_POINT: (TemperatureConverter, UnitOfTemperature.FAHRENHEIT),
    CONF_APPARENT_TEMPERATURE: (TemperatureConverter, UnitOfTemperature.FAHRENHEIT),
    CONF_PRESSURE: (PressureConverter, UnitOfPressure.INHG),
    CONF_WIND_SPEED: (SpeedConverter, UnitOfSpeed.MILES_PER_HOUR),
    CONF_WIND_GUST: (SpeedConverter, UnitOfSpeed.MILES_PER_HOUR),
}


def local_value(hass: HomeAssistant | None, entity_id: str | None, key: str) -> float | None:
    """Fresh reading of a configured sensor in the service's units (°F, mph, inHg)."""
    if entity_id is None or hass is None:
        return None
    state = hass.states.get(entity_id)
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return None
    if dt_util.utcnow() - state.last_reported > LOCAL_MAX_AGE:
        return None
    try:
        value = float(state.state)
    except ValueError:
        return None
    converter = _CONVERTERS.get(key)
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if converter and unit and unit != converter[1]:
        try:
            value = converter[0].convert(value, unit, converter[1])
        except Exception:  # noqa: BLE001 - an unknown unit: do not guess
            return None
    return value
