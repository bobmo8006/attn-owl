from attn_owl.config import CATEGORY_KEYWORDS


def categorize(text: str) -> str:
    """Return the best-matching category for a piece of text."""
    text_lower = text.lower()
    scores = {}
    for category, keywords in CATEGORY_KEYWORDS.items():
        score = sum(1 for kw in keywords if kw in text_lower)
        if score > 0:
            scores[category] = score
    if not scores:
        return "Culture/Lifestyle"
    return max(scores, key=scores.get)
