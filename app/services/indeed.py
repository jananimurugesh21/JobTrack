import requests
from bs4 import BeautifulSoup
from urllib.parse import quote_plus, urlencode
import json
import re


INDEED_BASE_URL = 'https://in.indeed.com'

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                  '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
    'Accept-Encoding': 'gzip, deflate, br',
    'Cache-Control': 'no-cache',
    'Pragma': 'no-cache',
    'Sec-Ch-Ua': '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
    'Sec-Ch-Ua-Mobile': '?0',
    'Sec-Ch-Ua-Platform': '"Windows"',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'none',
    'Sec-Fetch-User': '?1',
    'Upgrade-Insecure-Requests': '1',
    'Connection': 'keep-alive',
}

EXPERIENCE_OPTIONS = [
    ('', 'Any'),
    ('entry_level', 'Entry Level'),
    ('mid_level', 'Mid Level'),
    ('senior_level', 'Senior Level'),
]

DATE_POSTED_OPTIONS = [
    ('', 'Any time'),
    ('1', 'Last 24 hours'),
    ('3', 'Last 3 days'),
    ('7', 'Last 7 days'),
    ('14', 'Last 14 days'),
]


def search_jobs(query, location='', experience='', date_posted='', page=1):
    """Search Indeed India for jobs by scraping search results."""
    if not query:
        return {'jobs': [], 'total': 0, 'error': None}

    params = {
        'q': query,
        'start': (page - 1) * 10,
    }

    if location:
        params['l'] = location
    if date_posted:
        params['fromage'] = date_posted
    if experience == 'entry_level':
        params['explvl'] = 'entry_level'
    elif experience == 'mid_level':
        params['explvl'] = 'mid_level'
    elif experience == 'senior_level':
        params['explvl'] = 'senior_level'

    try:
        session = requests.Session()
        url = f'{INDEED_BASE_URL}/jobs?' + urlencode(params)
        response = session.get(
            url,
            headers=HEADERS,
            timeout=15,
            allow_redirects=True,
        )
        response.raise_for_status()

        soup = BeautifulSoup(response.text, 'lxml')
        jobs = []

        # Strategy 1: JSON-LD structured data
        jobs = _parse_json_ld(soup)

        # Strategy 2: mosaic-data script
        if not jobs:
            script_tag = soup.find('script', id='mosaic-data')
            if script_tag:
                jobs = _parse_mosaic_data(script_tag.string)

        # Strategy 3: window._initialData in scripts
        if not jobs:
            jobs = _parse_initial_data(soup)

        # Strategy 4: parse HTML job cards directly
        if not jobs:
            jobs = _parse_html_cards(soup)

        total = _extract_total_count(soup) or len(jobs)

        if not jobs:
            return {
                'jobs': [],
                'total': 0,
                'error': 'Indeed returned no results. This may be due to anti-bot protection. '
                         'Try a different search query or try again later.'
            }

        return {'jobs': jobs, 'total': total, 'error': None}

    except requests.exceptions.Timeout:
        return {'jobs': [], 'total': 0, 'error': 'Indeed request timed out. Please try again.'}
    except requests.exceptions.ConnectionError:
        return {'jobs': [], 'total': 0, 'error': 'Could not connect to Indeed. Check your internet connection.'}
    except requests.exceptions.HTTPError as e:
        if e.response is not None and e.response.status_code == 403:
            return {
                'jobs': [],
                'total': 0,
                'error': 'Indeed blocked this request (403 Forbidden). '
                         'This is due to anti-bot protection. Try again later.',
            }
        return {'jobs': [], 'total': 0, 'error': f'Indeed HTTP error: {str(e)}'}
    except Exception as e:
        print(f'Indeed scraping error: {e}')
        return {'jobs': [], 'total': 0, 'error': f'Failed to fetch jobs from Indeed: {str(e)}'}


def _parse_json_ld(soup):
    """Parse job data from JSON-LD structured data (most reliable)."""
    jobs = []

    ld_scripts = soup.find_all('script', type='application/ld+json')
    for script in ld_scripts:
        if not script.string:
            continue
        try:
            data = json.loads(script.string)

            if isinstance(data, dict) and data.get('@type') == 'ItemList':
                items = data.get('itemListElement', [])
            elif isinstance(data, list):
                items = data
            else:
                continue

            for item in items:
                jp = item.get('item', item) if isinstance(item, dict) else {}
                if not isinstance(jp, dict):
                    continue
                if jp.get('@type') != 'JobPosting':
                    continue

                title = jp.get('title', '')
                if not title:
                    continue

                company = ''
                org = jp.get('hiringOrganization', {})
                if isinstance(org, dict):
                    company = org.get('name', '')

                loc = ''
                job_loc = jp.get('jobLocation')
                if isinstance(job_loc, dict):
                    address = job_loc.get('address', {})
                    if isinstance(address, dict):
                        loc = address.get('addressLocality', '')
                elif isinstance(job_loc, list) and job_loc:
                    address = job_loc[0].get('address', {}) if isinstance(job_loc[0], dict) else {}
                    loc = address.get('addressLocality', '') if isinstance(address, dict) else ''

                salary = ''
                base_salary = jp.get('baseSalary', {})
                if isinstance(base_salary, dict):
                    val = base_salary.get('value', {})
                    if isinstance(val, dict):
                        min_v = val.get('minValue', '')
                        max_v = val.get('maxValue', '')
                        if min_v and max_v:
                            salary = f'{min_v} - {max_v}'
                        elif min_v:
                            salary = str(min_v)

                job_url = jp.get('url', '')
                if job_url and not job_url.startswith('http'):
                    job_url = INDEED_BASE_URL + job_url

                posted = jp.get('datePosted', '')

                jobs.append({
                    'title': title,
                    'company': company or 'Unknown Company',
                    'location': loc,
                    'salary': salary,
                    'experience': '',
                    'url': job_url,
                    'tags': [],
                    'posted': posted,
                    'snippet': '',
                    'source': 'indeed',
                })

        except (json.JSONDecodeError, TypeError, KeyError):
            continue

    return jobs


def _parse_mosaic_data(script_content):
    """Parse Indeed's mosaic-data JSON for job listings."""
    if not script_content:
        return []

    jobs = []
    try:
        match = re.search(
            r'window\.mosaic\.providerData\["mosaic-provider-jobcards"\]\s*=\s*({.*?});',
            script_content, re.DOTALL
        )
        if not match:
            return []

        data = json.loads(match.group(1))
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
                elif min_sal:
                    salary = f'{min_sal} {sal_type}'

            job_key = item.get('jobkey', '')
            job_url = f'{INDEED_BASE_URL}/viewjob?jk={job_key}' if job_key else ''

            snippet = ''
            snippet_items = item.get('snippets', [])
            if snippet_items:
                snippet = ' '.join(snippet_items)

            posted = item.get('formattedRelativeTime', '')

            jobs.append({
                'title': title,
                'company': company,
                'location': loc,
                'salary': salary,
                'experience': '',
                'url': job_url,
                'tags': [],
                'posted': posted,
                'snippet': snippet,
                'source': 'indeed',
            })

    except (json.JSONDecodeError, KeyError, TypeError) as e:
        print(f'Indeed mosaic parse error: {e}')

    return jobs


def _parse_initial_data(soup):
    """Try parsing from window._initialData or similar embedded script data."""
    jobs = []

    for script in soup.find_all('script'):
        if not script.string:
            continue
        # Look for embedded JSON data
        match = re.search(r'window\._initialData\s*=\s*({.*?});', script.string, re.DOTALL)
        if not match:
            continue

        try:
            data = json.loads(match.group(1))
            results = data.get('searchResults', {}).get('results', [])

            for item in results:
                title = item.get('title', '')
                if not title:
                    continue

                company = item.get('company', {}).get('name', '') if isinstance(item.get('company'), dict) else item.get('company', '')
                loc = item.get('formattedLocation', '')
                salary = item.get('salary', {}).get('text', '') if isinstance(item.get('salary'), dict) else ''
                job_url = item.get('link', '')
                if job_url and not job_url.startswith('http'):
                    job_url = INDEED_BASE_URL + job_url

                posted = item.get('formattedRelativeTime', '')

                jobs.append({
                    'title': title,
                    'company': company or 'Unknown Company',
                    'location': loc,
                    'salary': salary,
                    'experience': '',
                    'url': job_url,
                    'tags': [],
                    'posted': posted,
                    'snippet': '',
                    'source': 'indeed',
                })

        except (json.JSONDecodeError, TypeError, KeyError):
            continue

    return jobs


def _parse_html_cards(soup):
    """Parse job listings from Indeed HTML structure."""
    jobs = []

    job_cards = (
        soup.select('div.job_seen_beacon') or
        soup.select('.jobsearch-ResultsList > li') or
        soup.select('[class*="job_seen_beacon"]') or
        soup.select('.resultContent')
    )

    for card in job_cards:
        title_el = card.select_one('h2.jobTitle a, h2.jobTitle span[title], [class*="jobTitle"] a')
        company_el = card.select_one('[data-testid="company-name"], .companyName, [class*="company"]')
        location_el = card.select_one('[data-testid="text-location"], .companyLocation, [class*="location"]')
        salary_el = card.select_one('.salary-snippet-container, [data-testid="attribute_snippet_testid"], [class*="salary"]')
        snippet_el = card.select_one('.job-snippet, .underShelfFooter')
        date_el = card.select_one('.date, [data-testid="myJobsStateDate"]')

        if not title_el:
            continue

        title = title_el.get_text(strip=True)
        company = company_el.get_text(strip=True) if company_el else 'Unknown Company'
        loc = location_el.get_text(strip=True) if location_el else ''
        salary = salary_el.get_text(strip=True) if salary_el else ''
        snippet = snippet_el.get_text(strip=True) if snippet_el else ''
        posted = date_el.get_text(strip=True) if date_el else ''

        job_url = ''
        link_el = card.select_one('h2.jobTitle a, [class*="jobTitle"] a')
        if link_el and link_el.get('href'):
            href = link_el['href']
            if href.startswith('/'):
                job_url = INDEED_BASE_URL + href
            else:
                job_url = href

        jobs.append({
            'title': title,
            'company': company,
            'location': loc,
            'salary': salary,
            'experience': '',
            'url': job_url,
            'tags': [],
            'posted': posted,
            'snippet': snippet,
            'source': 'indeed',
        })

    return jobs


def _extract_total_count(soup):
    """Extract total job count from Indeed search results page."""
    count_el = soup.select_one('.jobsearch-JobCountAndSortPane-jobCount')
    if count_el:
        text = count_el.get_text(strip=True)
        match = re.search(r'[\d,]+', text)
        if match:
            return int(match.group().replace(',', ''))

    results_el = soup.select_one('#searchCountPages')
    if results_el:
        text = results_el.get_text(strip=True)
        match = re.search(r'of\s+([\d,]+)', text)
        if match:
            return int(match.group(1).replace(',', ''))

    return 0
