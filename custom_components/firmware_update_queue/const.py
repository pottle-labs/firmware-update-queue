"""Constants for Firmware Update Queue."""

DOMAIN = "firmware_update_queue"

STORAGE_KEY = DOMAIN
STORAGE_VERSION = 1

CONF_TIMEOUT = "timeout_minutes"
CONF_DELAY = "delay_seconds"
CONF_FIRMWARE_ONLY = "firmware_only"

DEFAULT_TIMEOUT = 120
DEFAULT_DELAY = 30
DEFAULT_FIRMWARE_ONLY = False

STARTUP_DELAY = 60  # seconds after HA start before touching devices
AVAILABLE_TIMEOUT = 300  # wait for a device to be reachable
START_TIMEOUT = 300  # wait for an install to actually begin
SETTLE_TIMEOUT = 300  # wait for device to reboot and report new version
POLL_INTERVAL = 5
HISTORY_LIMIT = 50

STATUS_IDLE = "idle"
STATUS_PAUSED = "paused"
STATUS_SCHEDULED = "scheduled"
STATUS_UPDATING = "updating"

# Home Assistant's own updates always go to the end of the queue, in this
# order, because they restart Home Assistant or the whole machine.
SYSTEM_UPDATES = {
    "update.home_assistant_supervisor_update": 1,
    "update.home_assistant_core_update": 2,
    "update.home_assistant_operating_system_update": 3,
}
SYSTEM_TITLES = {
    "Home Assistant Supervisor": 1,
    "Home Assistant Core": 2,
    "Home Assistant Operating System": 3,
}
