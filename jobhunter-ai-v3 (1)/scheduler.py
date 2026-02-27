"""
JobHunter AI — Scheduler Module
Runs automated job hunting on a schedule (daily, custom intervals).
"""

import time
import schedule
from datetime import datetime
from loguru import logger
from rich.console import Console

console = Console()


def scheduled_search():
    """Daily automated job search and scoring."""
    from main import JobHunterEngine
    logger.info("=== Scheduled Search Started ===")
    try:
        engine = JobHunterEngine()
        jobs = engine.search_jobs()
        if jobs:
            scored = engine.score_jobs(jobs)
            # Track high-scoring ones
            for job in scored[:10]:
                if job.match_score >= 70:
                    engine.tracker.add_application(job.to_dict(), status="Discovered")
            engine.tracker.update_dashboard()
            console.print(f"[green]Scheduled search: Found {len(scored)} jobs, "
                          f"tracked {min(len(scored), 10)} top matches[/green]")
    except Exception as e:
        logger.error(f"Scheduled search failed: {e}")


def scheduled_follow_ups():
    """Check and send follow-up emails."""
    from main import JobHunterEngine
    logger.info("=== Scheduled Follow-ups ===")
    try:
        engine = JobHunterEngine()
        results = engine.radar.send_follow_ups()
        console.print(f"[green]Sent {len(results)} follow-up emails[/green]")
    except Exception as e:
        logger.error(f"Follow-up scheduling failed: {e}")


def scheduled_report():
    """Generate daily summary report."""
    from main import JobHunterEngine
    logger.info("=== Daily Report ===")
    try:
        engine = JobHunterEngine()
        summary = engine.tracker.export_summary()
        console.print(summary)

        # Save report
        from pathlib import Path
        report_dir = Path("data/reports")
        report_dir.mkdir(exist_ok=True)
        report_path = report_dir / f"daily_report_{datetime.now():%Y%m%d}.txt"
        with open(report_path, 'w') as f:
            f.write(summary)
    except Exception as e:
        logger.error(f"Report generation failed: {e}")


def run_scheduler():
    """Start the background scheduler."""
    console.print("[cyan]🕐 Starting JobHunter AI Scheduler...[/cyan]")

    # Schedule jobs
    schedule.every().day.at("08:00").do(scheduled_search)
    schedule.every().day.at("14:00").do(scheduled_search)  # Afternoon check
    schedule.every().day.at("10:00").do(scheduled_follow_ups)
    schedule.every().day.at("18:00").do(scheduled_report)

    console.print("[green]Scheduled tasks:[/green]")
    console.print("  08:00 — Morning job search")
    console.print("  10:00 — Follow-up emails")
    console.print("  14:00 — Afternoon job search")
    console.print("  18:00 — Daily report")

    while True:
        schedule.run_pending()
        time.sleep(60)


if __name__ == "__main__":
    run_scheduler()
