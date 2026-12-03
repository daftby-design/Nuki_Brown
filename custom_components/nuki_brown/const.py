"""Constants for Nuki Brown."""
from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "nuki_brown"
API_URL: Final = "https://api.nuki.io"
VERSION: Final = "1.2.0"
CARD_URL: Final = "/nuki_brown/nuki-brown-card.js"

CONF_LOCK_ID: Final = "lock_id"
CONF_BOOKING_URL: Final = "booking_ical_url"
CONF_AIRBNB_URL: Final = "airbnb_ical_url"
CONF_CHECK_IN: Final = "check_in_time"
CONF_CHECK_OUT: Final = "check_out_time"
CONF_HOURS_AHEAD: Final = "hours_ahead"
CONF_MAX_NIGHTS: Final = "max_nights"
CONF_AUTO_DELETE: Final = "auto_delete"
CONF_AUTO_DELETE_DAYS: Final = "auto_delete_days"
CONF_NOTIFY: Final = "notify_service"

CONF_ALERTS: Final = "door_alerts"
CONF_ALERT_ON: Final = "alert_on"
CONF_ALERT_NOTIFY: Final = "alert_notify_service"
CONF_ALERT_COMBINE: Final = "alert_combine"
CONF_QUIET: Final = "quiet_hours"
CONF_QUIET_START: Final = "quiet_start"
CONF_QUIET_END: Final = "quiet_end"
CONF_QUIET_ALWAYS: Final = "quiet_always_send"
CONF_QUIET_SUMMARY: Final = "quiet_summary"

DEFAULT_CHECK_IN: Final = "15:00:00"
DEFAULT_CHECK_OUT: Final = "11:00:00"
DEFAULT_HOURS_AHEAD: Final = 30
DEFAULT_MAX_NIGHTS: Final = 30
DEFAULT_AUTO_DELETE: Final = True
DEFAULT_AUTO_DELETE_DAYS: Final = 1
DEFAULT_QUIET_START: Final = "00:00:00"
DEFAULT_QUIET_END: Final = "09:00:00"

# Codes this integration creates for Booking.com guests are named "BDC <arrival date>",
# the same as the original script, so existing codes are recognised.
CODE_PREFIX: Final = "BDC "

UPDATE_INTERVAL: Final = timedelta(minutes=5)       # lock state, codes, activity log
BOOKINGS_INTERVAL: Final = timedelta(minutes=15)    # calendars and the create/revoke/clean-up run
ALERT_INTERVAL: Final = timedelta(minutes=1)        # activity log check while door alerts are on
ALERT_COMBINE_WINDOW: Final = timedelta(minutes=1)  # events closer together than this become one alert
ALERT_MAX_AGE: Final = timedelta(minutes=15)        # never alert about older events (e.g. after a restart)

EVENT_CODE_CREATED: Final = f"{DOMAIN}_code_created"
EVENT_CODE_REVOKED: Final = f"{DOMAIN}_code_revoked"
EVENT_DOOR_ALERT: Final = f"{DOMAIN}_door_alert"

SERVICE_CREATE_CODE: Final = "create_code"
SERVICE_DELETE_CODE: Final = "delete_code"
SERVICE_DELETE_EXPIRED: Final = "delete_expired_codes"
SERVICE_CHECK_BOOKINGS: Final = "check_bookings"

ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"
ATTR_NAME: Final = "name"
ATTR_CODE: Final = "code"
ATTR_START: Final = "start"
ATTR_END: Final = "end"
ATTR_BOOKING: Final = "booking_com"

# Nuki smart lock states (state.state)
LOCK_STATE_LOCKED: Final = 1
LOCK_STATE_UNLOCKING: Final = 2
LOCK_STATE_UNLOCKED: Final = 3
LOCK_STATE_LOCKING: Final = 4
LOCK_STATE_UNLATCHED: Final = 5
LOCK_STATE_UNLATCHING: Final = 7
LOCK_STATE_MOTOR_BLOCKED: Final = 254

DOOR_STATES: Final = {2: "closed", 3: "open", 4: "unknown", 5: "calibrating", 16: "uncalibrated",
                      240: "removed", 255: "unknown"}
DOOR_SENSOR_ABSENT: Final = (0, 1)   # unavailable / deactivated

LOG_ACTIONS: Final = {1: "unlocked", 2: "locked", 3: "unlatched", 4: "lock_n_go", 5: "lock_n_go_unlatch",
                      208: "door_warning", 209: "door_warning", 224: "doorbell", 240: "door_opened",
                      241: "door_closed", 242: "door_sensor_jammed", 243: "firmware_update",
                      252: "initialized", 253: "calibrated"}
LOG_TRIGGERS: Final = {0: "app", 1: "manual", 2: "button", 3: "automatic", 4: "web", 5: "app",
                       6: "auto_lock", 7: "accessory", 255: "keypad"}
