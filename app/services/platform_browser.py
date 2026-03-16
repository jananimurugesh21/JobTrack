"""
Platform browser automation service using Playwright.
Handles login and authenticated job searching on Naukri and Indeed.
"""
import json
import os
import time
import re
import threading
from datetime import datetime, timedelta
from urllib.parse import quote_plus, urlencode

from bs4 import BeautifulSoup
from curl_cffi import requests as cffi_requests
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout


# Cache for browser sessions to avoid re-login on every request
_session_cache = {}

# Stealth JS to inject into every page to avoid bot detection
_STEALTH_SCRIPT = """
    Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
    window.chrome = { runtime: {}, loadTimes: function(){}, csi: function(){} };
    Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
    Object.defineProperty(navigator, 'languages', {get: () => ['en-US', 'en']});
    Object.defineProperty(navigator, 'platform', {get: () => 'Win32'});
"""


def _find_full_chromium():
    """Find the full Chromium binary (not headless_shell) for stealth."""
    cache_dir = os.path.expanduser('~/.cache/ms-playwright')
    if os.path.isdir(cache_dir):
        for entry in sorted(os.listdir(cache_dir), reverse=True):
            if entry.startswith('chromium-') and 'headless' not in entry:
                candidate = os.path.join(cache_dir, entry, 'chrome-linux64', 'chrome')
                if os.path.isfile(candidate):
                    return candidate
    return None


class PlatformBrowser:
    """Manages Playwright browser sessions for Naukri and Indeed."""

    def __init__(self, platform, email, password, stored_cookies=None):
        self.platform = platform
        self.email = email
        self.password = password
        self.stored_cookies = stored_cookies
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self._logged_in = False

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def start(self):
        self.playwright = sync_playwright().start()
        # Use full Chromium binary to bypass Akamai/bot detection;
        # headless_shell is fingerprinted and blocked by Naukri.
        chrome_path = _find_full_chromium()
        launch_kwargs = dict(
            headless=True,
            args=[
                '--no-sandbox', '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
                '--disable-blink-features=AutomationControlled',
            ],
        )
        if chrome_path:
            launch_kwargs['executable_path'] = chrome_path
        self.browser = self.playwright.chromium.launch(**launch_kwargs)
        self.context = self.browser.new_context(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                       '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
            viewport={'width': 1920, 'height': 1080},
            locale='en-US',
        )
        self.page = self.context.new_page()
        # Inject stealth scripts before any navigation
        self.page.add_init_script(_STEALTH_SCRIPT)

        # Restore cookies if available
        if self.stored_cookies:
            try:
                cookies = json.loads(self.stored_cookies) if isinstance(self.stored_cookies, str) else self.stored_cookies
                self.context.add_cookies(cookies)
            except (json.JSONDecodeError, TypeError):
                pass

    def close(self):
        if self.context:
            try:
                self.context.close()
            except Exception:
                pass
        if self.browser:
            try:
                self.browser.close()
            except Exception:
                pass
        if self.playwright:
            try:
                self.playwright.stop()
            except Exception:
                pass

    def get_cookies_json(self):
        if self.context:
            cookies = self.context.cookies()
            return json.dumps(cookies)
        return None

    def login(self):
        if self.platform == 'naukri':
            return self._login_naukri()
        elif self.platform == 'indeed':
            return self._login_indeed()
        return False, 'Unknown platform'

    def search_jobs(self, keyword, location='', page=1, experience='',
                    max_pages=0):
        """Search for jobs. If max_pages > 1, fetches multiple pages."""
        if self.platform == 'naukri':
            if max_pages > 1:
                return self._search_naukri_all_pages(keyword, location,
                                                     experience, max_pages)
            return self._search_naukri(keyword, location, page, experience)
        elif self.platform == 'indeed':
            return self._search_indeed(keyword, location, page)
        return {'jobs': [], 'total': 0, 'error': 'Unknown platform'}

    def search_jobs_paged(self, keyword, location='', experience='',
                          max_pages=5):
        """Generator: yields (page_num, jobs_list) per page for live streaming."""
        if self.platform == 'naukri':
            yield from self._search_naukri_paged(keyword, location,
                                                  experience, max_pages)
        elif self.platform == 'indeed':
            result = self._search_indeed(keyword, location, 1)
            yield (1, result.get('jobs', []))

    # ── Naukri Login ──────────────────────────────────────────────────

    def _login_naukri(self):
        try:
            self.page.goto('https://www.naukri.com/nlogin/login',
                           wait_until='networkidle', timeout=30000)
            time.sleep(3)

            # Check if already logged in (cookies worked)
            if self._is_naukri_logged_in():
                self._logged_in = True
                return True, 'Already logged in via cookies'

            # Fill login form
            self.page.wait_for_selector('#usernameField', timeout=10000)
            self.page.fill('#usernameField', self.email)
            self.page.fill('#passwordField', self.password)
            time.sleep(1)

            # Click login button
            self.page.click('button[type="submit"]')

            # Wait for auth cookies to appear (Naukri may not redirect)
            for _ in range(16):
                time.sleep(1)
                if self._is_naukri_logged_in():
                    self._logged_in = True
                    return True, 'Login successful'

            # Check for error messages on the page
            error_el = self.page.query_selector('.errMsg, .error-msg, [class*="error"]')
            if error_el:
                error_text = error_el.inner_text().strip()
                if error_text:
                    return False, f'Login failed: {error_text}'

            return False, 'Login failed. Check your credentials or try again later. CAPTCHA may be required.'

        except PlaywrightTimeout:
            return False, 'Naukri login timed out. Please try again.'
        except Exception as e:
            return False, f'Naukri login error: {str(e)}'

    def _is_naukri_logged_in(self):
        try:
            cookies = self.context.cookies('https://www.naukri.com')
            cookie_names = [c['name'] for c in cookies]
            # Check for auth cookies
            if 'nauk_at' in cookie_names or 'NKWAP' in cookie_names:
                return True
            # Try navigating to profile to check
            self.page.goto('https://www.naukri.com/mnjuser/profile', wait_until='domcontentloaded', timeout=10000)
            return 'nlogin' not in self.page.url
        except Exception:
            return False

    def _search_naukri(self, keyword, location='', page=1, experience=''):
        try:
            # Build search URL using Naukri's slug-based pagination format
            keyword_slug = re.sub(r'[^a-z0-9]+', '-', keyword.lower().strip()).strip('-')
            url = f'https://www.naukri.com/{keyword_slug}-jobs'
            if location:
                loc_slug = re.sub(r'[^a-z0-9]+', '-', location.lower().strip()).strip('-')
                url += f'-in-{loc_slug}'
            # Naukri uses slug-suffix for pagination: -2, -3, etc.
            if page > 1:
                url += f'-{page}'

            # Build query params — always include experience for filter to persist
            params = {'nignbevent_src': 'jobsearchDeskGNB'}
            if experience == 'fresher':
                params['experience'] = '0'
            elif experience == '0-1':
                params['experience'] = '1'
            url += '?' + urlencode(params)

            self.page.goto(url, wait_until='domcontentloaded', timeout=20000)
            time.sleep(5)  # Let JS render fully

            # Extract jobs from page
            jobs = []

            # Try __NEXT_DATA__ first (works on some Naukri page versions)
            next_data = self.page.evaluate("""() => {
                const el = document.getElementById('__NEXT_DATA__');
                return el ? el.textContent : null;
            }""")

            if next_data:
                jobs = self._parse_naukri_next_data(next_data)

            # Primary: extract from visible DOM (most reliable with full Chromium)
            if not jobs:
                jobs = self._parse_naukri_dom()

            total = len(jobs)

            # Try to get total count from page
            count_text = self.page.evaluate("""() => {
                const el = document.querySelector('.search-head span, [class*="count"]');
                return el ? el.textContent : '';
            }""")
            if count_text:
                match = re.search(r'[\d,]+', count_text)
                if match:
                    total = int(match.group().replace(',', ''))

            return {'jobs': jobs, 'total': total, 'error': None}

        except Exception as e:
            return {'jobs': [], 'total': 0, 'error': f'Naukri search error: {str(e)}'}

    def _search_naukri_all_pages(self, keyword, location='', experience='',
                                  max_pages=5):
        """Fetch multiple pages from Naukri and combine results.
        max_pages=0 means unlimited (fetch all available pages).
        """
        all_jobs = []
        total = 0
        effective_max = max_pages if max_pages > 0 else 999
        for pg in range(1, effective_max + 1):
            result = self._search_naukri(keyword, location, pg, experience)
            page_jobs = result.get('jobs', [])
            if not page_jobs:
                break
            all_jobs.extend(page_jobs)
            if pg == 1:
                total = result.get('total', 0)
            # Stop if we've likely fetched everything
            if len(all_jobs) >= total or len(page_jobs) < 10:
                break
            time.sleep(2)  # Polite delay between pages
        return {'jobs': all_jobs, 'total': total or len(all_jobs), 'error': None}

    def _search_naukri_paged(self, keyword, location='', experience='',
                              max_pages=5):
        """Generator: yields (page_num, jobs_list) for each page.
        max_pages=0 means unlimited (fetch all available pages).
        """
        total = 0
        fetched = 0
        effective_max = max_pages if max_pages > 0 else 999
        for pg in range(1, effective_max + 1):
            result = self._search_naukri(keyword, location, pg, experience)
            page_jobs = result.get('jobs', [])
            if not page_jobs:
                break
            if pg == 1:
                total = result.get('total', 0)
            fetched += len(page_jobs)
            yield (pg, page_jobs)
            if fetched >= total or len(page_jobs) < 10:
                break
            time.sleep(2)

    def _parse_naukri_next_data(self, data_str):
        jobs = []
        try:
            data = json.loads(data_str)
            props = data.get('props', {}).get('pageProps', {})
            job_list = (props.get('initialState', {}).get('searchResult', {}).get('jobDetails', [])
                       or props.get('jobDetails', []))

            for item in job_list:
                if not isinstance(item, dict):
                    continue
                title = item.get('title', '')
                if not title:
                    continue

                company = item.get('companyName', 'Unknown Company')
                job_url = item.get('jdURL', '')
                if job_url and not job_url.startswith('http'):
                    job_url = 'https://www.naukri.com' + job_url

                loc, salary, exp = '', '', ''
                for ph in item.get('placeholders', []):
                    if isinstance(ph, dict):
                        ph_type = ph.get('type', '')
                        ph_label = ph.get('label', '')
                        if ph_type == 'location':
                            loc = ph_label
                        elif ph_type == 'salary':
                            salary = ph_label
                        elif ph_type == 'experience':
                            exp = ph_label

                tags_str = item.get('tagsAndSkills', '')
                tags = [t.strip() for t in tags_str.split(',') if t.strip()][:5] if isinstance(tags_str, str) else []
                posted = item.get('footerPlaceholderLabel', '') or item.get('createdDate', '')

                jobs.append({
                    'title': title, 'company': company, 'location': loc,
                    'salary': salary, 'experience': exp, 'url': job_url,
                    'tags': tags, 'posted': posted, 'source': 'naukri',
                })
        except (json.JSONDecodeError, TypeError, KeyError):
            pass
        return jobs

    def _parse_naukri_dom(self):
        jobs = []
        seen = set()  # Deduplicate DOM entries (Naukri renders each job twice)
        try:
            cards = self.page.query_selector_all(
                '.cust-job-tuple, .srp-jobtuple-wrapper, [data-job-id]'
            )
            for card in cards:
                title_el = card.query_selector(
                    'a.title, .title a, a[class*="title"], [class*="jobTitle"] a'
                )
                title = title_el.inner_text().strip() if title_el else ''
                if not title:
                    continue

                job_url = ''
                if title_el:
                    href = title_el.get_attribute('href')
                    if href:
                        job_url = href if href.startswith('http') else 'https://www.naukri.com' + href

                company_el = card.query_selector(
                    '.comp-name, a[class*="comp-name"], .subTitle a, [class*="companyName"]'
                )
                company = company_el.inner_text().strip() if company_el else 'Unknown Company'

                # Skip DOM duplicates
                dedup_key = (title, company)
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)

                loc_el = card.query_selector(
                    '.locWdth, .loc, .location, span[class*="loc"], [class*="location"]'
                )
                loc = loc_el.inner_text().strip() if loc_el else ''

                exp_el = card.query_selector(
                    '.expwdth, .exp, .experience, span[class*="exp"], [class*="experience"]'
                )
                exp = exp_el.inner_text().strip() if exp_el else ''

                sal_el = card.query_selector(
                    '.salwdth, .sal, .salary, span[class*="sal"], [class*="salary"]'
                )
                salary = sal_el.inner_text().strip() if sal_el else ''

                tag_els = card.query_selector_all('.tag-li, .chip, [class*="tags"] li')
                tags = [t.inner_text().strip() for t in tag_els[:5]]

                posted_el = card.query_selector(
                    '.job-post-day, [class*="postDate"], .fw500'
                )
                posted = posted_el.inner_text().strip() if posted_el else ''

                jobs.append({
                    'title': title, 'company': company, 'location': loc,
                    'salary': salary, 'experience': exp, 'url': job_url,
                    'tags': tags, 'posted': posted, 'source': 'naukri',
                })
        except Exception:
            pass
        return jobs

    # ── Indeed Login ──────────────────────────────────────────────────

    def _login_indeed(self):
        """Standard login — tries cookies first, then email+code flow won't work
        here because it needs user interaction. Use indeed_send_code /
        indeed_enter_code for interactive login."""
        try:
            self.page.goto('https://secure.indeed.com/auth',
                           wait_until='domcontentloaded', timeout=30000)
            time.sleep(2)

            # Check if already logged in via cookies
            if self._is_indeed_logged_in():
                self._logged_in = True
                return True, 'Already logged in via cookies'

            return False, 'Indeed requires verification code. Please connect via Settings.'

        except PlaywrightTimeout:
            return False, 'Indeed login timed out.'
        except Exception as e:
            return False, f'Indeed login error: {str(e)}'

    def indeed_send_code(self):
        """Step 1: Navigate to Indeed login, enter email, trigger code send.
        Returns (success, message)."""
        try:
            self.page.goto('https://secure.indeed.com/auth',
                           wait_until='domcontentloaded', timeout=30000)
            time.sleep(3)

            # Check if already logged in
            if self._is_indeed_logged_in():
                self._logged_in = True
                return True, 'Already logged in via cookies'

            # Enter email — Indeed uses dynamic IDs like ifl-InputFormField-:passport-ssr-xxx:
            email_input = self.page.query_selector(
                'input[type="email"], input[name="__email"], '
                'input[autocomplete="email"], input[id^="ifl-InputFormField"]'
            )
            if not email_input:
                return False, 'Could not find email input on Indeed login page.'

            email_input.fill(self.email)
            time.sleep(1)

            # Click the "Continue" button (not Google/Apple buttons)
            # Indeed has 3 submit buttons — Google, Apple, and the email Continue
            submit_btn = self.page.query_selector(
                'button.dd-privacy-allow[type="submit"], '
                'button[type="submit"]:last-of-type'
            )
            if submit_btn:
                submit_btn.click()
                time.sleep(5)

            # Indeed may show Google sign-in or code option.
            # Look for "Sign in with a code instead" link and click it.
            code_link = self.page.query_selector(
                'a:has-text("code"), button:has-text("code")'
            )
            if code_link:
                code_link.click()
                time.sleep(5)

            # Check if the passcode input appeared
            code_input = self.page.query_selector(
                '#passcode-input, input[name="passcode"], '
                'input[inputmode="numeric"], input[name="otp"], '
                'input[name="code"], input[name="verificationCode"]'
            )
            if code_input:
                return True, 'Verification code sent to your email. Check your inbox.'

            # Fallback: check page text for clues
            page_text = self.page.evaluate(
                '() => document.body.innerText.substring(0, 500)')
            if 'code' in page_text.lower() and 'sent' in page_text.lower():
                return True, 'Verification code sent to your email. Check your inbox.'

            return False, f'Could not trigger code send. Page: {page_text[:200]}'

        except PlaywrightTimeout:
            return False, 'Indeed login timed out.'
        except Exception as e:
            return False, f'Indeed error: {str(e)}'

    def indeed_enter_code(self, code):
        """Step 2: Enter the verification code and complete login.
        Returns (success, message)."""
        try:
            # Find the passcode input
            code_input = self.page.query_selector(
                '#passcode-input, input[name="passcode"], '
                'input[inputmode="numeric"], input[name="otp"], '
                'input[name="code"], input[name="verificationCode"]'
            )
            if not code_input:
                return False, 'Could not find code input field.'

            code_input.fill(code.strip())
            time.sleep(1)

            # Click "Sign in" button
            submit_btn = self.page.query_selector(
                'button[type="submit"], button:has-text("Sign in")'
            )
            if submit_btn:
                submit_btn.click()
                time.sleep(6)

            # Check if login succeeded
            if self._is_indeed_logged_in():
                self._logged_in = True
                return True, 'Login successful'

            # Check for error
            error_el = self.page.query_selector('[class*="error"], [role="alert"]')
            if error_el:
                error_text = error_el.inner_text().strip()
                if error_text:
                    return False, f'Code verification failed: {error_text}'

            # Try checking again after a bit more time
            time.sleep(3)
            if self._is_indeed_logged_in():
                self._logged_in = True
                return True, 'Login successful'

            return False, 'Code verification failed. Please try again.'

        except Exception as e:
            return False, f'Indeed verify error: {str(e)}'

    def _is_indeed_logged_in(self):
        try:
            cookies = self.context.cookies('https://indeed.com')
            cookie_names = [c['name'] for c in cookies]
            # INDEED_CSRF_TOKEN is the real auth cookie; CTK is set for all visitors
            if 'INDEED_CSRF_TOKEN' in cookie_names:
                return True
            # Also check for session auth cookies
            auth_cookies = {'indeed_rcc', 'LC', 'PW'}
            if auth_cookies & set(cookie_names):
                return True
        except Exception:
            pass
        return False

    def _search_indeed(self, keyword, location='', page=1):
        try:
            params = {'q': keyword, 'start': (page - 1) * 10}
            if location:
                params['l'] = location

            url = f'https://in.indeed.com/jobs?{urlencode(params)}'
            self.page.goto(url, wait_until='domcontentloaded', timeout=20000)
            time.sleep(3)

            jobs = []

            # Try mosaic-data script
            mosaic = self.page.evaluate('''() => {
                try {
                    const data = window.mosaic && window.mosaic.providerData &&
                                 window.mosaic.providerData["mosaic-provider-jobcards"];
                    return data ? JSON.stringify(data) : null;
                } catch(e) { return null; }
            }''')

            if mosaic:
                jobs = self._parse_indeed_mosaic(mosaic)

            # Fallback: parse from DOM
            if not jobs:
                jobs = self._parse_indeed_dom()

            total = len(jobs)
            count_text = self.page.evaluate('''() => {
                const el = document.querySelector('.jobsearch-JobCountAndSortPane-jobCount, #searchCountPages');
                return el ? el.textContent : '';
            }''')
            if count_text:
                match = re.search(r'[\d,]+', count_text)
                if match:
                    total = int(match.group().replace(',', ''))

            return {'jobs': jobs, 'total': total, 'error': None}

        except Exception as e:
            return {'jobs': [], 'total': 0, 'error': f'Indeed search error: {str(e)}'}

    def _parse_indeed_mosaic(self, data_str):
        jobs = []
        try:
            data = json.loads(data_str)
            results = data.get('metaData', {}).get('mosaicProviderJobCardsModel', {}).get('results', [])
            for item in results:
                title = item.get('title', '')
                company = item.get('company', 'Unknown Company')
                loc = item.get('formattedLocation', '') or item.get('jobLocationCity', '')

                salary = ''
                extracted_salary = item.get('extractedSalary')
                if extracted_salary:
                    min_sal = extracted_salary.get('min', '')
                    max_sal = extracted_salary.get('max', '')
                    sal_type = extracted_salary.get('type', '')
                    if min_sal and max_sal:
                        salary = f'{min_sal} - {max_sal} {sal_type}'

                job_key = item.get('jobkey', '')
                job_url = f'https://in.indeed.com/viewjob?jk={job_key}' if job_key else ''
                posted = item.get('formattedRelativeTime', '')

                jobs.append({
                    'title': title, 'company': company, 'location': loc,
                    'salary': salary, 'experience': '', 'url': job_url,
                    'tags': [], 'posted': posted, 'source': 'indeed',
                })
        except (json.JSONDecodeError, TypeError, KeyError):
            pass
        return jobs

    def _parse_indeed_dom(self):
        jobs = []
        try:
            cards = self.page.query_selector_all('div.job_seen_beacon, .jobsearch-ResultsList > li, .resultContent')
            for card in cards:
                title_el = card.query_selector('h2.jobTitle a, h2.jobTitle span[title], [class*="jobTitle"] a')
                title = title_el.inner_text().strip() if title_el else ''
                if not title:
                    continue

                company_el = card.query_selector('[data-testid="company-name"], .companyName')
                company = company_el.inner_text().strip() if company_el else 'Unknown Company'

                loc_el = card.query_selector('[data-testid="text-location"], .companyLocation')
                loc = loc_el.inner_text().strip() if loc_el else ''

                sal_el = card.query_selector('.salary-snippet-container, [class*="salary"]')
                salary = sal_el.inner_text().strip() if sal_el else ''

                job_url = ''
                link_el = card.query_selector('h2.jobTitle a, [class*="jobTitle"] a')
                if link_el:
                    href = link_el.get_attribute('href')
                    if href:
                        job_url = href if href.startswith('http') else 'https://in.indeed.com' + href

                posted_el = card.query_selector('.date, [data-testid="myJobsStateDate"]')
                posted = posted_el.inner_text().strip() if posted_el else ''

                jobs.append({
                    'title': title, 'company': company, 'location': loc,
                    'salary': salary, 'experience': '', 'url': job_url,
                    'tags': [], 'posted': posted, 'source': 'indeed',
                })
        except Exception:
            pass
        return jobs


class IndeedLoginSession:
    """Runs the entire Indeed login flow in a single dedicated thread.

    Playwright objects are bound to the thread that created them.
    Flask serves each request on a different thread, so we can't store a
    PlatformBrowser from send-code and reuse it in verify-code.

    This class creates its own persistent daemon thread.  The two-step flow
    communicates through threading Events:
      1. start_send_code() — launches browser, enters email, triggers code send
      2. submit_code(code) — passes the code to the thread, which enters it
    """

    def __init__(self, email, stored_cookies=None):
        self.email = email
        self.stored_cookies = stored_cookies

        # Step 1 results
        self._send_result = None       # (success, message)
        self._send_done = threading.Event()

        # Step 2 inputs / results
        self._code = None
        self._code_ready = threading.Event()
        self._verify_result = None     # (success, message)
        self._verify_done = threading.Event()

        # Cookies to return on success
        self.cookies_json = None

        self._thread = threading.Thread(target=self._run, daemon=True)

    def start_send_code(self):
        """Start the background thread (step 1).  Blocks until code is sent."""
        self._thread.start()
        self._send_done.wait(timeout=60)
        return self._send_result or (False, 'Timed out waiting for code send.')

    def submit_code(self, code, timeout=60):
        """Provide the verification code (step 2).  Blocks until verified."""
        self._code = code
        self._code_ready.set()
        self._verify_done.wait(timeout=timeout)
        return self._verify_result or (False, 'Timed out waiting for verification.')

    def cancel(self):
        """Signal the thread to stop waiting and clean up."""
        self._code_ready.set()  # unblock if waiting for code

    # ── internal thread target ───────────────────────────────────────

    def _run(self):
        browser = PlatformBrowser('indeed', self.email, '',
                                  stored_cookies=self.stored_cookies)
        try:
            browser.start()

            # ── Step 1: send code ──
            success, msg = browser.indeed_send_code()
            self._send_result = (success, msg)

            if success and 'Already logged in' in msg:
                self.cookies_json = browser.get_cookies_json()
                self._send_done.set()
                return

            self._send_done.set()

            if not success:
                return

            # ── Wait for code from verify-code route ──
            got_code = self._code_ready.wait(timeout=300)  # 5 min max
            if not got_code or not self._code:
                self._verify_result = (False, 'No verification code received.')
                self._verify_done.set()
                return

            # ── Step 2: enter code ──
            success, msg = browser.indeed_enter_code(self._code)
            if success:
                self.cookies_json = browser.get_cookies_json()
            self._verify_result = (success, msg)
            self._verify_done.set()

        except Exception as e:
            if not self._send_done.is_set():
                self._send_result = (False, f'Error: {e}')
                self._send_done.set()
            if not self._verify_done.is_set():
                self._verify_result = (False, f'Error: {e}')
                self._verify_done.set()
        finally:
            try:
                browser.close()
            except Exception:
                pass


def _search_indeed_http(keyword, location='', page=1, cookies_json=None,
                        experience=''):
    """Search Indeed using curl_cffi + cookies (bypasses Cloudflare via TLS impersonation).
    Returns dict with 'jobs', 'total', 'error' keys.
    """
    # Build cookies dict
    cookies_dict = {}
    if cookies_json:
        try:
            cookies = json.loads(cookies_json) if isinstance(cookies_json, str) else cookies_json
            for c in cookies:
                if isinstance(c, dict) and c.get('name') and c.get('value'):
                    cookies_dict[c['name']] = c['value']
        except (json.JSONDecodeError, TypeError, KeyError):
            pass

    params = {'q': keyword, 'start': (page - 1) * 10}
    if location:
        params['l'] = location
    if experience == 'fresher':
        params['sc'] = '0kf:attr(FCGTU);'  # Indeed "Entry Level / Fresher" filter
    elif experience == '0-1':
        params['sc'] = '0kf:attr(FCGTU);'  # Same filter — 0-1 is fresher-level on Indeed

    try:
        session = cffi_requests.Session(impersonate="chrome131")
        resp = session.get(
            'https://in.indeed.com/jobs', params=params,
            cookies=cookies_dict, timeout=15,
        )
        if resp.status_code == 403:
            return {'jobs': [], 'total': 0,
                    'error': 'Indeed blocked this request (403). '
                             'Cookies may be expired — re-export from browser.'}
        resp.raise_for_status()
    except Exception as e:
        return {'jobs': [], 'total': 0, 'error': f'Indeed HTTP error: {e}'}

    jobs = []
    soup = BeautifulSoup(resp.text, 'html.parser')

    # Try extracting from embedded JSON (mosaic data in script tags)
    for script in soup.find_all('script', type='application/json'):
        try:
            data = json.loads(script.string or '')
            # Look for job results in various JSON structures
            results = None
            if isinstance(data, dict):
                # mosaic provider format
                results = (data.get('metaData', {})
                           .get('mosaicProviderJobCardsModel', {})
                           .get('results', None))
                # alternate: props.pageProps
                if not results:
                    results = (data.get('props', {})
                               .get('pageProps', {})
                               .get('initialState', {})
                               .get('jobList', {})
                               .get('results', None))
            if results:
                for item in results:
                    if not isinstance(item, dict):
                        continue
                    title = item.get('title', item.get('displayTitle', ''))
                    if not title:
                        continue
                    company = item.get('company', item.get('companyName', 'Unknown'))
                    loc = item.get('formattedLocation', '') or item.get('jobLocationCity', '')
                    salary = ''
                    ext_sal = item.get('extractedSalary')
                    if ext_sal and isinstance(ext_sal, dict):
                        mn, mx = ext_sal.get('min', ''), ext_sal.get('max', '')
                        if mn and mx:
                            salary = f'{mn} - {mx} {ext_sal.get("type", "")}'
                    jk = item.get('jobkey', '')
                    url = f'https://in.indeed.com/viewjob?jk={jk}' if jk else ''
                    posted = item.get('formattedRelativeTime', '')
                    jobs.append({
                        'title': title, 'company': company, 'location': loc,
                        'salary': salary, 'experience': '', 'url': url,
                        'tags': [], 'posted': posted, 'source': 'indeed',
                    })
                if jobs:
                    break
        except (json.JSONDecodeError, TypeError, AttributeError):
            continue

    # Fallback: parse HTML cards
    if not jobs:
        for card in soup.select('div.job_seen_beacon'):
            title_el = card.select_one(
                'h2.jobTitle a span, h2.jobTitle span[title], '
                'h2.jobTitle a, [class*="jobTitle"] a')
            title = title_el.get_text(strip=True) if title_el else ''
            if not title:
                continue
            company_el = card.select_one(
                '[data-testid="company-name"], .companyName, '
                'span[class*="css-1h7lukg"]')
            company = company_el.get_text(strip=True) if company_el else 'Unknown'
            loc_el = card.select_one(
                '[data-testid="text-location"], .companyLocation, '
                'div[class*="css-1restlb"]')
            loc = loc_el.get_text(strip=True) if loc_el else ''
            sal_el = card.select_one(
                '.salary-snippet-container, [class*="salary"], '
                'div[class*="css-18z4q2i"]')
            salary = sal_el.get_text(strip=True) if sal_el else ''
            job_url = ''
            link_el = card.select_one('h2.jobTitle a')
            if link_el and link_el.get('href'):
                href = link_el['href']
                job_url = href if href.startswith('http') else 'https://in.indeed.com' + href
            posted_el = card.select_one('.date, [data-testid="myJobsStateDate"]')
            posted = posted_el.get_text(strip=True) if posted_el else ''
            jobs.append({
                'title': title, 'company': company, 'location': loc,
                'salary': salary, 'experience': '', 'url': job_url,
                'tags': [], 'posted': posted, 'source': 'indeed',
            })

    # Total count
    total = len(jobs)
    count_el = soup.select_one('.jobsearch-JobCountAndSortPane-jobCount, #searchCountPages')
    if count_el:
        m = re.search(r'[\d,]+', count_el.get_text())
        if m:
            total = int(m.group().replace(',', ''))

    return {'jobs': jobs, 'total': total, 'error': None}


def _matches_keyword(job, keyword):
    """Check if a job is relevant to the search keyword.
    Naukri mixes in 'recommended' jobs that don't match the query.

    Checks both title AND skills/tags for the technology qualifier.
    e.g. 'Java Developer' → 'java' must appear in title OR skills.
    """
    if not keyword:
        return True

    # Accept both dict (job object) and string (title only) for backwards compat
    if isinstance(job, dict):
        title_lower = job.get('title', '').lower()
        # Combine tags into a searchable string
        tags = job.get('tags', [])
        if isinstance(tags, str):
            tags_lower = tags.lower()
        elif isinstance(tags, list):
            tags_lower = ' '.join(tags).lower()
        else:
            tags_lower = ''
        searchable = title_lower + ' ' + tags_lower
    else:
        title_lower = str(job).lower()
        searchable = title_lower

    words = [w.lower() for w in keyword.split() if len(w) > 2]
    if not words:
        return True

    # The qualifier/technology word (e.g. 'java', 'react', 'python') must be
    # in title OR skills
    qualifier = words[0]
    if qualifier not in searchable:
        return False

    # If qualifier is only in tags (not title), the title must be a
    # software dev role — not "QC Chemist" or "Business Analyst" with java as a minor skill
    _DEV_ROLES = {
        'develop', 'program', 'fullstack', 'full stack', 'backend',
        'frontend', 'software', 'intern', 'train',
    }
    if qualifier not in title_lower:
        # Qualifier only in skills — title must be a dev/programming role
        if not any(role in title_lower for role in _DEV_ROLES):
            return False

    return True


def _matches_experience(job_exp_str, desired):
    """Check if a job's experience string matches the desired filter.
    Parses ranges like '0-1 Yrs', '2-5 Yrs', 'Fresher' etc.
    """
    if not desired:
        return True
    exp = job_exp_str.lower().strip()
    if not exp:
        return False

    # Direct keyword match
    if 'fresher' in exp:
        return True

    # Parse numeric range (e.g. '0-1', '2-5', '0 - 3')
    match = re.search(r'(\d+)\s*[-–]\s*(\d+)', exp)
    if match:
        min_yr = int(match.group(1))
        max_yr = int(match.group(2))
    else:
        # Single number (e.g. '0 Yrs', '1 Yr')
        single = re.search(r'(\d+)', exp)
        if single:
            min_yr = max_yr = int(single.group(1))
        else:
            return False

    if desired == 'fresher':
        return min_yr == 0  # Job accepts 0 years — fresher eligible
    elif desired == '0-1':
        return min_yr <= 1  # Job accepts 0 or 1 year experience
    return True


def get_platform_browser(platform, email, password, stored_cookies=None):
    """Factory function to create a PlatformBrowser instance."""
    return PlatformBrowser(platform, email, password, stored_cookies)


def login_and_search(platform, email, password, keyword, location='', page=1,
                     stored_cookies=None, experience='', max_pages=5):
    """
    Convenience function: login to platform (if needed) and search for jobs.
    Returns: (result_dict, cookies_json, login_status)
    """
    # Indeed: use HTTP requests with cookies (avoids Cloudflare bot detection)
    if platform == 'indeed' and stored_cookies:
        result = _search_indeed_http(keyword, location, page, stored_cookies,
                                     experience)
        if result.get('error'):
            return result, stored_cookies, result['error']
        return result, stored_cookies, 'Already logged in via cookies'

    browser = PlatformBrowser(platform, email, password, stored_cookies)
    try:
        browser.start()
        success, msg = browser.login()

        # If login failed and we had stored cookies, retry fresh
        if not success and stored_cookies:
            browser.close()
            browser = PlatformBrowser(platform, email, password, stored_cookies=None)
            browser.start()
            success, msg = browser.login()

        if not success:
            result = browser.search_jobs(keyword, location, page, experience)
            if not result['jobs']:
                result['error'] = msg
            return result, None, msg

        # Search with authenticated session — fetch multiple pages
        result = browser.search_jobs(keyword, location, page, experience,
                                     max_pages=max_pages)
        cookies = browser.get_cookies_json()

        # Server-side keyword relevance filter (Naukri mixes in recommended jobs)
        if result.get('jobs'):
            result['jobs'] = [
                j for j in result['jobs']
                if _matches_keyword(j, keyword)
            ]

        # Server-side experience filter (in case URL param didn't fully filter)
        if experience and result.get('jobs'):
            result['jobs'] = [
                j for j in result['jobs']
                if _matches_experience(j.get('experience', ''), experience)
            ]

        return result, cookies, msg
    finally:
        browser.close()


def sync_jobs_for_tag(user_id, tag, credentials, max_pages=5):
    """
    Sync jobs for a single search tag.
    Yields (event_type, data) tuples:
      ('status', message_str) — progress updates
      ('job', job_dict)       — individual job found
      ('page_done', page_num) — a page finished loading
    Fetches up to max_pages pages per platform.
    """
    if not tag.is_active:
        return

    platforms_to_search = []
    if tag.platform in ('naukri', 'both'):
        platforms_to_search.append('naukri')
    if tag.platform in ('indeed', 'both'):
        platforms_to_search.append('indeed')

    exp_label = {'fresher': 'Fresher', '0-1': '0-1 Yrs'}.get(tag.experience or '', '')

    for platform in platforms_to_search:
        cred = credentials.get(platform)
        if not cred:
            continue

        yield ('status', f'Searching {platform.title()} for "{tag.keyword}"'
               + (f' in {tag.location}' if tag.location else '')
               + (f' ({exp_label})' if exp_label else '')
               + '...')

        experience = tag.experience or ''

        # Indeed: use HTTP requests with cookies (bypasses Cloudflare)
        if platform == 'indeed' and cred.session_cookies:
            try:
                effective_max = max_pages if max_pages > 0 else 10
                page_count = 0
                for pg in range(1, effective_max + 1):
                    result = _search_indeed_http(
                        tag.keyword, tag.location or '', pg, cred.session_cookies,
                        experience)
                    page_jobs = result.get('jobs', [])
                    if result.get('error'):
                        yield ('status', f'Indeed: {result["error"]}')
                        break
                    if not page_jobs:
                        break
                    page_count += 1
                    yield ('status', f'Indeed: page {pg} — {len(page_jobs)} jobs')
                    for job in page_jobs:
                        yield ('job', {
                            'user_id': user_id,
                            'platform': platform,
                            'title': job.get('title', ''),
                            'company': job.get('company', 'Unknown'),
                            'location': job.get('location', ''),
                            'salary': job.get('salary', ''),
                            'experience': job.get('experience', ''),
                            'url': job.get('url', ''),
                            'tags': ','.join(job.get('tags', [])),
                            'snippet': job.get('snippet', ''),
                            'posted_date': job.get('posted', ''),
                            'search_tag_id': tag.id,
                        })
                    yield ('page_done', pg)
                    if len(page_jobs) < 10:
                        break
                    time.sleep(2)
                if page_count == 0:
                    yield ('status', 'Indeed: no results found')
            except Exception as e:
                yield ('status', f'Error syncing indeed/{tag.keyword}: {e}')
            continue

        # Naukri (and Indeed without cookies): use Playwright
        try:
            password = cred.get_password()
            browser = PlatformBrowser(platform, cred.email, password,
                                      cred.session_cookies)
            browser.start()

            success, login_msg = browser.login()
            if not success:
                # Retry without stale cookies
                yield ('status', f'{platform.title()}: retrying fresh login...')
                browser.close()
                browser = PlatformBrowser(platform, cred.email, password,
                                          stored_cookies=None)
                browser.start()
                success, login_msg = browser.login()
                if not success:
                    yield ('status', f'{platform.title()} login failed: {login_msg}')
                    browser.close()
                    continue

            # Fetch page-by-page for live streaming
            page_count = 0

            for page_num, page_jobs in browser.search_jobs_paged(
                    tag.keyword, tag.location or '', experience, max_pages):

                # Server-side keyword relevance filter (Naukri mixes in recommended jobs)
                page_jobs = [
                    j for j in page_jobs
                    if _matches_keyword(j, tag.keyword)
                ]

                # Server-side experience filter
                if experience:
                    page_jobs = [
                        j for j in page_jobs
                        if _matches_experience(j.get('experience', ''), experience)
                    ]

                page_count += 1
                yield ('status', f'{platform.title()}: page {page_num} — {len(page_jobs)} jobs')

                for job in page_jobs:
                    yield ('job', {
                        'user_id': user_id,
                        'platform': platform,
                        'title': job.get('title', ''),
                        'company': job.get('company', 'Unknown'),
                        'location': job.get('location', ''),
                        'salary': job.get('salary', ''),
                        'experience': job.get('experience', ''),
                        'url': job.get('url', ''),
                        'tags': ','.join(job.get('tags', [])),
                        'snippet': job.get('snippet', ''),
                        'posted_date': job.get('posted', ''),
                        'search_tag_id': tag.id,
                    })

                yield ('page_done', page_num)

            # Save cookies
            new_cookies = browser.get_cookies_json()
            if new_cookies:
                cred.session_cookies = new_cookies

            browser.close()

            if page_count == 0:
                yield ('status', f'{platform.title()}: no results found')

        except Exception as e:
            yield ('status', f'Error syncing {platform}/{tag.keyword}: {e}')
            try:
                browser.close()
            except Exception:
                pass
            continue


def sync_jobs_for_tags(user_id, tags, credentials, max_pages=5):
    """
    Sync jobs for all active search tags across platforms.
    Returns list of new SyncedJob dicts ready to be inserted.
    max_pages=0 means unlimited (fetch all pages).
    """
    all_jobs = []
    for tag in tags:
        for event_type, data in sync_jobs_for_tag(user_id, tag, credentials,
                                                    max_pages=max_pages):
            if event_type == 'job':
                all_jobs.append(data)
    return all_jobs
