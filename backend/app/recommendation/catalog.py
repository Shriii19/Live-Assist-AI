"""Curated local troubleshooting articles and a small conversation state machine."""

import copy
import json
from pathlib import Path
import re

from .web_access import advance_web, FAILURE, ISSUE_BREAK, NORMAL_ACCESS, OTHER_DEVICE, QUESTION, UNCERTAIN


KB = Path(__file__).resolve().parents[3] / "knowledge_base"
ARTICLES = {}
for path in sorted(KB.glob("*/*.json")):
    article = json.loads(path.read_text(encoding="utf-8"))
    ARTICLES[article["id"]] = article

EMPTY = {
    "topic": "Awaiting symptoms",
    "question": "What were you trying to do, and what happened instead?",
    "steps": ["Ask for the device, the affected task and the exact error message."],
    "keywords": [],
    "sources": [],
}

SUBJECTS = {
    "printer": re.compile(r"\b(print(?:er|ers|ing)?|print queue)\b"),
    "audio": re.compile(r"\b(sound|audio|speakers?|headphones?|hear|volume)\b"),
    "monitor": re.compile(r"\b(monitor|(?:second|external) (?:screen|display)|hdmi|displayport)\b"),
    "wifi": re.compile(r"\b(wi[ -]?fi|wireless network)\b"),
}
SYMPTOM = re.compile(
    r"\b(stuck|muted|silent|missing|invisible|blank|black|disconnected|disconnects?|"
    r"dropped|dropping|jammed|unavailable|broken|quiet|won't|trouble|problem|issue)\b"
)
WEB_WORD = re.compile(r"\b(web ?sites?|browser|internet|online|web ?pages?)\b")
AGREE = re.compile(r"^(yes|yeah|yep|it does|i can)[.! ]*$")
DISAGREE = re.compile(r"^(no|nope|it does not|i can't|i cannot)[.! ]*$")
KEYWORD_FORMS = {
    "Wi-Fi": r"wi[ -]?fi|wireless", "websites": r"web ?sites?|web ?pages?",
    "speakers": r"speakers?", "headphones": r"headphones?", "USB-C": r"usb[ -]?c",
    "app": r"app(?:lication)?s?", "printing": r"print|printing",
}


def article_card(article, variant=""):
    fields = {key: article[key] for key in ("topic", "question", "steps", "keywords", "sources")}
    fields.update(article.get("variants", {}).get(variant, {}))
    return copy.deepcopy(fields)


def library():
    return [article_card(article) for article in sorted(ARTICLES.values(), key=lambda item: item["topic"])]


def detect_issue(text):
    issue = None
    for part in ISSUE_BREAK.split(NORMAL_ACCESS.sub("working", text)):
        clause = part.strip()
        if QUESTION.search(clause) or not (FAILURE.search(clause) or SYMPTOM.search(clause)):
            continue
        for key, subject in SUBJECTS.items():
            if subject.search(clause):
                issue = key
                break
        if WEB_WORD.search(clause) and advance_web("waiting", clause) != "waiting":
            issue = "web"
    return issue


def follow_up(issue, variant, text, continuing):
    if UNCERTAIN.search(text) or QUESTION.search(text):
        return variant
    yes = continuing and not variant and AGREE.fullmatch(text)
    no = continuing and not variant and DISAGREE.fullmatch(text)
    if issue == "printer":
        if re.search(r"\b(?:not|isn't|is not) offline\b|\bno (?:jobs?|documents?) (?:are )?(?:stuck|pending|queued)\b", text):
            return ""
        if re.search(r"\b(stuck|queue|pending|paused)\b", text):
            return "queue"
        if "offline" in text or "off line" in text:
            return "offline"
    elif issue == "monitor":
        if re.search(r"\b(?:can(?:not|'t| not) see (?:the|its) menu|no power|no (?:light|menu)|won't turn on)\b", text):
            return "power"
        if re.search(r"\b(no signal|menu (?:appears|opens)|see (?:the|its) menu)\b", text):
            return "signal"
    elif issue == "audio":
        if no or re.search(r"\b(no sound anywhere|nothing (?:plays|works)|silent everywhere)\b", text):
            return "system"
        if re.search(r"\b(?:all|every|any) apps?\b", text) and (FAILURE.search(text) or "silent" in text):
            return "system"
        if re.search(r"\b(?:another|other) apps?\b", text) and FAILURE.search(text):
            return "system"
        if yes or re.search(r"\b(works in (?:another|other)|only (?:one|this|in)|other apps? (?:works?|plays?))\b", text):
            return "app"
    elif issue == "wifi":
        if no or re.search(r"\b(isn't listed|not (?:listed|visible)|can(?:not|'t| not) see|missing)\b", text):
            return "missing"
        if yes or re.search(r"\b(is listed|can see (?:it|the network)|it is visible)\b", text):
            return "visible"
    return variant


class Advice:
    """Keep caller-confirmed evidence in order and update after each completed phrase."""

    def __init__(self):
        self.issue = None
        self.variant = ""
        self.keywords = []

    def add(self, raw):
        text = " ".join(raw.lower().replace("’", "'").split())
        detected = detect_issue(text)
        # A reply about the comparison phone's Wi-Fi still answers the web
        # question, even when the caller doesn't repeat the word "website".
        if self.issue == "web" and detected == "wifi" and OTHER_DEVICE.search(text):
            detected = None
        continuing = self.issue is not None and detected in (None, self.issue)
        if detected and not continuing:
            self.issue = detected
            self.variant = ""
            self.keywords = []
        if self.issue is None:
            return
        if self.issue == "web":
            self.variant = advance_web(self.variant or "waiting", text)
        else:
            self.variant = follow_up(self.issue, self.variant, text, continuing)
        for keyword in ARTICLES[self.issue]["keywords"]:
            forms = KEYWORD_FORMS.get(keyword, re.escape(keyword.lower()))
            if keyword not in self.keywords and re.search(rf"\b(?:{forms})\b", text):
                self.keywords.append(keyword)

    def card(self):
        if self.issue is None:
            return copy.deepcopy(EMPTY)
        card = article_card(ARTICLES[self.issue], self.variant)
        card["keywords"] = self.keywords.copy()
        return card
