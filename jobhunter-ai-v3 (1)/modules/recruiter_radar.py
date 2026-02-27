"""
JobHunter AI — Recruiter Radar Module
Finds recruiter/hiring manager emails and automates personalized outreach.
Uses free methods: LinkedIn scraping, email pattern guessing, Hunter.io free tier.
"""

import re
import json
import smtplib
import time
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from loguru import logger

import requests
from bs4 import BeautifulSoup

from core import Config, DATA_DIR
from modules.ai_brain import AIBrain


class RecruiterRadar:
    """Find recruiter emails and manage outreach campaigns."""

    def __init__(self, ai_brain: AIBrain = None):
        self.cfg = Config()
        self.profile = self.cfg.get("profile", default={})
        self.email_cfg = self.cfg.get("email", default={})
        self.ai = ai_brain or AIBrain()
        self.outreach_log_path = DATA_DIR / "outreach_log.json"
        self.outreach_log = self._load_outreach_log()

    def _load_outreach_log(self) -> list:
        if self.outreach_log_path.exists():
            try:
                with open(self.outreach_log_path) as f:
                    return json.load(f)
            except:
                return []
        return []

    def _save_outreach_log(self):
        with open(self.outreach_log_path, 'w') as f:
            json.dump(self.outreach_log, f, indent=2)

    # ================================================================
    # EMAIL DISCOVERY
    # ================================================================

    def find_recruiter_email(self, company: str, recruiter_name: str = "",
                              domain: str = "") -> list[dict]:
        """Find recruiter emails using multiple free methods."""
        candidates = []

        # Method 1: Guess company domain
        if not domain:
            domain = self._guess_company_domain(company)

        if domain:
            # Method 2: Try common email patterns
            if recruiter_name:
                patterns = self._generate_email_patterns(recruiter_name, domain)
                for email in patterns:
                    candidates.append({
                        "email": email,
                        "source": "pattern_guess",
                        "confidence": 0.5,
                        "name": recruiter_name,
                    })

            # Method 3: Search for public HR/recruiting emails
            generic_emails = self._find_generic_recruiting_emails(domain, company)
            candidates.extend(generic_emails)

        # Method 4: Search LinkedIn for recruiter names at company
        if not recruiter_name:
            linkedin_results = self._search_linkedin_recruiters(company)
            if linkedin_results and domain:
                for person in linkedin_results:
                    patterns = self._generate_email_patterns(person["name"], domain)
                    for email in patterns[:2]:
                        candidates.append({
                            "email": email,
                            "source": "linkedin_pattern",
                            "confidence": 0.4,
                            "name": person["name"],
                            "title": person.get("title", ""),
                        })

        # Method 5: Verify emails that look promising
        verified = []
        for candidate in candidates:
            is_valid = self._verify_email_format(candidate["email"])
            candidate["format_valid"] = is_valid
            if is_valid:
                verified.append(candidate)

        logger.info(f"Found {len(verified)} potential recruiter emails for {company}")
        return verified

    def _guess_company_domain(self, company: str) -> str:
        """Guess company's email domain from company name."""
        # Clean company name
        clean = company.lower().strip()
        clean = re.sub(r'\s*(inc|llc|ltd|corp|co|company|technologies|tech|systems)\.?\s*$',
                       '', clean, flags=re.IGNORECASE)
        clean = re.sub(r'[^a-z0-9]', '', clean)

        # Common patterns
        domains = [
            f"{clean}.com",
            f"{clean}.io",
            f"{clean}.co",
        ]

        # Try to verify which domain exists
        for domain in domains:
            try:
                import socket
                socket.getaddrinfo(domain, None)
                return domain
            except:
                continue

        return domains[0] if domains else ""

    def _generate_email_patterns(self, name: str, domain: str) -> list[str]:
        """Generate common email patterns from name."""
        parts = name.lower().strip().split()
        if len(parts) < 2:
            return [f"{parts[0]}@{domain}"] if parts else []

        first = parts[0]
        last = parts[-1]
        fi = first[0]
        li = last[0]

        return [
            f"{first}.{last}@{domain}",
            f"{first}{last}@{domain}",
            f"{fi}{last}@{domain}",
            f"{first}.{li}@{domain}",
            f"{first}_{last}@{domain}",
            f"{first}@{domain}",
            f"{last}.{first}@{domain}",
        ]

    def _find_generic_recruiting_emails(self, domain: str, company: str) -> list[dict]:
        """Find generic recruiting emails (careers@, hr@, etc.)."""
        generic_prefixes = ["careers", "hr", "recruiting", "talent", "jobs", "hiring", "people"]
        results = []
        for prefix in generic_prefixes:
            email = f"{prefix}@{domain}"
            results.append({
                "email": email,
                "source": "generic_pattern",
                "confidence": 0.3,
                "name": f"{company} {prefix.title()} Team",
            })
        return results

    def _search_linkedin_recruiters(self, company: str) -> list[dict]:
        """Search for recruiters at a company via Google/LinkedIn public profiles."""
        recruiters = []
        try:
            query = f'site:linkedin.com/in "{company}" recruiter OR "talent acquisition" OR "hiring manager"'
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"
            }
            response = requests.get(
                "https://www.google.com/search",
                params={"q": query, "num": 5},
                headers=headers,
                timeout=10
            )

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, 'lxml')
                for result in soup.select('.g h3, h3'):
                    text = result.get_text(strip=True)
                    # Try to extract name from LinkedIn title format: "Name - Title - Company"
                    parts = text.split(' - ')
                    if len(parts) >= 2 and 'linkedin' not in parts[0].lower():
                        recruiters.append({
                            "name": parts[0].strip(),
                            "title": parts[1].strip() if len(parts) > 1 else "",
                        })

            logger.info(f"LinkedIn: Found {len(recruiters)} potential recruiters at {company}")
        except Exception as e:
            logger.debug(f"LinkedIn recruiter search failed: {e}")
        return recruiters[:5]

    def _verify_email_format(self, email: str) -> bool:
        """Basic email format validation."""
        pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        return bool(re.match(pattern, email))

    # ================================================================
    # EMAIL SENDING
    # ================================================================

    def send_email(self, to_email: str, subject: str, body: str,
                   attachments: list[str] = None, cc: str = None) -> bool:
        """Send email via SMTP (Gmail)."""
        try:
            msg = MIMEMultipart()
            msg['From'] = f"{self.email_cfg.get('sender_name', '')} <{self.email_cfg.get('sender_email', '')}>"
            msg['To'] = to_email
            msg['Subject'] = subject
            if cc:
                msg['Cc'] = cc

            # HTML body
            html_body = body.replace('\n', '<br>')
            msg.attach(MIMEText(html_body, 'html'))

            # Attachments
            if attachments:
                for filepath in attachments:
                    if Path(filepath).exists():
                        with open(filepath, 'rb') as f:
                            part = MIMEBase('application', 'octet-stream')
                            part.set_payload(f.read())
                            encoders.encode_base64(part)
                            part.add_header(
                                'Content-Disposition',
                                f'attachment; filename="{Path(filepath).name}"'
                            )
                            msg.attach(part)

            # Send
            with smtplib.SMTP(
                self.email_cfg.get("smtp_server", "smtp.gmail.com"),
                self.email_cfg.get("smtp_port", 587)
            ) as server:
                server.starttls()
                server.login(
                    self.email_cfg.get("sender_email", ""),
                    self.email_cfg.get("app_password", "")
                )
                server.send_message(msg)

            logger.info(f"Email sent to {to_email}: {subject}")
            return True

        except Exception as e:
            logger.error(f"Email send failed to {to_email}: {e}")
            return False

    def send_recruiter_outreach(self, recruiter: dict, job_data: dict,
                                 resume_path: str = None,
                                 email_type: str = "initial") -> dict:
        """Craft and send a personalized recruiter email."""
        # Check daily limit
        today = datetime.now().strftime("%Y-%m-%d")
        today_count = sum(1 for log in self.outreach_log
                          if log.get("date") == today and log.get("type") == "sent")
        max_daily = self.email_cfg.get("max_emails_per_day", 20)

        if today_count >= max_daily:
            logger.warning(f"Daily email limit reached ({max_daily})")
            return {"success": False, "error": "Daily limit reached"}

        # Check if already emailed this person about this job
        for log in self.outreach_log:
            if (log.get("to_email") == recruiter.get("email") and
                log.get("job_id") == job_data.get("job_id")):
                if email_type == "initial":
                    logger.info(f"Already contacted {recruiter.get('email')} about this job")
                    return {"success": False, "error": "Already contacted"}

        # Generate email content via AI
        email_content = self.ai.craft_recruiter_email(
            recruiter.get("name", "Hiring Manager"),
            job_data,
            self.profile,
            email_type=email_type
        )

        subject = email_content.get("subject", f"Re: {job_data.get('title', '')} Opportunity")
        body = email_content.get("body", "")

        if not body:
            logger.error("Failed to generate email content")
            return {"success": False, "error": "AI generation failed"}

        # Add email signature
        signature = f"""
<br><br>Best regards,<br>
{self.profile.get('first_name', '')} {self.profile.get('last_name', '')}<br>
{self.profile.get('email', '')}<br>
{self.profile.get('phone', '')}
"""
        if self.profile.get('linkedin_url'):
            signature += f'<a href="{self.profile["linkedin_url"]}">LinkedIn</a> | '
        if self.profile.get('github_url'):
            signature += f'<a href="{self.profile["github_url"]}">GitHub</a>'

        body += signature

        # Attachments
        attachments = []
        if resume_path and Path(resume_path).exists():
            attachments.append(resume_path)

        # Send
        success = self.send_email(
            recruiter.get("email", ""),
            subject,
            body,
            attachments=attachments
        )

        # Log the outreach
        log_entry = {
            "date": today,
            "timestamp": datetime.now().isoformat(),
            "to_email": recruiter.get("email", ""),
            "to_name": recruiter.get("name", ""),
            "company": job_data.get("company", ""),
            "job_title": job_data.get("title", ""),
            "job_id": job_data.get("job_id", ""),
            "type": "sent" if success else "failed",
            "email_type": email_type,
            "subject": subject,
        }
        self.outreach_log.append(log_entry)
        self._save_outreach_log()

        return {"success": success, "log": log_entry}

    def check_follow_ups(self) -> list[dict]:
        """Check which sent emails need follow-up."""
        follow_up_days = self.email_cfg.get("follow_up_days", 5)
        max_follow_ups = self.email_cfg.get("max_follow_ups", 2)
        cutoff = datetime.now() - timedelta(days=follow_up_days)

        needs_follow_up = []
        for log in self.outreach_log:
            if log.get("type") != "sent" or log.get("email_type") == "follow_up":
                continue

            sent_date = datetime.fromisoformat(log.get("timestamp", ""))
            if sent_date > cutoff:
                continue

            # Count existing follow-ups for this contact + job
            follow_up_count = sum(
                1 for l in self.outreach_log
                if l.get("to_email") == log.get("to_email")
                and l.get("job_id") == log.get("job_id")
                and l.get("email_type") == "follow_up"
            )

            if follow_up_count < max_follow_ups:
                needs_follow_up.append(log)

        return needs_follow_up

    def send_follow_ups(self) -> list[dict]:
        """Send follow-up emails for unanswered outreach."""
        needs_follow_up = self.check_follow_ups()
        results = []

        for log in needs_follow_up:
            job_data = {
                "company": log.get("company", ""),
                "title": log.get("job_title", ""),
                "job_id": log.get("job_id", ""),
            }
            recruiter = {
                "email": log.get("to_email", ""),
                "name": log.get("to_name", ""),
            }
            result = self.send_recruiter_outreach(
                recruiter, job_data, email_type="follow_up"
            )
            results.append(result)
            time.sleep(30)  # Delay between follow-ups

        logger.info(f"Sent {len(results)} follow-up emails")
        return results
