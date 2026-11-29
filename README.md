# ToyotaHomeAssistant

Home Assistant integration for Toyota Connected Services Europe (built on
[pytoyoda](https://github.com/pytoyoda/pytoyoda)), focused on a complete trip log.

- Odometer, fuel level, parking location, warnings, notifications, service history.
- Every trip stored with its score (acceleration, braking, constant speed), distance,
  fuel and EV vs. petrol distance; score sensors for today, week, month and year.
- Long-term statistics `toyotahomeassistant:*` (trip score, EV share, distance,
  EV/petrol distance, fuel, driving time, trips) for statistics graph cards.

## Installation

Add this repository to the Marketplace (integration), install, restart, then add
**ToyotaHomeAssistant** and log in with your Toyota account. Credentials and trips
stay in your own Home Assistant. Entity names are Dutch.
