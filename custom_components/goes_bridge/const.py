"""Constants for the GOES Bridge integration."""

from datetime import timedelta

DOMAIN = "goes_bridge"
DEFAULT_NAME = "Vitality GOES"
DEFAULT_PORT = 8765
SCAN_INTERVAL = timedelta(seconds=60)
API_VERSION = 1

CONF_IMAGES = "images"
CONF_IMAGE_WIDTH = "image_width"
CONF_CORRECT_FORECAST = "correct_forecast"
CONF_NOWCAST_FORECAST = "nowcast_forecast"
DEFAULT_IMAGE_WIDTH = 1024

# Options that point at local sensors which replace the airport observation.
CONF_TEMPERATURE = "temperature_entity"
CONF_HUMIDITY = "humidity_entity"
CONF_DEW_POINT = "dew_point_entity"
CONF_APPARENT_TEMPERATURE = "apparent_temperature_entity"
CONF_PRESSURE = "pressure_entity"
CONF_WIND_SPEED = "wind_speed_entity"
CONF_WIND_GUST = "wind_gust_entity"
CONF_WIND_BEARING = "wind_bearing_entity"
CONF_UV_INDEX = "uv_index_entity"

LOCAL_SENSORS = (
    CONF_TEMPERATURE,
    CONF_HUMIDITY,
    CONF_DEW_POINT,
    CONF_APPARENT_TEMPERATURE,
    CONF_PRESSURE,
    CONF_WIND_SPEED,
    CONF_WIND_GUST,
    CONF_WIND_BEARING,
    CONF_UV_INDEX,
)

# A local reading older than this is ignored; an airport observation older than this is
# not used to correct the forecast.
LOCAL_MAX_AGE = timedelta(minutes=30)
OBSERVATION_MAX_AGE = timedelta(minutes=100)
