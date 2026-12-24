"""Make a messy request readable before it is matched: politeness and filler, typos, small talk.

Everything here is plain Python over the recipe vocabulary - no model, no network.
"""

from __future__ import annotations

import os
import random
import re

# ------------------------------------------------------------------ filler
# words people wrap around a request that never change what they want
_LEAD = re.compile(
    r"^(?:(?:hey|hi|yo|ok|okay|so|um+|uh+|hmm+|well|alright)\b[\s,!.]*)*"
    r"(?:(?:jinni|genie|bro|dude|man|mate|buddy|pls|plz|please|kindly)\b[\s,!.]*)*"
    r"(?:(?:can|could|would|will)\s+(?:you|u|ya)\s+(?:please\s+|pls\s+|plz\s+|kindly\s+|just\s+)*)?"
    r"(?:(?:i\s+(?:want|wanna|need|would\s+like|'d\s+like|d\s+like)\s+(?:you\s+)?(?:to\s+)?)|"
    r"(?:help\s+me\s+(?:to\s+)?)|(?:how\s+(?:do|can|would|should)\s+i\s+)|(?:how\s+to\s+)|"
    r"(?:is\s+there\s+a\s+(?:way|command)\s+to\s+)|(?:let'?s\s+)|(?:go\s+ahead\s+and\s+))?"
    r"(?:(?:please|pls|plz|kindly|just|quickly)\s+)*", re.I)
_TAIL = re.compile(r"(?:[\s,]+(?:please|pls|plz|thanks|thank\s+you|thx|ty|for\s+me|bro|dude|man|"
                   r"real\s+quick|quickly|asap|now|lol|haha)\b)+[\s.!?]*$|[\s.!?]+$", re.I)
_MID = re.compile(r"\b(?:and\s+then|then)\b", re.I)


_CONTRACTIONS = [(r"\bwhat'?s\b", "what is"), (r"\bwhere'?s\b", "where is"), (r"\bwho'?s\b", "who is"),
                 (r"\bhow'?s\b", "how is"), (r"\bthat'?s\b", "that is"), (r"\bthere'?s\b", "there is"),
                 (r"\bit's\b", "it is"), (r"\bi'?m\b", "i am"), (r"\b(do|does|did|is|are|was|were|can|could|should|would|has|have)n'?t\b", r"\1 not"),
                 (r"\bcan'?t\b", "cannot"), (r"\bwon'?t\b", "will not"), (r"\bi'?ve\b", "i have"),
                 (r"\bi'?d\b", "i would"), (r"\blet'?s\b", "let us"), (r"\bwanna\b", "want to"), (r"\bgonna\b", "going to"),
                 (r"\bgimme\b", "give me"), (r"\bu\b", "you"), (r"\bpls|plz\b", "please"), (r"\bwat\b", "what")]


def expand_contractions(q: str) -> str:
    """what's -> what is: otherwise the stray "s" ends up as a file or host name."""
    for rx, rep in _CONTRACTIONS:
        q = re.sub(rx, rep, q, flags=re.I)
    return q


def strip_filler(query: str) -> str:
    """'can you please list my files thanks' -> 'list my files'. Never strips to nothing."""
    q = query.strip()
    if not q or q.startswith(":"):
        return q
    # contractions only outside quotes / commands people pasted
    if not re.search(r"[\"`|$]", q):
        q = expand_contractions(q)
    out = _LEAD.sub("", q, count=1)
    out = _TAIL.sub("", out)
    out = _MID.sub("and", out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    return out if re.search(r"\w", out) else q


# ------------------------------------------------------------------ typos
_VOCAB: dict[str, int] | None = None
_KNOWN: set[str] | None = None


def known() -> set[str]:
    """Every word Jinni has seen, command syntax included: these are never 'typos'."""
    global _KNOWN
    if _KNOWN is None:
        from .kb import ENTRIES
        k = set(vocab())
        for e in ENTRIES:
            for c in e.cmds.values():
                k.update(re.findall(r"[a-z][a-z+#]+", c.lower()))
        _KNOWN = k
    return _KNOWN


def more_known(words: set[str]):
    """Words the command library uses ("mount", "publish"): real words, so not typos either."""
    known().update(words)


def vocab() -> dict[str, int]:
    """Words people use to ask for things (recipe intents and descriptions) -> how often.

    These are the only words a typo is corrected *to*: command syntax like Invoke or Select is not.
    """
    global _VOCAB
    if _VOCAB is None:
        from .kb import ENTRIES, PLACEHOLDER_RE
        from .slots import GENERIC, STOPWORDS
        from .retriever import SYN
        v: dict[str, int] = {}

        def add(text: str, w: int = 1):
            for t in re.findall(r"[a-z][a-z+#]{1,}", text.lower()):
                v[t] = v.get(t, 0) + w

        for e in ENTRIES:
            add(" ".join(e.intents), 2)
            add(PLACEHOLDER_RE.sub(" ", e.comment))
            add(e.id.replace("_", " "))
        add(" ".join(STOPWORDS | GENERIC | set(SYN)), 3)
        try:
            from .engine import KNOWN_NPM, KNOWN_PY
            add(" ".join(KNOWN_PY | KNOWN_NPM), 2)
        except ImportError:
            pass
        add(EXTRA_WORDS, 2)
        _VOCAB = v
    return _VOCAB


# everyday words that aren't in any recipe but are often values or chatter: never "correct" them
EXTRA_WORDS = """
hello hey thanks thank joke please sorry okay yes no maybe fine good great cool nice awesome bro dude
project projects feature fix bug bugs test tests demo backup backups notes todo readme main master dev prod
images photos pictures videos music desktop downloads documents home work stuff old new final temp tmp
server client api web site website app apps frontend backend data src lib dist build docs assets logs
typo typos foo bar baz qux hi bye lol ok
everything something anything nothing whatever today tomorrow yesterday morning tonight
youtube google github gmail reddit twitter linkedin stackoverflow wikipedia netflix spotify chatgpt
volume brightness wifi bluetooth screenshot calculator camera
""".lower()


def _damerau(a: str, b: str) -> int:
    from .habits import _damerau as d
    return d(a, b)


def _cwd_words(cwd: str | None) -> set[str]:
    try:
        names = os.listdir(cwd or ".")
    except OSError:
        return set()
    out = set()
    for n in names:
        low = n.lower()
        out.add(low)
        out.add(os.path.splitext(low)[0])
    return out


def correct(word: str, extra: set[str] = frozenset()) -> str | None:
    """Closest recipe word for a misspelled word, or None if it isn't clearly a typo."""
    w = word.lower()
    v = vocab()
    if len(w) < 3 or w in known() or w in extra or not w.isalpha():
        return None
    limit = 1 if len(w) <= 6 else 2
    short = len(w) == 3  # "shw", "kil", "lst": only a single missing letter
    best, best_key = None, None
    for cand, freq in v.items():
        if abs(len(cand) - len(w)) > limit or len(cand) < 3 or (short and len(cand) != 4):
            continue
        if cand[0] != w[0] and (len(cand) < 2 or cand[1] != w[1]):
            continue  # typos rarely touch both of the first two letters
        d = _damerau(w, cand)
        if d > limit:
            continue
        if len(w) <= 4 and len(cand) == len(w) and sorted(cand) != sorted(w):
            continue  # short word, one letter swapped for another: "sing" is not "ping"
        key = (d, -freq, abs(len(cand) - len(w)))
        if best_key is None or key < best_key:
            best, best_key = cand, key
    return best


def spell(query: str, cwd: str | None = None) -> tuple[str, list[tuple[str, str]]]:
    """('instal reqests', ...) -> ('install requests', [('instal', 'install'), ('reqests', 'requests')])."""
    protect = _cwd_words(cwd)
    changes: list[tuple[str, str]] = []
    # leave quoted text, urls, paths and file names alone
    parts = re.split(r"(\"[^\"]*\"|'[^']*'|\S*[/\\.:@]\S*)", query)
    out = []
    for i, part in enumerate(parts):
        if i % 2 == 1:
            out.append(part)
            continue

        def fix(m):
            w = m.group(0)
            before = part[:m.start()]
            if re.search(r"\b(?:called|named|titled|as)\s+$", before, re.I) or \
                    re.search(r"\b(?:message|msg|saying|says)\b|(?:^|\s)-m\s", before, re.I):
                return w  # a name you chose, not a typo
            if w[0].isupper() and (before.strip() or i > 0):
                return w  # Capitalised mid-sentence: a proper name
            c = correct(w, protect)
            if c and c != w.lower():
                changes.append((w, c))
                return c
            return w
        out.append(re.sub(r"[A-Za-z]+", fix, part))
    return "".join(out), changes


# ------------------------------------------------------------------ small talk
_GREET = re.compile(r"^(?:hi+|hello+|hey+|yo+|sup|hiya|howdy|salam|assalam\w*|good\s+(?:morning|evening|afternoon))"
                    r"(?:\s+(?:there|jinni|genie|bro|buddy))?$", re.I)
_THANKS = re.compile(r"^(?:thanks?(?:\s+you)?|thx|ty|cheers|great|nice|cool|awesome|perfect|love\s+it|good\s+job)"
                     r"(?:\s+(?:a\s+lot|so\s+much|jinni|bro|man|buddy))?$", re.I)
_WHO = re.compile(r"^(?:who|what)\s+(?:are|r)\s+(?:you|u)$|^what\s+can\s+(?:you|u)\s+do$|^help\s+me$", re.I)
_JOKE = re.compile(r"\b(?:joke|make\s+me\s+laugh|something\s+funny)\b", re.I)
_VIM = re.compile(r"\b(?:exit|quit|leave|close|get\s+out\s+of)\s+(?:from\s+)?vim?\b", re.I)
_LIFE = re.compile(r"\bmeaning\s+of\s+life\b", re.I)
_MATH = re.compile(r"^(?:what\s+is|what's|whats|calc(?:ulate)?|compute|solve|=)?\s*([\d\s.+\-*/()%^x]+?)\s*(?:=|\?)?$", re.I)
_BYE = re.compile(r"^(?:bye|goodbye|see\s+ya|cya|good\s*night|gn)$", re.I)

JOKES = [
    "I'd tell you a UDP joke, but you might not get it.",
    "There are 10 kinds of people: those who read binary and those who don't.",
    "A SQL query walks into a bar, sees two tables and asks: may I join you?",
    "I granted three wishes once. All of them were `git push --force`. Never again.",
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "My lamp has 99 problems, but a merge conflict ain't one.",
    "It works on my machine. Ship the machine.",
]


def _calc(expr: str):
    """Safe arithmetic: numbers and + - * / % ** ( ) only, no names, no calls."""
    import ast
    import operator as op
    ops = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.Mod: op.mod,
           ast.Pow: op.pow, ast.FloorDiv: op.floordiv, ast.USub: op.neg, ast.UAdd: op.pos}

    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 100:
                raise ValueError("too big")
            return ops[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in ops:
            return ops[type(n.op)](ev(n.operand))
        raise ValueError("not arithmetic")
    try:
        v = ev(ast.parse(expr.replace("^", "**").replace("x", "*"), mode="eval").body)
    except (SyntaxError, ValueError, ArithmeticError, KeyError, TypeError, RecursionError, MemoryError):
        return None
    if isinstance(v, float):
        v = int(v) if v.is_integer() else round(v, 10)
    return v


def small_talk(query: str) -> str | None:
    """A friendly line for chatter that isn't a request for a command."""
    q = re.sub(r"[\s!?.,:]+$", "", query.strip()).strip()
    if not q:
        return None
    if _GREET.match(q):
        return "hi! tell me what you want done, like \"list big files\" or \"run main.cpp\" (:examples for ideas)"
    if _THANKS.match(q):
        return "anytime! your wish is my command"
    if _WHO.match(q):
        return "I'm Jinni: say what you want, I suggest the command; -> to accept, up/down for others, :help"
    if _VIM.search(q):
        return "press Esc, then type :q! and Enter (or :wq to save first). you're free!"
    if _LIFE.search(q):
        return "42. (for anything else, ask me for a command)"
    pm = re.search(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)", q)
    if pm:
        v = _calc(f"{pm.group(1)}/100*{pm.group(2)}")
        return f"{pm.group(1)}% of {pm.group(2)} = {v}"
    m = _MATH.match(q)
    if m and re.search(r"\d\s*[-+*/x%^]\s*[\d(]", m.group(1)):
        val = _calc(m.group(1))
        if val is not None:
            return f"{m.group(1).strip()} = {val}"
    if _BYE.match(q):
        return "bye! (:q to leave)"
    if _JOKE.search(q):
        return random.choice(JOKES)
    return None
