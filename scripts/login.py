"""One-time manual login to store the OpenReview 2FA 'remember device' cookie."""

import os
import sys

from dotenv import load_dotenv
from selenium import webdriver
from selenium.webdriver.chrome.options import Options as ChromeOptions

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from ac_conference_helper.config.conference_config import (  # noqa: E402
    get_conference_config,
    get_default_conference,
)

load_dotenv()

conf = sys.argv[1] if len(sys.argv) > 1 else get_default_conference()
options = ChromeOptions()
options.add_argument(
    f"--user-data-dir={os.path.abspath(os.getenv('CHROME_PROFILE_DIR', '.chrome_profile'))}"
)
driver = webdriver.Chrome(options=options)
driver.get(get_conference_config(conf).area_chair_url)
input(
    "Log in in the browser window, enter your 2FA code and tick "
    "'Do not ask for a code on this device for the next 30 days'.\n"
    "Once the Area Chair console shows your papers, press Enter here..."
)
driver.quit()
