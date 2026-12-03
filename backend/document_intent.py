import re


_COMPARISON = re.compile(
    r"\b(compar(?:e|ing|ison|isons)|contrast(?:s|ing)?|differentiate|"
    r"similarities|differences|differ|versus|vs\.?)\b|"
    r"\b(what (?:changed|do they have in common)|which (?:one )?is better|"
    r"how (?:are|do) (?:they|these|the files) (?:different|similar|compare))\b",
    re.IGNORECASE,
)
_CONTINUATION = re.compile(
    r"(?:please )?(?:continue|go on|go deeper|explain (?:more|further)|"
    r"(?:give (?:me )?|add )?more detail(?:s)?|make it (?:longer|more detailed)|"
    r"put (?:it|that|this) (?:in|into) a table)[.!?\s]*", re.IGNORECASE,
)


def is_comparison_request(message, history=None):
    if _COMPARISON.search(message):
        return True
    if _CONTINUATION.fullmatch(message.strip()):
        for turn in reversed(history or []):
            if turn.get("role") == "user" and not _CONTINUATION.fullmatch(turn["content"].strip()):
                return bool(_COMPARISON.search(turn["content"]))
    return False
