"""
JobHunter AI — Auto Applicant Module
Playwright-based automated form filling and job application submission.
Handles multi-step applications with AI-powered Q&A.
"""

import re
import time
import random
from pathlib import Path
from datetime import datetime
from typing import Optional
from loguru import logger

try:
    from playwright.sync_api import sync_playwright, Page, Browser, BrowserContext
except ImportError:
    logger.warning("Playwright not installed. Run: pip install playwright && playwright install chromium")

from core import Config, DATA_DIR, human_delay
from modules.ai_brain import AIBrain


class AutoApplicant:
    """Automated job application engine using browser automation."""

    def __init__(self, ai_brain: AIBrain = None):
        self.cfg = Config()
        self.profile = self.cfg.get("profile", default={})
        self.ai = ai_brain or AIBrain()
        self.auto_cfg = self.cfg.get("automation", default={})
        self.headless = self.auto_cfg.get("headless", False)
        self.screenshot_dir = Path(self.auto_cfg.get("screenshot_dir", "data/screenshots"))
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None

    def start_browser(self):
        """Launch browser with anti-detection measures."""
        pw = sync_playwright().start()
        self.browser = pw.chromium.launch(
            headless=self.headless,
            args=[
                '--disable-blink-features=AutomationControlled',
                '--no-sandbox',
                '--disable-dev-shm-usage',
            ]
        )
        self.context = self.browser.new_context(
            viewport={"width": 1366, "height": 768},
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/120.0.0.0 Safari/537.36"),
            locale="en-US",
        )
        # Anti-detection scripts
        self.context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3]});
            window.chrome = {runtime: {}};
        """)
        self.page = self.context.new_page()
        logger.info("Browser started with anti-detection")

    def stop_browser(self):
        if self.browser:
            self.browser.close()

    # ================================================================
    # FORM DETECTION & FILLING
    # ================================================================

    def detect_form_fields(self) -> list[dict]:
        """Detect all fillable form fields on the current page."""
        fields = self.page.evaluate("""() => {
            const fields = [];
            
            // Text inputs
            document.querySelectorAll('input[type="text"], input[type="email"], '
                + 'input[type="tel"], input[type="url"], input[type="number"], '
                + 'input:not([type])').forEach(el => {
                fields.push({
                    type: el.type || 'text',
                    name: el.name || el.id || '',
                    label: (el.labels && el.labels[0]) ? el.labels[0].textContent.trim() : 
                           el.placeholder || el.getAttribute('aria-label') || '',
                    selector: el.id ? '#' + el.id : `input[name="${el.name}"]`,
                    value: el.value,
                    required: el.required,
                });
            });
            
            // Textareas
            document.querySelectorAll('textarea').forEach(el => {
                fields.push({
                    type: 'textarea',
                    name: el.name || el.id || '',
                    label: (el.labels && el.labels[0]) ? el.labels[0].textContent.trim() :
                           el.placeholder || el.getAttribute('aria-label') || '',
                    selector: el.id ? '#' + el.id : `textarea[name="${el.name}"]`,
                    value: el.value,
                    required: el.required,
                });
            });
            
            // Selects
            document.querySelectorAll('select').forEach(el => {
                const options = Array.from(el.options).map(o => ({
                    value: o.value, text: o.textContent.trim()
                }));
                fields.push({
                    type: 'select',
                    name: el.name || el.id || '',
                    label: (el.labels && el.labels[0]) ? el.labels[0].textContent.trim() : '',
                    selector: el.id ? '#' + el.id : `select[name="${el.name}"]`,
                    options: options,
                    required: el.required,
                });
            });
            
            // File inputs (for resume upload)
            document.querySelectorAll('input[type="file"]').forEach(el => {
                fields.push({
                    type: 'file',
                    name: el.name || el.id || '',
                    label: (el.labels && el.labels[0]) ? el.labels[0].textContent.trim() : 'Upload',
                    selector: el.id ? '#' + el.id : `input[type="file"][name="${el.name}"]`,
                    accept: el.accept || '',
                });
            });
            
            // Radio buttons
            document.querySelectorAll('input[type="radio"]').forEach(el => {
                fields.push({
                    type: 'radio',
                    name: el.name || '',
                    label: (el.labels && el.labels[0]) ? el.labels[0].textContent.trim() : '',
                    selector: el.id ? '#' + el.id : `input[type="radio"][name="${el.name}"]`,
                    value: el.value,
                });
            });
            
            // Checkboxes
            document.querySelectorAll('input[type="checkbox"]').forEach(el => {
                fields.push({
                    type: 'checkbox',
                    name: el.name || '',
                    label: (el.labels && el.labels[0]) ? el.labels[0].textContent.trim() : '',
                    selector: el.id ? '#' + el.id : `input[type="checkbox"][name="${el.name}"]`,
                    checked: el.checked,
                });
            });
            
            return fields;
        }""")
        return fields

    def smart_fill_field(self, field: dict, job_data: dict) -> str:
        """Use AI + pattern matching to determine the right value for a field."""
        label = field.get("label", "").lower()
        name = field.get("name", "").lower()
        field_key = f"{label} {name}"

        # Direct mapping for common fields
        direct_maps = {
            "first_name|first name|fname|given": self.profile.get("first_name", ""),
            "last_name|last name|lname|surname|family": self.profile.get("last_name", ""),
            "email|e-mail": self.profile.get("email", ""),
            "phone|telephone|mobile|cell": self.profile.get("phone", ""),
            "linkedin|linked in": self.profile.get("linkedin_url", ""),
            "github|git hub": self.profile.get("github_url", ""),
            "portfolio|website|personal site": self.profile.get("portfolio_url", ""),
            "city|location|address": self.profile.get("location", ""),
        }

        for pattern, value in direct_maps.items():
            if any(p in field_key for p in pattern.split("|")):
                return value

        # For dropdowns - try to match options
        if field.get("type") == "select" and field.get("options"):
            options = field["options"]
            # Experience level
            if any(kw in field_key for kw in ["experience", "years", "level"]):
                years = str(self.profile.get("years_experience", 2))
                for opt in options:
                    if years in opt.get("text", "") or years in opt.get("value", ""):
                        return opt["value"]
                # Default to first non-empty option
                for opt in options:
                    if opt.get("value"):
                        return opt["value"]

        # For complex questions, use AI
        if field.get("type") in ("textarea",) or len(label) > 30:
            answer = self.ai.answer_application_question(
                field.get("label", field.get("name", "")),
                job_data,
                self.profile
            )
            return answer

        return ""

    def fill_application_form(self, job_data: dict, resume_path: str = None):
        """Detect and fill all form fields on the application page."""
        fields = self.detect_form_fields()
        logger.info(f"Detected {len(fields)} form fields")

        for field in fields:
            try:
                selector = field.get("selector", "")
                if not selector:
                    continue

                if field["type"] == "file":
                    # Upload resume
                    if resume_path and Path(resume_path).exists():
                        self.page.set_input_files(selector, resume_path)
                        logger.info(f"Uploaded resume: {resume_path}")
                    continue

                if field["type"] in ("radio", "checkbox"):
                    # Handle radio/checkbox with AI decision
                    label = field.get("label", "").lower()
                    if any(kw in label for kw in ["agree", "terms", "acknowledge", "consent"]):
                        self.page.check(selector)
                    continue

                value = self.smart_fill_field(field, job_data)
                if not value:
                    continue

                # Human-like typing
                if field["type"] == "select":
                    self.page.select_option(selector, value=value)
                else:
                    element = self.page.locator(selector)
                    element.click()
                    human_delay(0.3, 0.7)
                    element.fill("")  # Clear first
                    # Type character by character for anti-detection
                    if self.auto_cfg.get("randomize_typing_speed", True):
                        for char in value:
                            element.type(char, delay=random.randint(30, 120))
                    else:
                        element.fill(value)

                human_delay(0.5, 1.5)
                logger.debug(f"Filled '{field.get('label', field.get('name', ''))}' → {value[:50]}...")

            except Exception as e:
                logger.debug(f"Could not fill field {field.get('name', '')}: {e}")
                continue

    def apply_to_job(self, job_data: dict, resume_path: str = None,
                     dry_run: bool = False) -> dict:
        """Full application flow for a single job."""
        result = {
            "success": False,
            "job_id": job_data.get("job_id", ""),
            "url": job_data.get("application_url", ""),
            "timestamp": datetime.now().isoformat(),
            "screenshots": [],
        }

        if not job_data.get("application_url"):
            logger.warning("No application URL provided")
            result["error"] = "No application URL"
            return result

        try:
            if not self.page:
                self.start_browser()

            # Navigate to application
            self.page.goto(job_data["application_url"], wait_until="domcontentloaded",
                           timeout=30000)
            human_delay(2, 4)

            # Screenshot before filling
            if self.auto_cfg.get("screenshot_on_apply", True):
                ss_path = str(self.screenshot_dir / f"{job_data.get('job_id', 'unknown')}_before.png")
                self.page.screenshot(path=ss_path)
                result["screenshots"].append(ss_path)

            # Look for "Apply" / "Easy Apply" button
            apply_buttons = [
                'button:has-text("Apply")', 'a:has-text("Apply")',
                'button:has-text("Easy Apply")', '[class*="apply"]',
                'button:has-text("Submit Application")',
            ]
            for btn_selector in apply_buttons:
                try:
                    btn = self.page.locator(btn_selector).first
                    if btn.is_visible():
                        btn.click()
                        human_delay(2, 4)
                        break
                except:
                    continue

            # Fill the form
            self.fill_application_form(job_data, resume_path)

            # Screenshot after filling
            if self.auto_cfg.get("screenshot_on_apply", True):
                ss_path = str(self.screenshot_dir / f"{job_data.get('job_id', 'unknown')}_filled.png")
                self.page.screenshot(path=ss_path, full_page=True)
                result["screenshots"].append(ss_path)

            if dry_run:
                logger.info(f"DRY RUN: Would submit application for {job_data.get('title', '')}")
                result["success"] = True
                result["dry_run"] = True
                return result

            # Try to find and click submit button
            submit_buttons = [
                'button[type="submit"]', 'button:has-text("Submit")',
                'button:has-text("Apply")', 'input[type="submit"]',
                'button:has-text("Send Application")',
            ]
            for btn_selector in submit_buttons:
                try:
                    btn = self.page.locator(btn_selector).first
                    if btn.is_visible():
                        btn.click()
                        human_delay(3, 5)
                        result["success"] = True
                        logger.info(f"✅ Applied to: {job_data.get('title', '')} at {job_data.get('company', '')}")
                        break
                except:
                    continue

            # Screenshot after submission
            if self.auto_cfg.get("screenshot_on_apply", True):
                ss_path = str(self.screenshot_dir / f"{job_data.get('job_id', 'unknown')}_after.png")
                self.page.screenshot(path=ss_path)
                result["screenshots"].append(ss_path)

        except Exception as e:
            logger.error(f"Application failed for {job_data.get('title', '')}: {e}")
            result["error"] = str(e)

        return result

    def batch_apply(self, jobs: list[dict], resume_paths: dict = None,
                    dry_run: bool = True, max_applications: int = None) -> list[dict]:
        """Apply to multiple jobs in sequence."""
        max_daily = max_applications or self.cfg.get("job_search", "max_daily_applications", default=25)
        results = []

        try:
            self.start_browser()

            for i, job in enumerate(jobs[:max_daily]):
                logger.info(f"[{i+1}/{min(len(jobs), max_daily)}] Applying to: {job.get('title', '')} at {job.get('company', '')}")

                resume_path = None
                if resume_paths and job.get("job_id") in resume_paths:
                    resume_path = resume_paths[job["job_id"]]

                result = self.apply_to_job(job, resume_path, dry_run=dry_run)
                results.append(result)

                # Random delay between applications
                if i < len(jobs) - 1:
                    delay = random.uniform(10, 30)
                    logger.info(f"Waiting {delay:.0f}s before next application...")
                    time.sleep(delay)

        finally:
            self.stop_browser()

        success_count = sum(1 for r in results if r.get("success"))
        logger.info(f"Batch complete: {success_count}/{len(results)} successful")
        return results
