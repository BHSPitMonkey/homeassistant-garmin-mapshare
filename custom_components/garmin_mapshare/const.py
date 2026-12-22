"""Constants for the Garmin MapShare integration."""

from datetime import timedelta

DOMAIN = "garmin_mapshare"

CONF_LINK_NAME = "link_name"
CONF_LINK_PASSWORD = "link_password"
CONF_ASSIGNED_DEVICE_ID = "assigned_device_id"

# Using share.garmin.com seems to work in all regions; explore.garmin.com only worked for US accounts?
BASE_URL = "https://share.garmin.com/Feed/Share/"
WEB_BASE_URL = "https://share.garmin.com/share/"
LOCATE_HOST = "https://share.garmin.com"

LOCATE_PENDING_TIMEOUT = timedelta(days=5)
LOCATE_STORAGE_VERSION = 1

MANUFACTURER = "Garmin"
PRODUCT_NAME = "Garmin MapShare"
DATA_ATTRIBUTION = PRODUCT_NAME

MOCK_LINK_NAME = "#dummy"
