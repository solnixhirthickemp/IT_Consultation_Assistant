from pathlib import Path

AGENTS_DIR = Path(__file__).parent.parent / "agents"


def load_agent_prompt(filename: str) -> str:
    """Load agent .md file, strip YAML frontmatter, return system prompt."""
    path = AGENTS_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"Agent file not found: {path}")

    content = path.read_text(encoding="utf-8")

    # Strip frontmatter between --- markers
    parts = content.split("---", maxsplit=2)
    if len(parts) >= 3:
        return parts[2].strip()

    return content.strip()
