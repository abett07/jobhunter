"""
JobHunter AI — Application Tracker Module
Tracks all applications in Excel with status pipeline, analytics, and reporting.
"""

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from loguru import logger

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.chart import BarChart, PieChart, Reference

from core import Config, DATA_DIR


# Status pipeline
STATUSES = [
    "Discovered", "Scored", "Resume Tailored", "Applied", "Email Sent",
    "Screening", "Phone Interview", "Technical Interview", "Final Interview",
    "Offer", "Accepted", "Rejected", "Withdrawn", "No Response"
]

# Status colors
STATUS_COLORS = {
    "Discovered": "D9E1F2",
    "Scored": "B4C6E7",
    "Resume Tailored": "8DB4E2",
    "Applied": "4472C4",
    "Email Sent": "5B9BD5",
    "Screening": "FFC000",
    "Phone Interview": "ED7D31",
    "Technical Interview": "FF6600",
    "Final Interview": "FF4500",
    "Offer": "70AD47",
    "Accepted": "00B050",
    "Rejected": "FF0000",
    "Withdrawn": "808080",
    "No Response": "A6A6A6",
}


class ApplicationTracker:
    """Track all job applications in a rich Excel workbook."""

    def __init__(self):
        self.cfg = Config()
        self.excel_path = Path(self.cfg.get("tracker", "excel_path",
                                             default="data/applications_tracker.xlsx"))
        self.excel_path.parent.mkdir(parents=True, exist_ok=True)
        self.wb = None
        self._init_workbook()

    def _init_workbook(self):
        """Initialize or load the Excel workbook."""
        if self.excel_path.exists():
            try:
                self.wb = load_workbook(str(self.excel_path))
                logger.info(f"Loaded tracker: {self.excel_path}")
            except Exception as e:
                logger.error(f"Failed to load tracker: {e}")
                self._create_new_workbook()
        else:
            self._create_new_workbook()

    def _create_new_workbook(self):
        """Create a new tracker workbook with formatted sheets."""
        self.wb = Workbook()

        # === Sheet 1: Applications ===
        ws = self.wb.active
        ws.title = "Applications"

        headers = [
            "Job ID", "Date Applied", "Job Title", "Company", "Location",
            "Status", "Match Score", "Source Board", "Salary Range",
            "Application URL", "Resume Used", "Cover Letter", "Recruiter Email",
            "Recruiter Name", "Follow-up Date", "Interview Date", "Notes",
            "AI Match Details", "Last Updated"
        ]

        # Style headers
        header_font = Font(bold=True, color="FFFFFF", size=11)
        header_fill = PatternFill(start_color="003366", end_color="003366", fill_type="solid")
        header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
        thin_border = Border(
            left=Side(style='thin'), right=Side(style='thin'),
            top=Side(style='thin'), bottom=Side(style='thin')
        )

        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align
            cell.border = thin_border

        # Column widths
        widths = [12, 12, 30, 25, 20, 16, 10, 14, 16, 40, 30, 30, 28, 20, 12, 12, 40, 40, 16]
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w

        # Freeze panes
        ws.freeze_panes = "A2"

        # Auto-filter
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"

        # === Sheet 2: Dashboard ===
        ds = self.wb.create_sheet("Dashboard")
        ds['A1'] = "📊 JobHunter AI — Application Dashboard"
        ds['A1'].font = Font(bold=True, size=16, color="003366")

        ds['A3'] = "Total Applications"
        ds['A4'] = "Applications This Week"
        ds['A5'] = "Response Rate"
        ds['A6'] = "Interview Rate"
        ds['A7'] = "Top Source Board"
        ds['A8'] = "Average Match Score"
        ds['A9'] = "Emails Sent"
        ds['A10'] = "Follow-ups Pending"

        for row in range(3, 11):
            ds.cell(row=row, column=1).font = Font(bold=True, size=11)
            ds.cell(row=row, column=2).font = Font(size=11)

        # === Sheet 3: Recruiter Outreach ===
        rs = self.wb.create_sheet("Recruiter Outreach")
        outreach_headers = [
            "Date", "Recruiter Name", "Email", "Company", "Job Title",
            "Email Type", "Status", "Follow-up Date", "Response", "Notes"
        ]
        for col_idx, header in enumerate(outreach_headers, 1):
            cell = rs.cell(row=1, column=col_idx, value=header)
            cell.font = header_font
            cell.fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
            cell.alignment = header_align
            cell.border = thin_border

        rs.freeze_panes = "A2"

        # === Sheet 4: Company Research ===
        cr = self.wb.create_sheet("Company Research")
        research_headers = [
            "Company", "Industry", "Size", "Tech Stack", "Culture Notes",
            "Interview Tips", "Talking Points", "Questions to Ask", "URL"
        ]
        for col_idx, header in enumerate(research_headers, 1):
            cell = cr.cell(row=1, column=col_idx, value=header)
            cell.font = header_font
            cell.fill = PatternFill(start_color="2E75B6", end_color="2E75B6", fill_type="solid")
            cell.alignment = header_align

        cr.freeze_panes = "A2"

        self._save()
        logger.info(f"Created new tracker: {self.excel_path}")

    def _save(self):
        """Save the workbook."""
        try:
            self.wb.save(str(self.excel_path))
        except Exception as e:
            logger.error(f"Failed to save tracker: {e}")

    # ================================================================
    # APPLICATION TRACKING
    # ================================================================

    def add_application(self, job_data: dict, status: str = "Applied",
                        resume_path: str = "", cover_letter_path: str = "",
                        match_details: str = "") -> int:
        """Add a new application to the tracker."""
        ws = self.wb["Applications"]
        row = ws.max_row + 1

        values = [
            job_data.get("job_id", ""),
            datetime.now().strftime("%Y-%m-%d"),
            job_data.get("title", ""),
            job_data.get("company", ""),
            job_data.get("location", ""),
            status,
            job_data.get("match_score", ""),
            job_data.get("source_board", ""),
            job_data.get("salary_range", ""),
            job_data.get("application_url", ""),
            resume_path,
            cover_letter_path,
            job_data.get("recruiter_email", ""),
            job_data.get("recruiter_name", ""),
            "",  # Follow-up date
            "",  # Interview date
            "",  # Notes
            match_details,
            datetime.now().strftime("%Y-%m-%d %H:%M"),
        ]

        for col_idx, value in enumerate(values, 1):
            cell = ws.cell(row=row, column=col_idx, value=str(value) if value else "")

            # Color-code status
            if col_idx == 6:  # Status column
                color = STATUS_COLORS.get(status, "FFFFFF")
                cell.fill = PatternFill(start_color=color, end_color=color, fill_type="solid")
                if status in ("Applied", "Offer", "Accepted"):
                    cell.font = Font(color="FFFFFF", bold=True)

        self._save()
        logger.info(f"Tracked: {job_data.get('title', '')} at {job_data.get('company', '')} [{status}]")
        return row

    def update_status(self, job_id: str, new_status: str, notes: str = ""):
        """Update the status of an existing application."""
        ws = self.wb["Applications"]
        for row in range(2, ws.max_row + 1):
            if ws.cell(row=row, column=1).value == job_id:
                # Update status
                status_cell = ws.cell(row=row, column=6)
                status_cell.value = new_status
                color = STATUS_COLORS.get(new_status, "FFFFFF")
                status_cell.fill = PatternFill(start_color=color, end_color=color, fill_type="solid")

                # Update notes
                if notes:
                    existing = ws.cell(row=row, column=17).value or ""
                    ws.cell(row=row, column=17).value = f"{existing}\n[{datetime.now():%m/%d}] {notes}"

                # Update last modified
                ws.cell(row=row, column=19).value = datetime.now().strftime("%Y-%m-%d %H:%M")

                self._save()
                logger.info(f"Updated {job_id} → {new_status}")
                return True

        logger.warning(f"Job ID {job_id} not found in tracker")
        return False

    def add_outreach(self, outreach_data: dict):
        """Add recruiter outreach entry."""
        ws = self.wb["Recruiter Outreach"]
        row = ws.max_row + 1

        values = [
            outreach_data.get("date", datetime.now().strftime("%Y-%m-%d")),
            outreach_data.get("to_name", ""),
            outreach_data.get("to_email", ""),
            outreach_data.get("company", ""),
            outreach_data.get("job_title", ""),
            outreach_data.get("email_type", "initial"),
            outreach_data.get("type", "sent"),
            "",  # Follow-up date
            "",  # Response
            "",  # Notes
        ]
        for col_idx, value in enumerate(values, 1):
            ws.cell(row=row, column=col_idx, value=str(value) if value else "")

        self._save()

    def add_company_research(self, company: str, research: dict):
        """Add company research data."""
        ws = self.wb["Company Research"]
        row = ws.max_row + 1

        values = [
            company,
            research.get("industry", ""),
            research.get("size", ""),
            str(research.get("tech_stack", "")),
            str(research.get("culture", "")),
            str(research.get("interview_tips", "")),
            str(research.get("talking_points", "")),
            str(research.get("questions_to_ask", "")),
            research.get("url", ""),
        ]
        for col_idx, value in enumerate(values, 1):
            ws.cell(row=row, column=col_idx, value=str(value)[:500] if value else "")

        self._save()

    # ================================================================
    # ANALYTICS
    # ================================================================

    def get_stats(self) -> dict:
        """Get application statistics."""
        ws = self.wb["Applications"]
        total = ws.max_row - 1  # Exclude header

        if total <= 0:
            return {"total": 0}

        statuses = {}
        sources = {}
        scores = []
        this_week = 0
        week_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")

        for row in range(2, ws.max_row + 1):
            status = ws.cell(row=row, column=6).value or ""
            source = ws.cell(row=row, column=8).value or ""
            score = ws.cell(row=row, column=7).value
            date_applied = ws.cell(row=row, column=2).value or ""

            statuses[status] = statuses.get(status, 0) + 1
            sources[source] = sources.get(source, 0) + 1

            if score:
                try:
                    scores.append(int(score))
                except:
                    pass

            if str(date_applied) >= week_ago:
                this_week += 1

        interview_statuses = {"Screening", "Phone Interview", "Technical Interview", "Final Interview"}
        interviews = sum(statuses.get(s, 0) for s in interview_statuses)
        responses = interviews + statuses.get("Rejected", 0) + statuses.get("Offer", 0)

        stats = {
            "total": total,
            "this_week": this_week,
            "statuses": statuses,
            "sources": sources,
            "avg_match_score": round(sum(scores) / len(scores), 1) if scores else 0,
            "response_rate": round(responses / total * 100, 1) if total > 0 else 0,
            "interview_rate": round(interviews / total * 100, 1) if total > 0 else 0,
            "top_source": max(sources, key=sources.get) if sources else "N/A",
        }
        return stats

    def update_dashboard(self):
        """Update the Dashboard sheet with current stats."""
        stats = self.get_stats()
        ds = self.wb["Dashboard"]

        ds['B3'] = stats.get("total", 0)
        ds['B4'] = stats.get("this_week", 0)
        ds['B5'] = f"{stats.get('response_rate', 0)}%"
        ds['B6'] = f"{stats.get('interview_rate', 0)}%"
        ds['B7'] = stats.get("top_source", "N/A")
        ds['B8'] = stats.get("avg_match_score", 0)

        # Status breakdown
        ds['A13'] = "Status Breakdown"
        ds['A13'].font = Font(bold=True, size=12)
        row = 14
        for status, count in sorted(stats.get("statuses", {}).items(), key=lambda x: -x[1]):
            ds.cell(row=row, column=1, value=status)
            ds.cell(row=row, column=2, value=count)
            color = STATUS_COLORS.get(status, "FFFFFF")
            ds.cell(row=row, column=1).fill = PatternFill(
                start_color=color, end_color=color, fill_type="solid"
            )
            row += 1

        # Source breakdown
        ds[f'A{row + 2}'] = "Source Breakdown"
        ds[f'A{row + 2}'].font = Font(bold=True, size=12)
        row += 3
        for source, count in sorted(stats.get("sources", {}).items(), key=lambda x: -x[1]):
            ds.cell(row=row, column=1, value=source)
            ds.cell(row=row, column=2, value=count)
            row += 1

        self._save()
        logger.info("Dashboard updated")

    def is_duplicate(self, job_id: str) -> bool:
        """Check if a job has already been tracked."""
        ws = self.wb["Applications"]
        for row in range(2, ws.max_row + 1):
            if ws.cell(row=row, column=1).value == job_id:
                return True
        return False

    def export_summary(self) -> str:
        """Export a text summary of current applications."""
        stats = self.get_stats()
        summary = f"""
═══════════════════════════════════════
  📊 JobHunter AI — Application Summary
  Generated: {datetime.now():%Y-%m-%d %H:%M}
═══════════════════════════════════════

Total Applications: {stats.get('total', 0)}
This Week: {stats.get('this_week', 0)}
Response Rate: {stats.get('response_rate', 0)}%
Interview Rate: {stats.get('interview_rate', 0)}%
Avg Match Score: {stats.get('avg_match_score', 0)}
Top Source: {stats.get('top_source', 'N/A')}

Status Breakdown:
"""
        for status, count in sorted(stats.get("statuses", {}).items(), key=lambda x: -x[1]):
            bar = "█" * count
            summary += f"  {status:20s} {count:3d} {bar}\n"

        return summary
