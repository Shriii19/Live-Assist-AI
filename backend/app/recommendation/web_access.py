"""Track the scope of a website failure as each caller reply arrives."""

import re


WEB = re.compile(r"\b(web\s?sites?|web\s?pages?|pages?|sites?|browsers?|internet|online)\b")
ISSUE_BREAK = re.compile(r"[.!?;,]|\s+(?:but|however|and)\s+")
NORMAL_ACCESS = re.compile(
    r"\b(?:no|without(?: any)?|(?:does not|doesn't|do not|don't) have (?:a|any)) "
    r"(?:problems?|issues?|trouble|difficulty)\b"
)
FAILURE = re.compile(
    r"\b(can'?t|cannot|couldn'?t|won'?t|wouldn'?t|doesn'?t|don'?t|isn'?t|aren'?t|"
    r"no|not|nothing|unable|fail\w*|offline|down|error|tim(?:e[sd]?|ing) out)\b"
)
DEVICE = r"\b(?:phones?|tablets?|ipads?|iphones?|(?:other|another) (?:devices?|computers?|laptops?)|all (?:the )?devices|every device)\b"
CLAUSE_BREAK = re.compile(rf"[.!?;]|\s+(?:but|however)\s+|\s+and\s+(?=(?:my |the |a )?{DEVICE})")
OTHER_DEVICE = re.compile(DEVICE)
POSITIVE = re.compile(
    r"\b(works?|working|loads?|opens?|browses?|fine|online|succeeds?)\b|"
    r"\bcan (?:get on|access|open|load|browse)|\b(?:can|does)\s*$"
)
SAME_FAILURE = re.compile(r"\b(same (?:issue|problem|thing)|neither)\b")
NEGATIVE_RESULT = re.compile(
    r"\b(?:open|load|work|access|browse|get online)\w*\b|"
    r"\b(?:offline|down|same error)\b|\b(?:can't|cannot|doesn't|does not)(?: either)?$"
)
UNCERTAIN = re.compile(
    r"\b(not sure|(?:don'?t|do not) know|haven'?t (?:tried|tested|checked)|maybe|might|"
    r"haven'?t got|don'?t have|have no (?:phone|other device)|only (?:one|this) device)\b"
)
QUESTION = re.compile(r"^(?:can|could|does|do|is|are|will|would|did|what|which|how|why|where|when)\s+(?!not\b)")
CELLULAR = re.compile(r"\b(mobile data|cellular|4g|5g|hotspot)\b")
YES = re.compile(r"yes|yeah|yep|(?:(?:yes|yeah|yep)[, ]+)?(?:it|they|the (?:web)?site) (?:can|do|does|works?|loads?|opens?)(?: fine| now)?")
NO = re.compile(r"no|nope|(?:(?:no|nope)[, ]+)?(?:it|they|the (?:web)?site) (?:can'?t|cannot|don'?t|doesn'?t|do not|does not|won't|will not)(?: (?:work|load|open))?(?: either)?")


def advance_web(stage, raw_line):
    line = " ".join(raw_line.lower().replace("\u2019", "'").split())
    if not line:
        return stage
    line = NORMAL_ACCESS.sub("working", line)
    previous_stage = stage
    if stage == "waiting":
        # A failure in a separate clause may refer to a printer or another service.
        if not any(WEB.search(part) and FAILURE.search(part) for part in ISSUE_BREAK.split(line)):
            return stage
        stage = "scope"

    for part in CLAUSE_BREAK.split(line):
        clause = part.strip(" ,:")
        if not clause or QUESTION.search(clause) or UNCERTAIN.search(clause) or CELLULAR.search(clause):
            continue
        if OTHER_DEVICE.search(clause):
            # The phone could itself be the original affected device.
            if previous_stage == "waiting" and not re.search(r"\b(laptop|computer|another|other|all|every)\b", line):
                continue
            clause = re.sub(r"^(yes|no)[, ]+(?=(my|the|an?|it)\b)", "", clause)
            if SAME_FAILURE.search(clause) or (FAILURE.search(clause) and NEGATIVE_RESULT.search(clause)):
                stage = "network"
            elif not FAILURE.search(clause) and POSITIVE.search(clause):
                stage = "device"
        elif previous_stage == stage == "scope":
            # Bare answers only answer the first question, never a later one.
            if YES.fullmatch(clause):
                stage = "device"
            elif NO.fullmatch(clause):
                stage = "network"
    return stage
