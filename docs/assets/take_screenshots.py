#!/usr/bin/env python3
"""Capture screenshots of all ShopFloor pages using Selenium."""

import time, os
from pathlib import Path
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

BASE = "http://localhost:80"
OUT = Path(__file__).parent / "screenshots"
OUT.mkdir(exist_ok=True)

opts = Options()
opts.add_argument("--headless=new")
opts.add_argument("--no-sandbox")
opts.add_argument("--disable-dev-shm-usage")
opts.add_argument("--window-size=1440,900")
opts.binary_location = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

driver = webdriver.Chrome(options=opts)
wait = WebDriverWait(driver, 10)

PAGES = [
    ("01_dashboard",         "/"),
    ("02_production_lines",  "/production"),
    ("03_machine_detail",    "/production"),          # will navigate to first machine
    ("04_quality_batches",   "/quality"),
    ("05_nonconformance",    "/quality/nonconformances"),
    ("06_oee_dashboard",     "/intelligence/oee"),
    ("07_downtime_analytics","/intelligence/downtime"),
    ("08_incident_list",     "/incidents"),
    ("09_simulator",         "/simulator"),
]

def screenshot(name, url, extra_fn=None):
    driver.get(BASE + url)
    time.sleep(2.5)  # let React render
    if extra_fn:
        extra_fn()
    path = OUT / f"{name}.png"
    driver.save_screenshot(str(path))
    print(f"  saved: {path.name} ({path.stat().st_size // 1024}KB)")

def click_first_machine():
    try:
        rows = driver.find_elements(By.CSS_SELECTOR, "table tbody tr, [class*='row']")
        if rows:
            rows[0].click()
            time.sleep(2)
    except Exception as e:
        print(f"    (could not click machine row: {e})")

print("Taking screenshots...")
screenshot("01_dashboard", "/")
screenshot("02_production_lines", "/production")

# Navigate to first machine detail
driver.get(BASE + "/production")
time.sleep(2)
try:
    link = driver.find_elements(By.CSS_SELECTOR, "a[href*='/production/machines/'], a[href*='/machines/'], tbody tr")
    if link:
        # Try to find a link to a machine
        machine_links = driver.find_elements(By.CSS_SELECTOR, "a[href*='machine']")
        if machine_links:
            href = machine_links[0].get_attribute("href")
            driver.get(href)
        else:
            # Try first table row
            rows = driver.find_elements(By.CSS_SELECTOR, "tbody tr")
            if rows:
                rows[0].click()
        time.sleep(2.5)
except Exception as e:
    print(f"    machine detail nav failed: {e}")
driver.save_screenshot(str(OUT / "03_machine_detail.png"))
print(f"  saved: 03_machine_detail.png")

screenshot("04_quality_batches", "/quality")
screenshot("05_nonconformance", "/quality/nonconformances")
screenshot("06_oee_dashboard", "/intelligence/oee")
screenshot("07_downtime_analytics", "/intelligence/downtime")
screenshot("08_incident_list", "/incidents")
screenshot("09_simulator", "/simulator")

driver.quit()
print("\nDone. Screenshots in:", OUT)
