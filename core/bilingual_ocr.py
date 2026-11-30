# -*- coding: utf-8 -*-
"""
TorahNotesOCR (Ohr HaKsav) - Offline Bilingual Hebrew + English OCR Module.

Combines:
  - Mishkefet-v1 (offline Hebrew handwriting CTC neural recognizer)
  - Microsoft TrOCR-small-handwritten (offline English handwritten & printed ViT encoder-decoder)
  - Hebrew lexicon validation (model_assets/hebrew_words.pkl) + English word/phonotactic scoring
  - Two-stage line & intra-line mixed-script routing:
      * Stage 1: Whole-line dual recognition & confidence/lexicon scoring for fast pure-Hebrew / pure-English routing
      * Stage 2: Ink-valley horizontal word/span segmentation for lines mixing Hebrew and English on the same line,
                 reassembled in logical Unicode BiDi order.
"""

from __future__ import annotations

import json
import os
import pickle
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
import torch
from PIL import Image

from core.resources import get_app_data_dir

# Valid OCR language modes
VALID_LANGUAGE_MODES = ("he", "he+en", "en")
DEFAULT_ENGLISH_MODEL_ID = "microsoft/trocr-small-handwritten"
ENGLISH_MODEL_DIRNAME = "trocr-small-handwritten"
ENHANCED_ENGLISH_MODEL_ID = "microsoft/trocr-base-handwritten"
ENHANCED_ENGLISH_MODEL_DIRNAME = "trocr-base-handwritten"

_HEBREW_CHAR_RE = re.compile(r"[\u0590-\u05FF]")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")
_ALNUM_EN_RE = re.compile(r"[A-Za-z0-9]")
_HEBREW_PREFIXES = ("ב", "ה", "ו", "כ", "ל", "מ", "ש")
_HEBREW_FINALS = frozenset("ךםןףץ")
_GERSHAYIM_VALID_RE = re.compile(r'^[\u05D0-\u05EA]{1,5}"[\u05D0-\u05EA]$')
_GERESH_VALID_RE = re.compile(r"^[\u05D0-\u05EA]{2,6}'$")

# Curated valid 2-letter Hebrew / Aramaic / Torah words
_VALID_2_LETTER_HEBREW = frozenset({
    "של", "על", "את", "עם", "או", "גם", "לא", "זה", "כל", "כי", "אך", "זו", "עד",
    "הם", "יש", "אל", "בן", "בו", "פי", "כך", "שם", "אם", "אף", "רק", "לו", "בה",
    "כן", "תל", "הן", "מן", "אז", "בי", "לי", "לך", "מי", "מה", "פה", "יד", "לב",
    "כח", "אש", "אב", "אח", "בת", "רב", "דף", "שן", "חם", "קר", "חג", "גג", "גן",
    "דג", "דם", "דת", "זך", "זר", "חד", "חי", "חן", "טל", "טף", "ים", "כד", "כף",
    "לח", "מר", "מת", "נר", "נס", "סף", "סל", "עז", "עץ", "ער", "פח", "פן", "פת",
    "צד", "צו", "צל", "צץ", "קב", "קץ", "קל", "קן", "קש", "רע", "רץ", "רש", "שד",
    "שה", "שי", "שק", "שר", "תא", "תם", "תף", "תו", "הא", "דא", "נא", "נו", "די",
    "בר", "מר", "גז", "גל", "דל", "הר", "זז", "זן", "חץ", "טס", "סב", "עט", "עף",
    "פז", "פס", "צר", "קו", "קל", "רך", "רם", "שב", "שך", "שם", "שר", "תת",
})

# Curated Torah, rabbinic, and common Hebrew abbreviations (normalized to ASCII ' and ")
_KNOWN_HEBREW_ABBREVIATIONS = frozenset({
    'בס"ד', 'בע"ה', 'אי"ה', 'ב"ה', 'רש"י', 'רמב"ם', 'רמב"ן', 'ראב"ד', 'הראב"ד',
    'רי"ף', 'רא"ש', 'רשב"א', 'רשב"ם', 'ריטב"א', 'ר"ן', 'ר"ת', 'מהר"ם', 'מהרש"א',
    'מהרש"ל', 'מהר"ל', 'מהרי"ל', 'מהרי"ט', 'ח"נ', 'נ"ש', 'נפק"מ', 'קמ"ל', 'סד"א',
    'דסד"א', 'לפי"ז', 'ברה"ר', 'ברה"י', 'משא"כ', 'א"כ', 'אי"כ', 'עיי"ש', 'עי"ש',
    'עכ"ד', 'עכ"ל', 'מנ"ל', 'ת"ר', 'י"ל', 'צ"ל', 'צ"ב', 'צ"ע', 'ממ"נ', 'פנ"י',
    'הנצי"ב', 'הגרש"פ', 'הגרי"ז', 'הגר"א', 'הגר"ח', 'גר"א', 'חז"ל', 'ב"ק', 'ב"מ',
    'ב"ב', 'ב"י', 'שו"ע', 'ש"ך', 'ט"ז', 'מג"א', 'מ"ב', 'רמ"א', 'ב"ח', 'א"ח',
    'יו"ד', 'חו"מ', 'אה"ע', 'או"ח', 'ס"ק', 'ד"ה', 'א"א', 'א"ל', 'א"ר', 'אר"י',
    'ב"ד', 'ב"ש', 'ביהמ"ק', 'ביה"כ', 'בנ"י', 'בע"כ', 'בע"מ', 'בעל"פ', 'בפ"ע',
    'בפ"ק', 'בר"פ', 'ג"כ', 'ד"א', 'ד"ת', 'ה"א', 'ה"ה', 'ה"מ', 'ה"נ', 'ה"ק',
    'הקב"ה', 'נימוק"י', 'הנימוק"י', 'פ"ק', 'פ"ב', 'פ"ג', 'פ"ד', 'ס"א', 'ס"ב',
    'ס"ג', 'ר"פ', 'ר"ה', 'ר"ח', 'יו"ט', 'יוה"כ', 'ת"ח', 'ת"ת', 'ק"ו', 'ק"ש',
    'ש"ס', 'ש"ץ', 'תנ"ך', 'חו"ל', 'א"י', 'ע"ש', 'ע"ז', 'ע"פ', 'ע"י', 'ע"ג',
    'ע"מ', 'ע"ד', 'ל"א', 'ל"ש', 'מ"מ', 'מ"ד', 'מ"ס', 'מ"ט', 'נ"מ', 'ס"ל',
    'ס"ס', 'כ"א', 'כ"כ', 'כ"מ', 'כ"ע', 'כ"ש', 'אע"פ', 'אעפ"י', 'אע"ג', 'עכ"פ',
    'מכ"מ', 'בד"כ', 'לפ"ז', 'לח"א', 'שליט"א', 'זצ"ל', 'ז"ל', 'ע"ה', 'הי"ד',
    'נ"י', 'ת"ל', 'ח"ו', 'ר"ל', 'ל"ע', 'דו"ק', 'וק"ל', 'אכמ"ל', 'א"ש', 'את"ל',
    'למ"ד', 'כמ"ד', 'המ"ד', 'הנ"ל', 'כנ"ל', 'לע"ד', 'לענ"ד', 'י"א', 'איכ"ל',
    'א"צ', 'ל"צ', 'ב"נ', 'י"ט', 'חוה"מ', 'מוצ"ש', 'ער"ש', 'בע"ש', 'י"ג', 'כ"ד',
    'תרי"ג', 'צה"ל', 'ארה"ב', 'ח"כ', 'מנכ"ל', 'ש"ח', 'ד"ר', 'עו"ד', 'רו"ח',
    # Geresh abbreviations
    "תוס'", "גמ'", "מתנ'", "מתני'", "וכו'", "וגו'", "פר'", "סי'", "עמ'", "מס'",
    "לכאו'", "אפ'", "אפי'", "שמ'", "בר'", "שמו'", "ויק'", "במד'", "דב'", "תה'",
    "מש'", "ישע'", "ירמ'", "יחז'", "שבו'", "כתו'", "קיד'", "סנה'", "גיט'", "חול'",
    "יבמ'", "נד'", "פסח'", "עירו'", "סוכ'", "ביצ'", "מגי'", "תענ'", "חגי'", "זבח'",
    "מנח'", "בכור'", "ערכ'", "תמור'", "כרית'", "מעיל'", "יומ'", "מקו'", "טומ'", "טהר'",
})

# Common English dotted abbreviations & citation forms
_COMMON_ENGLISH_ABBREVS = frozenset({
    "e.g", "e.g.", "i.e", "i.e.", "cf", "cf.", "dr", "dr.", "mr", "mr.", "mrs", "mrs.",
    "ms", "ms.", "jr", "jr.", "sr", "sr.", "st", "st.", "p", "p.", "pp", "pp.",
    "vs", "vs.", "v", "v.", "ch", "ch.", "sec", "sec.", "vol", "vol.", "no", "no.",
    "etc", "etc.", "ed", "ed.", "trans", "trans.", "fig", "fig.", "ref", "ref.",
    "b.k", "b.k.", "b.m", "b.m.", "b.b", "b.b.", "s.a", "s.a.", "o.c", "o.c.",
    "y.d", "y.d.", "c.m", "c.m.", "e.h", "e.h.", "d.h", "d.h.", "r", "r.",
    "a.m", "a.m.", "p.m", "p.m.", "u.s", "u.s.", "u.s.a", "u.s.a.",
})

# Compact high-frequency English & Torah-transliteration word set for fast offline lexicon scoring
_COMMON_ENGLISH_WORDS = frozenset({
    "a", "about", "above", "after", "again", "against", "all", "also", "am", "an", "and", "any",
    "are", "as", "at", "be", "because", "been", "before", "being", "below", "between", "both",
    "but", "by", "can", "could", "did", "do", "does", "doing", "down", "during", "each", "few",
    "for", "from", "further", "had", "has", "have", "having", "he", "her", "here", "hers", "him",
    "his", "how", "i", "if", "in", "into", "is", "it", "its", "just", "me", "more", "most", "my",
    "no", "nor", "not", "now", "of", "off", "on", "once", "only", "or", "other", "our", "out",
    "over", "own", "same", "she", "should", "so", "some", "such", "than", "that", "the", "their",
    "them", "then", "there", "these", "they", "this", "those", "through", "to", "too", "under",
    "until", "up", "very", "was", "we", "were", "what", "when", "where", "which", "while", "who",
    "whom", "why", "will", "with", "would", "you", "your",
    # Common verbs/nouns/study note terms
    "see", "note", "notes", "page", "pages", "chapter", "section", "verse", "line", "part", "book",
    "case", "cases", "law", "laws", "rule", "rules", "answer", "question", "proof", "reason",
    "explain", "explains", "explanation", "means", "meaning", "says", "said", "asks", "asked",
    "holds", "hold", "agrees", "argues", "writes", "wrote", "brings", "quotes", "cites", "comment",
    "comments", "summary", "review", "test", "exam", "class", "lecture", "shiur", "date", "name",
    "day", "week", "month", "year", "time", "first", "second", "third", "next", "last", "new",
    "old", "good", "bad", "great", "small", "big", "long", "short", "high", "low", "right", "left",
    "true", "false", "yes", "hello", "world", "english", "hebrew", "mixed", "text", "ocr", "one",
    "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "make", "made", "take",
    "give", "get", "got", "go", "goes", "went", "come", "came", "know", "think", "look", "want",
    "use", "find", "tell", "ask", "work", "seem", "feel", "try", "leave", "call", "need", "become",
    "must", "may", "might", "shall", "even", "still", "well", "back", "there", "however", "therefore",
    "since", "although", "though", "without", "within", "according", "example", "different", "similar",
    "point", "points", "person", "people", "man", "men", "woman", "child", "house", "home", "place",
    "hand", "head", "word", "words", "number", "numbers", "fact", "way", "thing", "things", "life", "money",
    # Everyday, creative writing, form, classroom & general English vocabulary (for beam LM rescoring)
    "able", "accept", "account", "across", "act", "action", "add", "address", "age", "agree", "air",
    "allow", "almost", "alone", "along", "already", "always", "among", "amount", "animal", "another",
    "anyone", "anything", "appear", "apply", "area", "around", "art", "article", "author", "available",
    "award", "away", "baby", "base", "basic", "beautiful", "begin", "beginning", "behind", "believe",
    "belong", "best", "better", "black", "blank", "blue", "board", "body", "born", "bottom", "box",
    "boy", "break", "bring", "brother", "build", "building", "business", "buy", "card", "care",
    "carry", "catch", "cause", "center", "certain", "chance", "change", "character", "check", "choice",
    "choose", "chosen", "circle", "city", "clear", "close", "color", "column", "common", "community",
    "company", "compare", "complete", "consider", "contain", "contest", "continue", "control", "copy",
    "correct", "cost", "country", "couple", "course", "cover", "create", "creative", "cut", "dark",
    "data", "daughter", "dead", "deal", "dear", "decide", "decision", "deep", "describe", "design",
    "detail", "develop", "die", "difference", "difficult", "direct", "direction", "discover", "discuss",
    "doctor", "dog", "door", "double", "draw", "dream", "dress", "drink", "drive", "drop", "early",
    "earth", "east", "easy", "eat", "edge", "edit", "education", "effect", "effort", "either", "else",
    "email", "empty", "end", "energy", "enjoy", "enough", "enter", "entire", "entry", "equal", "error",
    "especially", "essay", "event", "ever", "every", "everyone", "everything", "evidence", "exact",
    "expect", "experience", "express", "extra", "eye", "face", "fail", "fair", "fall", "family", "far",
    "fast", "father", "favorite", "fear", "feature", "feeling", "felt", "field", "fight", "figure",
    "file", "fill", "final", "finally", "fine", "finger", "finish", "fire", "firm", "fish", "fit",
    "floor", "fly", "focus", "follow", "following", "food", "foot", "force", "foreign", "forget",
    "form", "former", "forward", "found", "free", "friend", "front", "full", "fun", "future", "game",
    "garden", "general", "gift", "girl", "glass", "goal", "god", "gold", "gone", "government", "grade",
    "green", "ground", "group", "grow", "guess", "guide", "hair", "half", "hall", "happen", "happy",
    "hard", "hat", "hear", "heard", "heart", "heat", "heavy", "help", "herself", "hide", "himself",
    "history", "hit", "hobby", "holiday", "honest", "hope", "horse", "hospital", "hot", "hour", "huge",
    "human", "hundred", "husband", "idea", "identify", "image", "imagine", "important", "improve",
    "include", "including", "increase", "indeed", "index", "individual", "industry", "information",
    "inside", "instead", "interest", "interesting", "international", "interview", "introduce", "invite",
    "involve", "island", "issue", "item", "job", "join", "journey", "joy", "judge", "jump", "keep",
    "kept", "key", "kid", "kill", "kind", "king", "kitchen", "knew", "knowledge", "land", "language",
    "large", "late", "later", "laugh", "lay", "lead", "leader", "learn", "least", "leg", "length",
    "less", "lesson", "let", "letter", "level", "library", "lie", "light", "like", "likely", "limit",
    "link", "list", "listen", "little", "live", "local", "lock", "lonely", "lose", "loss", "lost", "lot",
    "loud", "love", "lovely", "luck", "lucky", "lunch", "machine", "magazine", "magic", "mail", "main",
    "major", "manage", "manager", "many", "map", "march", "mark", "market", "marry", "master", "match",
    "material", "math", "matter", "maybe", "meal", "mean", "measure", "media", "medical", "meet",
    "meeting", "member", "memory", "mention", "message", "method", "middle", "mile", "milk", "million",
    "mind", "mine", "minute", "mirror", "miss", "mistake", "mix", "model", "modern", "moment", "monday",
    "morning", "mother", "mountain", "mouse", "mouth", "move", "movement", "movie", "much", "music",
    "myself", "mystery", "narrow", "nation", "national", "natural", "nature", "near", "nearly",
    "necessary", "neck", "negative", "neighbor", "neither", "network", "never", "news", "newspaper",
    "nice", "night", "nobody", "noise", "none", "noon", "normal", "north", "nose", "nothing", "notice",
    "novel", "object", "observe", "obtain", "obvious", "occasion", "occur", "ocean", "october", "offer",
    "office", "officer", "official", "often", "oil", "okay", "open", "operate", "opinion", "opportunity",
    "opposite", "option", "orange", "order", "ordinary", "organize", "origin", "original", "otherwise",
    "ought", "ourselves", "outside", "overall", "owner", "pack", "package", "pain", "paint", "pair",
    "palace", "paper", "paragraph", "parent", "park", "particular", "partner", "party", "pass",
    "passage", "past", "path", "patient", "pattern", "pause", "pay", "peace", "pen", "pencil", "percent",
    "perfect", "perform", "perhaps", "period", "permit", "personal", "phone", "photo", "phrase", "pick",
    "picture", "piece", "pink", "plan", "plane", "planet", "plant", "plastic", "plate", "play", "player",
    "pleasant", "please", "pleasure", "plenty", "plus", "pocket", "poem", "poet", "poetry", "police",
    "policy", "polite", "pool", "poor", "popular", "position", "positive", "possible", "post", "pot",
    "pound", "pour", "power", "powerful", "practice", "praise", "pray", "prayer", "prefer", "prepare",
    "present", "president", "press", "pressure", "pretty", "prevent", "previous", "price", "pride",
    "primary", "prince", "princess", "principal", "principle", "print", "private", "prize", "probably",
    "problem", "process", "produce", "product", "professional", "professor", "program", "progress",
    "project", "promise", "proper", "property", "protect", "proud", "prove", "provide", "public", "pull",
    "pupil", "purple", "purpose", "push", "put", "quality", "quarter", "queen", "quick", "quickly",
    "quiet", "quite", "quote", "race", "radio", "rain", "raise", "ran", "range", "rank", "rapid", "rare",
    "rate", "rather", "reach", "react", "read", "reader", "reading", "ready", "real", "realize",
    "really", "receive", "recent", "recently", "recognize", "recommend", "record", "red", "reduce",
    "refer", "reference", "reflect", "refuse", "regard", "region", "register", "regular", "relate",
    "relation", "relative", "relax", "release", "relief", "religion", "remain", "remark", "remember",
    "remind", "remove", "rent", "repair", "repeat", "replace", "reply", "report", "represent", "request",
    "require", "research", "reserve", "resident", "respect", "respond", "response", "rest", "restaurant",
    "result", "return", "reveal", "reward", "rhythm", "rice", "rich", "rid", "ride", "ring", "rise",
    "risk", "river", "road", "rock", "role", "roll", "roof", "room", "root", "rope", "rose", "rough",
    "round", "route", "row", "royal", "rub", "ruin", "run", "running", "rush", "sad", "safe", "safety",
    "sail", "sake", "salad", "salary", "sale", "salt", "sample", "sand", "sandwich", "sat", "satisfy",
    "saturday", "save", "saw", "say", "scale", "scan", "scene", "schedule", "scheme", "scholar",
    "school", "science", "scientific", "scientist", "score", "screen", "script", "sea", "search",
    "season", "seat", "secret", "secretary", "secure", "seed", "seek", "seen", "select", "selection",
    "self", "sell", "send", "senior", "sense", "sent", "sentence", "separate", "september", "series",
    "serious", "servant", "serve", "service", "session", "set", "settle", "several", "severe", "shade",
    "shadow", "shake", "shape", "share", "sharp", "sheet", "shelf", "shell", "shelter", "shift", "shine",
    "ship", "shirt", "shock", "shoe", "shoot", "shop", "shore", "shot", "shoulder", "shout", "show",
    "shower", "shut", "sick", "side", "sight", "sign", "signal", "signature", "silence", "silent",
    "silk", "silly", "silver", "simple", "simply", "sing", "single", "sink", "sir", "sister", "sit",
    "site", "situation", "size", "skill", "skin", "skirt", "sky", "sleep", "slice", "slide", "slight",
    "slip", "slow", "slowly", "smart", "smell", "smile", "smoke", "smooth", "snake", "snow", "soap",
    "social", "society", "sock", "soft", "soil", "soldier", "solid", "solution", "solve", "somebody",
    "somehow", "someone", "something", "sometimes", "somewhat", "somewhere", "son", "song", "soon",
    "sorry", "sort", "soul", "sound", "soup", "source", "south", "southern", "space", "spare", "speak",
    "speaker", "special", "specific", "speech", "speed", "spell", "spend", "spent", "spin", "spirit",
    "spite", "split", "spoke", "spoken", "spoon", "sport", "spot", "spread", "spring", "square", "staff",
    "stage", "stair", "stamp", "stand", "standard", "star", "stare", "start", "state", "statement",
    "station", "status", "stay", "steady", "steal", "steam", "steel", "steep", "step", "stick", "stiff",
    "stock", "stomach", "stone", "stood", "stop", "store", "storm", "story", "stories", "stove",
    "straight", "strange", "stranger", "strategy", "stream", "street", "strength", "stress", "stretch",
    "strict", "strike", "string", "strip", "stroke", "strong", "structure", "struggle", "student",
    "studio", "study", "stuff", "style", "subject", "submit", "substance", "succeed", "success",
    "successful", "sudden", "suddenly", "suffer", "sugar", "suggest", "suggestion", "suit", "suitable",
    "sum", "summer", "sun", "sunday", "sunny", "sunset", "super", "supper", "supply", "support",
    "suppose", "sure", "surely", "surface", "surprise", "surround", "survey", "survive", "suspect",
    "sweet", "swim", "swing", "switch", "symbol", "system", "table", "tail", "taken", "tale", "talent",
    "talk", "tall", "tank", "tap", "tape", "target", "task", "taste", "tax", "tea", "teach", "teacher",
    "team", "tear", "technical", "technique", "technology", "teen", "teeth", "telephone", "television",
    "temperature", "temple", "temporary", "tend", "tennis", "tent", "term", "terrible", "territory",
    "thank", "thanks", "theater", "theme", "themselves", "theory", "therefore", "thick", "thief", "thin",
    "thinking", "thirsty", "thirteen", "thirty", "thousand", "thread", "threat", "throat", "throughout",
    "throw", "thumb", "thursday", "thus", "ticket", "tide", "tidy", "tie", "tiger", "tight", "till",
    "tin", "tiny", "tip", "tire", "tired", "title", "today", "toe", "together", "toilet", "told",
    "tomato", "tomorrow", "ton", "tone", "tongue", "tonight", "too", "took", "tool", "tooth", "top",
    "topic", "total", "totally", "touch", "tough", "tour", "tourist", "toward", "towards", "towel",
    "tower", "town", "toy", "trace", "track", "trade", "tradition", "traditional", "traffic", "tragedy",
    "trail", "train", "training", "transfer", "translate", "transport", "trap", "trash", "travel",
    "tray", "treasure", "treat", "treatment", "tree", "tremendous", "trend", "trial", "triangle",
    "tribe", "trick", "trip", "troop", "trouble", "truck", "truly", "trunk", "trust", "truth", "tube",
    "tuesday", "tune", "tunnel", "turn", "twelve", "twenty", "twice", "twin", "twist", "type", "typical",
    "ugly", "ultimate", "umbrella", "unable", "uncle", "understand", "understood", "unfortunately",
    "uniform", "union", "unique", "unit", "unite", "united", "universe", "university", "unknown",
    "unless", "unlike", "unlikely", "unusual", "update", "upon", "upper", "upset", "upstairs", "urban",
    "urge", "urgent", "usage", "useful", "useless", "user", "usual", "usually", "vacation", "valley",
    "valuable", "value", "van", "variety", "various", "vary", "vast", "vegetable", "vehicle", "version",
    "versus", "vessel", "veteran", "via", "victim", "victory", "video", "view", "village", "violate",
    "violence", "violent", "violin", "virtual", "virtue", "visible", "vision", "visit", "visitor",
    "visual", "vital", "vivid", "vocabulary", "voice", "volume", "volunteer", "vote", "voter", "voting",
    "voyage", "wage", "wagon", "waist", "wait", "waiter", "wake", "walk", "wall", "wallet", "wander",
    "war", "warm", "warn", "warning", "wash", "waste", "watch", "water", "wave", "weak", "wealth",
    "weapon", "wear", "weather", "web", "website", "wedding", "wednesday", "weekend", "weekly", "weigh",
    "weight", "weird", "welcome", "welfare", "west", "western", "wet", "whale", "whatever", "wheat",
    "wheel", "whenever", "whereas", "wherever", "whether", "whisper", "whistle", "white", "whoever",
    "whole", "whose", "wide", "widely", "width", "wife", "wild", "wildlife", "willing", "win", "wind",
    "window", "wine", "wing", "winner", "winter", "wipe", "wire", "wisdom", "wise", "wish", "witness",
    "wolf", "women", "wonder", "wonderful", "wood", "wooden", "wool", "worker", "working", "workshop",
    "worldwide", "worry", "worse", "worship", "worst", "worth", "worthy", "wound", "wrap", "wrist",
    "write", "writer", "writing", "written", "wrong", "wrote", "yard", "yeah", "yearly", "yell",
    "yellow", "yesterday", "yet", "yield", "young", "youth", "zero", "zone",
    # Common Torah / Yeshiva English transliterations
    "torah", "gemara", "mishna", "mishnah", "rashi", "tosfos", "tosafos", "rambam", "ramban",
    "rashba", "ritva", "ran", "rosh", "rif", "tur", "shulchan", "aruch", "halacha", "halachah",
    "mitzvah", "mitzvos", "shabbos", "shabbat", "pesach", "sukkos", "yom", "tov", "bava", "kama",
    "metzia", "basra", "brachos", "berachos", "kesubos", "gittin", "kiddushin", "sanhedrin",
    "makkos", "shevuos", "chullin", "yevamos", "nedarim", "nazir", "sotah", "megillah", "taanis",
    "moed", "katan", "chagigah", "yoma", "rosh", "hashanah", "beitzah", "eruvin", "pesachim",
    "rabbi", "rav", "rebbe", "abaye", "rava", "hillel", "shammai", "akiva", "meir", "yehuda",
    "shimon", "elazar", "yochanan", "chazal", "pasuk", "parsha", "parshas", "bereishis", "shemos",
    "vayikra", "bamidbar", "devarim", "daf", "amud", "perek", "siman", "seif", "sugya", "kasha",
    "terutz", "machlokes", "shita", "sevara", "kal", "vachomer", "gezeira", "shava", "issur",
    "heter", "mutar", "assur", "chayav", "patur", "kasher", "pasul", "tamei", "tahor",
})

_ENGLISH_VOWELS = frozenset("aeiouyAEIOUY")


def normalize_language_mode(mode: Optional[str]) -> str:
    """Normalizes user/API language mode strings into 'he+en' (auto default), 'he', or 'en'."""
    if not mode:
        return "he+en"
    val = str(mode).strip().lower().replace(" ", "")
    if val in ("he", "heb", "hebrew"):
        return "he"
    if val in ("en", "eng", "english"):
        return "en"
    if val in ("auto", "he+en", "en+he", "heb+eng", "eng+heb", "both", "mixed", "bilingual", "hebrew+english"):
        return "he+en"
    return "he+en"


def _is_strict_offline() -> bool:
    """Returns True if air-gapped / strict offline mode is enabled via env var or ui_settings.json."""
    if os.environ.get("OHR_HAKSAV_OFFLINE_ONLY", "").strip().lower() in ("1", "true", "yes"):
        return True
    try:
        cfg_path = os.path.join(get_app_data_dir(), "ui_settings.json")
        if os.path.isfile(cfg_path):
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if bool(cfg.get("strict_offline_mode", False)):
                return True
    except Exception:
        pass
    return False


def _is_known_english_word(word: str) -> bool:
    """Fast O(1) English word lookup with simple morphological suffix checks."""
    if not word:
        return False
    lower = word.lower()
    if lower in _COMMON_ENGLISH_WORDS:
        return True
    if len(lower) >= 4:
        if lower.endswith("s") and lower[:-1] in _COMMON_ENGLISH_WORDS:
            return True
        if lower.endswith("es") and lower[:-2] in _COMMON_ENGLISH_WORDS:
            return True
        if lower.endswith("ies") and (lower[:-3] + "y") in _COMMON_ENGLISH_WORDS:
            return True
        if lower.endswith("ed"):
            if lower[:-2] in _COMMON_ENGLISH_WORDS or lower[:-1] in _COMMON_ENGLISH_WORDS:
                return True
        if lower.endswith("ing") and len(lower) >= 5:
            stem = lower[:-3]
            if stem in _COMMON_ENGLISH_WORDS or (stem + "e") in _COMMON_ENGLISH_WORDS:
                return True
        if lower.endswith("ly") and lower[:-2] in _COMMON_ENGLISH_WORDS:
            return True
        if lower.endswith("er") and (lower[:-2] in _COMMON_ENGLISH_WORDS or lower[:-1] in _COMMON_ENGLISH_WORDS):
            return True
        if lower.endswith("est") and (lower[:-3] in _COMMON_ENGLISH_WORDS or lower[:-2] in _COMMON_ENGLISH_WORDS):
            return True
    return False


def _has_trocr_tokenizer(d: str) -> bool:
    """Returns True if directory `d` holds either a SentencePiece or HuggingFace BPE tokenizer."""
    return (
        os.path.isfile(os.path.join(d, "sentencepiece.bpe.model"))
        or os.path.isfile(os.path.join(d, "tokenizer.json"))
        or (
            os.path.isfile(os.path.join(d, "vocab.json"))
            and os.path.isfile(os.path.join(d, "merges.txt"))
        )
    )


def _is_valid_trocr_dir(d: Optional[str]) -> bool:
    """Checks whether `d` directly contains all required offline TrOCR model files (small or base)."""
    if not d or not os.path.isdir(d):
        return False
    return (
        os.path.isfile(os.path.join(d, "config.json"))
        and _has_trocr_tokenizer(d)
        and (
            os.path.isfile(os.path.join(d, "model.safetensors"))
            or os.path.isfile(os.path.join(d, "pytorch_model.bin"))
        )
    )


def _detect_trocr_variant(model_dir: Optional[str]) -> str:
    """Detects whether a TrOCR model directory represents 'base' (enhanced) or 'small'."""
    if not model_dir:
        return "small"
    norm_name = os.path.basename(os.path.normpath(model_dir)).lower()
    if "base" in norm_name or "large" in norm_name:
        return "base"
    if os.path.isdir(model_dir):
        if os.path.isfile(os.path.join(model_dir, "sentencepiece.bpe.model")):
            return "small"
        if os.path.isfile(os.path.join(model_dir, "vocab.json")) or os.path.isfile(
            os.path.join(model_dir, "tokenizer.json")
        ):
            return "base"
    return "small"


def _get_preferred_english_variant() -> str:
    """Returns user/env English model preference: 'auto' (use base if installed else small), 'base', or 'small'."""
    env_pref = os.environ.get("OHR_HAKSAV_ENGLISH_MODEL", "").strip().lower()
    if env_pref in ("base", "enhanced", "large", "trocr-base-handwritten"):
        return "base"
    if env_pref in ("small", "default", "fast", "trocr-small-handwritten"):
        return "small"
    try:
        cfg_path = os.path.join(get_app_data_dir(), "ui_settings.json")
        if os.path.isfile(cfg_path):
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            val = str(cfg.get("english_model_variant", "auto")).strip().lower()
            if val in ("base", "enhanced"):
                return "base"
            if val in ("small", "fast"):
                return "small"
    except Exception:
        pass
    return "auto"


def resolve_english_model_dir(
    base_model_dir: Optional[str] = None,
    prefer_enhanced: Optional[bool] = None,
) -> str:
    """Finds the local offline TrOCR English model directory (supporting both trocr-base and trocr-small)."""
    env_dir = os.environ.get("OHR_HAKSAV_ENGLISH_MODEL_DIR")
    if env_dir and (_is_valid_trocr_dir(env_dir) or os.path.isfile(os.path.join(env_dir, "config.json"))):
        return env_dir

    pref = "base" if prefer_enhanced is True else ("small" if prefer_enhanced is False else _get_preferred_english_variant())
    dirnames = (
        [ENGLISH_MODEL_DIRNAME, ENHANCED_ENGLISH_MODEL_DIRNAME]
        if pref == "small"
        else [ENHANCED_ENGLISH_MODEL_DIRNAME, ENGLISH_MODEL_DIRNAME]
    )

    candidates: List[str] = []
    if base_model_dir:
        # Support passing a direct model folder even if its basename isn't standard
        if _is_valid_trocr_dir(base_model_dir) or (
            os.path.isfile(os.path.join(base_model_dir, "config.json"))
            and _has_trocr_tokenizer(base_model_dir)
        ):
            return base_model_dir
        for dn in dirnames:
            candidates.append(os.path.join(base_model_dir, dn))

    if getattr(sys, "frozen", False):
        root_dir = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    else:
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    for dn in dirnames:
        candidates.append(os.path.join(root_dir, "model_assets", dn))
        candidates.append(os.path.join(root_dir, "models", dn))

    for cand in candidates:
        if _is_valid_trocr_dir(cand) or os.path.isfile(os.path.join(cand, "config.json")):
            return cand

    # Default target download path depends on explicit preference
    default_dirname = ENHANCED_ENGLISH_MODEL_DIRNAME if pref == "base" else ENGLISH_MODEL_DIRNAME
    if base_model_dir:
        return os.path.join(base_model_dir, default_dirname)
    return os.path.join(root_dir, "model_assets", default_dirname)


def english_model_exists(base_model_dir: Optional[str] = None) -> bool:
    """Returns True if any local offline English TrOCR model (base or small) is present."""
    if base_model_dir:
        return (
            _is_valid_trocr_dir(base_model_dir)
            or _is_valid_trocr_dir(os.path.join(base_model_dir, ENHANCED_ENGLISH_MODEL_DIRNAME))
            or _is_valid_trocr_dir(os.path.join(base_model_dir, ENGLISH_MODEL_DIRNAME))
        )
    d = resolve_english_model_dir()
    return _is_valid_trocr_dir(d)


def get_english_model_variant(base_model_dir: Optional[str] = None) -> Optional[str]:
    """Returns active local English TrOCR variant ('base', 'small'), or None if not installed."""
    d = resolve_english_model_dir(base_model_dir=base_model_dir)
    if not _is_valid_trocr_dir(d):
        return None
    return _detect_trocr_variant(d)


class HebrewLexicon:
    """Fast O(1) Hebrew word frequency lookup backed by model_assets/hebrew_words.pkl."""

    def __init__(self, model_dir: Optional[str] = None):
        self.model_dir = model_dir
        self._counts: Optional[Dict[str, int]] = None
        self._loaded = False

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        candidates: List[str] = []
        if self.model_dir:
            candidates.append(os.path.join(self.model_dir, "hebrew_words.pkl"))
        root_dir = (
            getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
            if getattr(sys, "frozen", False)
            else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        candidates.append(os.path.join(root_dir, "model_assets", "hebrew_words.pkl"))
        for path in candidates:
            if os.path.isfile(path):
                try:
                    with open(path, "rb") as f:
                        data = pickle.load(f)
                    if isinstance(data, dict) and isinstance(data.get("counts"), dict):
                        self._counts = data["counts"]
                    elif isinstance(data, dict):
                        self._counts = data
                    return
                except Exception:
                    pass
        self._counts = {}

    def _is_valid_two_letter(self, word: str) -> bool:
        if len(word) != 2:
            return False
        if word in _VALID_2_LETTER_HEBREW:
            return True
        if self._counts and self._counts.get(word, 0) >= 200:
            return True
        return False

    def _matches_known_abbrev(self, norm_clean: str) -> bool:
        if norm_clean in _KNOWN_HEBREW_ABBREVIATIONS:
            return True
        if len(norm_clean) >= 4 and norm_clean[0] in _HEBREW_PREFIXES:
            if norm_clean[1:] in _KNOWN_HEBREW_ABBREVIATIONS:
                return True
        if len(norm_clean) >= 5 and norm_clean[0] == "ו" and norm_clean[1] in _HEBREW_PREFIXES:
            if norm_clean[2:] in _KNOWN_HEBREW_ABBREVIATIONS:
                return True
        return False

    def is_common_word(self, word: str, min_count: int = 20) -> bool:
        """Returns True if `word` is a genuinely common Hebrew word (used by cursive-swap safety guard)."""
        self._ensure_loaded()
        if not word or not self._counts:
            return False
        letters_only = "".join(_HEBREW_CHAR_RE.findall(word))
        if len(letters_only) < 2:
            return False
        if any(ch in _HEBREW_FINALS for ch in letters_only[:-1]):
            return False
        if self._counts.get(letters_only, 0) >= min_count:
            return True
        if len(letters_only) >= 4 and letters_only[0] in _HEBREW_PREFIXES:
            if self._counts.get(letters_only[1:], 0) >= min_count:
                return True
        return False

    def is_valid_word(self, token: str) -> bool:
        """Checks if a Hebrew token (or stripped prefix / valid Torah abbreviation) is a known Hebrew word."""
        self._ensure_loaded()
        clean = token.strip(".,:;!?()[]{}-–—/\\|")
        if not clean:
            return False

        # Normalize Unicode Hebrew geresh/gershayim to ASCII ' / "
        norm_clean = clean.replace("״", '"').replace("׳", "'")
        letters_only = "".join(_HEBREW_CHAR_RE.findall(norm_clean))
        if len(letters_only) < 2:
            # Never treat 1-letter tokens (or isolated final forms) as valid Hebrew words
            return False

        # Reject any illegal mid-word final letter form (ך, ם, ן, ף, ץ)
        if any(ch in _HEBREW_FINALS for ch in letters_only[:-1]):
            return False

        # Handle geresh / gershayim abbreviations with strict structural + lexicon validation
        if '"' in norm_clean or "'" in norm_clean:
            if '"' in norm_clean:
                # Gershayim must appear strictly once before the final Hebrew letter
                if not _GERSHAYIM_VALID_RE.match(norm_clean):
                    return False
                if self._matches_known_abbrev(norm_clean):
                    return True
                # Only accept non-curated gershayim acronyms if the underlying letters are genuinely attested
                if self._counts and self._counts.get(letters_only, 0) >= 10:
                    return True
                return False

            # Geresh (') handling
            if self._matches_known_abbrev(norm_clean):
                return True
            if self._counts and self._counts.get(norm_clean, 0) >= 5:
                return True
            if _GERESH_VALID_RE.match(norm_clean) and self._counts:
                if self._counts.get(letters_only, 0) >= 25:
                    return True
            return False

        # Pure 2-letter tokens require curated set OR high frequency (>= 200)
        if len(letters_only) == 2:
            return self._is_valid_two_letter(letters_only)

        # Words of length >= 3
        if not self._counts:
            return True
        if self._counts.get(letters_only, 0) >= 3:
            return True
        # Check stripping common single-letter Hebrew prefixes (ב, ה, ו, כ, ל, מ, ש)
        if letters_only[0] in _HEBREW_PREFIXES:
            stem = letters_only[1:]
            if len(stem) == 2:
                if self._is_valid_two_letter(stem):
                    return True
            elif self._counts.get(stem, 0) >= 5:
                return True
        if len(letters_only) >= 4 and letters_only[0] == "ו" and letters_only[1] in _HEBREW_PREFIXES:
            stem2 = letters_only[2:]
            if len(stem2) == 2:
                if self._is_valid_two_letter(stem2):
                    return True
            elif self._counts.get(stem2, 0) >= 5:
                return True
        return False


def _preprocess_trocr_image(img: Image.Image) -> torch.Tensor:
    """
    Pure-PIL/OpenCV preprocessing for TrOCR-small (384x384 RGB normalized to [-1, 1]).
    Avoids requiring torchvision in lightweight CPU/Docker/PyInstaller builds.
    Normalizes dim/uneven phone-photo paper lighting to bright white (~248) before
    background-relative ink cropping and horizontal padding so gray shadows and bleed-through
    never break tight cropping or create dark padding edges.
    """
    im_gray = img.convert("L")
    gray = np.asarray(im_gray, dtype=np.float32)
    h, w = gray.shape

    # 1. Halo-free illumination flattening: morphological dilation removes pen strokes first,
    #    so the background estimate tracks only paper lighting/shadows and lifts dim gray paper
    #    (~170-200) cleanly to bright white (~248) matching TrOCR's IAM training distribution.
    if h >= 8 and w >= 8:
        scale = min(1.0, 160.0 / float(max(h, w)))
        if scale < 1.0:
            sw = max(4, int(round(w * scale)))
            sh = max(4, int(round(h * scale)))
            small = cv2.resize(gray, (sw, sh), interpolation=cv2.INTER_AREA)
        else:
            small = gray
            sh, sw = h, w
        k_size = max(5, min(15, int(round(min(sh, sw) * 0.45)) | 1))
        dil_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_size, k_size))
        dilated = cv2.dilate(small, dil_k)
        blur_sigma = max(3.0, min(sh, sw) * 0.25)
        bg_small = cv2.GaussianBlur(dilated, (0, 0), sigmaX=blur_sigma)
        if scale < 1.0:
            local_bg = cv2.resize(bg_small, (w, h), interpolation=cv2.INTER_LINEAR)
        else:
            local_bg = bg_small
        flat = np.clip(gray / np.maximum(local_bg, 20.0) * 248.0, 0.0, 255.0)
    else:
        bg_est = float(np.percentile(gray, 90)) if gray.size > 0 else 255.0
        flat = np.clip(gray / max(bg_est, 20.0) * 248.0, 0.0, 255.0)

    # Gentle ink contrast stretch ONLY when real faded ink is present (e.g., fine ballpoint/pencil),
    # never amplifying noise on empty paper and leaving crisp black-on-white scans untouched.
    bg_flat = float(np.percentile(flat, 90)) if flat.size > 0 else 248.0
    p_ink = float(np.percentile(flat, 2)) if flat.size > 0 else 0.0
    if (bg_flat - p_ink) >= 22.0 and p_ink > 35.0:
        lo = max(0.0, p_ink - 10.0)
        denom = max(1.0, bg_flat - lo)
        flat = np.clip((flat - lo) / denom * 250.0, 0.0, 255.0)
        bg_flat = float(np.percentile(flat, 90))

    im = Image.fromarray(flat.astype(np.uint8)).convert("RGB")

    # 2. Purely background-relative tight crop (never floored at 160, which broke dim phone photos)
    ink_thresh = bg_flat - max(22.0, bg_flat * 0.12)
    ink_mask = flat < ink_thresh
    if np.any(ink_mask):
        ys, xs = np.where(ink_mask)
        pad_x = max(6, int((xs.max() - xs.min()) * 0.04))
        pad_y = max(5, int((ys.max() - ys.min()) * 0.14))
        x1 = max(0, int(xs.min()) - pad_x)
        y1 = max(0, int(ys.min()) - pad_y)
        x2 = min(im.width, int(xs.max()) + pad_x + 1)
        y2 = min(im.height, int(ys.max()) + pad_y + 1)
        if (x2 - x1) >= 8 and (y2 - y1) >= 8:
            im = im.crop((x1, y1, x2, y2))

    # 3. Pad narrow single-word / short crops horizontally with matched normalized paper fill
    cw, ch = im.size
    min_target_w = int(round(ch * 4.0))
    if ch > 0 and cw < min_target_w:
        bg_fill = int(np.clip(round(bg_flat), 235, 255))
        canvas = Image.new("RGB", (min_target_w, ch), (bg_fill, bg_fill, bg_fill))
        x_off = (min_target_w - cw) // 2
        canvas.paste(im, (x_off, 0))
        im = canvas

    im = im.resize((384, 384), Image.BICUBIC)
    arr = np.asarray(im, dtype=np.float32) / 255.0
    arr = (arr - 0.5) / 0.5
    return torch.from_numpy(arr).permute(2, 0, 1)


class EnglishRecognizer:
    """
    Offline English handwriting + printed text line recognizer powered by Microsoft TrOCR:
      - Default: microsoft/trocr-small-handwritten (~62M params, SentencePiece, CPU-friendly)
      - Optional Enhanced: microsoft/trocr-base-handwritten (~334M params, RoBERTa BPE, higher accuracy
        on messy or ALL-CAPS handwriting when installed in model_assets/trocr-base-handwritten/)
    Supports beam search with lightweight offline English word-frequency LM rescoring.
    """

    def __init__(
        self,
        model_dir: Optional[str] = None,
        device: Optional[str] = None,
        allow_download: Optional[bool] = None,
        prefer_enhanced: Optional[bool] = None,
    ):
        self.model_dir = model_dir or resolve_english_model_dir(prefer_enhanced=prefer_enhanced)
        self.model_variant = _detect_trocr_variant(self.model_dir)
        self.model_id = ENHANCED_ENGLISH_MODEL_ID if self.model_variant == "base" else DEFAULT_ENGLISH_MODEL_ID
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        if allow_download is None:
            self.allow_download = not _is_strict_offline()
        else:
            self.allow_download = bool(allow_download)
        self._model = None
        self._sp = None
        self._hf_tokenizer = None
        self._is_loaded = False

    def is_ready(self) -> bool:
        return (
            self._is_loaded
            and self._model is not None
            and (self._sp is not None or self._hf_tokenizer is not None)
        )

    def load(self) -> None:
        if self.is_ready():
            return

        try:
            from transformers import VisionEncoderDecoderModel
        except ImportError as exc:
            raise ImportError(
                "Bilingual Hebrew + English OCR requires 'transformers'. "
                "Install it with: pip install transformers sentencepiece"
            ) from exc

        local_ready = _is_valid_trocr_dir(self.model_dir)
        if not local_ready:
            effective_allow_download = self.allow_download and not _is_strict_offline()
            if not effective_allow_download:
                dl_flag = "--english-base" if self.model_variant == "base" else "--english"
                raise FileNotFoundError(
                    f"Offline English OCR model not found at: {self.model_dir}. "
                    f"Run 'python scripts/download_model.py {dl_flag}' to download it."
                )
            os.makedirs(self.model_dir, exist_ok=True)
            if self.model_variant == "base":
                from transformers import AutoTokenizer

                tok = AutoTokenizer.from_pretrained(self.model_id)
                tok.save_pretrained(self.model_dir)
                model = VisionEncoderDecoderModel.from_pretrained(self.model_id)
                model.save_pretrained(self.model_dir)
            else:
                from huggingface_hub import hf_hub_download
                import shutil

                sp_dl = hf_hub_download(self.model_id, "sentencepiece.bpe.model")
                shutil.copy2(sp_dl, os.path.join(self.model_dir, "sentencepiece.bpe.model"))
                model = VisionEncoderDecoderModel.from_pretrained(self.model_id)
                model.save_pretrained(self.model_dir)
        else:
            model = VisionEncoderDecoderModel.from_pretrained(self.model_dir, local_files_only=True)

        sp_path = os.path.join(self.model_dir, "sentencepiece.bpe.model")
        if os.path.isfile(sp_path):
            try:
                import sentencepiece as spm
            except ImportError as exc:
                raise ImportError(
                    "TrOCR-small requires 'sentencepiece'. Install it with: pip install sentencepiece"
                ) from exc
            self._sp = spm.SentencePieceProcessor(model_file=sp_path)
            self._hf_tokenizer = None
            self.model_variant = "small"
        else:
            from transformers import AutoTokenizer

            self._hf_tokenizer = AutoTokenizer.from_pretrained(self.model_dir, local_files_only=True)
            self._sp = None
            self.model_variant = "base"

        self._model = model.to(self.device).eval()
        self._is_loaded = True

    def _decode_ids(self, ids: List[int]) -> str:
        if self._hf_tokenizer is not None:
            text = self._hf_tokenizer.decode(ids, skip_special_tokens=True).strip()
        else:
            # Fairseq/XLMRoberta ID mapping: 0=<s>, 1=<pad>, 2=</s>, 3=<unk>, sp_id = id - 1 for id >= 4
            sp_ids = [i - 1 for i in ids if i >= 4]
            text = self._sp.decode(sp_ids).strip()
        # Clean stray leading/trailing underscore artifacts TrOCR occasionally emits on blank margins
        text = re.sub(r"\s*_{2,}\s*", " ", text)
        # Clean IAM-dataset whitespace artifacts before punctuation and contractions (e.g. "yes ," -> "yes,", "don 't" -> "don't")
        text = re.sub(r"\s+([,.;:!?])", r"\1", text)
        text = re.sub(r"([(\[{])\s+", r"\1", text)
        text = re.sub(r"\s+([)\]}])", r"\1", text)
        text = re.sub(r"\b([A-Za-z]+)\s+'(s|t|re|ve|ll|d|m)\b", r"\1'\2", text, flags=re.IGNORECASE)
        text = re.sub(r" {2,}", " ", text).strip()
        return text

    @torch.no_grad()
    def read(
        self,
        images: List[Image.Image],
        batch_size: int = 8,
        return_confidence: bool = False,
        max_new_tokens: int = 64,
        no_repeat_ngram_size: int = 3,
        num_beams: int = 1,
        rescore_beams: bool = True,
    ) -> Any:
        """Recognizes a list of line or word crops in batches (with optional English beam LM rescoring)."""
        if not images:
            return ([], []) if return_confidence else []

        self.load()
        texts: List[str] = []
        confs: List[float] = []
        eff_beams = max(1, int(num_beams or 1))
        n_return = eff_beams if (eff_beams > 1 and rescore_beams) else 1

        for start in range(0, len(images), batch_size):
            chunk = images[start : start + batch_size]
            batch_px = torch.stack([_preprocess_trocr_image(im) for im in chunk]).to(self.device)
            gen_kwargs: Dict[str, Any] = {
                "max_new_tokens": max_new_tokens,
                "use_cache": True,
                "output_scores": True,
                "return_dict_in_generate": True,
            }
            if no_repeat_ngram_size and no_repeat_ngram_size > 0:
                gen_kwargs["no_repeat_ngram_size"] = int(no_repeat_ngram_size)
            if eff_beams > 1:
                gen_kwargs["num_beams"] = eff_beams
                gen_kwargs["num_return_sequences"] = n_return
                gen_kwargs["early_stopping"] = True

            out = self._model.generate(batch_px, **gen_kwargs)
            seqs = out.sequences.cpu()
            scores = out.scores  # tuple of (batch, vocab) tensors when greedy
            seq_scores = getattr(out, "sequences_scores", None)

            for b_idx in range(len(chunk)):
                if eff_beams > 1 and seq_scores is not None and n_return > 1:
                    cands: List[Tuple[str, float]] = []
                    base_row = b_idx * n_return
                    for k in range(n_return):
                        row_idx = base_row + k
                        if row_idx >= len(seqs):
                            break
                        cand_txt = self._decode_ids(seqs[row_idx].tolist())
                        cand_logp = float(seq_scores[row_idx].item())
                        cands.append((cand_txt, cand_logp))
                    best_txt, best_conf = _select_best_english_beam(cands)
                    texts.append(best_txt)
                    confs.append(best_conf)
                    continue

                seq_ids = seqs[b_idx].tolist()
                decoded = self._decode_ids(seq_ids)
                texts.append(decoded)

                if eff_beams > 1 and seq_scores is not None:
                    conf = float(torch.exp(seq_scores[b_idx]).clamp(0.0, 1.0).item())
                else:
                    # Mean max-probability over emitted non-pad/non-eos tokens
                    step_probs: List[float] = []
                    for step_idx, step_logits in enumerate(scores):
                        tok_id = seq_ids[step_idx + 1] if (step_idx + 1) < len(seq_ids) else 2
                        if tok_id in (0, 1, 2):
                            break
                        prob = float(torch.softmax(step_logits[b_idx], dim=-1).max().item())
                        step_probs.append(prob)
                    conf = float(sum(step_probs) / len(step_probs)) if step_probs else 0.0
                confs.append(conf)

        if return_confidence:
            return texts, confs
        return texts


def score_hebrew_hypothesis(text: str, confidence: float, lexicon: HebrewLexicon) -> Tuple[float, float]:
    """
    Scores a Mishkefet Hebrew reading by combining acoustic confidence and Hebrew lexicon validity.
    Returns (composite_score, valid_word_ratio).
    """
    stripped = text.strip()
    if not stripped:
        return 0.0, 0.0

    tokens = [tok for tok in re.split(r"\s+", stripped) if tok]
    heb_tokens = [tok for tok in tokens if _HEBREW_CHAR_RE.search(tok)]
    if not heb_tokens:
        # Pure digits/punctuation — neutral
        return confidence * 0.65, 0.5

    valid = sum(1 for tok in heb_tokens if lexicon.is_valid_word(tok))
    valid_ratio = valid / float(len(heb_tokens))
    # Composite score heavily rewards real Hebrew words so gibberish Hebrew from English input scores low
    score = 0.55 * confidence + 0.45 * valid_ratio
    return score, valid_ratio


def _is_degenerate_repetition(text: str) -> bool:
    """Detects TrOCR autoregressive repetition loops (e.g. '000 000 000 000 ...')."""
    stripped = (text or "").strip()
    if not stripped:
        return False

    # Long single-character run (e.g. '00000000', 'mmmmmmmm', '........')
    if re.search(r"(.)\1{7,}", stripped):
        return True

    tokens = [tok.lower() for tok in re.split(r"\s+", stripped) if tok]
    if len(tokens) < 3:
        return False

    # Consecutive identical token runs: >= 4 of any token, or >= 3 all-zero tokens ('000 000 000')
    run_len = 1
    for i in range(1, len(tokens)):
        if tokens[i] == tokens[i - 1]:
            run_len += 1
            if run_len >= 4:
                return True
            if run_len >= 3 and re.fullmatch(r"0+", tokens[i]):
                return True
        else:
            run_len = 1

    # Repeated 2-token cycle >= 4 times (e.g. '0 000 0 000 0 000 0 000')
    if len(tokens) >= 8:
        for i in range(0, len(tokens) - 7):
            pair = (tokens[i], tokens[i + 1])
            if (
                (tokens[i + 2], tokens[i + 3]) == pair
                and (tokens[i + 4], tokens[i + 5]) == pair
                and (tokens[i + 6], tokens[i + 7]) == pair
            ):
                return True

    # Dominant single-token collapse across longer hallucinated outputs
    if len(tokens) >= 6:
        counts: Dict[str, int] = {}
        for tok in tokens:
            counts[tok] = counts.get(tok, 0) + 1
        max_freq = max(counts.values())
        if (max_freq / float(len(tokens))) >= 0.65:
            return True
        if len(tokens) >= 8 and (len(counts) / float(len(tokens))) <= 0.25:
            return True

    return False


def _clean_english_output(text: str, conf: float) -> Tuple[str, float]:
    """Filters blank, punctuation-only, degenerate repetition-loop, or ultra-low-confidence noise outputs."""
    stripped = (text or "").strip()
    if not stripped:
        return "", 0.0
    if not _ALNUM_EN_RE.search(stripped):
        return "", 0.0
    if _is_degenerate_repetition(stripped):
        return "", 0.0
    # Reject bare repeated-zero hallucinations (e.g. '000' or '0 000') when confidence is not high
    if re.fullmatch(r"[0\s.,\-]+", stripped) and stripped.count("0") >= 2 and conf < 0.75:
        return "", 0.0
    # Reject 1-2 character ultra-low-confidence specks/hallucinations (e.g. 'g.', 'or', 'mm' at 0.12-0.25)
    alnum_only = re.sub(r"[^A-Za-z0-9]", "", stripped)
    if len(alnum_only) <= 2 and conf < 0.28:
        return "", 0.0
    return stripped, conf


def _is_plausible_english_token(token: str) -> Tuple[bool, bool]:
    """
    Returns (is_known_word, is_plausible_english_or_number).
    Recognizes standard dotted abbreviations (e.g., cf., Dr., Mr., Mrs., p., pp., vs., ch., B.K., B.M., B.B.).
    """
    clean_keep_dots = token.strip(",:;!?()[]{}\"'/-–—")
    if not clean_keep_dots:
        return False, False

    lower_dots = clean_keep_dots.lower()
    if lower_dots in _COMMON_ENGLISH_ABBREVS or lower_dots.rstrip(".") in _COMMON_ENGLISH_ABBREVS:
        return True, True

    # General dotted initialisms like "B.K.", "S.A.", "A.B."
    if "." in clean_keep_dots and re.fullmatch(r"(?:[A-Za-z]\.){1,4}[A-Za-z]?", clean_keep_dots):
        return False, True

    clean = clean_keep_dots.strip(".")
    if not clean:
        return False, False
    # Never reward TrOCR's bare multi-zero hallucination token ('00', '000') as a known word
    if re.fullmatch(r"0{2,}", clean):
        return False, False
    # Numbers / daf citations like "24a", "12b", "123", "3.14"
    if re.fullmatch(r"\d+[abAB]?([.,:-]\d+[abAB]?)?", clean):
        return True, True
    lower = clean.lower()
    if _is_known_english_word(lower):
        return True, True
    # Must be mostly ASCII letters (allow apostrophes/hyphens like "don't", "well-known")
    if not re.fullmatch(r"[A-Za-z][A-Za-z'\-]*", clean):
        return False, False
    if len(clean) == 1:
        return lower in ("a", "i", "p", "v"), lower in ("a", "i", "p", "v", "b", "c")
    # Real English words (including transliterated names) almost always contain a vowel
    has_vowel = any(ch in _ENGLISH_VOWELS for ch in clean)
    # Reject bizarre repeated consonants or 5+ consecutive consonants
    bad_cluster = bool(re.search(r"[^aeiouyAEIOUY'\-]{5,}", clean))
    return False, (has_vowel and not bad_cluster)


def _english_beam_lm_bonus(text: str) -> float:
    """Computes a bounded [-1.0, +1.0] English lexicon/plausibility score for beam rescoring."""
    stripped = (text or "").strip()
    if not stripped or not _ALNUM_EN_RE.search(stripped) or _is_degenerate_repetition(stripped):
        return -2.0
    tokens = [tok for tok in re.split(r"\s+", stripped) if tok]
    if not tokens:
        return -2.0
    known = 0
    plaus = 0
    for tok in tokens:
        is_k, is_p = _is_plausible_english_token(tok)
        if is_k:
            known += 1
        if is_p:
            plaus += 1
    known_ratio = known / float(len(tokens))
    plaus_ratio = plaus / float(len(tokens))
    lex_score = 0.55 * known_ratio + 0.45 * plaus_ratio
    return (2.0 * lex_score) - 1.0


def _select_best_english_beam(
    candidates: List[Tuple[str, float]],
    lm_weight: float = 0.22,
) -> Tuple[str, float]:
    """
    Rescores TrOCR beam candidates [(text, acoustic_logp), ...] with lightweight offline English
    word-frequency scoring, breaking near-ties in favor of valid English words while rejecting
    degenerate repetition loops whenever a clean alternative beam exists.
    Returns (best_text, confidence_in_0_1).
    """
    if not candidates:
        return "", 0.0

    best_text = candidates[0][0]
    best_logp = candidates[0][1]
    best_combined = float("-inf")

    for cand_text, logp in candidates:
        stripped = (cand_text or "").strip()
        if not stripped or not _ALNUM_EN_RE.search(stripped) or _is_degenerate_repetition(stripped):
            combined = logp - 5.0
        else:
            combined = logp + lm_weight * _english_beam_lm_bonus(stripped)
        if combined > best_combined:
            best_combined = combined
            best_text = cand_text
            best_logp = logp

    conf = float(np.clip(np.exp(best_logp), 0.0, 1.0))
    return best_text, conf


def score_english_hypothesis(text: str, confidence: float) -> Tuple[float, float]:
    """
    Scores a TrOCR English reading by combining model confidence with English word/phonotactic plausibility.
    Returns (composite_score, plausible_ratio).
    """
    stripped = text.strip()
    if not stripped or not _ALNUM_EN_RE.search(stripped) or _is_degenerate_repetition(stripped):
        return 0.0, 0.0

    tokens = [tok for tok in re.split(r"\s+", stripped) if tok]
    if not tokens:
        return 0.0, 0.0

    known_hits = 0
    plausible_hits = 0
    for tok in tokens:
        is_known, is_plaus = _is_plausible_english_token(tok)
        if is_known:
            known_hits += 1
        if is_plaus:
            plausible_hits += 1

    known_ratio = known_hits / float(len(tokens))
    plausible_ratio = plausible_hits / float(len(tokens))
    lex_score = 0.60 * plausible_ratio + 0.40 * known_ratio
    # Gate lexicon bonus when TrOCR acoustic confidence is very low (< 0.50) so
    # hallucinated English stop-words on Hebrew ink (e.g. "of the" at 0.12 conf) never beat Hebrew.
    lex_gate = min(1.0, max(0.0, confidence) / 0.50)
    score = 0.58 * confidence + 0.42 * lex_gate * lex_score
    return score, plausible_ratio


def split_line_into_word_crops(line_img: Image.Image) -> List[Tuple[int, int, Image.Image]]:
    """
    Splits a single line image horizontally into word/span crops using vertical ink projection valleys.
    Strips faint horizontal ruled lines via horizontal morphological opening before projecting
    over the core vertical band [15%..85%] with a smoothed valley threshold.
    Returns a list of (x1, x2, crop_img) sorted left-to-right (ascending x1).
    """
    rgb = line_img.convert("RGB")
    gray = np.asarray(rgb.convert("L"), dtype=np.uint8)
    h, w = gray.shape
    if w < 40 or h < 10:
        return [(0, w, rgb)]

    # Flatten lighting gently and binarize ink
    blur = cv2.GaussianBlur(gray, (0, 0), sigmaX=max(h / 6.0, 3.0))
    flat = np.clip(gray.astype(np.float32) / np.maximum(blur.astype(np.float32), 1.0) * 200.0, 0, 255).astype(np.uint8)
    _, binary = cv2.threshold(flat, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Strip faint thin horizontal ruled lines inside the line crop via horizontal morphological open
    rule_len = max(25, int(round(min(w * 0.45, h * 1.8))))
    if rule_len < w:
        h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (rule_len, 1))
        horiz_runs = cv2.morphologyEx(binary, cv2.MORPH_OPEN, h_kernel)
        if np.any(horiz_runs):
            thick_k = max(3, int(round(h * 0.14)))
            thick_h = cv2.morphologyEx(
                horiz_runs,
                cv2.MORPH_OPEN,
                cv2.getStructuringElement(cv2.MORPH_RECT, (1, thick_k)),
            )
            thin_rules = cv2.subtract(horiz_runs, thick_h)
            if np.any(thin_rules):
                binary = cv2.subtract(binary, cv2.dilate(thin_rules, np.ones((3, 1), np.uint8)))

    # Project over the core vertical band [15%..85%] with light horizontal smoothing
    y1_band = int(round(h * 0.15))
    y2_band = max(y1_band + 1, int(round(h * 0.85)))
    band = binary[y1_band:y2_band, :]
    col_ink = (band > 0).sum(axis=0).astype(np.float32)
    if w >= 5:
        col_ink_smooth = np.convolve(
            col_ink, np.array([0.25, 0.5, 0.25], dtype=np.float32), mode="same"
        )
    else:
        col_ink_smooth = col_ink
    valley_thresh = max(1, int(0.04 * h))
    is_space = col_ink_smooth <= float(valley_thresh)

    # Measure ink-occupied spans
    raw_spans: List[Tuple[int, int]] = []
    in_span = False
    start_x = 0
    for x in range(w):
        if not is_space[x] and not in_span:
            start_x = x
            in_span = True
        elif is_space[x] and in_span:
            raw_spans.append((start_x, x))
            in_span = False
    if in_span:
        raw_spans.append((start_x, w))

    if len(raw_spans) <= 1:
        return [(0, w, rgb)]

    # Inter-word gap threshold: typically ~0.24 * line_height (adaptive to font/handwriting size)
    gaps = [raw_spans[i + 1][0] - raw_spans[i][1] for i in range(len(raw_spans) - 1)]
    min_word_gap = max(6, int(round(h * 0.24)))
    if gaps:
        # If there are distinct large gaps, also ensure we don't split inside letters
        med_gap = float(np.median(gaps))
        min_word_gap = max(min_word_gap, int(round(med_gap * 1.45)))

    merged: List[Tuple[int, int]] = [raw_spans[0]]
    for x1, x2 in raw_spans[1:]:
        prev_x1, prev_x2 = merged[-1]
        if (x1 - prev_x2) < min_word_gap:
            merged[-1] = (prev_x1, x2)
        else:
            merged.append((x1, x2))

    # Drop tiny noise specks narrower than 4px
    merged = [(x1, x2) for x1, x2 in merged if (x2 - x1) >= 4]
    if len(merged) <= 1:
        return [(0, w, rgb)]

    pad = max(3, int(round(h * 0.08)))
    crops: List[Tuple[int, int, Image.Image]] = []
    for x1, x2 in merged:
        cx1 = max(0, x1 - pad)
        cx2 = min(w, x2 + pad)
        crops.append((x1, x2, rgb.crop((cx1, 0, cx2, h))))
    return crops


def _reassemble_bidi_spans(spans: List[Tuple[str, str]]) -> str:
    """
    Reassembles visually left-to-right spans [(lang, text), ...] into logical Unicode BiDi order.
    - Pure-digit / punctuation spans are treated neutrally (inheriting neighbor script).
    - Uses character-count dominance PLUS right-edge / framing heuristics so a Hebrew line
      quoting a longer English phrase stays in RTL base order, while English lines ending with
      a single Hebrew word keep LTR order.
    """
    non_empty = [(lang, txt.strip()) for lang, txt in spans if txt and txt.strip()]
    if not non_empty:
        return ""
    if len(non_empty) == 1:
        return non_empty[0][1]

    # Resolve neutral (pure-digit / punctuation) spans to inherit neighbor script
    resolved: List[Tuple[str, str]] = []
    for idx, (lang, txt) in enumerate(non_empty):
        has_h = bool(_HEBREW_CHAR_RE.search(txt))
        has_l = bool(_LATIN_CHAR_RE.search(txt))
        if not has_h and not has_l:
            left_lang = next(
                (
                    ("he" if _HEBREW_CHAR_RE.search(non_empty[j][1]) else "en")
                    for j in range(idx - 1, -1, -1)
                    if _HEBREW_CHAR_RE.search(non_empty[j][1]) or _LATIN_CHAR_RE.search(non_empty[j][1])
                ),
                None,
            )
            right_lang = next(
                (
                    ("he" if _HEBREW_CHAR_RE.search(non_empty[j][1]) else "en")
                    for j in range(idx + 1, len(non_empty))
                    if _HEBREW_CHAR_RE.search(non_empty[j][1]) or _LATIN_CHAR_RE.search(non_empty[j][1])
                ),
                None,
            )
            if left_lang and right_lang and left_lang == right_lang:
                inherited = left_lang
            elif right_lang is not None and left_lang is None:
                inherited = right_lang
            elif left_lang is not None and right_lang is None:
                inherited = left_lang
            elif right_lang == "he":
                inherited = "he"
            elif left_lang == "en":
                inherited = "en"
            else:
                inherited = lang
            resolved.append((inherited, txt))
        elif has_h and not has_l:
            resolved.append(("he", txt))
        elif has_l and not has_h:
            resolved.append(("en", txt))
        else:
            resolved.append((lang, txt))

    heb_chars = sum(len(_HEBREW_CHAR_RE.findall(txt)) for _, txt in resolved)
    lat_chars = sum(len(_LATIN_CHAR_RE.findall(txt)) for _, txt in resolved)

    if heb_chars == 0:
        is_rtl = False
    elif lat_chars == 0:
        is_rtl = True
    elif heb_chars >= lat_chars:
        is_rtl = True
    else:
        # Check right-edge / first-span heuristic for Hebrew lines quoting longer English phrases
        meaningful = [
            (lg, txt) for lg, txt in resolved
            if _HEBREW_CHAR_RE.search(txt) or _LATIN_CHAR_RE.search(txt)
        ]
        leftmost_lang = meaningful[0][0] if meaningful else resolved[0][0]
        rightmost_lang, rightmost_txt = meaningful[-1] if meaningful else resolved[-1]
        heb_span_count = sum(1 for lg, _ in meaningful if lg == "he")
        rightmost_heb_words = len([w for w in rightmost_txt.split() if _HEBREW_CHAR_RE.search(w)])

        if rightmost_lang == "he" and (
            leftmost_lang == "he"
            or heb_span_count >= 2
            or rightmost_heb_words >= 2
            or rightmost_txt.rstrip().endswith((":", "-", "–", "—"))
        ):
            is_rtl = True
        else:
            is_rtl = False

    ordered = list(reversed(resolved)) if is_rtl else resolved
    return " ".join(txt for _, txt in ordered)


def _is_pure_digit_or_punct(text: str) -> bool:
    stripped = (text or "").strip()
    if not stripped:
        return True
    return not _HEBREW_CHAR_RE.search(stripped) and not _LATIN_CHAR_RE.search(stripped)


def _call_hebrew_read(
    hebrew_recognizer: Any,
    images: List[Image.Image],
    hebrew_read_kwargs: Optional[Dict[str, Any]] = None,
    **kwargs,
):
    merged_kwargs = dict(kwargs)
    if hebrew_read_kwargs:
        merged_kwargs.update(hebrew_read_kwargs)
    try:
        return hebrew_recognizer.read(images, **merged_kwargs)
    except TypeError:
        # Graceful fallback for lightweight/mock recognizers that don't accept extra kwargs
        return hebrew_recognizer.read(images, **kwargs)


def _call_english_read(
    english_recognizer: Any,
    images: List[Image.Image],
    english_read_kwargs: Optional[Dict[str, Any]] = None,
    **kwargs,
):
    merged_kwargs = dict(kwargs)
    if english_read_kwargs:
        merged_kwargs.update(english_read_kwargs)
    try:
        return english_recognizer.read(images, **merged_kwargs)
    except TypeError:
        return english_recognizer.read(images, **kwargs)


def recognize_lines_bilingual(
    crops: List[Image.Image],
    hebrew_recognizer: Any,
    english_recognizer: EnglishRecognizer,
    lexicon: HebrewLexicon,
    language_mode: str = "he+en",
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
    hebrew_read_kwargs: Optional[Dict[str, Any]] = None,
    english_read_kwargs: Optional[Dict[str, Any]] = None,
    cancel_event: Optional[Any] = None,
) -> Tuple[List[str], List[float], List[str]]:
    """
    Recognizes segmented line crops according to `language_mode`:
      - 'he': Hebrew only (Mishkefet-v1)
      - 'en': English only (TrOCR-small-handwritten)
      - 'he+en': Simultaneous Hebrew + English (handles both mixed-page and mixed-line!)
        Runs Mishkefet first and skips TrOCR on confident valid Hebrew lines
        (`h_conf >= 0.84 and h_valid >= 0.70`), then batches all Stage 2 word crops
        and merged span re-reads per engine for fast CPU throughput.

    Returns (texts, confidences, detected_langs) where each detected_lang is 'he', 'en', or 'mixed'.
    """
    mode = normalize_language_mode(language_mode)
    if not crops:
        return [], [], []

    def _cancelled() -> bool:
        return bool(cancel_event is not None and callable(getattr(cancel_event, "is_set", None)) and cancel_event.is_set())

    if mode == "he":
        texts, confs = _call_hebrew_read(
            hebrew_recognizer, crops, hebrew_read_kwargs=hebrew_read_kwargs, return_confidence=True
        )
        return texts, confs, ["he"] * len(crops)

    if mode == "en":
        if progress_callback:
            progress_callback(35, 100, "Reading English lines...")
        raw_texts, raw_confs = _call_english_read(
            english_recognizer,
            crops,
            english_read_kwargs=english_read_kwargs,
            return_confidence=True,
        )
        cleaned_texts: List[str] = []
        cleaned_confs: List[float] = []
        for t, c in zip(raw_texts, raw_confs):
            ct, cc = _clean_english_output(t, c)
            cleaned_texts.append(ct)
            cleaned_confs.append(cc)
        return cleaned_texts, cleaned_confs, ["en"] * len(crops)

    # --- Mode: 'he+en' (Simultaneous Hebrew + English) ---
    total = len(crops)
    if progress_callback:
        progress_callback(20, 100, "Scanning lines with Hebrew engine...")
    heb_texts, heb_confs = _call_hebrew_read(
        hebrew_recognizer,
        crops,
        hebrew_read_kwargs=hebrew_read_kwargs,
        return_confidence=True,
        emitting_only=True,
    )
    if _cancelled():
        return [""] * total, [0.0] * total, ["he"] * total

    # Score Hebrew first and skip TrOCR completely on high-confidence valid Hebrew lines!
    h_scores: List[float] = []
    h_valids: List[float] = []
    skip_english: List[bool] = []
    for idx in range(total):
        hs, hv = score_hebrew_hypothesis(heb_texts[idx], heb_confs[idx], lexicon)
        h_scores.append(hs)
        h_valids.append(hv)
        confident_heb = (
            heb_confs[idx] >= 0.84
            and hv >= 0.70
            and bool(_HEBREW_CHAR_RE.search(heb_texts[idx]))
        )
        skip_english.append(confident_heb)

    en_texts: List[str] = [""] * total
    en_confs: List[float] = [0.0] * total
    e_scores: List[float] = [0.0] * total
    e_valids: List[float] = [0.0] * total

    en_needed_indices = [i for i in range(total) if not skip_english[i]]
    if en_needed_indices:
        if progress_callback:
            progress_callback(48, 100, f"Scanning {len(en_needed_indices)} candidate English/mixed line(s)...")
        sub_crops = [crops[i] for i in en_needed_indices]
        sub_en_texts, sub_en_confs = _call_english_read(
            english_recognizer,
            sub_crops,
            english_read_kwargs=english_read_kwargs,
            return_confidence=True,
        )
        for line_idx, et, ec in zip(en_needed_indices, sub_en_texts, sub_en_confs):
            ct, cc = _clean_english_output(et, ec)
            en_texts[line_idx] = ct
            en_confs[line_idx] = cc
            es, ev = score_english_hypothesis(ct, cc)
            e_scores[line_idx] = es
            e_valids[line_idx] = ev

    if _cancelled():
        return [""] * total, [0.0] * total, ["he"] * total

    final_texts: List[str] = [""] * total
    final_confs: List[float] = [0.0] * total
    final_langs: List[str] = ["he"] * total

    # Stage 1 routing: resolve clear pure-Hebrew and pure-English lines; queue ambiguous ones
    ambiguous_indices: List[int] = []
    for idx in range(total):
        if skip_english[idx]:
            final_texts[idx] = heb_texts[idx]
            final_confs[idx] = heb_confs[idx]
            final_langs[idx] = "he"
            continue

        h_txt, h_conf, h_score, h_valid = heb_texts[idx], heb_confs[idx], h_scores[idx], h_valids[idx]
        e_txt, e_conf, e_score, e_valid = en_texts[idx], en_confs[idx], e_scores[idx], e_valids[idx]

        # Fast path 1: Clearly pure Hebrew line
        if (
            (h_score >= e_score + 0.14 and h_valid >= 0.45 and e_conf < 0.78)
            or (h_conf >= 0.82 and h_valid >= 0.70 and h_score > e_score and e_conf < 0.78)
        ):
            final_texts[idx] = h_txt
            final_confs[idx] = h_conf
            final_langs[idx] = "he"
            continue

        # Fast path 2: Clearly pure English line
        if (
            (e_score >= h_score + 0.14 and e_valid >= 0.60 and h_valid < 0.35)
            or (e_conf >= 0.80 and e_valid >= 0.85 and e_score > h_score)
        ):
            final_texts[idx] = e_txt
            final_confs[idx] = e_conf
            final_langs[idx] = "en"
            continue

        ambiguous_indices.append(idx)

    # Stage 2 (Batched): Word-crop classification across ALL ambiguous lines in one batch per engine
    if ambiguous_indices and not _cancelled():
        if progress_callback:
            progress_callback(68, 100, f"Resolving {len(ambiguous_indices)} mixed/ambiguous line(s)...")

        staged_lines: List[Tuple[int, List[Tuple[int, int, Image.Image]], int, int]] = []
        all_word_imgs: List[Image.Image] = []

        for line_idx in ambiguous_indices:
            word_crops = split_line_into_word_crops(crops[line_idx])
            if len(word_crops) >= 2:
                offset = len(all_word_imgs)
                all_word_imgs.extend(wc[2] for wc in word_crops)
                staged_lines.append((line_idx, word_crops, offset, len(word_crops)))
            else:
                if e_scores[line_idx] > h_scores[line_idx]:
                    final_texts[line_idx] = en_texts[line_idx]
                    final_confs[line_idx] = en_confs[line_idx]
                    final_langs[line_idx] = "en"
                else:
                    final_texts[line_idx] = heb_texts[line_idx]
                    final_confs[line_idx] = heb_confs[line_idx]
                    final_langs[line_idx] = "he"

        if all_word_imgs and not _cancelled():
            w_heb_texts, w_heb_confs = _call_hebrew_read(
                hebrew_recognizer,
                all_word_imgs,
                hebrew_read_kwargs=hebrew_read_kwargs,
                return_confidence=True,
                emitting_only=True,
            )
            w_en_texts, w_en_confs = english_recognizer.read(
                all_word_imgs, return_confidence=True, max_new_tokens=24
            )

            # Collect ALL merged spans across ALL mixed lines for a single batched re-read per engine
            mixed_line_plans: Dict[int, List[Tuple[str, Optional[str], float]]] = {}
            heb_span_jobs: List[Tuple[int, int, Image.Image]] = []
            en_span_jobs: List[Tuple[int, int, Image.Image]] = []

            for line_idx, word_crops, offset, count in staged_lines:
                raw_word_langs: List[str] = []
                for wi in range(count):
                    g_idx = offset + wi
                    wh_t, wh_c = w_heb_texts[g_idx], w_heb_confs[g_idx]
                    we_t, we_c = _clean_english_output(w_en_texts[g_idx], w_en_confs[g_idx])
                    if _is_pure_digit_or_punct(wh_t) and _is_pure_digit_or_punct(we_t):
                        raw_word_langs.append("neutral")
                    else:
                        wh_s, _ = score_hebrew_hypothesis(wh_t, wh_c, lexicon)
                        we_s, _ = score_english_hypothesis(we_t, we_c)
                        raw_word_langs.append("en" if we_s > wh_s else "he")

                # Resolve neutral digit tokens to inherit neighbor script
                word_langs: List[str] = list(raw_word_langs)
                for wi, wl in enumerate(word_langs):
                    if wl == "neutral":
                        left = next((word_langs[j] for j in range(wi - 1, -1, -1) if word_langs[j] in ("he", "en")), None)
                        right = next((word_langs[j] for j in range(wi + 1, len(word_langs)) if word_langs[j] in ("he", "en")), None)
                        word_langs[wi] = left or right or ("en" if e_scores[line_idx] > h_scores[line_idx] else "he")

                if "he" in word_langs and "en" in word_langs:
                    merged_spans: List[Tuple[str, int, int]] = []
                    for (x1, x2, _), wlang in zip(word_crops, word_langs):
                        if merged_spans and merged_spans[-1][0] == wlang:
                            prev_lang, prev_x1, _ = merged_spans[-1]
                            merged_spans[-1] = (prev_lang, prev_x1, x2)
                        else:
                            merged_spans.append((wlang, x1, x2))

                    crop = crops[line_idx]
                    lw, lh = crop.size
                    pad = max(3, int(round(lh * 0.08)))
                    plan: List[Tuple[str, Optional[str], float]] = []
                    for span_idx, (slang, sx1, sx2) in enumerate(merged_spans):
                        scrop = crop.crop((max(0, sx1 - pad), 0, min(lw, sx2 + pad), lh))
                        plan.append((slang, None, 0.0))
                        if slang == "en":
                            en_span_jobs.append((line_idx, span_idx, scrop))
                        else:
                            heb_span_jobs.append((line_idx, span_idx, scrop))
                    mixed_line_plans[line_idx] = plan
                else:
                    if e_scores[line_idx] > h_scores[line_idx]:
                        final_texts[line_idx] = en_texts[line_idx]
                        final_confs[line_idx] = en_confs[line_idx]
                        final_langs[line_idx] = "en"
                    else:
                        final_texts[line_idx] = heb_texts[line_idx]
                        final_confs[line_idx] = heb_confs[line_idx]
                        final_langs[line_idx] = "he"

            # Single batched re-read of all merged spans per engine!
            if progress_callback and (heb_span_jobs or en_span_jobs):
                progress_callback(84, 100, "Refining mixed Hebrew/English spans...")

            if heb_span_jobs and not _cancelled():
                hs_texts, hs_confs = _call_hebrew_read(
                    hebrew_recognizer,
                    [job[2] for job in heb_span_jobs],
                    hebrew_read_kwargs=hebrew_read_kwargs,
                    return_confidence=True,
                    emitting_only=True,
                )
                for (line_idx, span_idx, _), stxt, sconf in zip(heb_span_jobs, hs_texts, hs_confs):
                    slang = mixed_line_plans[line_idx][span_idx][0]
                    mixed_line_plans[line_idx][span_idx] = (slang, stxt, sconf)

            if en_span_jobs and not _cancelled():
                es_texts, es_confs = _call_english_read(
                    english_recognizer,
                    [job[2] for job in en_span_jobs],
                    english_read_kwargs=english_read_kwargs,
                    return_confidence=True,
                    max_new_tokens=48,
                )
                for (line_idx, span_idx, _), stxt, sconf in zip(en_span_jobs, es_texts, es_confs):
                    ct, cc = _clean_english_output(stxt, sconf)
                    slang = mixed_line_plans[line_idx][span_idx][0]
                    mixed_line_plans[line_idx][span_idx] = (slang, ct, cc)

            for line_idx, plan in mixed_line_plans.items():
                span_results = [(slang, stxt or "") for slang, stxt, _ in plan]
                span_confs = [sconf for _, stxt, sconf in plan if (stxt or "").strip()]
                combined_text = _reassemble_bidi_spans(span_results)
                if combined_text:
                    final_texts[line_idx] = combined_text
                    final_confs[line_idx] = float(sum(span_confs) / max(1, len(span_confs)))
                    final_langs[line_idx] = "mixed"
                elif e_scores[line_idx] > h_scores[line_idx]:
                    final_texts[line_idx] = en_texts[line_idx]
                    final_confs[line_idx] = en_confs[line_idx]
                    final_langs[line_idx] = "en"
                else:
                    final_texts[line_idx] = heb_texts[line_idx]
                    final_confs[line_idx] = heb_confs[line_idx]
                    final_langs[line_idx] = "he"

    return final_texts, final_confs, final_langs
