# Nuki Brown

Guest door codes for Nuki keypads, run from Home Assistant.

Nuki Brown reads your **Booking.com** calendar and gives each stay its own keypad code, created a set time before
check-in and removed after check-out. It leaves **Airbnb** stays alone, because Nuki's own Airbnb link already handles
those. It also shows your lock's state, battery, door sensor and activity in Home Assistant, and can send you an alert
when the door is locked, unlocked or a wrong code is typed.

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=daftby-design&repository=Nuki_Brown&category=integration)

## What it does

- **One code per Booking.com stay.** A stay is recognised by the nights it covers, so a calendar that shifts a stay's
  start date, a restart or a lost record never creates a second code.
- **Back-to-back guests work.** A check-out day that's also the next guest's check-in day isn't a clash: the first code
  stops at check-out time, the next starts at check-in time.
- **Extended stays** get one extra code that starts exactly when the first ends.
- **Airbnb reservations get no extra code.** Only entries Airbnb labels "Reserved" count. Mirrored Booking.com stays,
  which Airbnb shows as "Not available", still get their code.
- **Cancellations before arrival** remove the code. A code is never removed once the stay has started, and an empty
  calendar is treated as a fetch problem, not as "everything cancelled".
- **Long closures are ignored.** Calendar entries longer than the "longest real stay" setting (30 nights by default)
  get no code.
- **Ended codes are tidied up** a set number of days after they end. Codes with no end date, such as a cleaner's, are
  never touched.
- **Door alerts** (optional): a phone notification when the door is locked or unlocked, with quiet hours, a morning
  summary and events within a minute combined into one message.

## Installation

### HACS (recommended)

1. In HACS, open the menu (⋮) → **Custom repositories**, add `https://github.com/daftby-design/Nuki_Brown` with
   category **Integration**.
2. Search for **Nuki Brown**, download it and restart Home Assistant.

### Manually

Copy `custom_components/nuki_brown` into your Home Assistant `config/custom_components` folder and restart.

## Setup

1. Create an API token at [web.nuki.io](https://web.nuki.io): **Menu → API → Generate API token**.
2. In Home Assistant go to **Settings → Devices & services → Add integration → Nuki Brown** and paste the token.
3. Choose the lock if your account has more than one.
4. Optionally paste your calendar export links:
   - **Booking.com:** extranet → Rates & Availability → Sync calendars → Export calendar.
   - **Airbnb:** Calendar → Availability → Sync calendars → Export calendar.

Everything else can be changed later under the integration's **Configure** button, which has two pages:
**Guest door codes** and **Door alerts**.

### Guest door codes

| Setting | Default | What it does |
| --- | --- | --- |
| Check-in / check-out time | 15:00 / 11:00 | When codes start and stop working. |
| Create codes this many hours before check-in | 30 | 30 hours with a 15:00 check-in means 09:00 the day before. |
| Longest real stay (nights) | 30 | Longer calendar entries are treated as closures. |
| Delete ended codes automatically | On | Removes keypad codes whose end date has passed. |
| Days to wait after a code ends | 1 | How long to keep an ended code before removing it. |
| Send new codes to | (none) | A notify action, e.g. `notify.mobile_app_your_phone`, that gets each new code and the guest message. |

### Door alerts

| Setting | Default | What it does |
| --- | --- | --- |
| Send door alerts | Off | Checks the lock's activity every minute and sends an alert for new events. |
| Send alerts to | (none) | A notify action, e.g. `notify.mobile_app_your_iphone` or `notify.pushover`. |
| Alert me when | Unlocked, locked, wrong code | Also available: opened (unlatched), door opened, door closed. |
| Combine events within a minute | On | An unlock, door open and lock a few seconds apart arrive as one alert, about a minute after the first event. |
| Quiet hours | Off, 00:00 to 09:00 | No alerts between these times. |
| Still send during quiet hours | Wrong code | These still come through at night. |
| Morning summary | On | One message when quiet hours end, listing what happened. |

Wrong-code alerts stand out: the Home Assistant phone app shows them as **time-sensitive**, so they get through Focus
modes on an iPhone, and Pushover sends them at **high priority**. Every alert also fires a `nuki_brown_door_alert` event,
so you can leave "Send alerts to" empty and build your own automation instead. Use the **Send test door alert** button on
the device page to check it works.

The ntfy iPhone app currently has a known problem playing notification sounds, so on an iPhone use the Home Assistant
app or Pushover for alerts.

Codes created for Booking.com guests are named `BDC <arrival date>` on the lock, for example `BDC 20261201`. Codes made
by the earlier Nuki Brown script use the same names, so they're recognised and never duplicated.

## Dashboard card

Nuki Brown comes with a dashboard card that shows the lock, its battery and door, every keypad code and recent
activity, with buttons to lock the door, create, send and remove codes. It's loaded automatically, so there's nothing
extra to install.

Edit a dashboard → **Add card** → search for **Nuki Brown**, or add it in YAML:

```yaml
type: custom:nuki-brown-card
entity: lock.annexe_door                # your Nuki Brown lock
title: The Annexe                       # optional, defaults to the lock's name
image: /local/annexe.jpg                # optional header photo
guide_image: /local/lock_guide.png      # optional door guide picture, shown and shared with guests
show_unlock: false                      # optional, adds an Unlock button
```

Put any photos in your Home Assistant `config/www` folder; `/local/...` points there.

| Part of the card | What it does |
| --- | --- |
| Lock status | Locked or unlocked, door open or closed, battery level and warnings, and **Lock now**. |
| New door code | Guest's name and arrival and leaving days; the code works from your check-in to check-out time. |
| Staying now / Coming up | Guest codes, each with **Copy**, **Send** and **Remove**. **Send** shows the guest message with Share, Copy, Text and Email. |
| Permanent codes | Codes with no end date, such as a cleaner's. Never removed automatically. |
| Ended codes | Folded away until you open them. |
| Activity | The three most recent lock events, with **Show all activity** for the rest, grouped by day. |
| Something not right? | Check bookings now, Sync with lock, Remove all ended codes. |

**Share** can attach the door guide picture on phones that support it; on others, press and hold the picture to save
it.

## Entities

| Entity | Notes |
| --- | --- |
| Lock | Lock, unlock and open (unlatch). |
| Battery | Percentage, on locks that report it. |
| Lock battery / Keypad battery | On when the battery is low. |
| Door / Door sensor state | Only if the lock's door sensor is set up. |
| Active door codes | Number of codes working now. The `codes` attribute lists every keypad code with its status. |
| Next guest code starts | When the next guest's code starts working, with the guest and code as attributes. |
| Last activity | Time of the last lock event, with what happened, who and how (keypad, app, by hand, auto-lock). |
| Last booking check | When the calendars were last read; a `problem` attribute explains anything that went wrong. |
| Connected to Nuki | Whether the lock is online. |
| Check bookings now / Sync with lock / Delete ended codes / Send test door alert | Buttons. |

Door codes in attributes are kept out of Home Assistant's history database.

## Actions

| Action | What it does |
| --- | --- |
| `nuki_brown.create_code` | Creates a code between two times (random unless you give one). Returns the code and a ready-to-send guest message. |
| `nuki_brown.delete_code` | Deletes a code by name. |
| `nuki_brown.delete_expired_codes` | Deletes ended codes, optionally only those ended at least N days ago. |
| `nuki_brown.check_bookings` | Reads the calendars and creates or revokes codes straight away. |

## Events

- `nuki_brown_code_created`: `name`, `friendly_name`, `code`, `start`, `end`, `message`, `booking_com`, `lock_id`
- `nuki_brown_code_revoked`: `name`, `reason`, `lock_id`
- `nuki_brown_door_alert`: `title`, `message`, `urgent` (true for wrong codes), `kinds` (e.g. `["unlocked", "locked"]`), `lock_id`

## Automation examples

Send each new Booking.com code to your phone (or use the "Send new codes to" setting instead):

```yaml
automation:
  - alias: "Text me new guest door codes"
    triggers:
      - trigger: event
        event_type: nuki_brown_code_created
        event_data:
          booking_com: true
    actions:
      - action: notify.mobile_app_your_phone
        data:
          title: "Door code for {{ trigger.event.data.friendly_name }}"
          message: "{{ trigger.event.data.message }}"
```

Create a code for a friend and email them the message:

```yaml
script:
  friend_code:
    sequence:
      - action: nuki_brown.create_code
        data:
          config_entry_id: YOUR_ENTRY_ID
          name: "Sam"
          start: "2026-12-24 12:00:00"
          end: "2026-12-27 12:00:00"
        response_variable: result
      - action: notify.email
        data:
          title: "Your door code"
          message: "{{ result.message }}"
```

Warn when the lock battery is low:

```yaml
automation:
  - alias: "Nuki battery low"
    triggers:
      - trigger: state
        entity_id: binary_sensor.front_door_lock_battery
        to: "on"
    actions:
      - action: notify.mobile_app_your_phone
        data:
          message: "The Nuki lock battery is low. Replace it soon."
```

## How data is updated

The lock's state, codes and activity are read from Nuki Web every 5 minutes. While door alerts are on, the activity log
is also checked every minute (about 60 extra Nuki Web calls an hour, well within Nuki's limits), and a new event
refreshes the lock straight away. The calendars are read, and codes created,
revoked and tidied up, every 15 minutes, or straight away with **Check bookings now**. After you lock or unlock from Home
Assistant, the lock is checked again a few seconds later.

## Known limitations

- **Cloud only.** Nuki Brown uses the Nuki Web API, so the lock must be online (built-in Wi-Fi or a Nuki Bridge). It
  works alongside Home Assistant's built-in Nuki integration, which talks to a Bridge locally.
- **Nuki can be slow to sync.** A new code may take a few minutes to reach the keypad, and to appear in Nuki's list;
  until then it shows as `sending`. Test a new code at the door before a guest arrives.
- **Nuki may not return the digits of codes it didn't create**, for example those from its Airbnb link.
- **Calendars only show dates.** Every stay uses the check-in and check-out times you set.
- **Booking.com labels every entry the same way**, so a short manual block on your calendar looks like a stay and gets
  a code. Blocks longer than the "longest real stay" setting are ignored.

## Development

The booking rules live in `custom_components/nuki_brown/bookings.py` and the alert rules in `alerts.py`; neither has
Home Assistant imports. Run their tests with `pip install pytest && pytest`. GitHub Actions also runs Home Assistant's `hassfest` and the HACS checks on every
push.

## Licence

MIT. Not affiliated with or endorsed by Nuki Home Solutions.
