# ToyotaHomeAssistant

Home Assistant integration for Toyota Connected Services Europe (built on
[pytoyoda](https://github.com/pytoyoda/pytoyoda)), focused on a complete trip log.

- Odometer, fuel level, parking location, warnings, notifications, service history.
- Every trip stored with its score (acceleration, braking, constant speed), distance,
  fuel and EV vs. petrol distance; score sensors for today, week, month and year.
- Long-term statistics `toyotahomeassistant:*` (trip score, EV share, distance,
  EV/petrol distance, fuel, driving time, trips, refuels) for statistics graph cards.
- Trip counts per day/week/month, refuel log (detected from fuel level jumps),
  next service (time or km, whichever comes first) and an estimate of the hybrid
  battery warranty (extended by each Hybrid Service Check).
- Options: tank capacity and service interval.

## Installation

Add this repository to the Marketplace (integration), install, restart, then add
**ToyotaHomeAssistant** and log in with your Toyota account. Credentials and trips
stay in your own Home Assistant. Entity names are Dutch.
