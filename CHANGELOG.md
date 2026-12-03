# Changelog

## 1.0.0

First release, ported from the Nuki Brown door-code script and web page.

- Booking.com calendar → one keypad code per stay, created a set number of hours before check-in.
- Airbnb reservations skipped; extended stays get an extra code; cancellations before arrival revoke the code.
- Ended codes deleted automatically; codes with no end date are never touched.
- Lock entity (lock, unlock, open), battery, keypad battery, door, connection, active codes, next arrival and
  last activity sensors.
- Actions: create, delete and tidy up codes, and check bookings now.
- Events and an optional notify action for each new code.
