"""Review preferences shared by direct tasks and per-message relay requests."""

REVIEW_LANGUAGES = {"zh-CN": "简体中文", "en": "英文"}


def review_language(value):
    """Accept only known codes. Prompts use the corresponding trusted display name."""
    if not isinstance(value, str) or value not in REVIEW_LANGUAGES:
        raise ValueError("评审输出语言仅支持简体中文或英文")
    return value
