"""
JobHunter AI — Resume Forge Module (v3)
Fixed: Empty company names in filenames, added job_id-based naming fallback,
unique filenames with timestamp to prevent overwrites.
"""

import json
import re
from pathlib import Path
from datetime import datetime
from loguru import logger

from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn

from core import Config, DATA_DIR
from modules.ai_brain import AIBrain


class ResumeForge:
    """Generates tailored, ATS-friendly resumes for each job application."""

    def __init__(self, ai_brain: AIBrain = None):
        self.cfg = Config()
        self.profile = self.cfg.get("profile", default={})
        self.ai = ai_brain or AIBrain()
        self.output_dir = DATA_DIR / "resumes"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.cl_dir = DATA_DIR / "cover_letters"
        self.cl_dir.mkdir(parents=True, exist_ok=True)

    def _safe_filename(self, job_data: dict, prefix: str = "Resume") -> str:
        """Generate a safe, non-empty, unique filename from job data."""
        company = (job_data.get('company') or '').strip()
        title = (job_data.get('title') or '').strip()
        job_id = (job_data.get('job_id') or '').strip()

        # Build identifier: prefer company, fall back to title, then job_id
        if company:
            identifier = company
        elif title:
            identifier = title
        elif job_id:
            identifier = job_id[:20]
        else:
            identifier = "unknown"

        # Clean for filesystem safety
        clean = "".join(c for c in identifier if c.isalnum() or c in ' -_')[:35].strip()
        if not clean:
            clean = "job"
        clean = clean.replace(' ', '_')

        # Include time to prevent overwrites
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        return f"{prefix}_{clean}_{ts}.docx"

    def generate(self, job_data: dict, output_path: str = None) -> str:
        """Generate a tailored resume for a specific job."""
        company = job_data.get('company', '') or 'Unknown Company'
        title = job_data.get('title', '') or 'Unknown Role'
        logger.info(f"Forging resume for: {title} at {company}")

        # Step 1: AI tailoring
        tailored = self.ai.customize_resume(job_data, self.profile)

        if not tailored:
            logger.warning("AI tailoring failed, using base profile")
            tailored = {
                "summary": self.profile.get("summary", ""),
                "skills": self.profile.get("skills", {}).get("technical", []),
                "experience": self.profile.get("experience", []),
                "projects": self.profile.get("projects", []),
            }

        # Step 2: Build DOCX
        if output_path is None:
            filename = self._safe_filename(job_data, "Resume")
            output_path = str(self.output_dir / filename)

        doc = self._build_document(tailored, job_data)
        doc.save(output_path)
        logger.info(f"Resume saved: {output_path}")
        return output_path

    def _build_document(self, tailored: dict, job_data: dict) -> Document:
        """Build the actual Word document."""
        doc = Document()

        for section in doc.sections:
            section.top_margin = Cm(1.5)
            section.bottom_margin = Cm(1.5)
            section.left_margin = Cm(2)
            section.right_margin = Cm(2)

        # === HEADER ===
        name = f"{self.profile.get('first_name', '')} {self.profile.get('last_name', '')}".strip()
        name_para = doc.add_paragraph()
        name_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        name_run = name_para.add_run(name)
        name_run.font.size = Pt(22)
        name_run.font.bold = True
        name_run.font.color.rgb = RGBColor(26, 26, 26)

        contact_parts = []
        for key in ["email", "phone", "location", "linkedin_url", "github_url"]:
            val = self.profile.get(key, "")
            if val:
                contact_parts.append(val)
        if contact_parts:
            contact_para = doc.add_paragraph()
            contact_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            contact_run = contact_para.add_run(" | ".join(contact_parts))
            contact_run.font.size = Pt(9)
            contact_run.font.color.rgb = RGBColor(80, 80, 80)

        # === SUMMARY ===
        self._add_section_header(doc, "PROFESSIONAL SUMMARY")
        summary = tailored.get("summary", self.profile.get("summary", ""))
        if isinstance(summary, str) and summary.strip():
            p = doc.add_paragraph(summary.strip())
            p.style.font.size = Pt(10)
            self._set_paragraph_spacing(p)

        # === SKILLS ===
        self._add_section_header(doc, "TECHNICAL SKILLS")
        skills = tailored.get("skills", self.profile.get("skills", {}).get("technical", []))
        if isinstance(skills, list):
            skills_text = " \u2022 ".join(str(s) for s in skills[:15] if s)
        elif isinstance(skills, dict):
            skills_text = " \u2022 ".join(str(s) for s in list(skills.values())[:15])
        else:
            skills_text = str(skills)
        p = doc.add_paragraph(skills_text)
        p.style.font.size = Pt(10)
        self._set_paragraph_spacing(p)

        # === EXPERIENCE ===
        self._add_section_header(doc, "PROFESSIONAL EXPERIENCE")
        experiences = tailored.get("experience", self.profile.get("experience", []))
        for exp in experiences[:4]:
            if isinstance(exp, dict):
                tp = doc.add_paragraph()
                tr = tp.add_run(f"{exp.get('title', '')} \u2014 {exp.get('company', '')}")
                tr.font.bold = True
                tr.font.size = Pt(11)
                dr = tp.add_run(f"\n{exp.get('start_date', '')} \u2013 {exp.get('end_date', '')}")
                dr.font.size = Pt(9)
                dr.font.italic = True
                dr.font.color.rgb = RGBColor(100, 100, 100)
                self._set_paragraph_spacing(tp, before=6, after=2)
                for bullet in (exp.get("highlights", []) or [])[:5]:
                    if isinstance(bullet, str) and bullet.strip():
                        bp = doc.add_paragraph(bullet.strip(), style='List Bullet')
                        bp.style.font.size = Pt(10)
                        self._set_paragraph_spacing(bp, before=1, after=1)

        # === PROJECTS ===
        projects = tailored.get("projects", self.profile.get("projects", []))
        if projects:
            self._add_section_header(doc, "KEY PROJECTS")
            for proj in projects[:3]:
                if isinstance(proj, dict):
                    pp = doc.add_paragraph()
                    pn = pp.add_run(proj.get("name", ""))
                    pn.font.bold = True
                    pn.font.size = Pt(11)
                    self._set_paragraph_spacing(pp, before=4, after=2)
                    for b in (proj.get("highlights", []) or [])[:3]:
                        if isinstance(b, str) and b.strip():
                            bp = doc.add_paragraph(b, style='List Bullet')
                            self._set_paragraph_spacing(bp, before=1, after=1)

        # === EDUCATION ===
        education = self.profile.get("education", [])
        if education:
            self._add_section_header(doc, "EDUCATION")
            for edu in education:
                if isinstance(edu, dict):
                    ep = doc.add_paragraph()
                    er = ep.add_run(f"{edu.get('degree', '')} \u2014 {edu.get('school', '')} ({edu.get('graduation_year', '')})")
                    er.font.size = Pt(10)
                    self._set_paragraph_spacing(ep)

        # === CERTIFICATIONS ===
        certs = [c for c in self.profile.get("certifications", []) if isinstance(c, dict) and c.get("name")]
        if certs:
            self._add_section_header(doc, "CERTIFICATIONS")
            for cert in certs:
                cp = doc.add_paragraph(f"{cert.get('name', '')} ({cert.get('year', '')})")
                self._set_paragraph_spacing(cp)

        return doc

    def _add_section_header(self, doc, text):
        para = doc.add_paragraph()
        run = para.add_run(text)
        run.font.size = Pt(12)
        run.font.bold = True
        run.font.color.rgb = RGBColor(0, 51, 102)
        pPr = para._p.get_or_add_pPr()
        pBdr = pPr.makeelement(qn('w:pBdr'), {})
        bottom = pBdr.makeelement(qn('w:bottom'), {qn('w:val'): 'single', qn('w:sz'): '4', qn('w:space'): '1', qn('w:color'): '003366'})
        pBdr.append(bottom)
        pPr.append(pBdr)
        self._set_paragraph_spacing(para, before=12, after=4)

    def _set_paragraph_spacing(self, para, before=0, after=4):
        para.paragraph_format.space_before = Pt(before)
        para.paragraph_format.space_after = Pt(after)

    # ================================================================
    # COVER LETTER
    # ================================================================

    def generate_cover_letter_doc(self, job_data: dict, output_path: str = None) -> str:
        letter_text = self.ai.generate_cover_letter(job_data, self.profile)
        if not letter_text:
            logger.error("Cover letter generation failed")
            return ""

        if output_path is None:
            filename = self._safe_filename(job_data, "CoverLetter")
            output_path = str(DATA_DIR / "cover_letters" / filename)

        doc = Document()
        for section in doc.sections:
            section.top_margin = Cm(2.5)
            section.left_margin = Cm(2.5)
            section.right_margin = Cm(2.5)

        doc.add_paragraph(datetime.now().strftime("%B %d, %Y"))
        for para in letter_text.split('\n'):
            if para.strip():
                p = doc.add_paragraph(para.strip())
                p.style.font.size = Pt(11)

        doc.save(output_path)
        logger.info(f"Cover letter saved: {output_path}")
        return output_path
