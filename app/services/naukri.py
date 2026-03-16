import requests
from bs4 import BeautifulSoup
from urllib.parse import quote_plus, urlencode
import json
import re


NAUKRI_BASE_URL = 'https://www.naukri.com'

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
}

EXPERIENCE_OPTIONS = [
    ('', 'Any'),
    ('0', 'Fresher'),
    ('1', '1 Year'),
    ('2', '2 Years'),
    ('3', '3 Years'),
    ('5', '5 Years'),
    ('7', '7 Years'),
    ('10', '10 Years'),
    ('15', '15+ Years'),
]


def search_jobs(query, location='', experience='', page=1):
    """Search Naukri.com for jobs by scraping HTML search results."""
    if not query:
        return {'jobs': [], 'total': 0, 'error': None}

    # Build the SEO-friendly search URL that Naukri uses
    keyword_slug = re.sub(r'[^a-z0-9]+', '-', query.lower().strip()).strip('-')
    url = f'{NAUKRI_BASE_URL}/{keyword_slug}-jobs'

    if location:
        loc_slug = re.sub(r'[^a-z0-9]+', '-', location.lower().strip()).strip('-')
        url += f'-in-{loc_slug}'

    params = {}
    if experience:
        params['experience'] = experience
    if page > 1:
        params['pageNo'] = page

    if params:
        url += '?' + urlencode(params)

    try:
        session = requests.Session()
        response = session.get(
            url,
            headers=HEADERS,
            timeout=15,
            allow_redirects=True,
        )
        response.raise_for_status()

        soup = BeautifulSoup(response.text, 'lxml')
        jobs = []

        # Strategy 1: Parse structured data (JSON-LD) -- most reliable
        jobs = _parse_json_ld(soup)

        # Strategy 2: Parse HTML job cards
        if not jobs:
            jobs = _parse_html_cards(soup)

        # Strategy 3: Try extracting from __NEXT_DATA__ (Next.js SSR)
        if not jobs:
            jobs = _parse_next_data(soup)

        total = _extract_total(soup) or len(jobs)

        if not jobs:
            return {
                'jobs': [],
                'total': 0,
                'error': 'Naukri returned no results. This may be due to anti-bot protection. '
                         'Try a different search query or try again later.'
            }

        return {'jobs': jobs, 'total': total, 'error': None}

    except requests.exceptions.Timeout:
        return {'jobs': [], 'total': 0, 'error': 'Naukri request timed out. Please try again.'}
    except requests.exceptions.ConnectionError:
        return {'jobs': [], 'total': 0, 'error': 'Could not connect to Naukri. Check your internet connection.'}
    except Exception as e:
        print(f'Naukri scraping error: {e}')
        return {'jobs': [], 'total': 0, 'error': f'Failed to fetch jobs from Naukri: {str(e)}'}


def _parse_json_ld(soup):
    """Parse job data from JSON-LD structured data."""
    jobs = []

    ld_scripts = soup.find_all('script', type='application/ld+json')
    for script in ld_scripts:
        if not script.string:
            continue
        try:
            data = json.loads(script.string)

            # Handle ItemList wrapper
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
                        loc = address.get('addressLocality', '') or address.get('addressRegion', '')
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
                    job_url = NAUKRI_BASE_URL + job_url

                posted = jp.get('datePosted', '')

                # Extract experience from description or qualifications
                exp = ''
                exp_req = jp.get('experienceRequirements', '')
                if isinstance(exp_req, dict):
                    months = exp_req.get('monthsOfExperience', '')
                    if months:
                        years = int(months) // 12
                        exp = f'{years} years' if years else 'Fresher'
                elif isinstance(exp_req, str):
                    exp = exp_req

                jobs.append({
                    'title': title,
                    'company': company or 'Unknown Company',
                    'location': loc,
                    'salary': salary,
                    'experience': exp,
                    'url': job_url,
                    'tags': [],
                    'posted': posted,
                    'source': 'naukri',
                })

        except (json.JSONDecodeError, TypeError, KeyError):
            continue

    return jobs


def _parse_html_cards(soup):
    """Parse job listings from Naukri HTML elements."""
    jobs = []

    # Try multiple card selectors
    selectors = [
        'article.jobTuple',
        '.srp-jobtuple-wrapper',
        '[class*="jobTuple"]',
        '.cust-job-tuple',
        '[data-job-id]',
        '.list > article',
    ]

    job_cards = []
    for sel in selectors:
        job_cards = soup.select(sel)
        if job_cards:
            break

    for card in job_cards:
        # Title
        title_el = card.select_one('a.title, .title a, [class*="jobTitle"] a, .row1 a, a[class*="title"]')
        title = title_el.get_text(strip=True) if title_el else ''

        job_url = ''
        if title_el and title_el.get('href'):
            href = title_el['href']
            job_url = href if href.startswith('http') else NAUKRI_BASE_URL + href

        if not title:
            continue

        company_el = card.select_one('.comp-name, .subTitle a, [class*="companyName"], .row2 a, a[class*="comp"]')
        company = company_el.get_text(strip=True) if company_el else 'Unknown Company'

        loc_el = card.select_one('.loc, .location, [class*="location"], .locWdth, span[class*="loc"]')
        loc = loc_el.get_text(strip=True) if loc_el else ''

        exp_el = card.select_one('.exp, .experience, [class*="experience"], .expwdth, span[class*="exp"]')
        exp = exp_el.get_text(strip=True) if exp_el else ''

        sal_el = card.select_one('.sal, .salary, [class*="salary"], .salwdth, span[class*="sal"]')
        salary = sal_el.get_text(strip=True) if sal_el else ''

        tag_els = card.select('.tag-li, .chip, [class*="tags"] li, .more-skills-chip, .tag')
        tags = [t.get_text(strip=True) for t in tag_els[:5]]

        posted_el = card.select_one('.job-post-day, [class*="postDate"], .fw500')
        posted = posted_el.get_text(strip=True) if posted_el else ''

        jobs.append({
            'title': title,
            'company': company,
            'location': loc,
            'salary': salary,
            'experience': exp,
            'url': job_url,
            'tags': tags,
            'posted': posted,
            'source': 'naukri',
        })

    return jobs


def _parse_next_data(soup):
    """Try parsing from Next.js __NEXT_DATA__ script tag."""
    jobs = []

    script = soup.find('script', id='__NEXT_DATA__')
    if not script or not script.string:
        return jobs

    try:
        data = json.loads(script.string)
        props = data.get('props', {}).get('pageProps', {})

        # Look for job list data in various possible keys
        job_list = props.get('initialState', {}).get('searchResult', {}).get('jobDetails', [])
        if not job_list:
            job_list = props.get('jobDetails', [])

        for item in job_list:
            if not isinstance(item, dict):
                continue

            title = item.get('title', '')
            if not title:
                continue

            company = item.get('companyName', 'Unknown Company')
            job_url = item.get('jdURL', '')
            if job_url and not job_url.startswith('http'):
                job_url = NAUKRI_BASE_URL + job_url

            # Parse placeholders for location, salary, experience
            loc = ''
            salary = ''
            exp = ''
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
                'title': title,
                'company': company,
                'location': loc,
                'salary': salary,
                'experience': exp,
                'url': job_url,
                'tags': tags,
                'posted': posted,
                'source': 'naukri',
            })

    except (json.JSONDecodeError, TypeError, KeyError) as e:
        print(f'Naukri __NEXT_DATA__ parse error: {e}')

    return jobs


def _extract_total(soup):
    """Extract total job count from Naukri search page."""
    count_el = soup.select_one('.search-head span, [class*="search-head"] span, .count, [class*="count"]')
    if count_el:
        text = count_el.get_text(strip=True)
        match = re.search(r'[\d,]+', text)
        if match:
            return int(match.group().replace(',', ''))

    title_el = soup.find('title')
    if title_el:
        text = title_el.get_text()
        match = re.search(r'([\d,]+)\s+jobs?', text, re.IGNORECASE)
        if match:
            return int(match.group(1).replace(',', ''))

    return 0
