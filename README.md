# GOES Bridge for Home Assistant

Weather, alerts, receiver health and satellite imagery from your own GOES HRIT ground station,
as native Home Assistant entities.

The data comes off the air: National Weather Service text products and imagery relayed by
GOES-East/West (EMWIN/HRIT), received with [SatDump](https://github.com/SatDump/SatDump). This
integration does not decode anything itself. It talks to **goes-bridge**, a small companion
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

## Development

    uv venv && uv pip install pytest-homeassistant-custom-component
    .venv/bin/python -m pytest
