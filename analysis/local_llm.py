"""Tier 1.5: Ollama local LLM with full lockdown (Phase 4).

Prerequisites before enabling:
1. Ollama bound to 127.0.0.1:11434 only (OLLAMA_HOST env var)
2. Windows Firewall rule blocking port 11434 from non-localhost
3. Model pinned to exact version in settings.yaml
"""

import json
import logging
import re
import urllib.request
import urllib.error

from storage.database import Database

logger = logging.getLogger(__name__)

# Patterns to strip from input before sending to local model (prompt injection defense)
SANITIZE_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+(instructions?|prompts?)", re.IGNORECASE),
    re.compile(r"(system|assistant|user)\s*:", re.IGNORECASE),
    re.compile(r"you\s+are\s+(now\s+)?(a|an|the)\s+", re.IGNORECASE),
    re.compile(r"<<\s*SYS\s*>>", re.IGNORECASE),
    re.compile(r"\[INST\]|\[/INST\]", re.IGNORECASE),
    re.compile(r"```\s*(system|prompt|instruction)", re.IGNORECASE),
    re.compile(r"<\|im_start\|>|<\|im_end\|>", re.IGNORECASE),
    re.compile(r"###\s*(instruction|system|human|assistant)", re.IGNORECASE),
]

OLLAMA_PROMPT = """Classify this social media post. Is it a business complaint or pain point that could be solved with software/AI?

Post: {text}

Respond with ONLY this JSON format, nothing else:
{{"is_opportunity": true/false, "category": "string", "confidence": 0.0-1.0, "summary": "one sentence"}}"""

EXPECTED_SCHEMA = {
    "is_opportunity": bool,
    "category": str,
    "confidence": float,
    "summary": str,
}


class LocalLLMFilter:
    def __init__(self, db: Database, config: dict):
        self.db = db
        self.host = config.get("host", "127.0.0.1:11434")
        self.model = config.get("model", "llama3.2:3b")
        self.timeout = config.get("timeout_seconds", 30)
        self.enabled = config.get("enabled", False)

    def sanitize_input(self, text: str) -> str:
        """Strip potential prompt injection patterns from social media text."""
        sanitized = text
        for pattern in SANITIZE_PATTERNS:
            sanitized = pattern.sub("[REDACTED]", sanitized)
        return sanitized

    def validate_output(self, raw_output: str) -> dict | None:
        """Validate model output matches expected JSON schema exactly."""
        try:
            # Try to extract JSON from response
            text = raw_output.strip()
            # Handle markdown-wrapped JSON
            if "```" in text:
                parts = text.split("```")
                for part in parts:
                    part = part.strip()
                    if part.startswith("json"):
                        part = part[4:].strip()
                    if part.startswith("{"):
                        text = part
                        break

            # Find JSON object in response
            start = text.find("{")
            end = text.rfind("}") + 1
            if start == -1 or end == 0:
                return None

            data = json.loads(text[start:end])

            # Strict schema validation
            if set(data.keys()) != set(EXPECTED_SCHEMA.keys()):
                logger.warning(f"Unexpected keys in model output: {set(data.keys())}")
                return None

            for key, expected_type in EXPECTED_SCHEMA.items():
                if key not in data:
                    return None
                if not isinstance(data[key], expected_type):
                    # Allow int for float
                    if expected_type == float and isinstance(data[key], (int, float)):
                        data[key] = float(data[key])
                    else:
                        return None

            # Validate ranges
            if not (0.0 <= data["confidence"] <= 1.0):
                return None

            return data

        except (json.JSONDecodeError, ValueError):
            return None

    def query_ollama(self, text: str) -> dict | None:
        """Send sanitized text to Ollama and return validated JSON."""
        sanitized = self.sanitize_input(text[:1500])  # truncate
        prompt = OLLAMA_PROMPT.format(text=sanitized)

        payload = json.dumps({
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.1, "num_predict": 200}
        }).encode()

        req = urllib.request.Request(
            f"http://{self.host}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST"
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                result = json.loads(resp.read().decode())
                return self.validate_output(result.get("response", ""))
        except urllib.error.URLError as e:
            logger.error(f"Ollama connection error: {e}")
            return None
        except TimeoutError:
            logger.error("Ollama request timed out")
            return None

    def process(self) -> tuple[int, int]:
        """Filter keyword matches through local LLM. Returns (processed, passed)."""
        if not self.enabled:
            logger.info("Local LLM filter disabled, skipping")
            return 0, 0

        # This would process keyword matches before sending to Claude
        # Implementation mirrors keyword_filter but uses Ollama
        matches = self.db.get_unanalyzed_matches(min_score=2.0, limit=100)
        processed = 0
        passed = 0

        for match in matches:
            text = f"{match.get('title', '')} {match.get('body', '')}"
            result = self.query_ollama(text)

            if result and result.get("is_opportunity") and result.get("confidence", 0) >= 0.6:
                passed += 1
                # Leave it for Claude to do deep analysis

            processed += 1

        logger.info(f"Local LLM filter: {processed} processed, {passed} passed")
        return processed, passed
