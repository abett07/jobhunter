"""
JobHunter AI — Job Scout Module (v2)
Fixed: Indeed 403, RemoteOK JSON parse, visa/clearance filtering, better scoring fallback.
"""

import re
import json
import time
import random
import hashlib
from typing import Optional
from datetime import datetime
from dataclasses import dataclass, field, asdict
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from loguru import logger

try:
    import cloudscraper
    scraper = cloudscraper.create_scraper(
        browser={'browser': 'chrome', 'platform': 'windows', 'desktop': True}
    )
except ImportError:
    scraper = None
    logger.warning("cloudscraper not installed. Run: pip install cloudscraper")

# Scrapling - advanced anti-bot bypass for Indeed/Glassdoor
try:
    from scrapling.fetchers import StealthyFetcher, Fetcher
    HAS_SCRAPLING = True
except ImportError:
    HAS_SCRAPLING = False
    logger.info("Scrapling not installed. For better Indeed results: pip install 'scrapling[fetchers]' && scrapling install")

try:
    from fake_useragent import UserAgent
    ua = UserAgent()
except:
    ua = None

from core import Config, generate_job_id, human_delay


@dataclass
class JobPosting:
    """Standardized job posting data."""
    job_id: str = ""
    title: str = ""
    company: str = ""
    location: str = ""
    description: str = ""
    salary_range: str = ""
    experience_level: str = ""
    required_skills: list = field(default_factory=list)
    preferred_skills: list = field(default_factory=list)
    job_type: str = ""
    posted_date: str = ""
    application_url: str = ""
    source_board: str = ""
    company_info: str = ""
    is_remote: bool = False
    is_easy_apply: bool = False
    match_score: int = 0
    status: str = "discovered"
    scraped_at: str = ""
    raw_html: str = ""
    # Visa-related flags
    requires_clearance: bool = False
    requires_citizenship: bool = False
    sponsors_visa: bool = False
    visa_blocked: bool = False  # True = auto-skip this job

    def to_dict(self):
        d = asdict(self)
        d.pop("raw_html", None)
        return d


class JobScout:
    """Multi-platform job search engine with visa filtering."""

    def __init__(self):
        self.cfg = Config()
        self.session = requests.Session()
        self._setup_session()
        self.discovered_jobs: list[JobPosting] = []
        self.seen_ids = set()
        self._load_seen_ids()

        # Load visa filters
        visa_cfg = self.cfg.get("visa", default={})
        self.visa_exclude_keywords = [kw.lower() for kw in visa_cfg.get("exclude_keywords", [])]
        self.visa_boost_keywords = [kw.lower() for kw in visa_cfg.get("boost_keywords", [])]
        self.usa_only = visa_cfg.get("usa_only", True)
        self.require_sponsorship_signal = visa_cfg.get("require_sponsorship_signal", False)

    def _setup_session(self):
        """Configure session with anti-detection headers."""
        headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Cache-Control": "max-age=0",
        }
        if ua:
            headers["User-Agent"] = ua.random
        else:
            headers["User-Agent"] = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                                      "Chrome/122.0.0.0 Safari/537.36")
        self.session.headers.update(headers)

    def _load_seen_ids(self):
        seen_file = Path("data/seen_jobs.json")
        if seen_file.exists():
            try:
                with open(seen_file) as f:
                    self.seen_ids = set(json.load(f))
                logger.info(f"Loaded {len(self.seen_ids)} previously seen job IDs")
            except:
                self.seen_ids = set()

    def _save_seen_ids(self):
        Path("data").mkdir(exist_ok=True)
        with open("data/seen_jobs.json", 'w') as f:
            json.dump(list(self.seen_ids), f)

    def _is_duplicate(self, job_id: str) -> bool:
        return job_id in self.seen_ids

    # ================================================================
    # VISA / CLEARANCE FILTERING
    # ================================================================

    def check_visa_eligibility(self, job: JobPosting) -> JobPosting:
        """Check if job is compatible with F1 STEM OPT status.
        Checks both keywords from config AND common restrictive patterns."""
        searchable = f"{job.title} {job.description} {job.company}".lower()

        # Check configured exclude keywords
        for keyword in self.visa_exclude_keywords:
            if keyword in searchable:
                job.visa_blocked = True
                job.requires_clearance = "clearance" in keyword
                job.requires_citizenship = "citizen" in keyword or "citizenship" in keyword
                logger.debug(f"VISA BLOCKED: {job.title} at {job.company} — matched '{keyword}'")
                return job

        # Additional pattern-based checks (catch things config might miss)
        block_patterns = [
            r'must be a [\w\s]+ resident',        # "must be a SC resident"
            r'w-?2 only',                           # "W2 Only" or "W-2 only"
            r'must reside in',                      # "must reside in California"
            r'only .{0,20}(citizens?|residents?)',   # "only US citizens"
            r'no visa\b',                            # "no visa"
            r'(?:active|current|existing)\s+(?:security\s+)?clearance',  # "active clearance"
            r'must (?:have|hold|possess) .{0,30}clearance',  # "must hold clearance"
            r'(?:ts|top.?secret|sci|ssbi)',          # TS, TS/SCI, SSBI
            r'u\.?s\.?\s+person',                    # "U.S. person"
            r'export.?control',                      # ITAR/EAR export control
            r'(?:dod|department of defense)\b',      # DoD specific
            r'polygraph',                            # Polygraph requirement
        ]

        for pattern in block_patterns:
            if re.search(pattern, searchable, re.IGNORECASE):
                job.visa_blocked = True
                logger.debug(f"VISA BLOCKED (pattern): {job.title} — matched '{pattern}'")
                return job

        # Check for positive signals
        for keyword in self.visa_boost_keywords:
            if keyword in searchable:
                job.sponsors_visa = True
                break

        return job

    def _is_usa_eligible_location(self, location: str) -> bool:
        """Return True when a location appears to be US-based or US remote."""
        if not location:
            return True  # Keep unknowns; other filters still apply

        loc = location.lower()
        allow_terms = [
            "united states", "u.s.", "usa", "remote",
            "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
            "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho",
            "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana",
            "maine", "maryland", "massachusetts", "michigan", "minnesota",
            "mississippi", "missouri", "montana", "nebraska", "nevada",
            "new hampshire", "new jersey", "new mexico", "new york", "north carolina",
            "north dakota", "ohio", "oklahoma", "oregon", "pennsylvania",
            "rhode island", "south carolina", "south dakota", "tennessee", "texas",
            "utah", "vermont", "virginia", "washington", "west virginia",
            "wisconsin", "wyoming", "district of columbia", "washington dc", "dc"
        ]
        block_terms = [
            "canada", "india", "uk", "united kingdom", "germany", "france",
            "australia", "singapore", "europe", "emea", "apac", "latin america"
        ]

        if any(term in loc for term in block_terms):
            return False

        return any(term in loc for term in allow_terms)

    # ================================================================
    # SEARCH ALL BOARDS
    # ================================================================

    def search_all_boards(self, query: str = None, location: str = None,
                          max_per_board: int = 25) -> list[JobPosting]:
        """Search all enabled job boards with visa filtering."""
        from rich.progress import Progress
        from rich.console import Console

        console = Console()
        cfg = self.cfg.config
        boards = cfg.get("boards", {})

        if query is None:
            titles = cfg.get("job_search", {}).get("target_titles", ["cybersecurity analyst"])
            query = titles[0] if titles else "cybersecurity"
        if location is None:
            locs = cfg.get("job_search", {}).get("locations", ["United States"])
            location = locs[0] if locs else "United States"

        all_jobs = []
        board_methods = []

        if boards.get("indeed", {}).get("enabled", True):
            board_methods.append(("Indeed", lambda: self.search_indeed(query, location, max_per_board)))
        if boards.get("remoteok", {}).get("enabled", True):
            board_methods.append(("RemoteOK", lambda: self.search_remoteok(query, max_per_board)))
        if boards.get("linkedin", {}).get("enabled", True):
            board_methods.append(("LinkedIn", lambda: self.search_linkedin(query, location, max_per_board)))
        if boards.get("dice", {}).get("enabled", True):
            board_methods.append(("Dice", lambda: self.search_dice(query, location, max_per_board)))
        if boards.get("builtin", {}).get("enabled", True):
            board_methods.append(("BuiltIn", lambda: self.search_builtin(query, max_per_board)))
        if boards.get("ziprecruiter", {}).get("enabled", True):
            board_methods.append(("ZipRecruiter", lambda: self.search_ziprecruiter(query, location, max_per_board)))
        if boards.get("google_jobs", {}).get("enabled", True):
            board_methods.append(("Google Jobs", lambda: self.search_google_jobs(query, location, max_per_board)))

        with Progress() as progress:
            task = progress.add_task("[cyan]Searching job boards...", total=len(board_methods))

            for name, method in board_methods:
                progress.update(task, description=f"[cyan]Searching {name}...")
                try:
                    jobs = method()
                    all_jobs.extend(jobs)
                except Exception as e:
                    logger.error(f"{name} search failed: {e}")
                progress.advance(task)

        # Deduplicate
        unique_jobs = []
        for job in all_jobs:
            if not self._is_duplicate(job.job_id):
                unique_jobs.append(job)
                self.seen_ids.add(job.job_id)

        self._save_seen_ids()

        # Apply eligibility filtering
        eligible_jobs = []
        visa_blocked = 0
        location_blocked = 0
        sponsorship_unknown = 0

        for job in unique_jobs:
            job = self.check_visa_eligibility(job)
            if job.visa_blocked:
                visa_blocked += 1
                continue

            if self.usa_only and not self._is_usa_eligible_location(job.location):
                location_blocked += 1
                continue

            if self.require_sponsorship_signal and not job.sponsors_visa:
                sponsorship_unknown += 1
                continue

            eligible_jobs.append(job)

        self.discovered_jobs = eligible_jobs

        console.print(f"\n[green]✅ Found {len(eligible_jobs)} eligible jobs[/green] "
                      f"[dim]({len(all_jobs)} total, {len(all_jobs) - len(unique_jobs)} dupes, "
                      f"{visa_blocked} visa-blocked, {location_blocked} non-US, "
                      f"{sponsorship_unknown} no sponsorship signal)[/dim]")

        return eligible_jobs

    # ================================================================
    # INDEED (using cloudscraper to bypass 403)
    # ================================================================

    def search_indeed(self, query: str, location: str, max_results: int = 25) -> list[JobPosting]:
        """Scrape Indeed. Tries Scrapling StealthyFetcher first (Cloudflare bypass),
        then cloudscraper, then API fallback."""
        jobs = []

        # === Strategy 1: Scrapling StealthyFetcher (best anti-bot bypass) ===
        if HAS_SCRAPLING:
            try:
                url = f"https://www.indeed.com/jobs?q={query}&l={location}&sort=date&fromage=7"
                human_delay(2, 4)
                page = StealthyFetcher.fetch(url, headless=True, network_idle=True)

                if page.status == 200:
                    cards = page.css('div.job_seen_beacon, div.cardOutline, div[data-jk], li[data-jk]')
                    for card in cards[:max_results]:
                        try:
                            title_el = card.css_first('h2 a, a[data-jk], .jobTitle a')
                            company_el = card.css_first('[data-testid="company-name"], .companyName')
                            location_el = card.css_first('[data-testid="text-location"], .companyLocation')

                            if not title_el:
                                continue

                            title = title_el.text.strip()
                            company = company_el.text.strip() if company_el else "Unknown"
                            loc = location_el.text.strip() if location_el else location

                            jk = card.attrib.get('data-jk', '') or (title_el.attrib.get('data-jk', '') if title_el else '')
                            link = f"https://www.indeed.com/viewjob?jk={jk}" if jk else title_el.attrib.get('href', '')

                            job_id = generate_job_id(title, company, link)
                            job = JobPosting(
                                job_id=job_id, title=title, company=company,
                                location=loc, application_url=link,
                                source_board="Indeed", is_remote="remote" in loc.lower(),
                                scraped_at=datetime.now().isoformat(),
                            )
                            jobs.append(job)
                        except Exception as e:
                            logger.debug(f"Scrapling card parse: {e}")
                            continue

                    if jobs:
                        logger.info(f"Indeed (Scrapling): Found {len(jobs)} jobs")
                        return jobs
                else:
                    logger.debug(f"Indeed Scrapling returned {page.status}")

            except Exception as e:
                logger.debug(f"Scrapling Indeed failed: {e}")

        # === Strategy 2: cloudscraper ===
        client = scraper if scraper else self.session
        try:
            params = {
                "q": query, "l": location, "sort": "date",
                "fromage": "7", "limit": "25",
            }
            url = "https://www.indeed.com/jobs"
            human_delay(2, 4)

            response = client.get(url, params=params, timeout=20)

            if response.status_code != 200:
                logger.warning(f"Indeed returned {response.status_code}")
                return self._search_indeed_api(query, location, max_results)

            soup = BeautifulSoup(response.text, 'lxml')
            cards = soup.select('div.job_seen_beacon, div.cardOutline, div[data-jk]')

            if not cards:
                # Try script-embedded JSON data
                scripts = soup.find_all('script', type='application/ld+json')
                for script in scripts:
                    try:
                        data = json.loads(script.string)
                        if isinstance(data, list):
                            for item in data[:max_results]:
                                if item.get("@type") == "JobPosting":
                                    title = item.get("title", "")
                                    company = item.get("hiringOrganization", {}).get("name", "")
                                    if title:
                                        job_id = generate_job_id(title, company)
                                        job = JobPosting(
                                            job_id=job_id, title=title, company=company,
                                            location=item.get("jobLocation", {}).get("address", {}).get("addressLocality", location),
                                            description=item.get("description", "")[:2000],
                                            application_url=item.get("url", ""),
                                            source_board="Indeed",
                                            scraped_at=datetime.now().isoformat(),
                                        )
                                        jobs.append(job)
                    except:
                        continue

            for card in cards[:max_results]:
                try:
                    title_el = card.select_one('h2.jobTitle a, h2 a, a[data-jk]')
                    company_el = card.select_one('[data-testid="company-name"], .companyName, span.css-1h7lukg')
                    location_el = card.select_one('[data-testid="text-location"], .companyLocation, div.css-1restlb')
                    snippet_el = card.select_one('.job-snippet, [class*="snippet"], div.css-9446fg')
                    salary_el = card.select_one('[class*="salary"], .salary-snippet-container')

                    if not title_el:
                        continue

                    title = title_el.get_text(strip=True)
                    company = company_el.get_text(strip=True) if company_el else "Unknown"
                    loc = location_el.get_text(strip=True) if location_el else location

                    link = title_el.get('href', '')
                    # Extract job key from data attribute
                    jk = card.get('data-jk', '') or title_el.get('data-jk', '')
                    if jk:
                        link = f"https://www.indeed.com/viewjob?jk={jk}"
                    elif link and not link.startswith('http'):
                        link = f"https://www.indeed.com{link}"

                    job_id = generate_job_id(title, company, link)
                    job = JobPosting(
                        job_id=job_id, title=title, company=company,
                        location=loc,
                        description=snippet_el.get_text(strip=True) if snippet_el else "",
                        salary_range=salary_el.get_text(strip=True) if salary_el else "",
                        application_url=link,
                        source_board="Indeed",
                        is_remote="remote" in loc.lower(),
                        scraped_at=datetime.now().isoformat(),
                    )
                    jobs.append(job)
                except Exception as e:
                    logger.debug(f"Error parsing Indeed card: {e}")
                    continue

            logger.info(f"Indeed: Found {len(jobs)} jobs")
        except Exception as e:
            logger.error(f"Indeed search failed: {e}")
        return jobs

    def _search_indeed_api(self, query: str, location: str, max_results: int) -> list[JobPosting]:
        """Fallback: Search Indeed via their API-like endpoints."""
        jobs = []
        try:
            # Indeed has a JSON endpoint that sometimes works
            url = "https://www.indeed.com/jobs"
            params = {"q": query, "l": location, "sort": "date", "fromage": "7"}
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/122.0.0.0",
                "Accept": "text/html,application/xhtml+xml",
            }
            human_delay(2, 5)
            response = requests.get(url, params=params, headers=headers, timeout=20)
            if response.status_code == 200:
                soup = BeautifulSoup(response.text, 'lxml')
                # Look for window.mosaic data
                for script in soup.find_all('script'):
                    text = script.string or ""
                    if 'window.mosaic' in text and 'jobResults' in text:
                        # Extract JSON from script
                        match = re.search(r'window\.mosaic\.providerData\["mosaic-provider-jobcards"\]\s*=\s*({.*?});', text, re.DOTALL)
                        if match:
                            try:
                                data = json.loads(match.group(1))
                                results = data.get("metaData", {}).get("mosaicProviderJobCardsModel", {}).get("results", [])
                                for r in results[:max_results]:
                                    title = r.get("title", "")
                                    company = r.get("company", "")
                                    if title:
                                        job_id = generate_job_id(title, company)
                                        job = JobPosting(
                                            job_id=job_id, title=title, company=company,
                                            location=r.get("formattedLocation", ""),
                                            application_url=f"https://www.indeed.com/viewjob?jk={r.get('jobkey', '')}",
                                            source_board="Indeed",
                                            scraped_at=datetime.now().isoformat(),
                                        )
                                        jobs.append(job)
                            except:
                                pass
        except:
            pass
        logger.info(f"Indeed API fallback: Found {len(jobs)} jobs")
        return jobs

    # ================================================================
    # REMOTEOK (fixed JSON parsing)
    # ================================================================

    def search_remoteok(self, query: str, max_results: int = 25) -> list[JobPosting]:
        """Search RemoteOK via their public API (fixed User-Agent issue)."""
        jobs = []
        try:
            human_delay(1, 3)
            url = "https://remoteok.com/api"
            # RemoteOK requires a proper User-Agent and accepts JSON
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/122.0.0.0",
                "Accept": "application/json, text/plain, */*",
            }
            response = requests.get(url, headers=headers, timeout=20)

            if response.status_code != 200:
                logger.warning(f"RemoteOK returned {response.status_code}")
                return jobs

            # RemoteOK sometimes returns HTML instead of JSON when it detects bots
            content_type = response.headers.get("Content-Type", "")
            if "html" in content_type.lower():
                logger.warning("RemoteOK returned HTML instead of JSON (bot detection)")
                return jobs

            try:
                data = response.json()
            except json.JSONDecodeError:
                # Try to extract JSON from response
                text = response.text.strip()
                if text.startswith('['):
                    # Sometimes there's trailing HTML
                    bracket_end = text.rfind(']')
                    if bracket_end > 0:
                        try:
                            data = json.loads(text[:bracket_end + 1])
                        except:
                            logger.warning("RemoteOK: Could not parse JSON")
                            return jobs
                    else:
                        logger.warning("RemoteOK: Invalid JSON response")
                        return jobs
                else:
                    logger.warning("RemoteOK: Response is not JSON")
                    return jobs

            query_lower = query.lower()
            keywords = query_lower.split()

            # First item in RemoteOK API is metadata, skip it
            items = data[1:] if len(data) > 1 else data

            for item in items:
                if len(jobs) >= max_results:
                    break

                if not isinstance(item, dict):
                    continue

                position = item.get("position", "")
                company = item.get("company", "")
                description = item.get("description", "")
                tags = item.get("tags", [])

                # Filter by relevance
                searchable = f"{position} {description} {' '.join(tags)}".lower()
                if not any(kw in searchable for kw in keywords):
                    # Also check broader cyber/security terms
                    if not any(kw in searchable for kw in ["security", "cyber", "soc", "incident", "forensic"]):
                        continue

                job_id = generate_job_id(position, company, item.get("url", ""))

                # Clean HTML from description
                desc_clean = ""
                if description:
                    try:
                        desc_clean = BeautifulSoup(description, 'lxml').get_text()[:2000]
                    except:
                        desc_clean = re.sub(r'<[^>]+>', '', description)[:2000]

                job = JobPosting(
                    job_id=job_id, title=position, company=company,
                    location="Remote",
                    description=desc_clean,
                    salary_range=item.get("salary", ""),
                    required_skills=tags[:10] if isinstance(tags, list) else [],
                    application_url=item.get("url", f"https://remoteok.com/remote-jobs/{item.get('id', '')}"),
                    source_board="RemoteOK",
                    is_remote=True,
                    posted_date=item.get("date", ""),
                    scraped_at=datetime.now().isoformat(),
                )
                jobs.append(job)

            logger.info(f"RemoteOK: Found {len(jobs)} jobs")
        except Exception as e:
            logger.error(f"RemoteOK search failed: {e}")
        return jobs

    # ================================================================
    # LINKEDIN (public listings - this one works well)
    # ================================================================

    def search_linkedin(self, query: str, location: str,
                        max_results: int = 25) -> list[JobPosting]:
        """Scrape LinkedIn public job listings."""
        jobs = []
        try:
            # LinkedIn public job search - more reliable endpoint
            params = {
                "keywords": query,
                "location": location,
                "f_TPR": "r604800",  # Past week
                "f_E": "1,2,3",  # Entry, Associate, Mid-Senior
                "sortBy": "DD",
                "start": 0,
            }
            url = "https://www.linkedin.com/jobs/search/"
            human_delay(2, 5)
            response = self.session.get(url, params=params, timeout=20)

            if response.status_code != 200:
                logger.warning(f"LinkedIn returned {response.status_code}")
                # Try alternate URL format
                params2 = {"keywords": query, "location": location, "trk": "public_jobs_jobs-search-bar_search-submit",
                           "f_TPR": "r604800", "sortBy": "DD"}
                url2 = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
                human_delay(1, 3)
                response = self.session.get(url2, params=params2, timeout=20)
                if response.status_code != 200:
                    return jobs

            soup = BeautifulSoup(response.text, 'lxml')
            cards = soup.select('.base-card, .job-search-card, li')

            for card in cards[:max_results]:
                try:
                    title_el = card.select_one('.base-search-card__title, h3.base-search-card__title')
                    company_el = card.select_one('.base-search-card__subtitle, h4.base-search-card__subtitle')
                    location_el = card.select_one('.job-search-card__location, .base-search-card__metadata')
                    link_el = card.select_one('a.base-card__full-link, a[href*="/jobs/view"]')
                    date_el = card.select_one('time')

                    if not title_el:
                        continue

                    title = title_el.get_text(strip=True)
                    company = company_el.get_text(strip=True) if company_el else "Unknown"
                    loc = location_el.get_text(strip=True) if location_el else location
                    link = link_el.get('href', '') if link_el else ''
                    posted = date_el.get('datetime', '') if date_el else ''

                    if not title or len(title) < 3:
                        continue

                    job_id = generate_job_id(title, company, link)

                    job = JobPosting(
                        job_id=job_id, title=title, company=company,
                        location=loc,
                        application_url=link.split('?')[0] if link else '',
                        source_board="LinkedIn",
                        is_remote="remote" in loc.lower(),
                        posted_date=posted,
                        scraped_at=datetime.now().isoformat(),
                    )
                    jobs.append(job)
                except Exception as e:
                    logger.debug(f"LinkedIn parse error: {e}")
                    continue

            logger.info(f"LinkedIn: Found {len(jobs)} jobs")
        except Exception as e:
            logger.error(f"LinkedIn search failed: {e}")
        return jobs

    # ================================================================
    # DICE (improved selectors)
    # ================================================================

    def search_dice(self, query: str, location: str,
                    max_results: int = 25) -> list[JobPosting]:
        """Search Dice for tech/cybersecurity jobs."""
        jobs = []
        try:
            # Dice API endpoint
            url = "https://job-search-api.svc.dhigroupinc.com/v1/dice/jobs/search"
            params = {
                "q": query,
                "location": location,
                "radius": "50",
                "page": "1",
                "pageSize": str(max_results),
                "fields": "id|jobId|title|summary|date|company|location|salary",
                "filters.postedDate": "ONE_WEEK",
            }
            headers = {
                "x-api-key": "1YAt0R9wBg4WfsF9VB2778F5CHLAPMVW3WAZcKd8",  # Dice public API key
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/122.0.0.0",
            }
            human_delay(1, 3)
            response = requests.get(url, params=params, headers=headers, timeout=15)

            if response.status_code == 200:
                try:
                    data = response.json()
                    results = data.get("data", [])
                    for r in results[:max_results]:
                        title = r.get("title", "")
                        company = r.get("company", {}).get("name", "") if isinstance(r.get("company"), dict) else r.get("company", "")
                        loc = r.get("location", "")
                        if isinstance(loc, dict):
                            loc = loc.get("city", "") + ", " + loc.get("state", "")
                        job_url = f"https://www.dice.com/job-detail/{r.get('id', r.get('jobId', ''))}"

                        if title:
                            job_id = generate_job_id(title, company, job_url)
                            job = JobPosting(
                                job_id=job_id, title=title, company=company,
                                location=loc,
                                description=r.get("summary", "")[:2000],
                                salary_range=r.get("salary", ""),
                                application_url=job_url,
                                source_board="Dice",
                                scraped_at=datetime.now().isoformat(),
                            )
                            jobs.append(job)
                except json.JSONDecodeError:
                    logger.warning("Dice: JSON parse failed, trying HTML fallback")
            else:
                logger.warning(f"Dice API returned {response.status_code}, trying HTML")

            # HTML fallback
            if not jobs:
                url_html = "https://www.dice.com/jobs"
                params_html = {"q": query, "location": location, "radius": "30", "pageSize": str(max_results)}
                human_delay(1, 2)
                response = self.session.get(url_html, params=params_html, timeout=15)
                if response.status_code == 200:
                    soup = BeautifulSoup(response.text, 'lxml')
                    cards = soup.select('dhi-search-card, [class*="card"]')
                    for card in cards[:max_results]:
                        title_el = card.select_one('a[data-cy="card-title-link"], .card-title a, a.cardTitle')
                        company_el = card.select_one('[data-cy="search-result-company-name"], .card-company, a.companyLink')
                        if title_el:
                            title = title_el.get_text(strip=True)
                            company = company_el.get_text(strip=True) if company_el else ""
                            link = title_el.get('href', '')
                            if link and not link.startswith('http'):
                                link = f"https://www.dice.com{link}"
                            job_id = generate_job_id(title, company, link)
                            job = JobPosting(
                                job_id=job_id, title=title, company=company,
                                application_url=link, source_board="Dice",
                                scraped_at=datetime.now().isoformat(),
                            )
                            jobs.append(job)

            logger.info(f"Dice: Found {len(jobs)} jobs")
        except Exception as e:
            logger.error(f"Dice search failed: {e}")
        return jobs

    # ================================================================
    # GOOGLE JOBS
    # ================================================================

    def search_google_jobs(self, query: str, location: str,
                           max_results: int = 25) -> list[JobPosting]:
        """Search via Google Jobs."""
        jobs = []
        try:
            # Use SerpAPI-like Google search for jobs
            search_query = f"{query} jobs near {location}"
            url = "https://www.google.com/search"
            params = {"q": search_query, "ibp": "htl;jobs", "gl": "us"}
            human_delay(2, 4)

            client = scraper if scraper else self.session
            response = client.get(url, params=params, timeout=15)

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, 'lxml')
                # Google embeds job data in various ways
                for script in soup.find_all('script'):
                    text = script.string or ""
                    # Look for structured job data
                    if '"title"' in text and '"company_name"' in text:
                        try:
                            matches = re.findall(r'\{[^{}]*"title"\s*:\s*"[^"]+"\s*.*?"company_name"\s*:\s*"[^"]+"\s*[^{}]*\}', text)
                            for match in matches[:max_results]:
                                try:
                                    data = json.loads(match)
                                    title = data.get("title", "")
                                    company = data.get("company_name", "")
                                    if title and company:
                                        job_id = generate_job_id(title, company)
                                        job = JobPosting(
                                            job_id=job_id, title=title, company=company,
                                            location=data.get("location", location),
                                            source_board="Google Jobs",
                                            scraped_at=datetime.now().isoformat(),
                                        )
                                        jobs.append(job)
                                except:
                                    continue
                        except:
                            continue

            logger.info(f"Google Jobs: Found {len(jobs)} jobs")
        except Exception as e:
            logger.error(f"Google Jobs search failed: {e}")
        return jobs

    # ================================================================
    # BUILTIN
    # ================================================================

    def search_builtin(self, query: str, max_results: int = 25) -> list[JobPosting]:
        """Search BuiltIn for tech jobs."""
        jobs = []
        try:
            url = f"https://builtin.com/jobs/remote"
            params = {"search": query}
            human_delay(1, 3)
            client = scraper if scraper else self.session
            response = client.get(url, params=params, timeout=15)

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, 'lxml')
                cards = soup.select('[data-id="job-card"], .job-card, div[class*="job-listing"]')

                for card in cards[:max_results]:
                    title_el = card.select_one('h2 a, .job-title a, a[class*="title"]')
                    company_el = card.select_one('.company-name, [class*="company"]')
                    location_el = card.select_one('.job-location, [class*="location"]')

                    if not title_el:
                        continue

                    title = title_el.get_text(strip=True)
                    company = company_el.get_text(strip=True) if company_el else ""
                    link = title_el.get('href', '')
                    if link and not link.startswith('http'):
                        link = f"https://builtin.com{link}"

                    job_id = generate_job_id(title, company, link)
                    job = JobPosting(
                        job_id=job_id, title=title, company=company,
                        location=location_el.get_text(strip=True) if location_el else "Remote",
                        application_url=link, source_board="BuiltIn",
                        scraped_at=datetime.now().isoformat(),
                    )
                    jobs.append(job)

            logger.info(f"BuiltIn: Found {len(jobs)} jobs")
        except Exception as e:
            logger.error(f"BuiltIn search failed: {e}")
        return jobs

    # ================================================================
    # ZIPRECRUITER
    # ================================================================

    def search_ziprecruiter(self, query: str, location: str,
                            max_results: int = 25) -> list[JobPosting]:
        """Search ZipRecruiter."""
        jobs = []
        try:
            url = "https://www.ziprecruiter.com/jobs-search"
            params = {"search": query, "location": location, "days": "7"}
            human_delay(1, 3)
            client = scraper if scraper else self.session
            response = client.get(url, params=params, timeout=15)

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, 'lxml')
                cards = soup.select('.job_content, article[class*="job"], div[class*="job-listing"]')

                for card in cards[:max_results]:
                    title_el = card.select_one('.job_title a, h2 a, a[class*="job_link"]')
                    company_el = card.select_one('.hiring_company, [class*="company"]')
                    location_el = card.select_one('.job_location, [class*="location"]')

                    if not title_el:
                        continue

                    title = title_el.get_text(strip=True)
                    company = company_el.get_text(strip=True) if company_el else ""
                    link = title_el.get('href', '')

                    job_id = generate_job_id(title, company, link)
                    job = JobPosting(
                        job_id=job_id, title=title, company=company,
                        location=location_el.get_text(strip=True) if location_el else location,
                        application_url=link, source_board="ZipRecruiter",
                        scraped_at=datetime.now().isoformat(),
                    )
                    jobs.append(job)

            logger.info(f"ZipRecruiter: Found {len(jobs)} jobs")
        except Exception as e:
            logger.error(f"ZipRecruiter search failed: {e}")
        return jobs

    # ================================================================
    # ENRICH JOB DETAILS
    # ================================================================

    def enrich_job(self, job: JobPosting) -> JobPosting:
        """Fetch full job description from URL."""
        if not job.application_url:
            return job

        try:
            human_delay(2, 4)
            client = scraper if scraper else self.session
            response = client.get(job.application_url, timeout=15)

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, 'lxml')
                for tag in soup(['script', 'style', 'nav', 'footer', 'header']):
                    tag.decompose()

                desc_selectors = [
                    '#job-details', '.job-description', '[class*="description"]',
                    '[class*="job-detail"]', '.posting-content', '#jobDescriptionText',
                    '.show-more-less-html__markup', 'article', '.content-body', 'main',
                ]
                for selector in desc_selectors:
                    desc_el = soup.select_one(selector)
                    if desc_el and len(desc_el.get_text(strip=True)) > 100:
                        job.description = desc_el.get_text(separator='\n', strip=True)[:5000]
                        break

                if not job.description:
                    body = soup.find('body')
                    if body:
                        job.description = body.get_text(separator='\n', strip=True)[:3000]

                # Re-check visa eligibility with full description
                job = self.check_visa_eligibility(job)

            logger.debug(f"Enriched: {job.title} at {job.company} ({'BLOCKED' if job.visa_blocked else 'OK'})")
        except Exception as e:
            logger.debug(f"Enrich failed for {job.application_url}: {e}")

        return job

    def enrich_all(self, jobs: list[JobPosting], max_enrich: int = 50) -> list[JobPosting]:
        """Enrich top jobs with full descriptions and re-filter for visa."""
        from rich.progress import Progress
        enriched = []
        blocked = 0

        with Progress() as progress:
            task = progress.add_task("[cyan]Fetching job details...", total=min(len(jobs), max_enrich))
            for job in jobs[:max_enrich]:
                job = self.enrich_job(job)
                if not job.visa_blocked:
                    enriched.append(job)
                else:
                    blocked += 1
                progress.advance(task)

        if blocked > 0:
            logger.info(f"Enrichment visa filter removed {blocked} more jobs")

        return enriched
