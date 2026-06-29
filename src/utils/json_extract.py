import re
import json


def extract_json_from_text(text: str) -> str:
    """
    Extract first valid JSON object from text that may contain:
    - Pure JSON
    - JSON in ```json ... ``` blocks
    - JSON with surrounding prose
    """
    text = text.strip()

    # Try pure JSON first
    try:
        json.loads(text)
        return text
    except json.JSONDecodeError:
        pass

    # Try markdown code block
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
        candidate = match.group(1)
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            pass

    # Find first balanced { ... } block
    brace_count = 0
    start = -1
    for i, char in enumerate(text):
        if char == "{":
            if start == -1:
                start = i
            brace_count += 1
        elif char == "}":
            brace_count -= 1
            if brace_count == 0 and start != -1:
                candidate = text[start: i + 1]
                try:
                    json.loads(candidate)
                    return candidate
                except json.JSONDecodeError:
                    start = -1

    raise ValueError(f"No valid JSON found in text: {text[:300]}")
