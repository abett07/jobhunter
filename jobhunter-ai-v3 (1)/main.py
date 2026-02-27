"""
JobHunter AI — Main Orchestrator (v2)
Fixed: Better scoring without AI, visa filtering integration, model auto-detection.
"""

import sys
import json
import time
import random
from pathlib import Path
from datetime import datetime
from loguru import logger

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.prompt import Prompt, Confirm
from rich.progress import Progress

from core import Config, banner, DATA_DIR
from modules.ai_brain import AIBrain
from modules.job_scout import JobScout, JobPosting
from modules.resume_forge import ResumeForge
from modules.auto_applicant import AutoApplicant
from modules.recruiter_radar import RecruiterRadar
from modules.tracker import ApplicationTracker

console = Console()


class JobHunterEngine:
    """Main orchestration engine."""

    def __init__(self, config_path: str = None):
        self.cfg = Config()
        if config_path:
            self.cfg.load(config_path)
        else:
            self.cfg.load()

        self.profile = self.cfg.get("profile", default={})
        self.search_cfg = self.cfg.get("job_search", default={})

        # Initialize modules
        console.print("[dim]Initializing AI Brain...[/dim]")
        self.ai = AIBrain()

        if self.ai.is_available():
            console.print(f"[green]✅ AI ready: {self.ai.model}[/green]")
        else:
            console.print("[yellow]⚠️ AI unavailable — using keyword-based scoring (still works!)[/yellow]")
            console.print("[dim]  To enable AI: ollama serve → ollama pull qwen3:4b[/dim]")

        self.scout = JobScout()
        self.forge = ResumeForge(self.ai)
        self.applicant = AutoApplicant(self.ai)
        self.radar = RecruiterRadar(self.ai)
        self.tracker = ApplicationTracker()

        # Build scoring keywords from config
        self._build_scoring_keywords()

        logger.info("JobHunter Engine initialized")

    def _build_scoring_keywords(self):
        """Pre-compute scoring data from profile and config."""
        profile = self.profile
        skills = profile.get("skills", {}).get("technical", [])
        self.skill_keywords = {s.lower().strip() for s in skills if s}

        # Add derived keywords from experience
        experience_keywords = set()
        for exp in profile.get("experience", []):
            for h in exp.get("highlights", []):
                for word in h.lower().split():
                    if len(word) > 4:
                        experience_keywords.add(word)
        self.experience_keywords = experience_keywords

        self.boost_keywords = {kw.lower() for kw in self.search_cfg.get("boost_keywords", [])}
        self.avoid_keywords = {kw.lower() for kw in self.search_cfg.get("avoid_keywords", [])}
        self.target_titles = {t.lower() for t in self.search_cfg.get("target_titles", [])}
        self.priority_companies = {c.lower() for c in self.search_cfg.get("priority_companies", [])}

    # ================================================================
    # ENHANCED BASIC SCORING (works without AI)
    # ================================================================

    def _smart_score(self, job: JobPosting) -> int:
        """Smart keyword-based scoring — works even without AI."""
        score = 40  # Base score
        title_lower = job.title.lower()
        desc_lower = (job.description or "").lower()
        company_lower = job.company.lower()
        searchable = f"{title_lower} {desc_lower} {company_lower}"

        # === TITLE MATCHING (up to +25) ===
        for target in self.target_titles:
            target_words = target.split()
            # Exact match
            if target in title_lower:
                score += 25
                break
            # Partial match (most words present)
            matching_words = sum(1 for w in target_words if w in title_lower)
            if matching_words >= len(target_words) * 0.6:
                score += 15
                break

        # === SKILL MATCHING (up to +20) ===
        if desc_lower:
            matched_skills = 0
            for skill in self.skill_keywords:
                if skill in searchable:
                    matched_skills += 1
            if matched_skills > 0:
                skill_score = min(20, matched_skills * 3)
                score += skill_score

        # === BOOST KEYWORDS (up to +10) ===
        boost_count = sum(1 for kw in self.boost_keywords if kw in searchable)
        score += min(10, boost_count * 2)

        # === PRIORITY COMPANIES (+10) ===
        if any(pc in company_lower for pc in self.priority_companies):
            score += 10

        # === REMOTE BONUS (+3) ===
        if job.is_remote:
            score += 3

        # === EXPERIENCE LEVEL (+5 for entry/junior) ===
        if any(lvl in searchable for lvl in ["entry level", "junior", "associate", "early career", "0-2 years", "1-3 years"]):
            score += 5
        # Penalty for senior roles
        if any(lvl in title_lower for lvl in ["senior", "lead", "principal", "director", "vp", "manager"]):
            score -= 10

        # === AVOID KEYWORDS (penalty) ===
        for kw in self.avoid_keywords:
            if kw in searchable:
                score -= 15

        # === VISA SPONSORSHIP SIGNAL (+5) ===
        if job.sponsors_visa:
            score += 5

        # === SALARY POSTED BONUS (+2) ===
        if job.salary_range:
            score += 2

        # === EASY APPLY BONUS (+2) ===
        if job.is_easy_apply:
            score += 2

        return max(0, min(100, score))

    # ================================================================
    # FULL PIPELINE
    # ================================================================

    def run_full_pipeline(self, query: str = None, dry_run: bool = True,
                          max_applications: int = None):
        """Run the complete job hunting pipeline."""
        banner()
        max_apps = max_applications or self.search_cfg.get('max_daily_applications', 25)

        console.print(Panel(
            f"[bold]Pipeline Mode:[/bold] {'DRY RUN' if dry_run else '🔴 LIVE'}\n"
            f"[bold]Max Applications:[/bold] {max_apps}\n"
            f"[bold]AI Model:[/bold] {self.ai.model if self.ai.is_available() else 'OFFLINE (keyword scoring)'}\n"
            f"[bold]Visa Filter:[/bold] F1 STEM OPT (clearance/citizenship jobs auto-excluded)\n"
            f"[bold]Search Query:[/bold] {query or self.search_cfg.get('target_titles', [''])[0]}",
            title="🚀 Starting Full Pipeline",
            border_style="green" if dry_run else "red"
        ))

        # Step 1: Search
        console.print("\n[bold cyan]═══ STEP 1: Job Search ═══[/bold cyan]")
        jobs = self.search_jobs(query)
        if not jobs:
            console.print("[yellow]No new eligible jobs found. Try different keywords.[/yellow]")
            return

        # Step 2: Enrich top jobs
        console.print("\n[bold cyan]═══ STEP 2: Enriching Job Details ═══[/bold cyan]")
        enriched = self.scout.enrich_all(jobs, max_enrich=40)

        # Step 3: Scoring (AI or keyword-based)
        console.print("\n[bold cyan]═══ STEP 3: Scoring & Ranking ═══[/bold cyan]")
        if self.ai.is_available():
            console.print("[dim]Using AI + keyword hybrid scoring...[/dim]")
        else:
            console.print("[dim]Using keyword-based scoring (AI offline)...[/dim]")

        scored_jobs = self.score_jobs(enriched)

        # Step 4: Filter
        min_score = self.search_cfg.get("min_match_score", 55)
        qualified = [j for j in scored_jobs if j.match_score >= min_score]
        console.print(f"[green]{len(qualified)} jobs meet minimum score ({min_score})[/green]")

        if not qualified:
            console.print("[yellow]No jobs met the threshold. Showing top results:[/yellow]")
            self._show_job_table(scored_jobs[:15], title="Top Scored Jobs (below threshold)")
            # Still track them for reference
            for job in scored_jobs[:10]:
                self.tracker.add_application(job.to_dict(), status="Discovered")
            self.tracker.update_dashboard()
            return

        self._show_job_table(qualified[:20], title="✅ Qualified Jobs")

        # Step 5: Resume generation (only if AI available)
        resume_paths = {}
        if self.ai.is_available():
            console.print("\n[bold cyan]═══ STEP 4: Forging Tailored Resumes ═══[/bold cyan]")
            with Progress() as progress:
                task = progress.add_task("[cyan]Generating resumes...",
                                         total=min(len(qualified), max_apps))
                for job in qualified[:max_apps]:
                    try:
                        path = self.forge.generate(job.to_dict())
                        if path:
                            resume_paths[job.job_id] = path
                            self.forge.generate_cover_letter_doc(job.to_dict())
                    except Exception as e:
                        logger.error(f"Resume gen failed: {e}")
                    progress.advance(task)
            console.print(f"[green]Generated {len(resume_paths)} tailored resumes[/green]")
        else:
            console.print("\n[yellow]⚠️ Skipping resume tailoring (AI offline). Using base resume.[/yellow]")

        # Step 6: Apply
        console.print(f"\n[bold cyan]═══ STEP 5: {'DRY RUN' if dry_run else 'APPLYING'} ═══[/bold cyan]")
        job_dicts = [j.to_dict() for j in qualified[:max_apps]]
        results = self.applicant.batch_apply(job_dicts, resume_paths, dry_run=dry_run,
                                              max_applications=max_apps)

        # Step 7: Track
        console.print("\n[bold cyan]═══ STEP 6: Tracking Applications ═══[/bold cyan]")
        for job, result in zip(qualified[:max_apps], results):
            status = "Applied" if result.get("success") else "Discovered"
            self.tracker.add_application(
                job.to_dict(), status=status,
                resume_path=resume_paths.get(job.job_id, ""),
            )

        # Step 8: Recruiter outreach (only if AI available)
        if self.ai.is_available():
            console.print("\n[bold cyan]═══ STEP 7: Recruiter Outreach ═══[/bold cyan]")
            self.find_and_email_recruiters(qualified[:10])
        else:
            console.print("\n[dim]Skipping recruiter emails (AI offline)[/dim]")

        # Dashboard update
        self.tracker.update_dashboard()
        console.print("\n" + self.tracker.export_summary())
        console.print(Panel(
            f"[green]Pipeline complete![/green]\n"
            f"Tracker: {self.tracker.excel_path}\n"
            f"Resumes: data/resumes/\n"
            f"Logs: logs/",
            title="✅ Done"
        ))

    # ================================================================
    # INDIVIDUAL OPERATIONS
    # ================================================================

    def search_jobs(self, query: str = None) -> list[JobPosting]:
        """Search all boards."""
        titles = self.search_cfg.get("target_titles", [])
        if query:
            queries = [query]
        elif titles:
            queries = titles[:3]
        else:
            queries = ["cybersecurity analyst"]

        all_jobs = []
        for q in queries:
            console.print(f"[dim]Searching: {q}...[/dim]")
            jobs = self.scout.search_all_boards(query=q)
            all_jobs.extend(jobs)

        # Deduplicate across queries
        seen = set()
        unique = []
        for job in all_jobs:
            if job.job_id not in seen:
                seen.add(job.job_id)
                unique.append(job)

        return unique

    def score_jobs(self, jobs: list[JobPosting]) -> list[JobPosting]:
        """Score jobs using AI (if available) + keyword scoring."""
        scored = []
        ai_available = self.ai.is_available()
        ai_failures = 0

        with Progress() as progress:
            task = progress.add_task(
                "[cyan]AI scoring..." if ai_available else "[cyan]Keyword scoring...",
                total=len(jobs)
            )
            for job in jobs:
                try:
                    # Always compute keyword score
                    keyword_score = self._smart_score(job)

                    if ai_available and job.description and ai_failures < 5:
                        try:
                            match = self.ai.score_job_match(job.to_dict(), self.profile)
                            ai_score = match.get("score", 0)
                            if isinstance(ai_score, (int, float)) and 0 < ai_score <= 100:
                                # Blend: 60% AI + 40% keyword
                                job.match_score = int(ai_score * 0.6 + keyword_score * 0.4)
                            else:
                                job.match_score = keyword_score
                        except Exception as e:
                            ai_failures += 1
                            job.match_score = keyword_score
                    else:
                        job.match_score = keyword_score

                except Exception as e:
                    logger.debug(f"Scoring failed for {job.title}: {e}")
                    job.match_score = 40

                scored.append(job)
                progress.advance(task)

        if ai_failures > 0:
            console.print(f"[yellow]AI had {ai_failures} failures, used keyword scoring as fallback[/yellow]")

        return sorted(scored, key=lambda j: j.match_score, reverse=True)

    def find_and_email_recruiters(self, jobs: list[JobPosting], max_emails: int = 10):
        """Find recruiter emails and send outreach."""
        sent = 0
        for job in jobs:
            if sent >= max_emails:
                break
            try:
                recruiters = self.radar.find_recruiter_email(job.company)
                if recruiters:
                    best = max(recruiters, key=lambda r: r.get("confidence", 0))

                    import glob
                    resume_pattern = str(DATA_DIR / "resumes" / f"Resume_*{job.company.replace(' ', '_')[:20]}*")
                    matches = glob.glob(resume_pattern)
                    actual_resume = matches[0] if matches else None

                    result = self.radar.send_recruiter_outreach(
                        best, job.to_dict(), resume_path=actual_resume
                    )
                    if result.get("success"):
                        sent += 1
                        self.tracker.add_outreach(result.get("log", {}))
                        console.print(f"  [green]✉️ Emailed {best.get('name', '')} at {job.company}[/green]")
                    time.sleep(random.uniform(30, 60))
            except Exception as e:
                logger.debug(f"Outreach failed for {job.company}: {e}")

        console.print(f"[green]Sent {sent} recruiter emails[/green]")

    def research_company(self, company: str, job_title: str = ""):
        """Research a company."""
        research = self.ai.research_company(company, job_title)
        self.tracker.add_company_research(company, research)
        return research

    # ================================================================
    # DISPLAY
    # ================================================================

    def _show_job_table(self, jobs: list[JobPosting], title: str = "Jobs"):
        """Display jobs in a rich table."""
        table = Table(title=title, show_lines=True)
        table.add_column("#", style="dim", width=3)
        table.add_column("Score", justify="center", width=6)
        table.add_column("Title", width=30)
        table.add_column("Company", width=22)
        table.add_column("Location", width=18)
        table.add_column("Source", width=12)
        table.add_column("Visa", width=7)

        for i, job in enumerate(jobs, 1):
            score = str(job.match_score)
            if job.match_score >= 75:
                score_style = "[bold green]"
            elif job.match_score >= 55:
                score_style = "[yellow]"
            else:
                score_style = "[red]"

            visa_icon = "✅" if job.sponsors_visa else "❓"

            table.add_row(
                str(i),
                f"{score_style}{score}[/]",
                job.title[:30],
                job.company[:22],
                ("🌐 Remote" if job.is_remote else job.location)[:18],
                job.source_board[:12],
                visa_icon,
            )

        console.print(table)


# ================================================================
# CLI
# ================================================================

@click.group()
@click.option('--config', '-c', default=None, help='Path to config.yaml')
@click.pass_context
def cli(ctx, config):
    """🎯 JobHunter AI — Autonomous Job Application Agent"""
    ctx.ensure_object(dict)
    ctx.obj['config'] = config

@cli.command()
@click.option('--query', '-q', default=None, help='Search query')
@click.option('--dry-run/--live', default=True, help='Dry run mode (default: dry run)')
@click.option('--max-apps', '-m', default=None, type=int, help='Max applications')
@click.pass_context
def run(ctx, query, dry_run, max_apps):
    """🚀 Run the full pipeline."""
    engine = JobHunterEngine(ctx.obj.get('config'))
    engine.run_full_pipeline(query=query, dry_run=dry_run, max_applications=max_apps)

@cli.command()
@click.option('--query', '-q', default=None, help='Search query')
@click.pass_context
def search(ctx, query):
    """🔍 Search for jobs."""
    engine = JobHunterEngine(ctx.obj.get('config'))
    jobs = engine.search_jobs(query)
    if jobs:
        scored = engine.score_jobs(jobs)
        engine._show_job_table(scored[:25], title="Search Results")

@cli.command()
@click.pass_context
def stats(ctx):
    """📊 Show stats."""
    engine = JobHunterEngine(ctx.obj.get('config'))
    console.print(engine.tracker.export_summary())

@cli.command()
@click.pass_context
def follow_up(ctx):
    """✉️ Send follow-ups."""
    engine = JobHunterEngine(ctx.obj.get('config'))
    results = engine.radar.send_follow_ups()
    console.print(f"[green]Sent {len(results)} follow-ups[/green]")

@cli.command()
@click.argument('company')
@click.option('--title', '-t', default="Cybersecurity Analyst")
@click.pass_context
def research(ctx, company, title):
    """🔬 Research a company."""
    engine = JobHunterEngine(ctx.obj.get('config'))
    result = engine.research_company(company, title)
    console.print(Panel(json.dumps(result, indent=2), title=f"Research: {company}"))

@cli.command()
@click.pass_context
def dashboard(ctx):
    """🌐 Launch Streamlit dashboard."""
    import subprocess
    console.print("[cyan]Launching dashboard...[/cyan]")
    subprocess.run([sys.executable, "-m", "streamlit", "run", "dashboard.py",
                    "--server.port", "8501"])

@cli.command()
@click.pass_context
def models(ctx):
    """🤖 Show available Ollama models."""
    try:
        import ollama
        response = ollama.list()
        models_list = response.get("models", [])
        if models_list:
            table = Table(title="Available Ollama Models")
            table.add_column("Name")
            table.add_column("Size")
            table.add_column("Modified")
            for m in models_list:
                name = m.get("name", "unknown")
                size = m.get("size", 0)
                size_gb = f"{size / 1e9:.1f} GB" if size else "?"
                modified = m.get("modified_at", "")[:10]
                table.add_row(name, size_gb, modified)
            console.print(table)
        else:
            console.print("[yellow]No models found. Run: ollama pull qwen3:4b[/yellow]")
    except Exception as e:
        console.print(f"[red]Cannot connect to Ollama: {e}[/red]")


def main():
    if len(sys.argv) == 1:
        banner()
        console.print("\n[bold]Commands:[/bold]")
        console.print("  [cyan]run[/cyan]       — Full pipeline (search → score → apply → track)")
        console.print("  [cyan]search[/cyan]    — Search for jobs")
        console.print("  [cyan]stats[/cyan]     — View application stats")
        console.print("  [cyan]follow-up[/cyan] — Send follow-up emails")
        console.print("  [cyan]research[/cyan]  — Research a company")
        console.print("  [cyan]models[/cyan]    — Show available Ollama models")
        console.print("  [cyan]dashboard[/cyan] — Launch web dashboard")
        console.print("\nExample: [dim]python main.py run --dry-run -q 'SOC analyst'[/dim]")
        console.print("Example: [dim]python main.py run --dry-run[/dim]  (uses config titles)\n")
    cli()


if __name__ == "__main__":
    main()
