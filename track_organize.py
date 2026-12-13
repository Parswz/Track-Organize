# -*- coding: utf-8 -*-
"""
Track Organize
Sorts MP3s into artist folders, guessing the artist from the file name.
Needs only Python (tkinter ships with the Windows installer). No extra packages.

Run:  python track_organize.py
"""
import os
import re
import sys
import json
import base64
import shutil
import difflib
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from types import SimpleNamespace

AUDIO_EXTS = {".mp3", ".m4a", ".flac", ".wav", ".ogg", ".aac", ".wma", ".opus"}
UNSORTED = "_Unsorted"
LOG_NAME = "_organizer_undo_log.json"
FUZZY_CUTOFF = 0.90
FUZZY_MIN_LEN = 7

# =============================================================== name parsing

def norm_key(name: str) -> str:
    """Comparison key: lowercase, no leading 'The', no punctuation/spaces, unified Persian ye/kaf."""
    s = unicodedata.normalize("NFKC", name)
    s = s.replace("ي", "ی").replace("ك", "ک")
    s = s.lower().strip()
    s = re.sub(r"^the\s+", "", s)
    s = re.sub(r"[ً-ٟـ]", "", s)  # Arabic diacritics / tatweel
    s = re.sub(r"[^\w]+", "", s, flags=re.UNICODE)
    return s.replace("_", "")


DISC_TRACK_RE = re.compile(r"^\s*\d{1,2}[_\-]\d{1,3}\s*(?:-\s*|_+|\s+)")
TRACK_DOT_RE = re.compile(r"^\s*\d{1,3}\s*[\.\)]\s+")
TRACK_DASH_RE = re.compile(r"^\s*\d{1,3}\s+[-–—]\s+")
TRACK_UNDER_RE = re.compile(r"^\s*\d{1,3}_+(?=[^\d_])")
NOISE_RE = re.compile(
    r"\s*[\(\[][^\)\]]*(?:\d{3}|kbps|official|lyric|audio|video|remaster)[^\)\]]*[\)\]]\s*$", re.I)
QUALITY_TAIL_RE = re.compile(r"[_\s]+(?:320|256|192|128)(?:kbps)?$", re.I)
SITE_RE = re.compile(
    r"[\s_\-\.\(\[]*(?:www\.)?[a-z0-9]+\.(?:ir|com|net|org|info|me|co|app|xyz)[\)\]]?\s*$", re.I)
SITE_PREFIX_RE = re.compile(
    r"^\s*[\[\(]?\s*(?:www\.)?[a-z0-9\-]+\.(?:ir|com|net|org|info|me|co|app|xyz)\s*[\]\)]?\s*[-_\|\s]*", re.I)
BRACKET_NUM_RE = re.compile(r"^\s*[\[\(]\s*\d{1,3}\s*[\]\)]\s*[-_\.]?\s*")
SPACED_DASH_RE = re.compile(r"\s[-–—]\s")
FEAT_RE = re.compile(r"\s*[\(\[]?\s*(?<!\w)(?:feat\.?|ft\.?|featuring)\s.*$", re.I)
MULTI_RE = re.compile(r"\s*(?:,|&|(?<=\s)x(?=\s)|\band\b|،|(?<!\w)و(?!\w)|;|\s{2,})\s*", re.I)
FEAT_SPLIT_RE = re.compile(r"\s*[\(\[]?\s*(?<!\w)(?:feat\.?|ft\.?|featuring|فیت)(?!\w)\s*", re.I)
PROTECTED_RE = re.compile(r"tyler,?\s+the\s+creator", re.I)  # names that contain a comma


def is_numeric(p: str) -> bool:
    return bool(re.fullmatch(r"[\d\s.]*", p))


def is_feat(tok: str) -> bool:
    return bool(re.fullmatch(r"(?:feat|ft|featuring)\.?", tok.strip(), re.I))


JUNK_PREFIX_RE = re.compile(
    r"^\s*(?:[#~*]+\s*|\[\s*(?:hq|hd|new)\s*\]\s*[-_.:]?\s*|(?:new|hq)\s*[-_:]\s*|track\s*\d+\s*[-_.:]?\s+)", re.I)
JUNK_SUFFIX_RES = [
    re.compile(r"\s*[\(\[]\s*(?:\d{1,2}|copy|hq|hd|lq|music version|official[^)\]]*|audio|lyrics?|video"
               r"|\d{3}\s*(?:kbps)?)\s*[\)\]]\s*$", re.I),
    re.compile(r"[\s_\-]*\b(?:copy|final)\b(?:[\s_]*\(\d+\))?\s*$", re.I),
    re.compile(r"[\s_~\-\.\u2022\u00b7\U0001F000-\U0001FAFF\u2600-\u27BF]+$"),
]


# ---------------------------------------------------------------- spam / promo tags
# Download sites, channel ids, ads glued to the artist or title ("Artist - Title - radiojavan",
# "Title [@channel]", "Artist (Download from site)", "Title | www.site.com").
_TLDS = r"(?:ir|com|net|org|info|me|co|app|xyz|biz|tv|fm|cc|ws|click|top|online|site|link|pro)"
SPAM_URL_RE = re.compile(
    r"(?:https?://|www\.)\S+|(?:t\.me|telegram\.me|instagram\.com|youtube\.com|youtu\.be)/\S*"
    r"|(?<![A-Za-z0-9.@])[a-z0-9]+\.%s(?![\w])\S*" % _TLDS, re.I)
SPAM_HANDLE_RE = re.compile(r"(?<![\w@])@[\w.]{2,}", re.I)
# well-known download/promo names (extend freely)
SPAM_SITES = (r"radio\s*javan|radiojavan|nex1(?:\s*music)?|bia2(?:\s*music)?|melovaz|musicfa|mp3fa|ahangify"
              r"|avaz\s*music|ganja2music|arman\s*music|songha|mytop|tag\s*music|rubika|eitaa"
              r"|رادیو\s*جوان|نکس\s*وان|بیا\s*تو\s*میوزیک|ملوواز|موزیک\s*فا|آهنگیفای|گنجه\s*موزیک")
_NB = r"(?<![^\W_])"          # word start (underscore counts as a separator)
_NA = r"(?![^\W_])"           # word end
SPAM_SITE_RE = re.compile(_NB + r"(?:%s)" % SPAM_SITES + _NA, re.I)
SPAM_PHRASE_RE = re.compile(
    _NB + r"(?:download(?:ed)?\s+(?:from|at|on)|dl\s+(?:from|at)|دانلود\s+از|لینک\s+دانلود|تلگرام|telegram"
    r"|اینستاگرام|instagram|فالو|follow\s+us|کانال|ادمین|join\s+us|عضو\s+شوید|عضویت|لینک\s+دانلود)" + _NA, re.I)
_FILLER = {"from", "at", "on", "us", "by", "in", "ما", "ممنون", "the"}


def _has_spam_token(text: str) -> bool:
    return bool(SPAM_URL_RE.search(text) or SPAM_HANDLE_RE.search(text) or SPAM_SITE_RE.search(text))


def _only_spam(text: str) -> bool:
    """True if nothing but ad words is left once urls / @ids / site names / call-to-action words go."""
    if not (_has_spam_token(text) or SPAM_PHRASE_RE.search(text)):
        return False
    rest = SPAM_PHRASE_RE.sub(" ", SPAM_SITE_RE.sub(" ", SPAM_HANDLE_RE.sub(" ", SPAM_URL_RE.sub(" ", text))))
    words = [w for w in re.split(r"[\s_\-|.:,]+", rest) if w and w.lower() not in _FILLER]
    return not words


def strip_spam(text: str) -> str:
    """Remove promo tags (sites, @ids, 'download from ...') but keep the real artist and title."""
    s = text or ""
    # 1) bracketed groups that are ads:  (www.site.com)  [@channel]  (Download from X)
    s = re.sub(r"\s*[\(\[\{]([^\)\]\}]*)[\)\]\}]",
               lambda m: "" if _only_spam(m.group(1)) else m.group(0), s)
    # 2) whole edge parts that are ads:  'Artist - Title - radiojavan'  '| site.com | Title'
    bits = re.split(r"(\s+[-|]\s+|\s*\|\s*)", s)
    parts, seps = bits[0::2], bits[1::2]
    while len(parts) > 1 and _only_spam(parts[-1]):
        parts.pop(); seps.pop()
    while len(parts) > 1 and _only_spam(parts[0]):
        parts.pop(0); seps.pop(0)
    s = parts[0] + "".join(sp + pt for sp, pt in zip(seps, parts[1:]))
    # 3) loose urls / @ids / known site names glued to the title or artist
    for rx in (SPAM_URL_RE, SPAM_HANDLE_RE, SPAM_SITE_RE):
        s = rx.sub("\x00", s)
    s = re.sub(r"\s*\x00+\s*", " ", s)      # only touch spacing where something was removed
    return s.strip(" _-|.")


def clean_stem(filename: str) -> str:
    """File name without extension, site tags, disc/track prefix (1_4 - ) and (320) noise."""
    s = unicodedata.normalize("NFKC", os.path.splitext(filename)[0]).strip()
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", s)          # all kinds of dashes -> '-'
    s = re.sub(r"(?<=\s)~(?=\s)", "-", s)                   # ' ~ ' used as a separator
    s = strip_spam(s)
    for _ in range(2):
        s = SITE_RE.sub("", s)
    for _ in range(3):
        n = JUNK_PREFIX_RE.sub("", s, count=1)
        if n == s:
            break
        s = n
    s = SITE_PREFIX_RE.sub("", s, count=1)
    s = BRACKET_NUM_RE.sub("", s, count=1)
    if DISC_TRACK_RE.match(s):
        s = DISC_TRACK_RE.sub("", s, count=1)
    elif TRACK_DOT_RE.match(s):
        s = TRACK_DOT_RE.sub("", s, count=1)
    elif TRACK_DASH_RE.match(s) and SPACED_DASH_RE.search(TRACK_DASH_RE.sub("", s, count=1)):
        s = TRACK_DASH_RE.sub("", s, count=1)
    elif TRACK_UNDER_RE.match(s):
        s = TRACK_UNDER_RE.sub("", s, count=1)
    for _ in range(6):                                         # peel noise off the end
        before = s
        s = NOISE_RE.sub("", s)
        for rx in JUNK_SUFFIX_RES:
            s = rx.sub("", s)
        s = QUALITY_TAIL_RE.sub("", s.strip(" _-."))
        if s == before:
            break
    return s.strip(" _-.")


def file_sig(filename: str) -> str:
    """Naming 'source' signature: numbered rips ('1_4 - ', '11 - ', '01. ') and plain names tend
    to use different orders (Title - Artist vs Artist - Title). Learned per signature."""
    raw = unicodedata.normalize("NFKC", os.path.splitext(filename)[0])
    if DISC_TRACK_RE.match(raw):
        prefix = "disc"
    elif TRACK_DOT_RE.match(raw) or BRACKET_NUM_RE.match(raw):
        prefix = "numdot"
    elif TRACK_DASH_RE.match(raw) and SPACED_DASH_RE.search(TRACK_DASH_RE.sub("", raw, count=1)):
        prefix = "numdash"
    elif TRACK_UNDER_RE.match(raw):
        prefix = "numunder"
    else:
        prefix = "none"
    quality = bool(re.search(r"(?:320|256|192|128)(?:\s*kbps)?\s*[\)\]_]*\s*$", raw, re.I))
    official = bool(re.search(r"\((?:official|lyrics?|audio|video|music video)[^)]*\)\s*$", raw, re.I))
    return prefix + ("+q" if quality else "") + ("+o" if official else "")


def default_order(sig: str) -> str:
    return "last" if sig.startswith(("disc", "numdash", "numunder")) else "first"


def split_parts(s: str):
    """-> (parts, mode); mode = dash | under | single"""
    if SPACED_DASH_RE.search(s):
        parts = re.split(r"\s+[-–—]\s+", s)
        return [p.replace("_", " ").strip() for p in parts if p.strip()], "dash"
    if "_" in s:
        if re.search(r"_[-–—]_", s):
            parts = re.split(r"_[-–—]_", s)
            return [p.replace("_", " ").strip() for p in parts if p.strip()], "dash"
        return [t for t in s.split("_") if t.strip()], "under"
    if "-" in s and (s.count("-") == 1 or not re.search(r"\s", s)):
        parts = [p.strip() for p in s.split("-") if p.strip()]
        if len(parts) == 2 or (len(parts) >= 2 and re.search(r"\s", s)):
            return parts, "dash"
        if len(parts) >= 3:              # Artist-Name-Song-Title: word soup, treat like underscores
            return parts, "under"
    return ([s] if s else []), "single"


def sub_artists(part: str):
    """'A  B' / 'A & B' / 'A feat. B' -> ['A', 'B']"""
    p = FEAT_SPLIT_RE.sub("; ", part).strip()
    hidden = {}

    def hide(m):
        key = "\x00%d\x00" % len(hidden)
        hidden[key] = m.group(0)
        return key

    p = PROTECTED_RE.sub(hide, p)
    subs = [x.strip(" )]") for x in MULTI_RE.split(p) if x and x.strip(" )]")] or [p]
    out = []
    for x in subs:
        for k, v in hidden.items():
            x = x.replace(k, v)
        out.append(x)
    return out


def artist_display(part: str) -> str:
    """'A  B' (double space) -> 'A, B'; everything else (feat. ...) is kept."""
    return re.sub(r"\s{2,}", ", ", part.strip())


def sanitize(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "", name).strip(" .")


def best_match(key: str, known: dict, fuzzy: bool = True):
    """known: {key: folder_name}. Exact match, or (for long names) a close typo match."""
    if key in known:
        return key
    if not fuzzy or len(key) < FUZZY_MIN_LEN:
        return None
    cand = difflib.get_close_matches(key, list(known.keys()), n=1, cutoff=FUZZY_CUTOFF)
    return cand[0] if cand else None


# =============================================================== library knowledge

def scan_audio(root: str):
    """All audio files under root (skipping hidden/system folders)."""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if not d.startswith((".", "$")) and d != "System Volume Information"]
        for f in filenames:
            if os.path.splitext(f)[1].lower() in AUDIO_EXTS:
                out.append(os.path.join(dirpath, f))
    return out


def existing_artist_folders(root: str):
    """Top-level folders of root = existing artists."""
    known = {}
    try:
        for d in os.listdir(root):
            p = os.path.join(root, d)
            if os.path.isdir(p) and not d.startswith((".", "$", "_")) \
                    and d != "System Volume Information":
                k = norm_key(d)
                if k:
                    known.setdefault(k, d)
    except OSError:
        pass
    return known


def build_context(root, all_files):
    """Learns from the whole library (also files already inside folders):
    - which names are artists (they repeat; titles don't),
    - per naming 'source', whether the artist comes first or last."""
    ctx = SimpleNamespace(known=existing_artist_folders(root), afreq=Counter(),
                          ngrams=Counter(), parsed={}, order={}, margin={}, orient={},
                          alias={}, spell=defaultdict(Counter), fsize=Counter())
    for k, folder in list(ctx.known.items()):       # how many songs each artist folder holds
        try:
            ctx.fsize[k] = sum(1 for n in os.listdir(os.path.join(root, folder))
                               if os.path.splitext(n)[1].lower() in AUDIO_EXTS)
        except Exception:
            pass
    dash = []
    for f in all_files:
        base = os.path.basename(f)
        parts, mode = split_parts(clean_stem(base))
        sig = file_sig(base)
        ctx.parsed[f] = (parts, mode, sig)
        if mode == "under":
            seen = set()
            for n in (2, 3):
                for i in range(len(parts) - n + 1):
                    k = norm_key(" ".join(parts[i:i + n]))
                    if k and not k.isdigit() and k not in seen:
                        seen.add(k)
                        ctx.ngrams[k] += 1
        elif mode == "dash" and len(parts) >= 2:
            dash.append(f)
            ctx.order.setdefault(sig, default_order(sig))

    orient = {}
    for _ in range(4):  # a few rounds: counts -> orientation -> counts
        ctx.afreq = Counter()
        for f in dash:
            parts, _m, sig = ctx.parsed[f]
            idx = orient[f] if f in orient else (0 if ctx.order[sig] == "first" else len(parts) - 1)
            if is_numeric(parts[idx]):
                continue
            for a in sub_artists(parts[idx]):
                k = norm_key(a)
                if k:
                    ctx.afreq[k] += 1
                    if _ == 0:
                        ctx.spell[k][a] += 1
        votes = defaultdict(Counter)
        changed = False
        for f in dash:
            parts, _m, sig = ctx.parsed[f]
            a, b = 0, len(parts) - 1
            sa = _part_score(parts[a], ctx, own=orient.get(f) == a)
            sb = _part_score(parts[b], ctx, own=orient.get(f) == b)
            if sa > sb:
                idx = a
            elif sb > sa:
                idx = b
            else:
                idx = a if ctx.order[sig] == "first" else b
            if sa != sb and max(sa, sb) >= 3:
                votes[sig]["first" if idx == a else "last"] += 1
            if orient.get(f) != idx:
                orient[f] = idx
                changed = True
        for sig, v in votes.items():
            if abs(v["first"] - v["last"]) >= 2:
                new = "first" if v["first"] > v["last"] else "last"
                if ctx.order[sig] != new:
                    ctx.order[sig] = new
                    changed = True
        ctx.margin = {sg: abs(v["first"] - v["last"]) for sg, v in votes.items()}
        if not changed:
            break
    ctx.orient = orient
    _alias_typos(ctx)
    _partial_names(ctx)
    return ctx


def _partial_names(ctx):
    """'Shad' next to a folder 'Shad Name' -> same artist (only if the word is unique to it)."""
    owners = defaultdict(set)
    for key, folder in list(ctx.known.items()):
        words = [norm_key(w) for w in re.split(r"\s+", folder.strip()) if norm_key(w)]
        if len(words) < 2:
            continue
        for w in {words[0], words[-1]}:
            if len(w) >= 4 and not w.isdigit():
                owners[w].add(folder)
    for w, folders in owners.items():
        if len(folders) == 1 and w not in ctx.known:
            ctx.known[w] = next(iter(folders))


def _alias_typos(ctx):
    """'Kahlid' / 'Drke' next to a well-known 'Khalid' / 'Drake' -> same artist."""
    canon_keys = {k for k, c in ctx.afreq.items() if c >= 2 and len(k) >= 5}
    canon_keys |= {k for k in ctx.known if len(k) >= 5}
    pool = sorted(canon_keys)
    for k, c in list(ctx.afreq.items()):
        if k in canon_keys or len(k) < 4 or c >= 2:
            continue
        m = difflib.get_close_matches(k, pool, n=1, cutoff=0.7)
        if not m or abs(len(m[0]) - len(k)) > 2:
            continue
        ratio = difflib.SequenceMatcher(None, k, m[0]).ratio()
        swapped = sorted(k) == sorted(m[0]) and k[0] == m[0][0]   # 'Prahum' vs 'Parhum'
        if ratio >= 0.84 or (swapped and len(k) >= 5):
            ctx.alias[k] = m[0]
    for t, c in ctx.alias.items():
        ctx.afreq[c] += ctx.afreq[t]
    for t, c in ctx.alias.items():
        ctx.afreq[t] = ctx.afreq[c]
        if c in ctx.known:
            ctx.known.setdefault(t, ctx.known[c])


def score(k: str, ctx) -> int:
    """How 'artist-like' a name is in this library."""
    return ctx.afreq[k] + ctx.ngrams[k] + (5 if k in ctx.known else 0)


def _part_score(part: str, ctx, own: bool = False) -> int:
    """own=True: this file's own vote for the name is not counted (no self-confirmation)."""
    subs = sub_artists(part)
    s = max((max(score(norm_key(a), ctx) - (1 if own else 0), 0) for a in subs), default=0)
    if len(subs) > 1:
        s += 1                       # 'A  B' / 'A & B' lists are almost always artists
    if re.search(r"[\(\[\?!]", part):
        s -= 1                       # '(Remix)', '?', '!' look like titles
    return s


def is_artist_key(k: str, L: int, ctx) -> bool:
    """Is this token run (L tokens) a known artist name?  Used for underscore-style names."""
    if not k or k.isdigit():
        return False
    if k in ctx.known:
        return True
    a, g = ctx.afreq[k], ctx.ngrams[k]
    if L == 1:
        return a >= 2 and len(k) >= 3
    if L == 2:
        return a >= 1 or g >= 2
    return a >= 1


def pick_main(names, ctx, first_only: bool):
    """Which of several credited artists gets the folder."""
    if not first_only:
        return ", ".join(names)
    if len(names) == 1:
        return names[0]
    have = [n for n in names if best_match(norm_key(n), ctx.known)]
    if have:                             # an existing folder wins; the better-known one if several
        def weight(n):
            k = norm_key(n)
            m = best_match(k, ctx.known)
            return (score(k, ctx) + ctx.fsize.get(m, 0) if m else 0, -have.index(n))
        return max(have, key=weight)
    scores = [score(norm_key(n), ctx) for n in names]
    thr = max(2, max(scores) / 2)        # first credited name the library really knows
    for n, sc in zip(names, scores):
        if sc >= thr:
            return n
    return names[0]


# =============================================================== ID3 tags (pure Python)

JUNK_TAGS = {"", "unknown", "unknownartist", "variousartists", "various", "va", "none", "artist"}


def _syncsafe(b: bytes) -> int:
    return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]


def _decode_text(data: bytes) -> str:
    if not data:
        return ""
    enc, body = data[0], data[1:]
    try:
        if enc == 1:
            txt = body.decode("utf-16")
        elif enc == 2:
            txt = body.decode("utf-16-be")
        elif enc == 3:
            txt = body.decode("utf-8")
        else:
            try:
                txt = body.decode("utf-8")
            except UnicodeDecodeError:
                try:
                    txt = body.decode("cp1256")
                except UnicodeDecodeError:
                    txt = body.decode("latin-1")
    except UnicodeDecodeError:
        return ""
    parts = [x.strip() for x in txt.replace("\ufeff", "").split("\x00") if x.strip()]
    return "; ".join(parts)


def read_id3(path: str):
    """-> (artist, title) from ID3v2.2/2.3/2.4 or ID3v1. Empty strings when missing/unreadable."""
    artist = title = ""
    try:
        with open(path, "rb") as fh:
            head = fh.read(10)
            if head[:3] == b"ID3" and len(head) == 10:
                ver, flags, size = head[3], head[5], _syncsafe(head[6:10])
                pos = 0
                if flags & 0x40:  # extended header
                    es = fh.read(4)
                    ext = _syncsafe(es) if ver == 4 else int.from_bytes(es, "big") + 4
                    pos = ext
                idlen, hlen = (3, 6) if ver == 2 else (4, 10)
                while pos + hlen <= size:
                    fh.seek(10 + pos)
                    fhd = fh.read(hlen)
                    if len(fhd) < hlen or fhd[0] == 0:
                        break
                    fid = fhd[:idlen].decode("latin-1")
                    if ver == 2:
                        fsz = int.from_bytes(fhd[3:6], "big")
                    elif ver == 4:
                        fsz = _syncsafe(fhd[4:8])
                    else:
                        fsz = int.from_bytes(fhd[4:8], "big")
                    if fsz <= 0 or pos + hlen + fsz > size:
                        break
                    if fid in ("TIT2", "TT2", "TPE1", "TP1") and fsz < 4096:
                        txt = _decode_text(fh.read(fsz))
                        if fid in ("TIT2", "TT2"):
                            title = title or txt
                        else:
                            artist = artist or txt
                    pos += hlen + fsz
            if not (artist and title):
                fh.seek(-128, 2)
                tail = fh.read(128)
                if tail[:3] == b"TAG":
                    def v1(b):
                        b = b.split(b"\x00")[0].strip()
                        try:
                            return b.decode("utf-8")
                        except UnicodeDecodeError:
                            return b.decode("cp1256", "ignore")
                    title = title or v1(tail[3:33])
                    artist = artist or v1(tail[33:63])
    except (OSError, ValueError):
        pass
    return strip_spam(artist).strip(), strip_spam(title).strip()


def tag_names(tag_artist: str):
    """Tag artist string -> list of artist names ([] if it's junk)."""
    if not tag_artist or "." in tag_artist.replace(". ", " ").strip(". ") and \
            re.search(r"\.(?:com|ir|net|org)\b", tag_artist, re.I):
        return []
    names = []
    for chunk in re.split(r"[;/]", tag_artist):
        names += sub_artists(chunk)
    names = [n for n in names if norm_key(n) not in JUNK_TAGS]
    return names


def resolve_by_tags(stem_key: str, tags, ctx, first_only):
    """Both tags present AND visible in the file name -> trustworthy.
    Returns (folder, kind, stem, title) or None."""
    if not tags:
        return None
    ta, tt = tags
    names, tk = tag_names(ta), norm_key(tt)
    if not names or not tk or tk.isdigit():
        return None
    keys = [norm_key(n) for n in names]
    if tk not in stem_key or any(k and k not in stem_key for k in keys) or tk in keys:
        return None
    folder = sanitize(pick_main(names, ctx, first_only))
    stem = _stem(", ".join(names), tt)
    if not folder or not stem:
        return None
    return folder, "known", stem, tt


# =============================================================== resolving one file

def canon(name: str, ctx) -> str:
    """Spelling of an artist as used by an existing folder / by most files (e.g. 'dorcci' -> 'Dorcci')."""
    k = norm_key(name)
    if k in ctx.known:
        return ctx.known[k]
    k = ctx.alias.get(k, k)
    if k in ctx.known:
        return ctx.known[k]
    if ctx.spell.get(k):
        return ctx.spell[k].most_common(1)[0][0]
    return name


def _stem(artist: str, title: str):
    artist, title = sanitize(artist), sanitize(title)
    if not artist or not title:
        return None
    return f"{artist} - {title}"


def span_strength(k: str, toks, ctx) -> int:
    """How sure are we that this token run is one artist's name? 0 = not a name."""
    L = len(toks)
    if not k or k.isdigit() or any(re.search(r"[\(\)\[\]\?!]", t) or is_feat(t) for t in toks):
        return 0
    if k in ctx.known:
        return 10 + L
    a, g = ctx.afreq[k], ctx.ngrams[k]
    st = 0
    if a >= 1 and (L >= 2 or (a >= 2 and len(k) >= 3)):
        st = 4 + 2 * min(a, 6)
    if L == 2 and g >= 2 and not any(re.search(r"\d", t) for t in toks):
        st = max(st, min(g, 3))          # only seen as a repeated word pair: weak
    return st


def find_spans(tokens, ctx):
    """Finds known artist names inside an underscore-separated file name.
    At every position the best-supported reading wins (a known single name beats a
    repeated word pair that merely contains it)."""
    spans, i, n = [], 0, len(tokens)
    while i < n:
        best = None
        for L in (4, 3, 2, 1):
            if i + L > n:
                continue
            seg = tokens[i:i + L]
            st = span_strength(norm_key(" ".join(seg)), seg, ctx)
            if st and (best is None or st > best[0]):
                best = (st, L)
        if best:
            st, L = best
            spans.append({"i": i, "L": L, "name": " ".join(tokens[i:i + L]), "strength": st,
                          "feat": i > 0 and is_feat(tokens[i - 1])})
            i += L
        else:
            i += 1
    return spans


def resolve_under(tokens, ctx, first_only):
    """Title_Words_Artist_Name_Other_Artist -> (folder, kind, stem, title)"""
    tokens = list(tokens)
    kind = "freq"
    spans = find_spans(tokens, ctx)
    cand = [s for s in spans if not s["feat"]]
    art = []
    for sp in cand:   # credited artists: well-supported names + names right next to them
        if sp["strength"] >= 4 or (art and sp["i"] == art[-1]["i"] + art[-1]["L"]):
            art.append(sp)
    if not art and cand:
        art, kind = cand[:1], "guess"       # only a weak hint (a repeated word pair)
    if not art:
        return None, None, None, None
    spans = [sp for sp in spans if sp in art or sp["feat"]]

    covered = set()
    for s in spans:
        covered.update(range(s["i"], s["i"] + s["L"]))
    first = art[0]["i"]
    if first > 0:
        title_toks = tokens[:first]
        while title_toks and is_feat(title_toks[-1]):
            title_toks.pop()
        extras = [t for j, t in enumerate(tokens) if j > first and j not in covered]
    else:
        title_toks = [t for j, t in enumerate(tokens) if j not in covered]
        extras = []
    title = " ".join(title_toks).strip()
    names = [s["name"] for s in art]
    main = pick_main(names, ctx, first_only)
    folder = sanitize(main)
    if not folder:
        return None, None, None, None
    if best_match(norm_key(folder), ctx.known):
        kind = "known"
    stem = None
    if title:
        shown = ", ".join(canon(n, ctx) for n in names)
        extra = " ".join(extras)
        if extra and norm_key(extra) in norm_key(title):
            extra = ""                   # already part of the title (e.g. 'feat X ... X')
        stem = _stem(shown, title + (f" ({extra})" if extra else ""))
    return folder, kind, stem, title


def resolve_dash(parts, ctx, sig, first_only, tags=None, own_idx=None):
    """'Artist - Title' / 'Title - Artist' / 'Title - A  B' ... -> (folder, kind, stem, title)"""
    known, n = ctx.known, len(parts)

    # 1) a multi-part artist at either end that matches an existing folder (e.g. 'First - Last - Song')
    for L in range(min(3, n - 1), 1, -1):
        for i in dict.fromkeys((0, n - L)):
            seg = parts[i:i + L]
            if any(is_numeric(p) for p in seg):
                continue
            m = best_match(norm_key(" ".join(seg)), known)
            if m:
                title = " - ".join(parts[:i] + parts[i + L:])
                return known[m], "known", _stem(" ".join(seg), title), title

    # 2) which end is the artist?
    ends = [i for i in dict.fromkeys((0, n - 1)) if not is_numeric(parts[i])]
    if not ends:
        return None, None, None, None
    kind = "freq"
    pick = None
    if len(ends) == 1:
        pick = ends[0]
    else:
        a, b = ends[0], ends[-1]
        # 2a) tags tell us directly which end is the artist / the title
        if tags and tag_names(tags[0]):
            tkeys = {norm_key(x) for x in tag_names(tags[0])}
            tt = norm_key(tags[1]) if tags[1] else ""

            def is_art(i):
                return any(norm_key(x) in tkeys for x in sub_artists(parts[i]))

            def is_tit(i):
                return bool(tt) and norm_key(parts[i]) == tt
            if is_art(a) != is_art(b):
                pick, kind = (a if is_art(a) else b), "known"
            elif is_tit(a) != is_tit(b):
                pick, kind = (b if is_tit(a) else a), "known"
        # 2b) an existing folder / the library's repeated names
        if pick is None:
            sc = {i: _part_score(parts[i], ctx, own=(i == own_idx)) for i in ends}
            kn = {i: any(best_match(norm_key(x), known) for x in sub_artists(parts[i])) for i in ends}
            if kn[a] != kn[b]:
                pick, kind = (a if kn[a] else b), "known"
            elif sc[a] != sc[b]:
                pick = a if sc[a] > sc[b] else b
            else:  # 2c) nothing to go on: the usual order of this kind of file name
                pick = a if ctx.order.get(sig, default_order(sig)) == "first" else b
                kind = "freq" if ctx.margin.get(sig, 0) >= 5 else "guess"  # habit of this source
    part = parts[pick]
    names = sub_artists(part)
    main = pick_main(names, ctx, first_only)
    folder = sanitize(main)
    if not folder:
        return None, None, None, None
    if best_match(norm_key(folder), known) and kind != "guess":
        kind = "known"
    title = " - ".join(parts[:pick] + parts[pick + 1:])
    shown = artist_display(part)
    for nm in names:
        cn = canon(nm, ctx)
        if cn != nm:
            shown = shown.replace(nm, cn)
    return folder, kind, _stem(shown, title), title


def resolve(parts, mode, ctx, first_only, sig="none", tags=None, own_idx=None):
    if not parts or mode == "single":
        return None, None, None, None
    if mode == "under":
        return resolve_under(parts, ctx, first_only)
    if len(parts) < 2:
        return None, None, None, None
    return resolve_dash(parts, ctx, sig, first_only, tags, own_idx)


# =============================================================== planning

def build_plan(root: str, first_only: bool = True, only_loose: bool = True, use_tags: bool = True):
    """
    Returns (root, plan). Each item: src, artist_folder, new_name, title, ext, status
    status = exists | new | guess | unknown | ok | rename
    only_loose=True: only files directly in root are planned/moved, but files already
    inside folders are still used to learn who the artists are.
    """
    root = os.path.abspath(root)
    all_files = scan_audio(root)
    ctx = build_context(root, all_files)
    files = [f for f in all_files if os.path.dirname(f) == root] if only_loose else all_files

    resolved = []
    spellings = defaultdict(Counter)
    for f in files:
        parts, mode, sig = ctx.parsed[f]
        tags = read_id3(f) if use_tags else None
        stem_key = norm_key(clean_stem(os.path.basename(f)))
        res = resolve_by_tags(stem_key, tags, ctx, first_only)
        if not res:
            res = resolve(parts, mode, ctx, first_only, sig, tags, ctx.orient.get(f))
        folder, kind, stem, title = res
        if not folder and tags and tag_names(tags[0]):   # file name told us nothing, tags might
            names = tag_names(tags[0])
            folder, kind = sanitize(pick_main(names, ctx, first_only)), "guess"
            if tags[1]:
                stem, title = _stem(", ".join(names), tags[1]), tags[1]
        ext = os.path.splitext(f)[1]
        new_name = (stem + ext) if stem else os.path.basename(f)
        # never lose information: the new name must keep (almost) everything the old one had
        old_len = len(norm_key(clean_stem(os.path.basename(f))))
        if stem and (len(norm_key(stem)) < 0.7 * old_len or not title
                     or norm_key(title) == norm_key(folder or "")):
            new_name = os.path.basename(f)
        resolved.append((f, folder, kind, new_name, title or "", ext))
        if folder:
            spellings[ctx.alias.get(norm_key(folder), norm_key(folder))][folder] += 1

    known = ctx.known
    new_known = {}
    plan = []
    for src, folder, kind, new_name, title, ext in resolved:
        item = {"src": src, "new_name": new_name, "title": title, "ext": ext}
        key = norm_key(folder) if folder else ""
        key = ctx.alias.get(key, key)
        if not key:
            item.update(artist_folder=UNSORTED, status="unknown", new_name=os.path.basename(src))
            plan.append(item)
            continue
        m = best_match(key, known)
        if m:
            name, status = known[m], "exists"
        else:
            m2 = best_match(key, new_known)
            if m2:
                name = new_known[m2]
            else:
                name = canon(folder, ctx) if ctx.spell.get(key) else spellings[key].most_common(1)[0][0]
                new_known[key] = name
            status = "guess" if kind == "guess" else "new"
        if os.path.dirname(src) == os.path.join(root, name):
            status = "ok" if new_name == os.path.basename(src) else "rename"
        item.update(artist_folder=name, status=status)
        plan.append(item)
    return root, plan


def retarget(item: dict, artist: str, known: dict, title=None):
    """Manual fix: send this file to another artist folder (and rename accordingly)."""
    artist = sanitize(artist)
    if not artist:
        return
    if title is not None:
        item["title"] = title.strip()
    m = best_match(norm_key(artist), known)
    item["artist_folder"] = known[m] if m else artist
    item["status"] = "exists" if m else "new"
    if item.get("title"):
        item["new_name"] = f"{item['artist_folder']} - {sanitize(item['title'])}{item['ext']}"


def suggest_artists(filenames, query, known_names, limit=8):
    """Rank artist folders for the edit dialog: names found inside the file name first,
    then word overlap / fuzzy; filtered live by what the user has typed."""
    if isinstance(filenames, str):
        filenames = [filenames]
    stems = [norm_key(clean_stem(os.path.splitext(os.path.basename(f))[0])) for f in filenames]
    q = norm_key(query or "")
    names = {}
    for n in known_names:
        names.setdefault(norm_key(n), n)
    for f in filenames[:1]:
        try:
            for part in split_parts(clean_stem(os.path.splitext(os.path.basename(f))[0]))[1]:
                for a in sub_artists(part):
                    k = norm_key(a)
                    if k and k not in names and len(k) >= 2:
                        names[k] = sanitize(a)
        except Exception:
            pass
    scored = []
    for k, n in names.items():
        sc = 0.0
        for st in stems:
            if k and k in st:
                sc = max(sc, 100 + len(k))
            else:
                words = [w for w in re.split(r"\s+", n.lower()) if len(w) >= 3]
                hit = sum(1 for w in words if norm_key(w) and norm_key(w) in st)
                if hit:
                    sc = max(sc, 40 + 10 * hit)
        if q:
            if k.startswith(q):
                sc += 200
            elif q in k:
                sc += 120
            elif sc == 0:
                continue
        elif sc == 0:
            continue
        scored.append((-sc, n.lower(), n))
    scored.sort()
    out = [n for _, _, n in scored[:limit]]
    if q and not out:
        out = [n for n in difflib.get_close_matches(query, list(names.values()), n=limit, cutoff=.6)]
    return out


# =============================================================== applying

def unique_path(path: str) -> str:
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    i = 2
    while os.path.exists(f"{base} ({i}){ext}"):
        i += 1
    return f"{base} ({i}){ext}"


def apply_plan(root: str, plan, make_m3u: bool = False, progress=None, rename: bool = True):
    """Moves the files and writes an undo log. Returns the number of files moved."""
    moves = []
    todo = [p for p in plan if p["status"] in ("exists", "new", "guess", "unknown", "rename")]
    for i, p in enumerate(todo):
        dst_dir = os.path.join(root, p["artist_folder"])
        os.makedirs(dst_dir, exist_ok=True)
        fname = p.get("new_name") if rename else None
        dst = unique_path(os.path.join(dst_dir, fname or os.path.basename(p["src"])))
        if os.path.abspath(dst) == os.path.abspath(p["src"]):
            continue
        try:
            shutil.move(p["src"], dst)
            moves.append({"from": p["src"], "to": dst})
        except OSError:
            pass
        if progress:
            progress(i + 1, len(todo))

    if make_m3u:
        folders = {os.path.dirname(m["to"]) for m in moves if
                   os.path.basename(os.path.dirname(m["to"])) != UNSORTED}
        for d in folders:
            tracks = sorted(f for f in os.listdir(d)
                            if os.path.splitext(f)[1].lower() in AUDIO_EXTS)
            if tracks:
                with open(os.path.join(d, os.path.basename(d) + ".m3u"), "w",
                          encoding="utf-8") as fh:
                    fh.write("#EXTM3U\n" + "\n".join(tracks) + "\n")

    if moves:
        log = {"time": datetime.now().isoformat(timespec="seconds"), "moves": moves}
        with open(os.path.join(root, LOG_NAME), "w", encoding="utf-8") as fh:
            json.dump(log, fh, ensure_ascii=False, indent=1)
    return len(moves)


def undo_last(root: str):
    """Reverts the last run and removes folders left empty."""
    lp = os.path.join(root, LOG_NAME)
    if not os.path.exists(lp):
        return None
    with open(lp, encoding="utf-8") as fh:
        log = json.load(fh)
    n = 0
    for m in reversed(log["moves"]):
        if os.path.exists(m["to"]):
            os.makedirs(os.path.dirname(m["from"]), exist_ok=True)
            shutil.move(m["to"], unique_path(m["from"]))
            n += 1
            d = os.path.dirname(m["to"])
            try:
                rest = [f for f in os.listdir(d) if not f.lower().endswith(".m3u")]
                if not rest:
                    for f in os.listdir(d):
                        os.remove(os.path.join(d, f))
                    os.rmdir(d)
            except OSError:
                pass
    os.remove(lp)
    return n


# =============================================================== logo (embedded, no image files needed)

LOGOTYPE_B64 = '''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'''
ICON_B64 = '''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'''


# =============================================================== GUI

BG, SURF, SURF2, BORDER = "#0e0f12", "#15171b", "#1c1f25", "#272b33"
TEXT, MUTED, ACCENT, ACCENT_HI = "#e9eaee", "#8a8f9a", "#8b7cff", "#9b8eff"
STATUS_COLORS = {"new": "#6ee7a8", "exists": "#7cc4ff", "guess": "#ffd166",
                 "unknown": "#ff9f6b", "rename": "#c4a7ff", "ok": "#6b7280", "skip": "#6b7280"}
STATUS_ORDER = ["new", "exists", "guess", "unknown", "rename", "ok", "skip"]

STR = {
    "en": {
        "choose": "Choose folder",
        "placeholder": "Choose your flash drive or music folder…",
        "opts_t": "OPTIONS",
        "opt_loose": "Sort only loose files",
        "opt_loose_d": "Songs already inside an artist folder are left alone.",
        "opt_main": "One folder per song (main artist)",
        "opt_main_d": "“Ali feat. Bob” goes to Ali. Turn off to make a “Ali, Bob” folder.",
        "opt_rename": "Rename files to “Artist - Title”",
        "opt_rename_d": "Clean names with no ads or numbers. The title is never removed.",
        "opt_m3u": "Create a playlist in each folder",
        "opt_m3u_d": "Adds an .m3u file so the artist's songs play in order.",
        "col_cur": "Current name", "col_new": "New name", "col_folder": "Folder", "col_status": "Status",
        "st_new": "New folder", "st_exists": "Existing folder", "st_guess": "Guess — check",
        "st_unknown": "Unknown", "st_ok": "In place", "st_rename": "Rename only", "st_skip": "Skipped",
        "rescan": "Rescan", "undo": "Undo last run", "start": "Start organizing",
        "hint": "Double-click to edit · Ctrl/Shift+click selects several rows (Ctrl+A = all) · right-click to move, copy or skip",
        "m_set_many": "Move {n} selected files to artist…", "edit_many": "{n} files will go to this artist folder (titles are kept):", "m_skip_many": "Skip {n} selected", "m_unskip_many": "Un-skip {n} selected", "sugg": "Suggestions (click to pick):",
        "songs": "{n} songs",
        "confirm": "Confirm", "confirm_q": "Move {n} files?\n(You can undo afterwards)",
        "nothing": "Nothing to do", "nothing_t": "Everything is already in place.",
        "done": "Done", "done_t": "{n} files moved.",
        "undo_none": "No undo log found.", "undo_done": "{n} files restored.",
        "edit_t": "Edit artist / title", "edit_p": "Artist folder for this file:", "ok": "OK", "cancel": "Cancel",
        "m_set": "Edit artist / title…", "m_skip": "Skip this file", "m_unskip": "Don't skip",
        "edit_title": "Song title (used in the new name):", "edit_file": "File name (select and copy parts of it):",
        "swap": "⇄ Swap artist and title",
        "c_cur": "Copy current name", "c_new": "Copy new name", "c_folder": "Copy folder name",
        "c_title": "Copy song title", "e_cut": "Cut", "e_copy": "Copy", "e_paste": "Paste",
        "lang": "فارسی",
    },
    "fa": {
        "choose": "انتخاب پوشه",
        "placeholder": "فلش یا پوشه‌ی آهنگ‌ها را انتخاب کنید…",
        "opts_t": "تنظیمات",
        "opt_loose": "فقط فایل‌های بیرون از پوشه",
        "opt_loose_d": "آهنگ‌هایی که الان توی پوشه‌ی آرتیست هستند دست نمی‌خورند.",
        "opt_main": "هر آهنگ فقط یک پوشه (آرتیست اصلی)",
        "opt_main_d": "«Ali feat. Bob» می‌رود پوشه‌ی Ali. خاموشش کنی پوشه‌ی «Ali, Bob» ساخته می‌شود.",
        "opt_rename": "تغییر نام فایل به «Artist - Title»",
        "opt_rename_d": "اسم تمیز، بدون تبلیغ و شماره. اسم آهنگ هیچ‌وقت حذف نمی‌شود.",
        "opt_m3u": "ساخت پلی‌لیست در هر پوشه",
        "opt_m3u_d": "یک فایل m3u کنار آهنگ‌ها می‌گذارد تا پشت‌سرهم پخش شوند.",
        "col_cur": "نام فعلی", "col_new": "نام جدید", "col_folder": "پوشه", "col_status": "وضعیت",
        "st_new": "پوشه‌ی جدید", "st_exists": "پوشه‌ی موجود", "st_guess": "حدسی — بررسی کنید",
        "st_unknown": "نامشخص", "st_ok": "سر جای خود", "st_rename": "فقط تغییر نام", "st_skip": "نادیده",
        "rescan": "اسکن مجدد", "undo": "بازگردانی آخرین اجرا", "start": "شروع دسته‌بندی",
        "hint": "دوبار کلیک: ویرایش · Ctrl/Shift+کلیک: انتخاب چند ردیف (Ctrl+A = همه) · کلیک راست: انتقال، کپی یا نادیده گرفتن",
        "m_set_many": "انتقال {n} فایل انتخاب‌شده به آرتیست…", "edit_many": "{n} فایل به این پوشه‌ی آرتیست می‌روند (عنوان‌ها حفظ می‌شوند):", "m_skip_many": "نادیده گرفتن {n} مورد", "m_unskip_many": "برگرداندن {n} مورد", "sugg": "پیشنهادها (کلیک کنید):",
        "songs": "{n} آهنگ",
        "confirm": "تأیید", "confirm_q": "{n} فایل جابه‌جا شود؟\n(بعداً می‌توانید بازگردانی کنید)",
        "nothing": "کاری نیست", "nothing_t": "همه‌چیز سر جای خودش است.",
        "done": "انجام شد", "done_t": "{n} فایل جابه‌جا شد.",
        "undo_none": "لاگی برای بازگردانی پیدا نشد.", "undo_done": "{n} فایل برگردانده شد.",
        "edit_t": "ویرایش آرتیست / آهنگ", "edit_p": "پوشه‌ی آرتیست برای این فایل:", "ok": "تأیید", "cancel": "انصراف",
        "m_set": "ویرایش آرتیست / آهنگ…", "m_skip": "نادیده گرفتن این فایل", "m_unskip": "نادیده نگیر",
        "edit_title": "اسم آهنگ (برای نام جدید):", "edit_file": "نام فایل (بخش‌هایی از آن را انتخاب و کپی کنید):",
        "swap": "⇄ جابه‌جایی آرتیست و آهنگ",
        "c_cur": "کپی نام فعلی", "c_new": "کپی نام جدید", "c_folder": "کپی نام پوشه",
        "c_title": "کپی اسم آهنگ", "e_cut": "برش", "e_copy": "کپی", "e_paste": "چسباندن",
        "lang": "English",
    },
}
CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".track_organize.json")


def load_lang():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as fh:
            lang = json.load(fh).get("lang", "en")
        return lang if lang in STR else "en"
    except Exception:
        return "en"


def save_lang(lang):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"lang": lang}, fh)
    except Exception:
        pass


def main():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    class App:
        def __init__(self):
            self.lang = load_lang()
            self.root = tk.Tk()
            self.root.title("Track Organize")
            self.root.geometry("1180x720")
            self.root.minsize(900, 560)
            self.root.configure(bg=BG)
            self.state = {"root": None, "plan": [], "known": {}}
            self.first_only = tk.BooleanVar(value=True)
            self.only_loose = tk.BooleanVar(value=True)
            self.do_rename = tk.BooleanVar(value=True)
            self.make_m3u = tk.BooleanVar(value=False)
            self.labels = []  # (widget, key) pairs that follow the language
            self._style()
            self._build()
            self.apply_lang()

        # ---------------------------------------------------------- helpers
        def t(self, key, **kw):
            s = STR[self.lang][key]
            return s.format(**kw) if kw else s

        def _style(self):
            st = ttk.Style()
            try:
                st.theme_use("clam")
            except tk.TclError:
                pass
            font = ("Segoe UI", 10)
            st.configure(".", background=BG, foreground=TEXT, font=font)
            st.configure("TFrame", background=BG)
            st.configure("TLabel", background=BG, foreground=TEXT)
            st.configure("TCheckbutton", background=BG, foreground=TEXT, focuscolor=BG)
            st.map("TCheckbutton", background=[("active", BG)],
                   indicatorcolor=[("selected", ACCENT), ("!selected", SURF2)],
                   foreground=[("active", "#ffffff")])
            st.configure("Treeview", background=SURF, fieldbackground=SURF, foreground=TEXT,
                         rowheight=30, borderwidth=0, relief="flat", font=font)
            st.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
            st.map("Treeview", background=[("selected", "#2a2850")],
                   foreground=[("selected", "#ffffff")])
            st.configure("Treeview.Heading", background=SURF2, foreground=MUTED, relief="flat",
                         borderwidth=0, padding=(10, 8), font=("Segoe UI", 9, "bold"))
            st.map("Treeview.Heading", background=[("active", SURF2)])
            st.configure("Vertical.TScrollbar", background=BORDER, troughcolor=BG, bordercolor=BG,
                         arrowcolor=MUTED, relief="flat")
            st.configure("Thin.Horizontal.TProgressbar", background=ACCENT, troughcolor=SURF,
                         bordercolor=BG, lightcolor=ACCENT, darkcolor=ACCENT, thickness=3)
            st.configure("TCombobox", fieldbackground=SURF2, background=SURF2, foreground=TEXT,
                         arrowcolor=MUTED, bordercolor=BORDER, lightcolor=SURF2, darkcolor=SURF2)
            self.root.option_add("*TCombobox*Listbox.background", SURF2)
            self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
            self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)

        def _btn(self, parent, key, cmd, accent=False, register=True):
            bg = ACCENT if accent else SURF2
            hi = ACCENT_HI if accent else BORDER
            b = tk.Button(parent, text=self.t(key), command=cmd, relief="flat", bd=0, padx=18,
                          pady=9, cursor="hand2", bg=bg, fg="#ffffff" if accent else TEXT,
                          activebackground=hi, activeforeground="#ffffff", highlightthickness=0,
                          font=("Segoe UI", 10, "bold" if accent else "normal"))
            b.bind("<Enter>", lambda e: b.configure(bg=hi))
            b.bind("<Leave>", lambda e: b.configure(bg=bg))
            if register:
                self.labels.append((b, key))
            return b

        def _lbl(self, parent, key, **kw):
            w = tk.Label(parent, text=self.t(key), bg=kw.pop("bg", BG), fg=kw.pop("fg", MUTED), **kw)
            self.labels.append((w, key))
            return w

        def _check(self, parent, key, var, cmd=None):
            w = ttk.Checkbutton(parent, text=self.t(key), variable=var, command=cmd)
            self.labels.append((w, key))
            return w

        # ---------------------------------------------------------- layout
        def _build(self):
            r = self.root
            self.logo = None
            try:
                self.icon = tk.PhotoImage(data=ICON_B64)
                r.iconphoto(True, self.icon)
                self.logo = tk.PhotoImage(data=LOGOTYPE_B64)
            except Exception:
                pass

            head = tk.Frame(r, bg=BG)
            head.pack(fill="x", padx=22, pady=(16, 8))
            if self.logo:
                tk.Label(head, image=self.logo, bg=BG, bd=0).pack(side="left")
            else:
                tk.Label(head, text="TRACK ORGANIZE", bg=BG, fg=TEXT,
                         font=("Segoe UI", 17, "bold")).pack(side="left")
            self._btn(head, "lang", self.toggle_lang).pack(side="right")

            row = tk.Frame(r, bg=BG)
            row.pack(fill="x", padx=22, pady=(6, 4))
            card = tk.Frame(row, bg=SURF, highlightthickness=1, highlightbackground=BORDER)
            card.pack(side="left", fill="x", expand=True)
            self.path_lbl = tk.Label(card, bg=SURF, fg=MUTED, anchor="w", padx=14, pady=10,
                                     font=("Segoe UI", 10))
            self.path_lbl.pack(fill="x")
            self._btn(row, "choose", self.choose, accent=True).pack(side="left", padx=(10, 0))

            self._lbl(r, "opts_t", font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=24, pady=(12, 0))
            opts = tk.Frame(r, bg=BG)
            opts.pack(fill="x", padx=22, pady=(2, 2))
            for i, (key, var, cmd) in enumerate((
                    ("opt_loose", self.only_loose, self.scan),
                    ("opt_main", self.first_only, self.scan),
                    ("opt_rename", self.do_rename, self.show),
                    ("opt_m3u", self.make_m3u, None))):
                cell = tk.Frame(opts, bg=BG)
                cell.grid(row=i // 2, column=i % 2, sticky="nw", padx=(0, 30), pady=(2, 6))
                self._check(cell, key, var, cmd).pack(anchor="w")
                self._lbl(cell, key + "_d", font=("Segoe UI", 8), justify="left",
                          wraplength=360).pack(anchor="w", padx=(24, 0))

            self.chips = tk.Frame(r, bg=BG)
            self.chips.pack(fill="x", padx=22, pady=(10, 6))

            wrap = tk.Frame(r, bg=SURF, highlightthickness=1, highlightbackground=BORDER)
            wrap.pack(fill="both", expand=True, padx=22, pady=4)
            cols = ("cur", "new", "folder", "status")
            self.tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="extended")
            for c, w in zip(cols, (360, 330, 220, 150)):
                self.tree.column(c, width=w, minwidth=90, anchor="w", stretch=(c != "status"))
            for st, color in STATUS_COLORS.items():
                self.tree.tag_configure(st, foreground=color)
            sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
            self.tree.configure(yscrollcommand=sb.set)
            self.tree.pack(side="left", fill="both", expand=True)
            sb.pack(side="right", fill="y")
            self.tree.bind("<Double-1>", self.on_double)
            self.tree.bind("<Button-3>", self.on_right)
            self.tree.bind("<Control-c>", self.on_ctrl_c)
            self.tree.bind("<Control-a>", lambda e: (self.tree.selection_set(self.tree.get_children()), "break")[1])
            self.menu = tk.Menu(r, tearoff=0, bg=SURF2, fg=TEXT, activebackground=ACCENT,
                                activeforeground="#ffffff", bd=0)

            self._lbl(r, "hint", font=("Segoe UI", 9)).pack(anchor="w", padx=24, pady=(6, 0))
            self.bar = ttk.Progressbar(r, mode="determinate", style="Thin.Horizontal.TProgressbar")
            self.bar.pack(fill="x", padx=22, pady=(6, 8))

            foot = tk.Frame(r, bg=BG)
            foot.pack(fill="x", padx=22, pady=(0, 18))
            self._btn(foot, "rescan", self.scan).pack(side="left")
            self._btn(foot, "undo", self.undo).pack(side="left", padx=8)
            tk.Label(foot, text="Track Organize  ·  by Parswz", bg=BG, fg=MUTED,
                     font=("Segoe UI", 8)).pack(side="left", padx=14)
            self._btn(foot, "start", self.run, accent=True).pack(side="right")

        # ---------------------------------------------------------- language
        def apply_lang(self):
            for w, key in self.labels:
                w.configure(text=self.t(key))
            self.tree.heading("cur", text=self.t("col_cur"))
            self.tree.heading("new", text=self.t("col_new"))
            self.tree.heading("folder", text=self.t("col_folder"))
            self.tree.heading("status", text=self.t("col_status"))
            if not self.state["root"]:
                self.path_lbl.configure(text=self.t("placeholder"))
            self.show()

        def toggle_lang(self):
            self.lang = "fa" if self.lang == "en" else "en"
            save_lang(self.lang)
            self.apply_lang()

        # ---------------------------------------------------------- actions
        def choose(self):
            d = filedialog.askdirectory(title=self.t("choose"))
            if d:
                self.state["root"] = d
                self.path_lbl.configure(text=d, fg=TEXT)
                self.scan()

        def scan(self):
            if not self.state["root"]:
                return
            self.root.update_idletasks()
            r, plan = build_plan(self.state["root"], self.first_only.get(), self.only_loose.get())
            self.state["plan"] = plan
            self.state["known"] = existing_artist_folders(r)
            self.show()

        def show(self):
            self.tree.delete(*self.tree.get_children())
            plan = self.state["plan"]
            for i, p in enumerate(plan):
                old = os.path.basename(p["src"])
                new = p["new_name"] if self.do_rename.get() else old
                self.tree.insert("", "end", iid=str(i),
                                 values=(old, new if new != old else "—", p["artist_folder"],
                                         self.t("st_" + p["status"])),
                                 tags=(p["status"],))
            for w in self.chips.winfo_children():
                w.destroy()
            tk.Label(self.chips, text=self.t("songs", n=len(plan)), bg=BG, fg=TEXT,
                     font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 16))
            c = Counter(p["status"] for p in plan)
            for st in STATUS_ORDER:
                if c[st]:
                    tk.Label(self.chips, text=f"●  {c[st]}  {self.t('st_' + st)}", bg=BG,
                             fg=STATUS_COLORS[st], font=("Segoe UI", 9)).pack(side="left", padx=(0, 14))

        def _row_item(self, iid):
            try:
                return self.state["plan"][int(iid)]
            except (ValueError, IndexError, TypeError):
                return None

        def on_double(self, event):
            iid = self.tree.identify_row(event.y)
            if iid:
                sel = self.tree.selection()
                self.edit_artist(list(sel) if iid in sel and len(sel) > 1 else [iid])

        def on_right(self, event):
            iid = self.tree.identify_row(event.y)
            item = self._row_item(iid) if iid else None
            if not item:
                return
            sel = list(self.tree.selection())
            if iid not in sel:
                self.tree.selection_set(iid)
                sel = [iid]
            self.menu.delete(0, "end")
            if len(sel) > 1:
                n = len(sel)
                self.menu.add_command(label=self.t("m_set_many").format(n=n),
                                      command=lambda: self.edit_artist(sel))
                self.menu.add_command(label=self.t("c_cur") + f" ({n})",
                                      command=lambda: self.copy_text("\n".join(
                                          os.path.basename(self._row_item(i)["src"]) for i in sel if self._row_item(i))))
                self.menu.add_separator()
                self.menu.add_command(label=self.t("m_skip_many").format(n=n),
                                      command=lambda: self.set_skip(sel, True))
                self.menu.add_command(label=self.t("m_unskip_many").format(n=n),
                                      command=lambda: self.set_skip(sel, False))
                self.menu.tk_popup(event.x_root, event.y_root)
                return
            self.menu.add_command(label=self.t("m_set"), command=lambda: self.edit_artist([iid]))
            self.menu.add_separator()
            for key, getter in (("c_cur", lambda it: os.path.basename(it["src"])),
                                ("c_new", lambda it: it["new_name"]),
                                ("c_folder", lambda it: it["artist_folder"]),
                                ("c_title", lambda it: it.get("title", ""))):
                self.menu.add_command(label=self.t(key),
                                      command=lambda g=getter: self.copy_text(g(item)))
            self.menu.add_separator()
            skip_key = "m_unskip" if item["status"] == "skip" else "m_skip"
            self.menu.add_command(label=self.t(skip_key), command=lambda: self.toggle_skip(iid))
            self.menu.tk_popup(event.x_root, event.y_root)

        def copy_text(self, text):
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(text)
                self.root.update()
            except Exception:
                pass

        def on_ctrl_c(self, _event=None):
            names = [os.path.basename(it["src"]) for it in
                     (self._row_item(i) for i in self.tree.selection()) if it]
            if names:
                self.copy_text("\n".join(names))
            return "break"

        def edit_menu(self, widget):
            """Right-click Cut/Copy/Paste on a text field (Ctrl+C / Ctrl+V already work)."""
            m = tk.Menu(self.root, tearoff=0, bg=SURF2, fg=TEXT, activebackground=ACCENT,
                        activeforeground="#ffffff", bd=0)

            def popup(e):
                m.delete(0, "end")
                for key, ev in (("e_cut", "<<Cut>>"), ("e_copy", "<<Copy>>"), ("e_paste", "<<Paste>>")):
                    m.add_command(label=self.t(key), command=lambda ev=ev: widget.event_generate(ev))
                widget.focus_set()
                m.tk_popup(e.x_root, e.y_root)
            widget.bind("<Button-3>", popup)

        def set_skip(self, iids, skip):
            for i in iids:
                it = self._row_item(i)
                if not it:
                    continue
                if skip and it["status"] != "skip":
                    it["prev_status"] = it["status"]
                    it["status"] = "skip"
                elif not skip and it["status"] == "skip":
                    it["status"] = it.get("prev_status", "new")
            self.show()

        def toggle_skip(self, iid):
            item = self._row_item(iid)
            if not item:
                return
            if item["status"] == "skip":
                item["status"] = item.get("prev_status", "new")
            else:
                item["prev_status"] = item["status"]
                item["status"] = "skip"
            self.show()

        def edit_artist(self, iids):
            if not isinstance(iids, (list, tuple)):
                iids = [iids]
            items = [it for it in (self._row_item(i) for i in iids) if it]
            if not items:
                return
            many = len(items) > 1
            item = items[0]
            known_names = sorted(set(self.state["known"].values()), key=str.lower)
            files = [it["src"] for it in items]
            dlg = tk.Toplevel(self.root)
            dlg.title(self.t("edit_t"))
            dlg.configure(bg=BG)
            dlg.transient(self.root)
            dlg.resizable(False, False)

            def field_label(text):
                tk.Label(dlg, text=text, bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(
                    anchor="w", padx=18, pady=(12, 3))

            def entry(var, readonly=False):
                e = tk.Entry(dlg, textvariable=var, width=58, relief="flat", bd=0,
                             bg=SURF2, fg=TEXT, insertbackground=TEXT, selectbackground=ACCENT,
                             selectforeground="#ffffff", readonlybackground=SURF2,
                             disabledforeground=TEXT, highlightthickness=1,
                             highlightbackground=BORDER, highlightcolor=ACCENT,
                             font=("Segoe UI", 10), state="readonly" if readonly else "normal")
                e.pack(padx=18, ipady=6)
                e._var = var            # keep the variable alive (tkinter frees it otherwise)
                self.edit_menu(e)
                return e

            if many:
                field_label(self.t("edit_many").format(n=len(items)))
            else:
                field_label(self.t("edit_file"))
                entry(tk.StringVar(value=os.path.basename(item["src"])), readonly=True)

            field_label(self.t("edit_p"))
            art_var = tk.StringVar(value="" if (many or item["artist_folder"] == UNSORTED)
                                   else item["artist_folder"])
            art_entry = entry(art_var)

            field_label(self.t("sugg"))
            lb = tk.Listbox(dlg, height=6, width=58, bg=SURF2, fg=TEXT, bd=0, relief="flat",
                            highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                            selectbackground=ACCENT, selectforeground="#ffffff",
                            activestyle="none", exportselection=False, font=("Segoe UI", 10))
            lb.pack(padx=18)

            def refresh(*_a):
                lb.delete(0, "end")
                for n in suggest_artists(files, art_var.get(), known_names, limit=8):
                    lb.insert("end", n)
            art_var.trace_add("write", refresh)
            refresh()

            def pick(_e=None):
                sel = lb.curselection()
                if sel:
                    art_var.set(lb.get(sel[0]))
                    art_entry.icursor("end")
                    art_entry.focus_set()
            lb.bind("<<ListboxSelect>>", pick)

            title_var = tk.StringVar(value="" if many else item.get("title", ""))
            if not many:
                field_label(self.t("edit_title"))
                entry(title_var)

            def swap():
                a, t = art_var.get(), title_var.get()
                art_var.set(t)
                title_var.set(a)
            result = {}

            def ok(_e=None):
                result["v"] = (art_var.get(), title_var.get())
                dlg.destroy()

            bf = tk.Frame(dlg, bg=BG)
            bf.pack(fill="x", padx=18, pady=(14, 16))
            self._btn(bf, "ok", ok, accent=True, register=False).pack(side="right")
            self._btn(bf, "cancel", dlg.destroy, register=False).pack(side="right", padx=8)
            if not many:
                self._btn(bf, "swap", swap, register=False).pack(side="left")
            dlg.bind("<Return>", ok)
            dlg.bind("<Escape>", lambda e: dlg.destroy())
            art_entry.focus_set()
            dlg.grab_set()
            self.root.wait_window(dlg)
            if result.get("v") and result["v"][0].strip():
                for it in items:
                    retarget(it, result["v"][0], self.state["known"], None if many else result["v"][1])
                self.show()

        def run(self):
            todo = [p for p in self.state["plan"] if p["status"] not in ("ok", "skip")
                    and (p["status"] != "rename" or self.do_rename.get())]
            if not todo:
                messagebox.showinfo(self.t("nothing"), self.t("nothing_t"))
                return
            if not messagebox.askyesno(self.t("confirm"), self.t("confirm_q", n=len(todo))):
                return

            def prog(i, n):
                self.bar["maximum"] = n
                self.bar["value"] = i
                self.root.update_idletasks()

            n = apply_plan(self.state["root"], self.state["plan"], self.make_m3u.get(), prog,
                           self.do_rename.get())
            self.bar["value"] = 0
            messagebox.showinfo(self.t("done"), self.t("done_t", n=n))
            self.scan()

        def undo(self):
            if not self.state["root"]:
                return
            n = undo_last(self.state["root"])
            if n is None:
                messagebox.showinfo("Undo", self.t("undo_none"))
            else:
                messagebox.showinfo("Undo", self.t("undo_done", n=n))
                self.scan()

        def loop(self):
            self.root.mainloop()

    App().loop()


if __name__ == "__main__":
    main()
