# Changelog

## 1.1.0

- New dashboard card (`custom:nuki-brown-card`), loaded automatically: lock status and Lock now, codes grouped into
  staying now, coming up, permanent and ended, with copy, send and remove; new code form; activity timeline; check
  bookings, sync and remove ended codes.
- The Last activity sensor now lists the 20 most recent events in a `recent` attribute.
- The Active door codes sensor now includes the check-in and check-out times for the card.

## 1.0.0

First release, ported from the Nuki Brown door-code script and web page.

- Booking.com calendar → one keypad code per stay, created a set number of hours before check-in.
- Airbnb reservations skipped; extended stays get an extra code; cancellations before arrival revoke the code.
- Ended codes deleted automatically; codes with no end date are never touched.
- Lock entity (lock, unlock, open), battery, keypad battery, door, connection, active codes, next arrival and
  last activity sensors.
- Actions: create, delete and tidy up codes, and check bookings now.
- Events and an optional notify action for each new code.
