"""Tier 1: Keyword/regex-based filtering for complaint and pain point signals."""

import logging
import re
from storage.database import Database

logger = logging.getLogger(__name__)

# Patterns with weights. Higher weight = stronger signal.
COMPLAINT_PATTERNS = {
    # Direct frustration
    r"\b(frustrated|frustrating|annoying|annoyed|infuriating)\b": 2,
    r"\b(hate|hating|despise)\s+(doing|using|dealing|managing)\b": 3,
    r"\b(waste|wasting)\s+(time|hours|money|days)\b": 3,
    r"\b(sick\s+and\s+tired|fed\s+up|had\s+enough)\b": 3,
    r"\b(nightmare|hellish|painful|tedious|soul.?crushing)\b": 2,

    # Pain points / problems
    r"\b(pain\s*point|bottleneck|dealbreaker|deal.?breaker)\b": 3,
    r"\b(struggle|struggling|struggled)\s+(with|to)\b": 2,
    r"\b(can'?t\s+find|no\s+good\s+(way|tool|solution|software))\b": 3,
    r"\b(wish\s+there\s+was|if\s+only\s+there\s+was|someone\s+should\s+(build|make|create))\b": 4,
    r"\b(there\s+has\s+to\s+be\s+a\s+better\s+way)\b": 4,
    r"\b(looking\s+for\s+(a\s+)?(tool|solution|software|app|service|alternative))\b": 3,

    # Manual work signals
    r"\b(manual(ly)?|by\s+hand|spreadsheet|copy.?paste|data\s+entry)\b": 2,
    r"\b(takes?\s+(me\s+)?(hours|forever|too\s+long|all\s+day))\b": 3,
    r"\b(automate|automation|streamline)\b": 2,
    r"\b(repetitive|redundant|duplicate\s+work)\b": 2,

    # Spending / cost complaints
    r"\b(too\s+expensive|overpriced|costs?\s+too\s+much|rip.?off)\b": 3,
    r"\b(paying|spend|spent)\s+\$?\d+": 2,
    r"\b(cheaper|affordable)\s+(alternative|option|solution)\b": 3,

    # Broken processes
    r"\b(broken|outdated|clunky|buggy|unreliable)\b": 2,
    r"\b(workaround|hack|jerry.?rig|duct.?tape)\b": 2,
    r"\b(falls?\s+apart|breaks?\s+(every|all\s+the\s+time|constantly))\b": 3,

    # Business-specific
    r"\b(invoic|billing|payroll|scheduling|inventory|crm|erp)\b": 1,
    r"\b(client\s+management|project\s+management|lead\s+generation)\b": 1,
    r"\b(onboard|compliance|permit|inspection|quote|estimat)\b": 1,
}


class KeywordFilter:
    def __init__(self, db: Database, min_score: float = 3.0):
        self.db = db
        self.min_score = min_score
        self.patterns = {
            re.compile(pattern, re.IGNORECASE): weight
            for pattern, weight in COMPLAINT_PATTERNS.items()
        }

    def process(self) -> tuple[int, int]:
        """Process unfiltered content through keyword patterns.
        Returns (total_processed, passed_filter)."""
        unprocessed = self.db.get_unprocessed_content()
        total = len(unprocessed)
        passed = 0

        for item in unprocessed:
            text = f"{item['title'] or ''} {item['body'] or ''}"
            scores = {}
            total_score = 0.0

            for pattern, weight in self.patterns.items():
                matches = pattern.findall(text)
                if matches:
                    scores[pattern.pattern] = weight * len(matches)
                    total_score += weight * len(matches)

            # Always record the match (even if score is 0) so we don't reprocess
            self.db.insert_keyword_match(
                raw_content_id=item["id"],
                pattern_scores=scores,
                total_score=total_score
            )

            if total_score >= self.min_score:
                passed += 1

        logger.info(f"Keyword filter: {total} processed, {passed} passed (min_score={self.min_score})")
        return total, passed
