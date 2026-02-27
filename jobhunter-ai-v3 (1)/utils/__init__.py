"""
JobHunter AI — Utilities
"""


def sanitize_filename(name: str, max_len: int = 50) -> str:
    """Clean a string for use as a filename."""
    clean = "".join(c for c in name if c.isalnum() or c in ' -_.')
    return clean[:max_len].strip()


def truncate(text: str, max_len: int = 200) -> str:
    """Truncate text with ellipsis."""
    if len(text) <= max_len:
        return text
    return text[:max_len - 3] + "..."


def extract_salary_range(text: str) -> dict:
    """Extract salary info from job posting text."""
    import re
    
    patterns = [
        r'\$[\d,]+\s*[-–]\s*\$[\d,]+',
        r'\$[\d,]+[kK]\s*[-–]\s*\$[\d,]+[kK]',
        r'[\d,]+\s*[-–]\s*[\d,]+\s*(?:per year|annually|/yr)',
    ]
    
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return {"raw": match.group(), "found": True}
    
    return {"raw": "", "found": False}


def skill_overlap(required: list, candidate: list) -> dict:
    """Calculate skill overlap between job requirements and candidate."""
    req_lower = {s.lower().strip() for s in required if s}
    cand_lower = {s.lower().strip() for s in candidate if s}
    
    matching = req_lower & cand_lower
    missing = req_lower - cand_lower
    
    overlap_pct = len(matching) / len(req_lower) * 100 if req_lower else 0
    
    return {
        "matching": list(matching),
        "missing": list(missing),
        "overlap_percent": round(overlap_pct, 1),
        "total_required": len(req_lower),
        "total_matching": len(matching),
    }


def format_duration(seconds: int) -> str:
    """Format seconds into human-readable duration."""
    if seconds < 60:
        return f"{seconds}s"
    elif seconds < 3600:
        return f"{seconds // 60}m {seconds % 60}s"
    else:
        hours = seconds // 3600
        mins = (seconds % 3600) // 60
        return f"{hours}h {mins}m"
