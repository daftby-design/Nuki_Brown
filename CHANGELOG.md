# Changelog

## 1.2.2

- Dashboard card is easier to read and tap, following Apple's Human Interface Guidelines: status, battery and error text
  now has enough contrast in light and dark mode, headings are no longer in capitals, small text is at least 13px, and
  every button is at least 44px tall.
- The card uses the system font on Apple devices and Home Assistant's own font everywhere else.

## 1.2.1

- Added the Locks & access category to the manifest, which clears the HACS "no categories" warning.
- Releases are now published on GitHub, so HACS shows the version number and offers updates instead of tracking
  commits.
- The dashboard card now reports the same version as the integration.

## 1.2.0

- Door alerts: a notification when the door is locked, unlocked or a wrong code is typed, through any notify action
  (Home Assistant phone app, Pushover, …). The activity log is checked every minute while alerts are on.
- Quiet hours with chosen events still allowed through, and a morning summary of what happened overnight.
- Events within a minute of each other arrive as one alert, e.g. "Door: unlocked, opened, locked at 18:02".
- Wrong-code alerts are time-sensitive in the Home Assistant app and high priority in Pushover.
- New `nuki_brown_door_alert` event and a **Send test door alert** button.
- The **Configure** button now has two pages: Guest door codes and Door alerts.
- Dashboard card: Activity now always shows the three most recent events, with **Show all activity** for the rest.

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
