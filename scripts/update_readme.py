#!/usr/bin/env python3
"""Auto-update README.md's project totals (and the projects table and tech stack, where the README has them)
using the GitHub API."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
import urllib.parse
import urllib.request
import html

TOKEN = os.environ.get("GH_TOKEN", "")
USERNAME = os.environ.get("GITHUB_USERNAME", "CryptoPilot16")

# Project registry — emoji, description, and stack are manually curated; lines auto-counted.
# New repos not listed here are auto-discovered and appended with defaults.
PROJECTS = [
    {"repo": "axiom",             "emoji": "✈️", "desc": "Airline ops substrate", "stack": ["Rust", "Node.js", "PostgreSQL", "Next.js"], "preview": "/projects/axiom/assets/preview.png"},
    {"repo": "mythex",            "emoji": "⚔️",  "desc": "A browser-based 3D MMORPG engine", "stack": ["JavaScript", "TypeScript", "React", "Vite", "Solana"], "preview": "/projects/mythex/assets/preview.png"},
    {"repo": "pm-relay",          "emoji": "📊", "desc": "Multi-venue spread tracking and execution",         "stack": ["Python", "Node.js", "React", "Polygon", "Playwright"], "preview": "/projects/pm-relay/assets/preview.png"},
    {"repo": "Tailwinds",         "emoji": "✈️",  "desc": "Flight data aggregation and alerting",              "stack": ["TypeScript", "Next.js", "Node.js", "PostgreSQL", "Tailwind CSS"], "preview": "/projects/Tailwinds/assets/preview.png"},
    {"repo": "f1_analytics",      "emoji": "🏎️",  "desc": "F1 telemetry analysis and fantasy optimization",    "stack": ["JavaScript", "React", "Vite", "Node.js"], "preview": "/projects/f1_analytics/assets/preview.png"},
    {"repo": "skybuddy",          "emoji": "🌍", "desc": "3D social flight tracker",                          "stack": ["JavaScript", "Cesium.js", "Node.js", "PostgreSQL", "Playwright"],
     "preview": "/projects/skybuddy/assets/preview.png"},
    {"repo": "skybuddy-ios",      "emoji": "✈️",  "desc": "Capacitor iOS wrapper for SkyBuddy — loads app.skybuddy.live", "stack": ["Claude Code", "JavaScript", "Node.js"],
     "preview": "/projects/skybuddy/assets/preview.png"},
    {"repo": "TradingOdds",       "emoji": "🎯", "desc": "Prediction market execution layer",                 "stack": ["TypeScript", "Next.js", "React", "Tailwind CSS", "ethers.js"], "preview": "/projects/TradingOdds/assets/preview.png"},
    {"repo": "smartmoney-radar",  "emoji": "🔍", "desc": "On-chain wallet profiling and flow monitoring",     "stack": ["TypeScript", "Next.js", "React", "PostgreSQL", "ethers.js", "Solana"], "preview": "/projects/smartmoney-radar/assets/preview.png"},
    {"repo": "clawnux-v3",        "emoji": "🤖", "desc": "AI-powered autonomous software factory",                          "stack": ["Shell", "Next.js", "PostgreSQL", "Claude Code"], "preview": "/projects/clawnux-v3/assets/preview.png"},
    {"repo": "govdeals-platform", "emoji": "🏛️",  "desc": "Gov surplus property scraper with Zillow valuations", "stack": ["TypeScript", "Python", "Next.js", "Node.js", "PostgreSQL", "Playwright"], "preview": "/projects/govdeals-platform/assets/preview.png"},
    {"repo": "watch-control",     "emoji": "⌚",  "desc": "Approve Codex and Claude Code commands from your Apple Watch — native watchOS app + Node.js bridge over Tailscale", "stack": ["Swift", "SwiftUI", "watchOS", "Node.js", "Shell", "Python", "Next.js", "Tailscale"],
     "preview": "/projects/watchcontrol/assets/preview.png"},
    {"repo": "echoes",            "emoji": "👻", "desc": "Eternal Conversational Hologram Of Embedded Souls", "stack": ["TypeScript", "Next.js", "Tailwind CSS", "Three.js", "Python", "FastAPI", "PostgreSQL", "RunPod"],
     "preview": "/projects/echoes/assets/preview.png"},
    {"repo": "tokens",            "emoji": "🪙", "desc": "Multi-model API usage dashboard and cost tracker",  "stack": ["JavaScript", "Node.js", "HTML"], "preview": "/projects/tokens/assets/preview.png"},
    {"repo": "snapmolt",          "emoji": "📞", "desc": "Outbound voice-call bridge with AI & TTS",           "stack": ["JavaScript", "Node.js", "Twilio", "Express"], "preview": "/projects/snapmolt/assets/preview.png"},
    {"repo": "uploader",          "emoji": "📤", "desc": "Telegram bot that saves files to your VPS and replies with the path", "stack": ["JavaScript", "Node.js", "Telegram"],
     "preview": "/projects/uploader/assets/preview.png"},
    {"repo": "smartcommit",       "emoji": "🔁", "desc": "Autopilot commits across all your repos",                         "stack": ["Shell", "Ollama", "GitHub API", "Telegram"],
     "preview": "/projects/smartcommits/assets/preview.png"},
    {"repo": "nysm",              "emoji": "📡", "desc": "WiFi-based body detection and multi-camera home surveillance with 3D spatial mapping", "stack": ["JavaScript", "Node.js", "Express"], "preview": "/projects/nysm/assets/preview.png"},
    {"repo": "terminal",          "emoji": "📟", "desc": "Unified X + Telegram feed (aggregation only)", "stack": ["TypeScript", "Node.js", "Python", "Telethon", "Express"]},
    {"repo": "watcher",           "emoji": "👁️", "desc": "Mission control for multi-agent operations — 3D office floor visibility, sessions, runs, flows, logs, health", "stack": ["TypeScript", "Next.js", "Three.js", "PostgreSQL", "React"],
     "preview": "/projects/watcher/assets/preview.png"},
    {"repo": "agenda",            "emoji": "📅", "desc": "Personal schedule viewer",
     "stack": ["TypeScript", "React", "Vite", "Node.js", "Caddy"]},
    # One entry for all of ZAZA: lines of the extra repos are added to the main one's.
    {"repo": "zazadog-site",      "emoji": "⚡", "desc": "$ZAZA site, ZAZA World pixel MMORPG and on-chain reward vault",
     "stack": ["JavaScript", "Node.js", "Rust", "Solana", "Python"], "extra_repos": ["zaza-vault"]},
]

# Keep project names compact in the README table for cleaner spacing.
MAX_PROJECT_NAME_LEN = 16
DISPLAY_NAME_OVERRIDES = {
    "smartmoney-radar": "smartmoney",
    "govdeals-platform": "govdeals",
    "pm-relay": "Oddsgap",
    "zazadog-site": "ZAZA",
}

# Path to the website directory — write projects.json here after each sync
WEBSITE_DIR = os.environ.get("WEBSITE_DIR", "/opt/cryptopilotdev")

# What analyze_repo found, kept between runs so a repo is only cloned again after a push: cloning every repo every hour
# downloaded ~30 GB a day. The file names private repos, so it lives outside this repo.
CACHE_FILE = os.environ.get("REPO_CACHE_FILE") or os.path.expanduser("~/.cache/profile-readme/repo-analysis.json")
REPO_STATE = {}  # lowercase repo name -> what must still match for its cached analysis to hold, from discover_repos()

# Repos to never include (profile repo, forks, etc.)
IGNORE_REPOS = {USERNAME, USERNAME.lower(), ".github", "dotfiles", "cryptopilotdev", "cryptopilot16.github.io"}
IGNORE_REPO_EXACT = {f"App{i}" for i in range(1, 11)}
IGNORE_REPO_EXACT_LOWER = {name.lower() for name in IGNORE_REPO_EXACT}

# Only show auto-discovered repos created on or after this date
AUTO_DISCOVER_SINCE = "2026-01-01T00:00:00Z"
# Repos tagged with this GitHub topic are never auto-discovered (kept off the README and cryptopilot.dev).
HIDE_TOPIC = "hide-from-profile"

# Language → stack label mapping for auto-discovered repos
LANG_MAP = {
    "Python": "Python", "JavaScript": "JavaScript", "TypeScript": "TypeScript",
    "Shell": "Shell", "Go": "Go", "Rust": "Rust", "Java": "Java",
    "HTML": "HTML", "CSS": "CSS", "Vue": "Vue", "Svelte": "Svelte",
}

TECH_ROW_ORDER = ["Languages", "Frontend", "Backend", "Infra", "Web3", "AI", "Other"]

# Baseline badges we always show, plus dynamic additions from project stacks.
BASE_TECH_STACK = {
    "Languages": ["Python", "TypeScript", "JavaScript"],
    "Frontend": ["React", "Next.js", "Cesium.js"],
    "Backend": ["Node.js", "PostgreSQL"],
    "Infra": ["Linux", "Caddy", "PM2", "Playwright"],
    "Web3": ["Polygon", "ethers.js"],
    "AI": ["Claude API", "Claude Code", "Codex"],
}

TECH_BADGES = {
    "Python": {"category": "Languages", "color": "3776AB", "logo": "python", "logoColor": "white"},
    "TypeScript": {"category": "Languages", "color": "3178C6", "logo": "typescript", "logoColor": "white"},
    "JavaScript": {"category": "Languages", "color": "F7DF1E", "logo": "javascript", "logoColor": "black"},
    "Shell": {"category": "Languages", "color": "4EAA25", "logo": "gnubash", "logoColor": "white"},
    "Swift": {"category": "Languages", "color": "F05138", "logo": "swift", "logoColor": "white"},
    "Go": {"category": "Languages", "color": "00ADD8", "logo": "go", "logoColor": "white"},
    "Rust": {"category": "Languages", "color": "000000", "logo": "rust", "logoColor": "white"},
    "Java": {"category": "Languages", "color": "007396", "logo": "openjdk", "logoColor": "white"},
    "HTML": {"category": "Languages", "color": "E34F26", "logo": "html5", "logoColor": "white"},
    "CSS": {"category": "Languages", "color": "1572B6", "logo": "css3", "logoColor": "white"},
    "React": {"category": "Frontend", "color": "61DAFB", "logo": "react", "logoColor": "black"},
    "Next.js": {"category": "Frontend", "color": "000000", "logo": "nextdotjs", "logoColor": "white"},
    "Tailwind CSS": {"category": "Frontend", "color": "06B6D4", "logo": "tailwindcss", "logoColor": "white"},
    "Three.js": {"category": "Frontend", "color": "000000", "logo": "threedotjs", "logoColor": "white"},
    "Cesium.js": {"category": "Frontend", "color": "6CADDF", "logo": "cesium", "logoColor": "white"},
    "Leaflet": {"category": "Frontend", "color": "199900", "logo": "leaflet", "logoColor": "white"},
    "Vite": {"category": "Frontend", "color": "646CFF", "logo": "vite", "logoColor": "white"},
    "Vue": {"category": "Frontend", "color": "4FC08D", "logo": "vuedotjs", "logoColor": "white"},
    "Svelte": {"category": "Frontend", "color": "FF3E00", "logo": "svelte", "logoColor": "white"},
    "SwiftUI": {"category": "Frontend", "color": "0091FF", "logo": "swift", "logoColor": "white"},
    "Node.js": {"category": "Backend", "color": "339933", "logo": "nodedotjs", "logoColor": "white"},
    "FastAPI": {"category": "Backend", "color": "009688", "logo": "fastapi", "logoColor": "white"},
    "PostgreSQL": {"category": "Backend", "color": "4169E1", "logo": "postgresql", "logoColor": "white"},
    "Express": {"category": "Backend", "color": "000000", "logo": "express", "logoColor": "white"},
    "Stripe": {"category": "Backend", "color": "635BFF", "logo": "stripe", "logoColor": "white"},
    "Twilio": {"category": "Backend", "color": "F22F46", "logo": "twilio", "logoColor": "white"},
    "SendGrid": {"category": "Backend", "color": "51A9E3", "logo": "sendgrid", "logoColor": "white"},
    "Linux": {"category": "Infra", "color": "FCC624", "logo": "linux", "logoColor": "black"},
    "Caddy": {"category": "Infra", "color": "1F88C0", "logo": "caddy", "logoColor": "white"},
    "PM2": {"category": "Infra", "color": "2B037A", "logo": "pm2", "logoColor": "white"},
    "Playwright": {"category": "Infra", "color": "2EAD33", "logo": "playwright", "logoColor": "white"},
    "Puppeteer": {"category": "Infra", "color": "40B5A4", "logo": "puppeteer", "logoColor": "white"},
    "Vitest": {"category": "Infra", "color": "6E9F18", "logo": "vitest", "logoColor": "white"},
    "Vercel": {"category": "Infra", "color": "000000", "logo": "vercel", "logoColor": "white"},
    "tmux": {"category": "Infra", "color": "1BB91F"},
    "Tailscale": {"category": "Infra", "color": "242424", "logo": "tailscale", "logoColor": "white"},
    "watchOS": {"category": "Infra", "color": "000000", "logo": "apple", "logoColor": "white"},
    "Telegram": {"category": "Infra", "color": "26A5E4", "logo": "telegram", "logoColor": "white"},
    "Docker": {"category": "Infra", "color": "2496ED", "logo": "docker", "logoColor": "white"},
    "GitHub Actions": {"category": "Infra", "color": "2088FF", "logo": "githubactions", "logoColor": "white"},
    "RunPod": {"category": "Infra", "color": "FF6A00", "logo": "kubernetes", "logoColor": "white"},
    "Polygon": {"category": "Web3", "color": "8247E5", "logo": "polygon", "logoColor": "white"},
    "ethers.js": {"category": "Web3", "color": "2535A0", "logo": "ethereum", "logoColor": "white"},
    "Solana": {"category": "Web3", "color": "14F195", "logo": "solana", "logoColor": "black"},
    "Claude API": {"category": "AI", "color": "CC785C", "logo": "anthropic", "logoColor": "white", "badge": "Claude_API"},
    "Claude Code": {"category": "AI", "color": "CC785C", "logo": "anthropic", "logoColor": "white", "badge": "Claude_Code"},
    "Codex": {"category": "AI", "color": "000000", "logo": "openai", "logoColor": "white"},
    "OpenAI": {"category": "AI", "color": "000000", "logo": "openai", "logoColor": "white"},
    "Anthropic": {"category": "AI", "color": "CC785C", "logo": "anthropic", "logoColor": "white"},
    "Ollama": {"category": "AI", "color": "111111", "logo": "ollama", "logoColor": "white"},
    "Whisper": {"category": "AI", "color": "111111", "logo": "openai", "logoColor": "white"},
}

TECH_ALIAS_MAP = {
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "next": "Next.js",
    "nextjs": "Next.js",
    "reactjs": "React",
    "tailwind": "Tailwind CSS",
    "tailwindcss": "Tailwind CSS",
    "tailwind css": "Tailwind CSS",
    "three": "Three.js",
    "three.js": "Three.js",
    "vitejs": "Vite",
    "fastapi": "FastAPI",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "vue.js": "Vue",
    "cesium": "Cesium.js",
    "leaflet.js": "Leaflet",
    "ethers": "ethers.js",
    "ethersjs": "ethers.js",
    "solana web3": "Solana",
    "tmux session": "tmux",
    "anthropic": "Anthropic",
    "claude": "Claude API",
    "claude sonnet": "Claude API",
    "openai api": "OpenAI",
    "telegram bot": "Telegram",
}

TECH_CANONICAL_BY_LOWER = {name.lower(): name for name in TECH_BADGES}

# File extensions to count
CODE_EXTENSIONS = {
    ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".sh", ".bash",
    ".css", ".html", ".json", ".sql", ".yml", ".yaml",
    ".rs", ".go", ".java", ".c", ".cpp", ".h",
    ".md", ".toml", ".cfg", ".ini", ".env",
    ".svelte", ".vue",
}

SKIP_DIRS = {"node_modules", ".git", "vendor", "dist", "build", ".next",
             "__pycache__", ".venv", "venv", "env", ".tox", "coverage",
             ".nyc_output", "target", "out"}


def gh_api(path):
    """Call GitHub API."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "readme-updater",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(f"https://api.github.com/{path}", headers=headers)
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read())
    except Exception as e:
        print(f"  API error for {path}: {e}")
        return None


def detect_stack_from_repo(repo_path):
    """Detect tech stack by inspecting dependency files and code in a cloned repo."""
    stack = set()

    # --- package.json (Node/JS/TS ecosystem) ---
    pkg_path = os.path.join(repo_path, "package.json")
    if os.path.isfile(pkg_path):
        try:
            pkg = json.loads(open(pkg_path, "r").read())
            all_deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
            dep_map = {
                "react": "React", "next": "Next.js", "vue": "Vue", "svelte": "Svelte",
                "vite": "Vite", "tailwindcss": "Tailwind CSS", "three": "Three.js",
                "cesium": "Cesium.js", "leaflet": "Leaflet", "express": "Express",
                "fastify": "Node.js", "stripe": "Stripe", "pg": "PostgreSQL",
                "sequelize": "PostgreSQL", "prisma": "PostgreSQL", "drizzle-orm": "PostgreSQL",
                "playwright": "Playwright", "puppeteer": "Puppeteer", "vitest": "Vitest",
                "ethers": "ethers.js", "@solana/web3.js": "Solana",
                "@anthropic-ai/sdk": "Claude API", "anthropic": "Claude API",
                "openai": "OpenAI", "ollama": "Ollama",
                "twilio": "Twilio", "@sendgrid/mail": "SendGrid",
                "node-telegram-bot-api": "Telegram", "telegraf": "Telegram", "grammy": "Telegram",
            }
            for dep, tech in dep_map.items():
                if dep in all_deps:
                    stack.add(tech)
            if any(dep in all_deps for dep in ("typescript", "ts-node", "@types/node")):
                stack.add("TypeScript")
            else:
                stack.add("JavaScript")
            stack.add("Node.js")
        except (json.JSONDecodeError, OSError):
            pass

    # --- requirements.txt / pyproject.toml (Python) ---
    for req_file in ("requirements.txt", "requirements-dev.txt"):
        req_path = os.path.join(repo_path, req_file)
        if os.path.isfile(req_path):
            stack.add("Python")
            try:
                content = open(req_path, "r").read().lower()
                py_dep_map = {
                    "fastapi": "FastAPI", "flask": "Python", "django": "Python",
                    "anthropic": "Claude API", "openai": "OpenAI",
                    "playwright": "Playwright", "psycopg": "PostgreSQL",
                    "sqlalchemy": "PostgreSQL", "stripe": "Stripe",
                    "twilio": "Twilio", "sendgrid": "SendGrid",
                }
                for dep, tech in py_dep_map.items():
                    if dep in content:
                        stack.add(tech)
            except OSError:
                pass

    pyproj = os.path.join(repo_path, "pyproject.toml")
    if os.path.isfile(pyproj):
        stack.add("Python")
        try:
            content = open(pyproj, "r").read().lower()
            if "fastapi" in content:
                stack.add("FastAPI")
            if "anthropic" in content:
                stack.add("Claude API")
        except OSError:
            pass

    # --- Cargo.toml (Rust) / go.mod (Go) ---
    if os.path.isfile(os.path.join(repo_path, "Cargo.toml")):
        stack.add("Rust")
    if os.path.isfile(os.path.join(repo_path, "go.mod")):
        stack.add("Go")

    # --- Dockerfile / docker-compose ---
    if os.path.isfile(os.path.join(repo_path, "Dockerfile")) or os.path.isfile(os.path.join(repo_path, "docker-compose.yml")):
        stack.add("Docker")

    # --- .github/workflows (GitHub Actions) ---
    if os.path.isdir(os.path.join(repo_path, ".github", "workflows")):
        stack.add("GitHub Actions")

    # --- CLAUDE.md presence → Claude Code ---
    if os.path.isfile(os.path.join(repo_path, "CLAUDE.md")):
        stack.add("Claude Code")

    # --- Detect languages from file extensions (catches projects without dependency files) ---
    ext_lang = {
        ".js": "JavaScript", ".mjs": "JavaScript", ".jsx": "JavaScript",
        ".ts": "TypeScript", ".tsx": "TypeScript",
        ".py": "Python", ".sh": "Shell", ".bash": "Shell",
        ".go": "Go", ".rs": "Rust", ".java": "Java",
        ".html": "HTML", ".css": "CSS",
        ".svelte": "Svelte", ".vue": "Vue",
    }
    for root, dirs, files in os.walk(repo_path):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext in ext_lang:
                stack.add(ext_lang[ext])

    return stack


def extract_readme_desc(repo_path):
    """Extract a one-line description from a project's README.md."""
    for fname in ("README.md", "readme.md", "Readme.md"):
        fpath = os.path.join(repo_path, fname)
        if not os.path.isfile(fpath):
            continue
        try:
            with open(fpath, "r", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    if line.startswith(("#", "![", "[![", "<", "|", "---", "===")):
                        continue
                    if line.count("](") > 2:
                        continue
                    # Strip markdown formatting
                    clean = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', line)
                    clean = re.sub(r'[*_`>]', '', clean).strip()
                    if len(clean) > 15:
                        return clean[:80].rstrip(".,;:")
        except OSError:
            pass
    return ""


def analyze_repo(repo_name):
    """Clone repo shallow, count lines, and detect stack. Returns (lines, detected_stack, readme_desc)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        if TOKEN:
            clone_url = f"https://x-access-token:{TOKEN}@github.com/{USERNAME}/{repo_name}.git"
        else:
            clone_url = f"https://github.com/{USERNAME}/{repo_name}.git"
        try:
            result = subprocess.run(
                ["git", "clone", "--depth", "1", "--quiet", clone_url, tmpdir + "/repo"],
                capture_output=True, text=True, timeout=60,
            )
        except subprocess.TimeoutExpired:  # one slow repo mustn't stop the run (and its message holds the token)
            print(f"  Clone timed out for {repo_name}")
            return None, set(), ""
        if result.returncode != 0:
            print(f"  Clone failed for {repo_name}: {result.stderr.strip()}")
            return None, set(), ""

        repo_path = tmpdir + "/repo"

        # Count lines
        total = 0
        for dirpath, dirs, files in os.walk(repo_path):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            rel = os.path.relpath(dirpath, repo_path)
            if any(s in rel for s in SKIP_DIRS):
                continue
            for f in files:
                ext = os.path.splitext(f)[1].lower()
                if ext in CODE_EXTENSIONS:
                    try:
                        with open(os.path.join(dirpath, f), "r", errors="ignore") as fh:
                            total += sum(1 for _ in fh)
                    except (OSError, UnicodeDecodeError):
                        pass

        # Detect stack and extract description from README
        detected_stack = detect_stack_from_repo(repo_path)
        readme_desc = extract_readme_desc(repo_path)

        return total, detected_stack, readme_desc


def script_version():
    """Changes with this file, so new counting rules don't reuse old results."""
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def load_repo_cache():
    """The saved analyses, or none if the file is missing, unreadable or from another version of this script."""
    try:
        with open(CACHE_FILE) as f:
            cache = json.load(f)
        return cache["repos"] if cache.get("version") == script_version() else {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def save_repo_cache(repos):
    try:
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        with open(CACHE_FILE + ".tmp", "w") as f:
            json.dump({"version": script_version(), "repos": repos}, f)
        os.replace(CACHE_FILE + ".tmp", CACHE_FILE)
    except OSError as e:
        print(f"  Could not write {CACHE_FILE}: {e}")


def analyze_repo_cached(repo_name, old, new):
    """analyze_repo, skipping the clone when the repo hasn't changed since `old` was saved. Results go in `new`."""
    state = REPO_STATE.get(repo_name.lower())
    hit = old.get(repo_name)
    if state and hit and hit["state"] == state:
        new[repo_name] = hit
        return hit["lines"], set(hit["stack"]), hit["readme_desc"]
    lines, stack, readme_desc = analyze_repo(repo_name)
    if state and lines is not None:
        new[repo_name] = {"state": state, "lines": lines, "stack": sorted(stack), "readme_desc": readme_desc}
    return lines, stack, readme_desc


def format_lines(n):
    """Format line count: 1234 -> ~1K, 56789 -> ~57K, 1029686 -> ~1.03M."""
    if n is None:
        return "—"
    if n >= 999_500:
        return f"~{n / 1_000_000:.2f}M"
    if n < 500:
        return f"~{n}"
    elif n < 1000:
        return f"~{round(n / 100) * 100}"
    else:
        k = round(n / 1000)
        return f"~{k}K"


def infer_project_emoji(repo_name, desc="", stack=None):
    """Pick a more specific emoji from repo name/description/stack hints."""
    stack = stack or []
    text = f"{repo_name} {desc} {' '.join(stack)}".lower()

    if any(k in text for k in ("nysm", "surveil", "security", "csi", "camera", "wifi", "radar")):
        return "📡"
    if any(k in text for k in ("f1", "formula", "race", "racing")):
        return "🏎️"
    if any(k in text for k in ("flight", "aviation", "airline", "airport", "sky")):
        return "✈️"
    if any(k in text for k in ("trade", "trading", "market", "odds", "dex", "token", "wallet", "crypto", "defi", "solidity")):
        return "📈"
    if any(k in text for k in ("agent", "ai", "llm", "claude", "openai", "codex", "whisper", "chatbot")):
        return "🤖"
    if any(k in text for k in ("deploy", "infra", "server", "ops", "watch", "monitor", "toolkit", "control")):
        return "🛠️"
    if any(k in text for k in ("3d", "simulator", "visual", "vision", "render", "image", "video")):
        return "🧭"
    return "📦"


def compact_project_name(repo_name, max_len=MAX_PROJECT_NAME_LEN):
    """Return a short display name for README while preserving repo identity separately."""
    name = DISPLAY_NAME_OVERRIDES.get(repo_name, repo_name)
    if len(name) <= max_len:
        return name

    # Prefer whole '-' segments when possible.
    if "-" in name:
        parts = name.split("-")
        chosen = []
        for part in parts:
            candidate = "-".join(chosen + [part])
            if len(candidate) <= max_len:
                chosen.append(part)
            else:
                break
        if chosen:
            candidate = "-".join(chosen)
            if len(candidate) <= max_len:
                return candidate

    # Hard truncate as fallback.
    if max_len <= 3:
        return name[:max_len]
    return name[: max_len - 3] + "..."


def discover_repos():
    """Fetch all repos (including private) and merge with curated PROJECTS list."""
    known = {p["repo"].lower(): p for p in PROJECTS}
    known.update({r.lower(): p for p in PROJECTS for r in p.get("extra_repos", [])})
    merged = list(PROJECTS)  # start with curated order

    # Fetch all repos owned by user (public + private with auth)
    page = 1
    while True:
        endpoint = f"user/repos?per_page=100&page={page}&affiliation=owner&sort=updated"
        if not TOKEN:
            endpoint = f"users/{USERNAME}/repos?per_page=100&page={page}&type=owner"
        data = gh_api(endpoint)
        if not data:
            break
        for r in data:
            name = r["name"]
            lowered = name.lower()
            REPO_STATE[lowered] = f"{r.get('pushed_at')}|{r.get('default_branch')}"
            if (
                r.get("fork")
                or name in IGNORE_REPOS
                or lowered in IGNORE_REPOS
                or name in IGNORE_REPO_EXACT
                or lowered in IGNORE_REPO_EXACT_LOWER
                or HIDE_TOPIC in (r.get("topics") or [])
            ):
                continue
            if name.lower() not in known:
                created = r.get("created_at", "")
                if created < AUTO_DISCOVER_SINCE:
                    continue
                lang = (r.get("language") or "").strip()
                lang_stack = [LANG_MAP[lang]] if lang in LANG_MAP else [lang] if lang else []
                desc = (r.get("description") or "").strip() or name
                merged.append({
                    "repo": name,
                    "emoji": infer_project_emoji(name, desc, lang_stack),
                    "desc": desc[:60],
                    "stack": [],
                    "_auto": True,
                })
                print(f"  [auto-discovered] {name} (created {created[:10]})")
        if len(data) < 100:
            break
        page += 1

    return merged


def build_projects_table(projects_data):
    """Build HTML table with wider project column and non-wrapping project labels."""
    lines = [
        "<table>",
        "<colgroup>",
        '  <col width="32%" />',
        '  <col width="40%" />',
        '  <col width="20%" />',
        '  <col width="8%" />',
        "</colgroup>",
        "<tr>",
        "  <th align=\"left\">Project</th>",
        "  <th align=\"left\">Description</th>",
        "  <th align=\"left\">Stack</th>",
        "  <th align=\"right\">Lines</th>",
        "</tr>",
    ]
    for p in projects_data:
        stack_str = " ".join(f"<code>{html.escape(s)}</code>" for s in p["stack"])
        emoji = p.get("emoji", "📦")
        display_repo = p.get("display_repo", p["repo"])
        name_cell = html.escape(display_repo)
        lines.extend([
            "<tr>",
            f"  <td><nobr>{emoji}&nbsp;<b>{name_cell}</b></nobr></td>",
            f"  <td>{html.escape(p['desc'])}</td>",
            f"  <td>{stack_str}</td>",
            f"  <td align=\"right\">{html.escape(p['lines_fmt'])}</td>",
            "</tr>",
        ])
    total = sum(p.get("lines_raw", 0) for p in projects_data)
    total_fmt = format_lines(total)
    count = len(projects_data)
    lines.extend([
        "<tr>",
        "  <td></td>",
        "  <td></td>",
        f"  <td><b>{count} projects</b></td>",
        f"  <td align=\"right\"><b>{html.escape(total_fmt)}</b></td>",
        "</tr>",
        "</table>",
    ])
    return "\n".join(lines)


def normalize_tech_name(name):
    """Normalize stack item labels to canonical tech badge names."""
    raw = (name or "").strip()
    if not raw or raw == "—":
        return ""
    lowered = raw.lower()
    if lowered in TECH_ALIAS_MAP:
        return TECH_ALIAS_MAP[lowered]
    if lowered in TECH_CANONICAL_BY_LOWER:
        return TECH_CANONICAL_BY_LOWER[lowered]
    return raw


def build_badge_url(tech_name):
    """Build shields.io badge URL for a tech label."""
    meta = TECH_BADGES.get(tech_name)
    if not meta:
        label = urllib.parse.quote(tech_name.replace(" ", "_"), safe=".")
        return f"https://img.shields.io/badge/{label}-4B5563?style=flat-square"

    badge_label = meta.get("badge", tech_name).replace(" ", "_")
    label = urllib.parse.quote(badge_label, safe=".")
    url = f"https://img.shields.io/badge/{label}-{meta['color']}?style=flat-square"
    logo = meta.get("logo")
    if logo:
        url += f"&logo={urllib.parse.quote(logo)}"
    logo_color = meta.get("logoColor")
    if logo_color:
        url += f"&logoColor={urllib.parse.quote(logo_color)}"
    return url


def ordered_techs_for_row(row_name, row_values):
    """Keep baseline ordering stable; append new entries alphabetically."""
    base = BASE_TECH_STACK.get(row_name, [])
    ordered = [t for t in base if t in row_values]
    extras = sorted([t for t in row_values if t not in base], key=str.lower)
    return ordered + extras


def build_tech_stack_table(projects_data):
    """Build the HTML tech stack table from baseline + project stacks."""
    rows = {row: set(values) for row, values in BASE_TECH_STACK.items()}
    rows.setdefault("Other", set())

    for p in projects_data:
        for stack_item in p.get("stack", []):
            tech = normalize_tech_name(stack_item)
            if not tech:
                continue
            meta = TECH_BADGES.get(tech)
            row = meta["category"] if meta else "Other"
            rows.setdefault(row, set()).add(tech)

    html = ["<table>"]
    for row in TECH_ROW_ORDER:
        values = rows.get(row, set())
        if not values:
            continue
        ordered_techs = ordered_techs_for_row(row, values)
        html.append("<tr>")
        html.append(f'<td align="center"><b>{row}</b></td>')
        html.append("<td>")
        for tech in ordered_techs:
            html.append(f'<img src="{build_badge_url(tech)}" />')
        html.append("</td>")
        html.append("</tr>")
    html.append("</table>")
    return "\n".join(html)


PROJECT_STATS_START = "<!-- PROJECT-STATS:START -->"
PROJECT_STATS_END = "<!-- PROJECT-STATS:END -->"


def build_project_stats(count, total_fmt):
    """The README's "// projects" line: two badges, the number of projects and their total lines of code."""
    def badge(text):
        # shields.io reads "-" and "_" in a badge's text as separators unless they are doubled
        path = urllib.parse.quote(text.replace("-", "--").replace("_", "__"), safe="~.")
        return (f'<img src="https://img.shields.io/badge/{path}-000000?style=flat-square" '
                f'height="34" alt="{html.escape(text)}" />')
    return (f"{PROJECT_STATS_START}\n"
            f"{badge(f'{count} projects')}&nbsp;&nbsp;\n"
            f"{badge(f'{total_fmt} lines of code')}\n"
            f"{PROJECT_STATS_END}")


def update_readme(projects_data):
    """Replace the project totals, and the tech stack and projects table where the README still has them."""
    readme_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md")
    with open(readme_path, "r") as f:
        content = f.read()

    # No featured section any more: drop the old FEATURED PROJECTS block if it is still there.
    content = re.sub(r"\n*<!-- FEATURED PROJECTS -->[\s\S]*</table>\s*</div>", "", content, count=1)

    new_tech_table = build_tech_stack_table(projects_data)
    # The README has migrated from "### Tech Stack" markdown to an HTML
    # block anchored on "// tech stack". Try both so the script keeps
    # working if either layout is used.
    tech_pattern_md = r"(### Tech Stack\s*\n\s*\n)(<table>.*?</table>)"
    tech_pattern_html = (
        r"(// </span>tech stack[^\n]*</h3>\n</div>\n\n<div style=\"padding:4px 0\">\n)"
        r"<table[^>]*>.*?</table>"
    )
    if re.search(tech_pattern_md, content, flags=re.S):
        content = re.sub(tech_pattern_md, rf"\1{new_tech_table}", content, flags=re.S, count=1)
    elif re.search(tech_pattern_html, content, flags=re.S):
        content = re.sub(tech_pattern_html, rf"\1{new_tech_table}", content, flags=re.S, count=1)

    # Replace the projects table — handles both markdown ### heading and HTML <!-- PROJECTS --> style
    new_table = build_projects_table(projects_data)

    # Pattern 1: markdown ### Projects heading
    projects_pattern_md = (
        r"(### Projects\s*\n\s*\n)"
        r"(?:\| Project \| Description \|.*?\n(?:\|.*\n)+|<table>.*?</table>\s*)"
    )
    # Pattern 2: HTML <!-- PROJECTS --> block — anchored to the "// projects" header
    # to avoid matching the tech stack div which uses the same padding style
    projects_pattern_html = (
        r"(// </span>projects[^\n]*</h3>\n</div>\n\n<div style=\"padding:4px 0\">\n)"
        r"<table[^>]*>.*?</table>"
    )

    if re.search(projects_pattern_md, content, flags=re.S):
        content = re.sub(projects_pattern_md, rf"\1{new_table}\n", content, flags=re.S, count=1)
    elif re.search(projects_pattern_html, content, flags=re.S):
        content = re.sub(projects_pattern_html, rf"\1{new_table}", content, flags=re.S, count=1)

    # Update the project count/lines summary line in the section header
    total_lines = sum(p.get("lines_raw", 0) for p in projects_data)
    total_fmt = format_lines(total_lines)
    count = len(projects_data)
    content = re.sub(
        r'(// </span>projects &nbsp;)<span[^>]*>·[^<]*</span>',
        rf'\1<span style="font-size:13px;font-weight:400;color:#444">· {count} repos · {total_fmt} lines</span>',
        content
    )

    # Owner, 2026-12-02: the tech stack box and the projects table are off the README; only the two totals show.
    # Rewritten between its markers on every run, so the numbers stay current.
    stats = build_project_stats(count, total_fmt)
    content = re.sub(
        re.escape(PROJECT_STATS_START) + r".*?" + re.escape(PROJECT_STATS_END),
        lambda _m: stats, content, flags=re.S, count=1,
    )

    with open(readme_path, "w") as f:
        f.write(content)
    print(f"Updated {readme_path}")


def merge_stack(curated_stack, detected_stack, is_auto=False):
    """Merge curated stack with auto-detected stack.

    For curated projects: use the curated stack as-is (already hand-picked).
    For auto-discovered projects: pick the most important detected techs (max 5).
    """
    if not is_auto and curated_stack:
        # Curated projects already have a hand-picked stack — use it unchanged
        return curated_stack

    if not detected_stack:
        return curated_stack if curated_stack else ["—"]

    # For auto-discovered repos, pick the key stack items (max 5)
    # Priority: frameworks/tools > languages > generic stuff
    normalized = set()
    for t in detected_stack:
        n = normalize_tech_name(t)
        if n:
            normalized.add(n)

    # Filter out generic/noise: HTML, CSS, Shell are usually not the key stack
    noise = {"HTML", "CSS", "Shell"}
    key_techs = [t for t in normalized if t not in noise]
    filler = [t for t in normalized if t in noise]

    # If we have nothing interesting, fall back to the noise
    if not key_techs:
        key_techs = filler

    return sorted(key_techs, key=str.lower)[:5] if key_techs else ["—"]


def update_header_bio(repo_root="."):
    """Fetch the GitHub bio and write it as the subtitle line in header.svg."""
    data = gh_api(f"users/{USERNAME}")
    bio = (data or {}).get("bio") or ""
    bio = bio.strip()

    svg_path = os.path.join(repo_root, "header.svg")
    if not os.path.isfile(svg_path):
        print(f"  header.svg not found at {svg_path}, skipping bio update")
        return

    with open(svg_path, "r", encoding="utf-8") as f:
        content = f.read()

    bio_line = f'  <text fill="#8b949e" x="40" y="200" font-family="monospace" font-size="16">{html.escape(bio)}</text>'

    # Replace existing bio line if present, otherwise insert before </svg>
    if re.search(r'<text[^>]*y="200"[^>]*>', content):
        content = re.sub(r'  <text[^>]*y="200"[^>]*>.*?</text>', bio_line, content)
    else:
        content = content.replace("</svg>", f"{bio_line}\n</svg>")

    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(content)

    print(f"  Bio updated in header.svg: {bio!r}")


def write_projects_json(projects_data):
    """Write privacy-safe aggregate project stats to the public website."""
    output_path = os.path.join(WEBSITE_DIR, "projects.json")
    language_names = {"JavaScript", "TypeScript", "Python", "Rust", "Shell", "Swift", "HTML", "CSS", "Go", "Java"}
    languages = {item for p in projects_data for item in p.get("stack", []) if item in language_names}
    stats = {
        "projects": len(projects_data),
        "lines_raw": sum(p.get("lines_raw", 0) for p in projects_data),
        "languages": len(languages),
    }
    try:
        with open(output_path, "w") as f:
            json.dump(stats, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(f"Wrote {output_path} ({stats['projects']} aggregate projects; private metadata omitted)")
    except OSError as e:
        print(f"  Could not write {output_path}: {e}")


def main():
    print(f"Updating projects for {USERNAME}...")
    all_projects = discover_repos()
    projects_data = []
    old_cache, new_cache = load_repo_cache(), {}

    for p in all_projects:
        print(f"  {p['repo']}...", end=" ", flush=True)
        lines, detected_stack, readme_desc = analyze_repo_cached(p["repo"], old_cache, new_cache)
        for extra in p.get("extra_repos", []):
            more, more_stack, _ = analyze_repo_cached(extra, old_cache, new_cache)
            if more is not None:
                lines = (lines or 0) + more
            detected_stack |= more_stack
        fmt = format_lines(lines)
        stack = merge_stack(p.get("stack", []), detected_stack, is_auto=p.get("_auto", False))
        emoji = p.get("emoji")
        if not emoji or emoji == "📦":
            emoji = infer_project_emoji(p["repo"], p["desc"], stack)
        # Prefer README description when no hardcoded desc is set, or for auto-discovered repos
        if readme_desc and (p.get("_auto") or not p.get("desc")):
            p["desc"] = readme_desc
        print(f"{fmt} lines, stack: {', '.join(stack)}")
        # Skip auto-discovered repos with no meaningful code
        if p.get("_auto") and (lines or 0) < 50:
            print(f"    (skipped — too small)")
            continue
        projects_data.append({
            "repo": p["repo"],
            "display_repo": compact_project_name(p["repo"]),
            "emoji": emoji,
            "desc": p["desc"],
            "stack": stack,
            "lines_fmt": fmt,
            "lines_raw": lines or 0,
            "preview":  p.get("preview", ""),
        })

    save_repo_cache(new_cache)

    # Sort projects by total lines of code, descending
    projects_data.sort(key=lambda p: p["lines_raw"], reverse=True)

    update_readme(projects_data)
    update_header_bio(repo_root=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    write_projects_json(projects_data)

    # Auto-commit and push if running outside CI (the GH Actions workflow has its own commit step)
    if not os.environ.get("GITHUB_ACTIONS"):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        result = subprocess.run(
            ["git", "-C", repo_root, "diff", "--quiet", "README.md", "header.svg"],
            capture_output=True,
        )
        if result.returncode != 0:
            subprocess.run(["git", "-C", repo_root, "add", "README.md", "header.svg"], check=True)
            subprocess.run(
                ["git", "-C", repo_root, "commit", "-m", "Update projects + tech stack (auto-sync)"],
                check=True,
            )
            subprocess.run(["git", "-C", repo_root, "push"], check=True)
            print("Committed and pushed README update.")
        else:
            print("No changes to README.")

    print("Done.")


if __name__ == "__main__":
    main()
