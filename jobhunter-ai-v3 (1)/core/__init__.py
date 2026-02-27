"""
JobHunter AI — Core Configuration & Shared Utilities
"""

import os
import yaml
import hashlib
from pathlib import Path
from datetime import datetime
from loguru import logger
from rich.console import Console
from rich.panel import Panel

console = Console()

# Project paths
ROOT_DIR = Path(__file__).parent.parent
CONFIG_DIR = ROOT_DIR / "config"
DATA_DIR = ROOT_DIR / "data"
LOGS_DIR = ROOT_DIR / "logs"
TEMPLATES_DIR = ROOT_DIR / "templates"

# Ensure directories exist
for d in [DATA_DIR, LOGS_DIR, DATA_DIR / "screenshots", DATA_DIR / "resumes",
          DATA_DIR / "cover_letters", DATA_DIR / "company_research"]:
    d.mkdir(parents=True, exist_ok=True)

# Configure logging
logger.add(
    LOGS_DIR / "jobhunter_{time:YYYY-MM-DD}.log",
    rotation="1 day",
    retention="30 days",
    level="INFO",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {module}:{function} | {message}"
)


class Config:
    """Singleton configuration manager."""
    _instance = None
    _config = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def load(self, config_path: str = None):
        if config_path is None:
            config_path = CONFIG_DIR / "config.yaml"
        
        if not Path(config_path).exists():
            console.print(Panel(
                "[red]Config not found![/red]\n"
                f"Copy config_template.yaml to config.yaml and fill in your details:\n"
                f"  cp {CONFIG_DIR}/config_template.yaml {CONFIG_DIR}/config.yaml",
                title="⚠️ Setup Required"
            ))
            raise FileNotFoundError(f"Config file not found: {config_path}")
        
        with open(config_path, 'r') as f:
            self._config = yaml.safe_load(f)
        
        logger.info(f"Config loaded from {config_path}")
        return self._config

    @property
    def config(self):
        if self._config is None:
            self.load()
        return self._config

    def get(self, *keys, default=None):
        """Nested config access: config.get('ai', 'llm_model')"""
        val = self._config
        for key in keys:
            if isinstance(val, dict):
                val = val.get(key, default)
            else:
                return default
        return val


def generate_job_id(title: str, company: str, url: str = "") -> str:
    """Generate unique job ID from title + company + url."""
    raw = f"{title.lower().strip()}{company.lower().strip()}{url.strip()}"
    return hashlib.md5(raw.encode()).hexdigest()[:12]


def timestamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def date_stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def human_delay(min_sec: float = 1.0, max_sec: float = 3.0):
    """Random delay to mimic human behavior."""
    import random
    import time
    delay = random.uniform(min_sec, max_sec)
    time.sleep(delay)


def banner():
    console.print(Panel.fit(
        "[bold cyan]🎯 JobHunter AI[/bold cyan]\n"
        "[dim]Autonomous Job Application Agent[/dim]\n"
        "[dim]Local • Free • Private • Powered by Ollama[/dim]",
        border_style="cyan"
    ))
