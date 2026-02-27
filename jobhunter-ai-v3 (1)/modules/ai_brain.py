"""
JobHunter AI — AI Brain Module (v3)
Fixed: qwen3:4b JSON parse failures via text-mode extraction with regex fallbacks.
Small models can't reliably produce valid JSON, so we:
  1. Try JSON mode first
  2. Fall back to text mode with structured prompts
  3. Extract key-value pairs with regex
  4. For resume: generate each section separately (plain text) instead of one JSON blob
"""

import json
import re
from typing import Optional
from loguru import logger

try:
    import ollama
except ImportError:
    ollama = None

from core import Config


class AIBrain:
    """Local AI engine using Ollama. Optimized for small models (4B params)."""

    def __init__(self):
        self.cfg = Config()
        self.model = self.cfg.get("ai", "llm_model", default="qwen3:4b")
        self.fallback_models = self.cfg.get("ai", "fallback_models", default=[])
        self.embed_model = self.cfg.get("ai", "embedding_model", default="nomic-embed-text")
        self.temperature = self.cfg.get("ai", "temperature", default=0.7)
        self.max_tokens = self.cfg.get("ai", "max_tokens", default=1536)
        self.base_url = self.cfg.get("ai", "ollama_url", default="http://localhost:11434")
        self.disable_thinking = self.cfg.get("ai", "disable_thinking", default=True)
        self.available = False
        self._detect_model()

    def _detect_model(self):
        """Auto-detect available models from Ollama."""
        if ollama is None:
            logger.error("ollama package not installed. Run: pip install ollama")
            return

        try:
            response = ollama.list()
            models = response.get("models", [])
            available_names = []
            for m in models:
                name = m.get("name", "") or m.get("model", "")
                if name:
                    available_names.append(name)
                    base = name.split(":")[0]
                    available_names.append(base)

            if not available_names:
                logger.error("No Ollama models found! Run: ollama pull qwen3:4b")
                return

            logger.info(f"Available Ollama models: {[m for m in available_names if ':' in m]}")

            if self._model_available(self.model, available_names):
                logger.info(f"✅ Using configured model: {self.model}")
                self.available = True
                return

            for fallback in self.fallback_models:
                if self._model_available(fallback, available_names):
                    logger.warning(f"Primary '{self.model}' not found. Using fallback: {fallback}")
                    self.model = fallback
                    self.available = True
                    return

            for name in available_names:
                if ":" in name and "embed" not in name.lower():
                    logger.warning(f"No configured models found. Using: {name}")
                    self.model = name
                    self.available = True
                    return

            logger.error(f"Model '{self.model}' not found. Available: {available_names}")

        except Exception as e:
            logger.error(f"Cannot connect to Ollama: {e}")
            logger.info("Start Ollama with: ollama serve")

    def _model_available(self, model_name: str, available: list) -> bool:
        model_lower = model_name.lower()
        for avail in available:
            if model_lower == avail.lower():
                return True
            if model_lower in avail.lower() or avail.lower() in model_lower:
                return True
        return False

    # ================================================================
    # CORE GENERATION
    # ================================================================

    def generate(self, prompt: str, system: str = "", temperature: float = None,
                 json_mode: bool = False) -> str:
        """Generate text using local Ollama model."""
        if not self.available:
            return ""

        try:
            effective_prompt = prompt
            if self.disable_thinking and "qwen3" in self.model.lower():
                effective_prompt = "/no_think\n" + prompt

            messages = []
            if system:
                messages.append({"role": "system", "content": system})
            messages.append({"role": "user", "content": effective_prompt})

            options = {
                "temperature": temperature or self.temperature,
                "num_predict": self.max_tokens,
                "num_gpu": 99,
                "num_ctx": 4096,
            }

            kwargs = {
                "model": self.model,
                "messages": messages,
                "options": options,
                "stream": False,
            }
            if json_mode:
                kwargs["format"] = "json"

            response = ollama.chat(**kwargs)
            result = response["message"]["content"].strip()
            result = re.sub(r'<think>.*?</think>', '', result, flags=re.DOTALL).strip()
            return result
        except Exception as e:
            logger.error(f"AI generation failed: {e}")
            return ""

    def _try_parse_json(self, text: str) -> dict:
        """Try multiple strategies to extract valid JSON from text."""
        if not text:
            return {}

        # Strategy 1: Direct parse
        try:
            return json.loads(text)
        except:
            pass

        # Strategy 2: Find JSON block in code fences or braces
        for pattern in [r'```json\s*(\{.*?\})\s*```', r'```\s*(\{.*?\})\s*```',
                        r'(\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\})']:
            matches = re.findall(pattern, text, re.DOTALL)
            for match in matches:
                try:
                    parsed = json.loads(match)
                    if isinstance(parsed, dict):
                        return parsed
                except:
                    continue

        # Strategy 3: Fix trailing commas and try again
        cleaned = re.sub(r',\s*([}\]])', r'\1', text)
        brace_start = cleaned.find('{')
        brace_end = cleaned.rfind('}')
        if brace_start >= 0 and brace_end > brace_start:
            try:
                return json.loads(cleaned[brace_start:brace_end + 1])
            except:
                pass

        # Strategy 4: Regex key-value extraction
        result = {}
        for key, val in re.findall(r'"(\w+)"\s*:\s*("(?:[^"\\]|\\.)*"|\d+\.?\d*|true|false)', text, re.DOTALL):
            try:
                result[key] = json.loads(val)
            except:
                result[key] = val.strip('"')
        return result

    def _generate_and_parse_json(self, prompt: str, system: str = "",
                                  temperature: float = 0.3) -> dict:
        """Generate and parse JSON with fallback strategies."""
        # Attempt 1: JSON mode
        result = self.generate(prompt, system=system, temperature=temperature, json_mode=True)
        parsed = self._try_parse_json(result)
        if parsed:
            return parsed

        # Attempt 2: Text mode extraction
        logger.debug("JSON mode failed, trying text mode...")
        result = self.generate(prompt, system=system, temperature=temperature, json_mode=False)
        parsed = self._try_parse_json(result)
        if parsed:
            return parsed

        return {}

    def is_available(self) -> bool:
        return self.available

    # ================================================================
    # JOB MATCHING (simpler prompt for small models)
    # ================================================================

    def score_job_match(self, job_data: dict, profile: dict) -> dict:
        """Score job match using simplified prompt."""
        if not self.available:
            return {"score": 50, "recommendation": "manual_review"}

        desc_short = (job_data.get('description', '') or '')[:600]
        skills_short = ', '.join(profile.get('skills', {}).get('technical', [])[:10])

        prompt = f"""Rate this job match 0-100.

Job: {job_data.get('title', '')} at {job_data.get('company', '')}
Requires: {desc_short}

Candidate has: {skills_short}
Plus: IR Analyst at Okta, SOC Analyst, MS Cybersecurity, CEH

Reply ONLY with: {{"score": NUMBER, "recommendation": "strong_match|good_match|stretch|skip", "reasoning": "ONE SENTENCE"}}"""

        parsed = self._generate_and_parse_json(prompt, temperature=0.3)
        if parsed and "score" in parsed:
            score = parsed.get("score", 50)
            if not isinstance(score, (int, float)) or score < 0 or score > 100:
                parsed["score"] = 50
            return parsed

        # Last resort: find any number in the response
        result = self.generate(prompt, temperature=0.3)
        score_match = re.search(r'\b(\d{1,3})\b', result)
        if score_match:
            s = int(score_match.group(1))
            return {"score": min(s, 100), "recommendation": "manual_review"}

        return {"score": 50, "recommendation": "manual_review"}

    # ================================================================
    # RESUME CUSTOMIZATION (section-by-section, NOT one JSON blob)
    # ================================================================

    def customize_resume(self, job_data: dict, profile: dict) -> dict:
        """Tailor resume section-by-section using plain text prompts.
        This is the KEY FIX: small models fail at generating a single large
        JSON object, but they can handle individual text generation tasks."""
        if not self.available:
            return {}

        title = job_data.get('title', '')
        company = job_data.get('company', '')
        desc = (job_data.get('description', '') or '')[:600]
        skills = profile.get('skills', {}).get('technical', [])
        experience = profile.get('experience', [])
        projects = profile.get('projects', [])

        result = {}

        # --- SUMMARY: plain text generation ---
        summary_prompt = f"""Rewrite this professional summary for a {title} role at {company}.
3-4 sentences. Mirror keywords from the job. Be specific.

Current: {profile.get('summary', '')}
Job requires: {desc[:300]}

Write ONLY the new summary, no labels or quotes:"""

        new_summary = self.generate(summary_prompt, temperature=0.6)
        if new_summary and len(new_summary) > 40:
            # Strip any leading labels the model might add
            for prefix in ["summary:", "professional summary:", "new summary:",
                          "here is", "here's", "rewritten:"]:
                if new_summary.lower().startswith(prefix):
                    new_summary = new_summary[len(prefix):].strip()
            new_summary = new_summary.strip('"\'').strip()
            if len(new_summary) > 40:
                result["summary"] = new_summary
                logger.debug(f"✅ Summary tailored ({len(new_summary)} chars)")

        # --- SKILLS: reorder as comma-separated list ---
        skills_prompt = f"""Reorder these skills for a {title} job, most relevant first.
Return ONLY a comma-separated list, nothing else.

Skills: {', '.join(skills[:15])}
Job needs: {desc[:200]}

Reordered list:"""

        skills_result = self.generate(skills_prompt, temperature=0.3)
        if skills_result:
            parsed_skills = [s.strip().strip('•-*').strip()
                            for s in skills_result.replace('\n', ',').split(',')
                            if s.strip() and len(s.strip()) > 1]
            if len(parsed_skills) >= 5:
                result["skills"] = parsed_skills[:15]
                logger.debug(f"✅ Skills reordered ({len(parsed_skills)} items)")

        # --- EXPERIENCE BULLETS: one role at a time ---
        tailored_exp = []
        for exp in experience[:2]:
            bullets = exp.get('highlights', [])
            if not bullets:
                tailored_exp.append(exp)
                continue

            bullet_prompt = f"""Rewrite these resume bullets for a {title} application.
Use action verbs. Add metrics. Keep each under 25 words. Match job keywords.

Role: {exp.get('title', '')} at {exp.get('company', '')}
Original:
{chr(10).join('- ' + b for b in bullets[:5])}

Job keywords: {desc[:200]}

Rewritten bullets (each on new line starting with -):"""

            bullet_result = self.generate(bullet_prompt, temperature=0.5)
            if bullet_result:
                new_bullets = []
                for line in bullet_result.split('\n'):
                    line = line.strip()
                    if line and line[0] in '-•*–':
                        cleaned = re.sub(r'^[-•*–]\s*', '', line).strip()
                        if len(cleaned) > 15:
                            new_bullets.append(cleaned)

                if len(new_bullets) >= 2:
                    tailored_exp.append({
                        **exp,
                        "highlights": new_bullets[:5],
                    })
                    logger.debug(f"✅ Bullets rewritten for {exp.get('title', '')}")
                else:
                    tailored_exp.append(exp)
            else:
                tailored_exp.append(exp)

        tailored_exp.extend(experience[2:])
        if tailored_exp:
            result["experience"] = tailored_exp

        result["projects"] = projects

        success = bool(result.get("summary") or result.get("skills") or
                       (result.get("experience") and result["experience"] != experience))
        if success:
            logger.info(f"✅ Resume tailored for {title} at {company}")
        else:
            logger.warning(f"Resume tailoring produced no changes for {title}")

        return result if success else {}

    # ================================================================
    # COVER LETTER
    # ================================================================

    def generate_cover_letter(self, job_data: dict, profile: dict,
                               tone: str = "professional") -> str:
        if not self.available:
            return ""

        prompt = f"""Write a {tone} cover letter under 300 words for:
Role: {job_data.get('title', '')} at {job_data.get('company', '')}
Job: {(job_data.get('description', '') or '')[:600]}

About me: IR Analyst at Okta (forensics, malware analysis, Python scripts),
SOC Analyst at Cloudchip (Splunk, QRadar, CrowdStrike), MS Cybersecurity UNT, CEH.
I'm on F1 STEM OPT, authorized to work in the US.

Rules:
- Open with a specific hook about the company
- Connect my experience to their needs
- Do NOT start with "I am writing to express"
- Close with a call to action

Write the letter:"""

        return self.generate(prompt, temperature=0.7)

    # ================================================================
    # APPLICATION Q&A
    # ================================================================

    def answer_application_question(self, question: str, job_data: dict,
                                     profile: dict) -> str:
        if not self.available:
            return self._static_answer(question)

        prompt = f"""Answer this job application question in under 80 words:
Question: {question}
Role: {job_data.get('title', '')}
My background: IR Analyst at Okta, SOC Analyst, MS Cybersecurity, CEH, F1 STEM OPT.
Answer:"""

        return self.generate(prompt, temperature=0.5)

    def _static_answer(self, question: str) -> str:
        q = question.lower()
        if any(w in q for w in ["authorization", "sponsor", "visa", "eligible"]):
            return "Authorized to work in the US on F1 STEM OPT. Will require sponsorship for long-term employment."
        if any(w in q for w in ["salary", "compensation", "pay"]):
            return "$65,000 - $90,000"
        if any(w in q for w in ["experience", "years"]):
            return "2 years of professional cybersecurity experience: IR at Okta, SOC at Cloudchip."
        if any(w in q for w in ["clearance"]):
            return "I do not currently hold a security clearance."
        if any(w in q for w in ["relocate"]):
            return "Yes, open to relocation within the US."
        if any(w in q for w in ["start", "available"]):
            return "Available to start within 2 weeks."
        return ""

    # ================================================================
    # RECRUITER EMAIL
    # ================================================================

    def craft_recruiter_email(self, recruiter_name: str, job_data: dict,
                               profile: dict, email_type: str = "initial") -> dict:
        if not self.available:
            title = job_data.get("title", "the open position")
            company = job_data.get("company", "your company")
            return {
                "subject": f"{title} — Abett Reddy, IR Analyst & CEH",
                "body": f"Hi {recruiter_name},\n\nI came across the {title} role at {company}. As an IR Analyst from Okta with a Master's in Cybersecurity from UNT, I bring hands-on forensics, malware analysis, and SIEM skills.\n\nWould you be open to a brief conversation?\n\nBest,\nAbett"
            }

        prompt = f"""Write a {'cold outreach' if email_type == 'initial' else 'follow-up'} email to {recruiter_name} about the {job_data.get('title', '')} at {job_data.get('company', '')}.
From: Abett Reddy, IR Analyst (Okta), CEH, MS Cybersecurity.
Under 100 words. Start with Subject: line, then body.

Write:"""

        result = self.generate(prompt, temperature=0.7)
        if result:
            lines = result.strip().split('\n')
            subject = ""
            body_lines = []
            for line in lines:
                if line.lower().startswith('subject:') and not subject:
                    subject = line.split(':', 1)[1].strip()
                else:
                    body_lines.append(line)
            if subject:
                return {"subject": subject, "body": '\n'.join(body_lines).strip()}

        return {"subject": f"{job_data.get('title', '')} — Abett Reddy",
                "body": result or f"Hi {recruiter_name},\n\nInterested in the {job_data.get('title', '')} role. I bring IR experience from Okta and SIEM skills. Brief chat?\n\nBest,\nAbett"}

    # ================================================================
    # COMPANY RESEARCH
    # ================================================================

    def research_company(self, company_name: str, job_title: str) -> dict:
        if not self.available:
            return {"overview": f"Research {company_name} on LinkedIn and Glassdoor."}

        prompt = f"""Research {company_name} for a {job_title} interview. Cover:
1. Company overview (2-3 sentences)
2. Their security tech stack
3. Three interview topics
4. Three questions to ask them"""

        result = self.generate(prompt, temperature=0.5)
        return {"overview": result} if result else {"overview": f"Research {company_name} manually."}

    def extract_job_details(self, raw_text: str) -> dict:
        if not self.available:
            return {"title": "", "raw_text": raw_text[:500]}

        prompt = f"""Extract from this job posting as JSON:
{{"title": "", "company": "", "requires_clearance": false, "requires_citizenship": false, "sponsors_visa": false}}

Text: {raw_text[:1000]}"""

        parsed = self._generate_and_parse_json(prompt, temperature=0.2)
        return parsed if parsed else {"title": "", "raw_text": raw_text[:500]}
