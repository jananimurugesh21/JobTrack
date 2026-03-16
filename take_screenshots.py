"""Quick script to capture screenshots for README using Selenium + Chrome"""
import os
import time
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options

SCREENSHOTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'screenshots')
os.makedirs(SCREENSHOTS_DIR, exist_ok=True)

BASE = 'http://127.0.0.1:5000'

PAGES = [
    ('dashboard', '/'),
    ('kanban', '/jobs/'),
    ('tasks', '/tasks/'),
    ('resumes', '/resumes/'),
    ('templates', '/templates/'),
    ('leetcode', '/leetcode/'),
    ('job_search', '/search/'),
    ('integrations', '/platform/'),
    ('job_feed', '/feed/'),
]

options = Options()
options.add_argument('--headless=new')
options.add_argument('--window-size=1400,800')
options.add_argument('--force-dark-mode')

driver = webdriver.Chrome(options=options)

try:
    # Login first
    driver.get(f'{BASE}/login')
    time.sleep(1)
    driver.find_element(By.CSS_SELECTOR, 'input[type="email"]').send_keys('janani@jobtrack.com')
    driver.find_element(By.CSS_SELECTOR, 'input[type="password"]').send_keys('janani123')
    driver.find_element(By.CSS_SELECTOR, 'button[type="submit"]').click()
    time.sleep(2)
    print('Logged in!')

    for name, path in PAGES:
        driver.get(f'{BASE}{path}')
        time.sleep(1.5)
        filepath = os.path.join(SCREENSHOTS_DIR, f'{name}.png')
        driver.save_screenshot(filepath)
        print(f'Saved: {filepath}')

    print(f'\nDone! All {len(PAGES)} screenshots saved to screenshots/ folder.')
finally:
    driver.quit()
