# GOES Bridge for Home Assistant

Weather, alerts, receiver health and satellite imagery from your own GOES HRIT ground station,
as native Home Assistant entities.

The data comes off the air: National Weather Service text products and imagery relayed by
GOES-East/West (EMWIN/HRIT), received with [SatDump](https://github.com/SatDump/SatDump). This
integration does not decode anything itself. It talks to
[**goes-bridge**](https://github.com/rchiechi/goes-bridge), a small companion
service that runs on the receiving machine next to
[Vitality GOES](https://github.com/JVital2013/vitality-goes) and serves the parsed data as
JSON. You need that service running on your network; the integration only asks for its address.

## What you get

**Weather entity** with daily, twice-daily and hourly forecasts

- Current conditions from the hourly regional weather roundup, or from your own outdoor
  sensors if you select them in the options (temperature, humidity, dew point, feels-like,
  pressure, wind speed, gust, direction, UV index).
- Hourly forecast for about seven days, built from the NWS point forecast matrix: its
  3-hourly values (first ~60 hours) and 6-hourly values (to day 7) are interpolated to every
  hour.
- Twice-daily forecast carrying the zone forecast wording as `detailed_description`.
- Forecast correction: the first hours of the forecast are shifted toward the temperature and
  dew point being measured right now, and the shift fades out over about 12 hours. The amount
  applied is shown as the `temperature_correction` attribute. Can be switched off.

**Rain nowcast** for the next 15 to 90 minutes

- The service follows the echoes on the NWS radar mosaics (one frame every 15 minutes) and
  slides the newest frame forward along their movement.
- *Rain probability next hour* (the 15-minute steps, radar time and echo movement are in its
  attributes), *Rain expected in* (minutes until the chance first reaches 30 %, 0 while it
  rains) and a *Rain expected* binary sensor (rain now, or 30 % or more within the hour).
- *Precipitation type*: rain, mixed or snow, from the wet-bulb temperature of your outdoor
  temperature and humidity sensors (the airport observation if none are set).
- In the hourly forecast, the hours the nowcast covers take their chance of precipitation
  from the radar, and their condition becomes rain or snow when it is likely. Can be switched
  off.

**Sensors**

- Summary (forecast discussion, with the text in the `summary` attribute), zone forecast,
  number of alerts in force, forecast and observation timestamps, and whether each came by
  satellite or from the backfill.
- Receiver: SNR, peak SNR, Viterbi BER, frequency offset, time of the last file received.

**Binary sensors**

- Alert in force (warnings, watches, advisories and special weather statements for your zone
  or county).
- Receiving, Viterbi lock, deframer lock, backfill in use.

**Images**

- One image entity per satellite or radar product you select in the options, showing the
  newest frame.

Long texts (discussion, zone forecast, alert bodies) are kept out of the recorder.

## Install

0. Set up [goes-bridge](https://github.com/rchiechi/goes-bridge) on the machine that runs
   SatDump. Its README describes the whole chain (SatDump, Vitality GOES, the service) and
   what to change for a station in another region.
1. In HACS, add this repository as a custom repository of type *Integration*, then install
   **GOES Bridge** and restart Home Assistant.
2. *Settings → Devices & services → Add integration → GOES Bridge*. Enter the host and port
   of the goes-bridge service (default port 8765) and a name. Entity IDs are derived from the
   name: "Vitality GOES" gives `weather.vitality_goes`.
3. Open the integration's *Configure* dialog to pick local sensors and images.

If you are replacing YAML `rest`/`template` entities with the same names, remove those first
so the entity IDs are free.

## Notes

- Values are reported in the units of the source products (°F, mph, inHg, inches); Home
  Assistant converts them to your unit system.
- The forecast is for the NWS forecast point of your zone, usually an airport. The correction
  above is what ties it to your location.
- The service is polled once a minute over plain HTTP on your LAN.
- The rain nowcast needs goes-bridge 0.2.0 or newer. It tracks rain that moves in; showers
  that form overhead give no warning. With frames 15 minutes apart, arrival times are good to
  about a quarter of an hour, not to the minute. In an eight-day test against a rain gauge the
  30 % rule announced half of the rain onsets in advance, by a median of 26 minutes, with no
  false alarms; a 10 % rule over 90 minutes announced nine of ten with two false alarms.

## Development

    uv venv && uv pip install pytest-homeassistant-custom-component
    .venv/bin/python -m pytest
