# FilenameParser.py
#
# Decode as much as possible of a fanzine PDF's filename into the columns of a Fanzine Index Page row.
#
# The filenames follow a loose convention in which every part but the first is optional and each part comes in
# several formats:
#     <Series name> <issue> <editor(s)> <date> <apa mailing> <country> <scanning credit>
# e.g.  "XXV World S-F Convention Jacobs, Lee 1967-08 FAPA 120 US.pdf"
#       "Notes #7-Helm, Sam-1987-04_US_Corflu2026.pdf"
#
# The approach:
#   1. Clean up: strip the extension, queue markers ("HOLD -", " - Copy"), scanning credits ("_AS2", "Corflu2026"),
#      the country code, and normalize separators (underscores, glued "Name-1987-04", etc.)
#   2. Pull out the APA mailing and the date.  The date is the right-most date-like thing in the name.  Whatever follows
#      the date (other than the mailing, country and credit) goes to Notes.
#   3. What precedes the date is <series> <issue> <editors>.  The issue number is the divider; when there isn't one, fall
#      back on other clues: "[no number]", a " - " separator, a "Lname, Fname" editor, a glued "FirstLast" name,
#      or a name from the list of known fans.
# Anything that can't be placed confidently is reported in Flags so a person can check it.
#
# Run this file directly to decode a list of filenames into a tab-separated report:
#     python FilenameParser.py <file of filenames> [<file of known fan names, one per line>]

import os
import re
import sys
from dataclasses import dataclass, field


# The APAs to recognize are the "apas" setting in FE's settings file, passed in as apas=.  An entry may give other
# spellings after the APA's name, separated by "|" (as FanacAnalyzer's Known APAs setting does): "APA45|APA-45" means a
# mailing spelled either way (in any case) belongs to the APA written "APA45" -- the first spelling is the one written.
# Returns every spelling, lowercased, and the name it stands for.
def ApaSpellings(apas: list[str]|None) -> dict[str, str]:
    spellings: dict[str, str]={}
    for entry in apas or []:
        names=[x.strip() for x in entry.split("|") if x.strip() != ""]
        for name in names:
            spellings.setdefault(name.lower(), names[0])
    return spellings


# A regex alternation matching any of the spellings (longest first, so "APA-L" is tried before a shorter name)
def ApaAlternation(spellings: dict[str, str]) -> str:
    return "|".join(re.escape(s) for s in sorted(spellings, key=len, reverse=True))

# Two-letter country codes recognized at the end of a filename.  The common four are also accepted in mixed case ("Us", "Au").
gCountries: set[str]={"US", "UK", "CA", "AU", "NZ", "SE", "DE", "SA", "IT", "FR", "NL", "IE", "JP", "DK", "FI", "ES"}
gCountriesAnyCase: set[str]={"US", "UK", "CA", "AU"}
gCountryNames: dict[str, str]={"italy": "IT", "usa": "US", "canada": "CA", "australia": "AU", "england": "UK", "sweden": "SE", "germany": "DE"}

# Scanning-credit and source tags tacked onto the end of filenames (case-sensitive)
gCreditPat=r"AS2?|GF|GP|SH|PM|JG|Seattle|Corflu ?\d{4}|SchallesColl|DaveGalvin|RichardMeli\w*|from[A-Z]\w*"

# Markers at the front of a filename which flag it for special handling in the queue
gPrefixFlags: list[tuple[str, str]]=[
    (r"HOLD\s*-?\s*", "hold"),
    (r"DO NOT USE\s+", "do not use"),
    (r"separate MAYBE\s+", "separate maybe"),
    (r"break apart\s*-?\s*", "break apart"),
    (r"insert\s*-\s*", "insert"),
    (r"fix\s+", "fix"),
    (r"pt\d+\s*-\s*", "part"),
]

# Words which, when they are all there is between the issue number and the date, are part of the title rather than an editor
gNotEditorWords: set[str]={"supplement", "trailer", "special", "flyer", "announcement", "program", "index", "annish", "extra", "maybe"}

gMonthNames: list[str]=["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
gSeasons: dict[str, str]={"sp": "Spring", "su": "Summer", "fa": "Fall", "wi": "Winter", "spring": "Spring", "summer": "Summer",
                          "fall": "Fall", "autumn": "Fall", "winter": "Winter",
                          "spr": "Spring", "sum": "Summer", "fal": "Fall", "aut": "Fall", "win": "Winter"}

_year=r"(?:1[89]|20)[\dx#]{2}"      # Allows 196x, 19xx and 196#
_monthName=r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
_season=r"(?i:Spring|Summer|Fall|Autumn|Winter|Spr|Sum|Fal|Aut|Win|Sp|Su|Fa|Wi)"      # Any case: "1980-Wi", "1980-win", "1980-WINTER"
gDatePats: list[re.Pattern]=[
    # 1987, 1987-11, 1987-11-04, 1961-63 (a range), 19xx-xx, 1966c, 1998-03a
    re.compile(rf"(?<![\w'])(?P<y>{_year})(?:-(?P<m>\d\d?|xx)(?:-(?P<d>\d\d?|xx))?)?(?P<sfx>[ac])?(?!\w)"),
    # 196502
    re.compile(r"(?<![\w'])(?P<y>(?:1[89]|20)\d\d)(?P<m>0[1-9]|1[0-2])(?!\w)"),
    # 1979-Wi, 1987-Fall
    re.compile(rf"(?<![\w'])(?P<y>{_year})-(?P<s>{_season})(?![A-Za-z])"),
    # Winter 1980, wi 1980 (and, after _Normalize, Wi-1980 and Winter1980); Winter 1980-81, Winter 1980-1981
    re.compile(rf"(?<!\w)(?P<s>{_season})\.?,?\s+(?P<y>{_year})(?:-(?P<y2>\d\d|\d{{4}}))?(?!\w)"),
    # 1981 Jan
    re.compile(rf"(?<![\w'])(?P<y>{_year})\s+(?P<mn>{_monthName})(?![a-z])"),
    # November 1990, Dec 26, 1953
    re.compile(rf"(?<!\w)(?P<mn>{_monthName})\s+(?:(?P<d>\d\d?),?\s+)?(?P<y>(?:1[89]|20)\d\d)(?!\w)"),
]

# One unit of an issue designation.  Several may follow each other ("2 v1n1", "#55 V10.1")
_issueUnit=(r"(?P<nonum>\[no number\]|no-number|no number)"
            r"|(?P<vn>[vV](?:ol)?\.?\s?(?P<v>\d+)(?:\s?(?:[nN](?:o\.?)?|\.|#)\s?(?P<n>\d+))?)"     # v6n7, v.2 no.1, V10.1, V2
            r"|(?P<pp>pgs?\.?\s?(?P<pages>\d+(?:-\d+)?))"                                           # pgs. 25-30
            r"|(?P<w>(?:#|[Nn]o\.\s?)?\d+(?:\.\d+)?[a-z]?\+?(?:-\d+)?)")                           # 17, #16, 17.5, 12+, 11-14, no. 2
gIssuePat=re.compile(rf"(?<![\w#.'$%-])(?:{_issueUnit})(?![\w%.$+')-])")


@dataclass
class ParsedFilename:
    Filename: str=""
    DisplayText: str=""
    Series: str=""
    Issue: str=""       # The issue designation as written in the filename
    Whole: str=""
    Vol: str=""
    Num: str=""
    Month: str=""
    Day: str=""
    Year: str=""
    Editors: list[str]=field(default_factory=list)
    Mailing: str=""
    Country: str=""
    Notes: list[str]=field(default_factory=list)
    Credits: list[str]=field(default_factory=list)   # Scanning credits/source tags (e.g., "AS2", "Corflu 2026")
    Flags: list[str]=field(default_factory=list)     # Queue markers and things a person should check

    # The Editor column's value: multiple editors are separated by " / "
    @property
    def Editor(self) -> str:
        return " / ".join(self.Editors)


class KnownNames:
    # A list of fans' names (e.g., from Fancyclopedia) used to find editors the other heuristics miss.
    # It may be layered over a base list (e.g., a page's own editors over Fancyclopedia's names); its own names come first.
    def __init__(self, names: list[str]|None=None, base: "KnownNames|None"=None) -> None:
        self.Base=base
        self.ByLastName: dict[str, list[list[str]]]={}      # lowercase last name -> list of names, each a list of words
        self.FirstCount: dict[str, int]={}                  # lowercase word -> number of names with it as the first name
        self.LastCount: dict[str, int]={}                   # lowercase word -> number of names with it as the last name
        self.Forms: dict[tuple[str, ...], list[list[str]]]={}   # name key (see _Key) -> the ways the table writes that name
        self.WordIndex: dict[str, set[tuple[str, ...]]]={}       # lowercase word -> keys of the names it appears in
        for name in names or []:
            name=re.sub(r"\s*\([^()]*\)$", "", name.strip())     # Drop Fancyclopedia's disambiguators: "Mike Wallis (CA)"
            words=name.split()
            if len(words) > 1:
                key=self._Key(words)
                if words not in self.Forms.setdefault(key, []):
                    self.Forms[key].append(words)
                for w in words:
                    self.WordIndex.setdefault(w.lower(), set()).add(key)
            if len(words) > 1 and words not in self.ByLastName.get(words[-1].lower(), []):
                self.ByLastName.setdefault(words[-1].lower(), []).append(words)
                self.FirstCount[words[0].lower()]=self.FirstCount.get(words[0].lower(), 0)+1
                self.LastCount[words[-1].lower()]=self.LastCount.get(words[-1].lower(), 0)+1

    @staticmethod
    def Load(path: str) -> "KnownNames":
        with open(path, encoding="utf-8") as f:
            return KnownNames([x for x in f if x.strip() and not x.startswith(("#", "("))])

    # A name's identity: "Fname MI Lname" is the same name as "Fname Lname" when the middle is one or two initials ("D", "D.", "A. E.")
    @staticmethod
    def _Key(words: list[str]) -> tuple[str, ...]:
        low=[w.lower() for w in words]
        if 3 <= len(low) <= 4 and all(re.fullmatch(r"[a-z]\.?", w) for w in low[1:-1]):
            return (low[0], low[-1])
        return tuple(low)

    # Is this list of words a known fan's name?
    def IsKnown(self, words: list[str]) -> bool:
        return len(words) > 1 and (self._Key(words) in self.Forms or (self.Base is not None and self.Base.IsKnown(words)))

    # Is this word the last name of a known fan?
    def HasLastName(self, word: str) -> bool:
        return bool(self.ByLastName.get(word.lower())) or (self.Base is not None and self.Base.HasLastName(word))

    # How many names have this word as their (first, last) name?
    def _Counts(self, word: str) -> tuple[int, int]:
        first, last=self.Base._Counts(word) if self.Base is not None else (0, 0)
        return first+self.FirstCount.get(word, 0), last+self.LastCount.get(word, 0)

    # If a list of words ends with a known "First Last" name, return the index where the name starts, else None
    def FindTrailingName(self, words: list[str], startAt: int) -> int|None:
        low=[w.strip("(),").lower() for w in words]
        for name in sorted(self.ByLastName.get(low[-1], []), key=len, reverse=True):
            n=len(name)
            if len(low)-n >= startAt and low[-n:] == [w.lower() for w in name]:
                return len(low)-n
        return self.Base.FindTrailingName(words, startAt) if self.Base is not None else None

    # Is a two-word name written last-name-first without the comma ("Ellington Dick")?
    # Yes if the reversed name is a known fan's, or if the first word is more typical as a last name and the second as a first name.
    def IsReversed(self, words: list[str]) -> bool:
        if len(words) != 2 or self.IsKnown(words):
            return False
        if self.IsKnown(words[::-1]):
            return True
        (aFirst, aLast), (bFirst, bLast)=self._Counts(words[0].lower()), self._Counts(words[1].lower())
        return aLast > aFirst and bFirst > bLast

    # If a single word appears in only one name in the table, return that name (its fullest form: "Arthur D. Hlavaty")
    # A word this table has decides it; only a word it lacks is looked up in the base.
    def Expand(self, word: str) -> str|None:
        keys=self.WordIndex.get(word.lower(), set())
        if len(keys) == 1:
            return " ".join(max(self.Forms[next(iter(keys))], key=len))
        if len(keys) == 0 and self.Base is not None:
            return self.Base.Expand(word)
        return None


# pageEditors: the editors named at the top of the page the file is being added to.  They're checked before knownNames.
def ParseFilename(filename: str, apas: list[str]|None=None, knownNames: KnownNames|None=None, pageEditors: list[str]|None=None) -> ParsedFilename:
    if pageEditors:
        knownNames=KnownNames(pageEditors, base=knownNames)
    pf=ParsedFilename(Filename=filename)
    s=filename.strip()

    # Extension(s): ".pdf", ".pdf.pdf", and the occasional "UKpdf.pdf"
    while re.search(r"\.pdf$", s, flags=re.IGNORECASE):
        s=s[:-4].rstrip()
    s=re.sub(r"(?<=[A-Za-z])pdf$", "", s)

    # Queue markers at the front
    s=s.lstrip(" _-")
    for pat, flag in gPrefixFlags:
        m=re.match(pat, s, flags=re.IGNORECASE)
        if m:
            pf.Flags.append(flag)
            s=s[m.end():].lstrip(" _-")

    # Queue markers and remarks at the end
    while True:
        if m:=re.search(r"\s*-\s*Copy$", s):
            pf.Flags.append("copy")
        elif m:=re.search(r"(?<=[A-Za-z])0001$", s):
            pf.Flags.append("second scan")
        elif m:=re.search(r"[-_ ]?AS2$", s):
            pf.Credits.insert(0, "AS2")
        elif m:=re.search(r"\s*\(([^()]*)\)$", s):
            inner=m.group(1).strip()
            if inner.lower() in gCountryNames:
                pf.Country=gCountryNames[inner.lower()]
            elif re.fullmatch(r"[A-Z]+", inner):   # An all-caps acronym is part of the title, e.g. "(SFLAGGSA)"
                break
            else:
                pf.Notes.insert(0, inner)
        else:
            break
        s=s[:m.start()].rstrip()

    s=_Normalize(s)

    # Credits and country, peeled off the end in whatever order they come
    while True:
        if (m:=re.search(rf"(?:^|\s)({gCreditPat})$", s)) and m.start() > 0:
            pf.Credits.insert(0, m.group(1))
        elif (m:=re.search(r"(?:^|\s)([A-Za-z]{2})$", s)) and m.start() > 0 and pf.Country == "" and _IsCountry(m.group(1)):
            pf.Country=m.group(1).upper()
        else:
            break
        s=s[:m.start()].rstrip(" |-")

    if m:=re.search(r"\s*\bundated\b", s, flags=re.IGNORECASE):
        pf.Notes.append("undated")
        s=(s[:m.start()]+s[m.end():]).strip()

    # Numbered APA mailings can be anywhere after the series name.  (Unnumbered ones are only believed after the date.)
    canonical=ApaSpellings(apas)
    apaPat=_ApaPattern(canonical)
    mailings: list[str]=[]
    for m in reversed(list(apaPat.finditer(s))):
        if s[:m.start()].strip(" |") == "" or m.group("num") is None or m.group("num").lower() == "xx":
            continue
        mailings.insert(0, _FormatMailing(m, canonical))
        s=(s[:m.start()].rstrip()+" "+s[m.end():].lstrip()).strip()

    # The date
    head, tail=s, ""
    if dm:=_FindDate(s):
        _StoreDate(pf, dm)
        head, tail=s[:dm.start()], s[dm.end():]
    elif m:=re.match(r"((?:1[89]|20)\d\d) ", s):
        pf.Year=m.group(1)      # A leading year ("2001 Aurealis Awards Ceremony booklet") is part of the title, but is also the year

    # The tail: anything after the date
    tailEditors=""
    for m in reversed(list(apaPat.finditer(tail))):
        mailings.insert(0, _FormatMailing(m, canonical))
        tail=tail[:m.start()]+" "+tail[m.end():]
    tail=re.sub(r"\s+", " ", tail).strip(" |,")
    if tail:
        if _CommaNameStart(tail) == 0:
            tailEditors=tail        # e.g. "In Fealty to Mervyn Binns 65th birthday 1999 Wright, Bill"
        else:
            pf.Notes.append(tail)
    pf.Mailing=" & ".join(mailings)

    # The head: <series> <issue> <editors>
    series, editorText=_SplitHead(pf, head.strip(" |"), None if tailEditors else knownNames)
    if editorText == "" and tailEditors:
        editorText=tailEditors
    elif tailEditors:
        pf.Notes.append(tailEditors)

    series=series.strip(" |,-–")
    if mailings:
        series=re.sub(r"\s+(?:for|in)$", "", series)    # "Egoboo for You for SAPS 28"
    pf.Series=series
    pf.DisplayText=(series+" "+pf.Issue).strip()

    pf.Editors=_NormalizeEditors(pf, editorText, knownNames)
    if knownNames is not None:
        for i, ed in enumerate(pf.Editors):
            if " " not in ed and (full:=knownNames.Expand(ed)):
                pf.Editors[i]=full
                pf.Flags.append(f"expanded {ed}")

    if pf.Issue == "":
        pf.Flags.append("no issue")
    if len(pf.Editors) == 0:
        pf.Flags.append("no editor")
    if pf.Year == "":
        pf.Flags.append("no year")
    return pf


def _Normalize(s: str) -> str:
    s=s.replace("_", " ")
    s=re.sub(r"(\d{4}) -(\d\d)", r"\1-\2", s)                                          # "1986 -03-15"
    s=re.sub(r"\s+[-–]\s+", " | ", s)                                                  # A spaced hyphen is a field separator
    s=re.sub(r"(?<=[A-Za-z])#", " #", s)                                               # "Sapstick#2"
    s=re.sub(r"\bc((?:1[89]|20)\d\d)\b", r"\g<1>c", s)                                  # "c1974" -> "1974c" (circa)
    s=re.sub(r"(?<=[A-Za-z])-(?=(?:1[89]|20)\d\d(?!\d))", " ", s)                       # "McGuff-1993-06"
    s=re.sub(r"(?<=[A-Za-z.])(?=(?:1[89]|20)\d\d(?:-|\b))", " ", s)                     # "Thorne1965-06", "George1969", "S.1977"
    s=re.sub(r"\b((?:1[89]|20)\d\d)(?=[A-Z])", r"\1 ", s)                              # "1973Corflu"
    s=re.sub(rf"(?<=\d)-(?=[A-Za-z])(?!{_season}\b|shot)", " ", s)                      # "#7-Helm", "1988-06-FAPA205" (but not "1979-Wi", "1-shot")
    s=re.sub(r"-(?=[A-Z][a-z]{2,}[A-Z][a-z]{3,})", " ", s)                              # "ABV-VickiRosenweig"
    s=re.sub(r"(?<=\w)-(?=(?:US|UK|CA|AU)\b)", " ", s)                                 # "Huttcon90-AU"
    s=re.sub(r"^([A-Za-z]*[a-z])(\d+)\b", r"\1 \2", s)                                 # "BCSFAzine433"
    s=re.sub(r"\s+", " ", s).strip()
    return re.sub(rf"-\s*(?=(?:{gCreditPat})$)", " ", s)                               # "UK-Corflu 2026", "Floyd-Seattle"


def _IsCountry(s: str) -> bool:
    return s in gCountries or s.upper() in gCountriesAnyCase


def _ApaPattern(spellings: dict[str, str]) -> re.Pattern:
    alts=ApaAlternation(spellings) or "(?!)"        # (With no APAs, a pattern that never matches)
    return re.compile(rf"(?<![\w'-])(?P<apa>{alts})(?![A-Za-z])\s*#?\s*(?P<num>\d+|xx)?(?:\s?(?P<pm>pm|sup))?(?![\w])", flags=re.IGNORECASE)


def _FormatMailing(m: re.Match, canonical: dict[str, str]) -> str:
    # Matches FE's Mailing column format: "FAPA 120", "OMPA 40 postmailing"
    out=canonical.get(m.group("apa").lower(), m.group("apa"))
    if m.group("num") and m.group("num").lower() != "xx":
        out+=" "+m.group("num")
    if m.group("pm") and m.group("pm").lower() == "pm":
        out+=" postmailing"
    return out


def _FindDate(s: str) -> re.Match|None:
    # The date is the right-most date-like thing which isn't at the very start (that would be part of the title)
    best: re.Match|None=None
    for pat in gDatePats:
        for m in pat.finditer(s):
            if s[:m.start()].strip(" |") == "":
                continue
            if m.groupdict().get("y2") and _WinterSpanYear(m.groupdict()) is None:
                continue        # A season before any other range ("Winter 1980-83", "Fall 1980-81") isn't a date: just the range is
            if best is None or m.end() > best.end() or (m.end() == best.end() and m.start() < best.start()):
                best=m
    return best


# A winter spanning a one-year range -- "Winter 1980-81", "Winter 1980-1981", "Winter 1999-00" -- is the winter at the start of
# the second year (as FanzineDate reads it): return that year.  None for any other season or range.
def _WinterSpanYear(g: dict) -> int|None:
    if gSeasons[g["s"].lower()] != "Winter" or not g["y"].isdigit():
        return None
    y2=int(g["y2"]) if len(g["y2"]) == 4 else int(g["y"][:2])*100+int(g["y2"])
    if y2 < int(g["y"]):
        y2+=100         # "Winter 1999-00"
    return y2 if y2 == int(g["y"])+1 else None


def _StoreDate(pf: ParsedFilename, m: re.Match) -> None:
    g=m.groupdict()
    year=g["y"]
    if not year.isdigit():
        pf.Notes.append(f"date {m.group(0)}")      # 196x, 19xx-xx
        return
    pf.Year=year

    if g.get("m") and g["m"].isdigit():
        mon=int(g["m"])
        if 1 <= mon <= 12:
            pf.Month=gMonthNames[mon-1]
        elif len(g["m"]) == 2:
            pf.Notes.append(f"{year}-{g['m']}")     # A range of years: "1961-63"
    elif g.get("s"):
        pf.Month=gSeasons[g["s"].lower()]
        if g.get("y2"):
            pf.Year=str(_WinterSpanYear(g))     # (_FindDate accepts a season with a range only when this is a year)
    elif g.get("mn"):
        pf.Month=next(x for x in gMonthNames if x.lower().startswith(g["mn"][:3].lower()))

    if g.get("d") and g["d"].isdigit() and 1 <= int(g["d"]) <= 31:
        pf.Day=str(int(g["d"]))
    if g.get("sfx") == "c":
        pf.Notes.append("circa")


def _SplitHead(pf: ParsedFilename, head: str, knownNames: KnownNames|None) -> tuple[str, str]:
    # Split "<series> <issue> <editors>" into series and editor text, storing the issue in pf
    bar=head.find("|")

    # The issue number is the best divider
    for m in gIssuePat.finditer(head):
        if head[:m.start()].strip() == "":
            continue
        if bar >= 0 and m.start() > bar:
            break
        if m.group("w") and re.fullmatch(r"(?:1[89]|20)\d\d", m.group("w")):     # A year in the title: "Flushing in 1980 flyer"
            continue
        end=m.end()
        _StoreIssue(pf, m)
        while m2:=gIssuePat.match(head, end+1 if head[end:end+1] == " " else end):     # "2 v1n1", "#55 V10.1"
            _StoreIssue(pf, m2)
            end=m2.end()
        pf.Issue=re.sub(r"(?<!\S)(?:#|[Nn]o\.\s?)", "", head[m.start():end]).strip()    # "#13" is issue 13
        if m.group("nonum"):
            pf.Issue=""
        rest=head[end:].strip(" ,")
        return head[:m.start()], _EditorPart(pf, rest)

    # A " - " separator
    if bar > 0:
        return head[:bar], _EditorPart(pf, head[bar+1:])

    # A "Lname, Fname" editor
    if (i:=_CommaNameStart(head)) is not None and i > 0:
        if knownNames is not None:
            # A multi-word last name may have been cut short: "Singing the Marseillaise Nielsen Hayden, Patrick"
            last, first=head[i:].split("&")[0].split(",", 1)
            words=head[:i].split()
            if words and knownNames.IsKnown(first.split()+words[-1:]+last.split()):
                i=head.rindex(words[-1], 0, i)
        return head[:i], _EditorPart(pf, head[i:])

    # A glued "FirstLast" name, e.g. "Moving Tales JaniceMorningstar"
    if (m:=re.search(r"(?<=\s)(?!Mac)[A-Z][a-z]{2,}[A-Z][a-z]{3,}\b", head)):
        return head[:m.start()], head[m.start():]

    # "SMOFville Hills et al", "Star Wars Roots (Gilliland)"
    if (m:=re.search(r"\s(\S+ et al|\([A-Z][a-z][\w .]*\))$", head)):
        return head[:m.start()], m.group(1)

    # A known fan's name at the end: "Dark Worlds Squink Blog (probably Wally Weber)", "Pecon flyer Blyly"
    words=head.split()
    if knownNames is not None and len(words) > 1:
        pf.Flags.append("editor guessed")
        if (i:=knownNames.FindTrailingName(words, 1)) is not None:
            if i > 1 and words[i-1].startswith("(") and ")" not in words[i-1]:
                i-=1        # Keep "(probably Wally Weber)" together
            return " ".join(words[:i]), " ".join(words[i:])
        if len(words[-1]) >= 5 and words[-1][0].isupper() and knownNames.HasLastName(words[-1]):
            i=len(words)-3 if len(words) > 3 and words[-2] == "&" else len(words)-1     # "Platcha & Schultz"
            return " ".join(words[:i]), " ".join(words[i:])
        pf.Flags.remove("editor guessed")

    return head, ""


def _StoreIssue(pf: ParsedFilename, m: re.Match) -> None:
    if m.group("vn"):
        pf.Vol=m.group("v")
        pf.Num=m.group("n") or ""
    elif m.group("pp"):
        pf.Notes.append(f"pp. {m.group('pages')}")
    elif m.group("w"):
        w=re.sub(r"^(?:#|[Nn]o\.\s?)", "", m.group("w"))
        if pf.Whole == "":
            pf.Whole=w
        else:
            pf.Notes.append(m.group("w"))


def _EditorPart(pf: ParsedFilename, rest: str) -> str:
    # What follows the issue is normally the editors, but may have a " - " separated remark or be a title word
    rest=re.sub(r"\[no number\]|no-number", "", rest).strip(" |,")
    while m:=re.search(r"\(([^()]*)\)", rest):                     # "(aka Blue Reprint Plus!) Warren, Anne"
        pf.Notes.append(m.group(1))
        rest=(rest[:m.start()]+" "+rest[m.end():]).strip()
    if "|" in rest:
        rest, remark=rest.split("|", 1)
        pf.Notes.append(remark.strip(" |"))
        rest=rest.strip()
    if rest and all(w.lower() in gNotEditorWords or w[0].islower() for w in rest.split()):
        pf.Notes.append(rest)
        return ""
    return rest


def _CommaNameStart(s: str) -> int|None:
    # Find where a run of "Lname, Fname [& Lname, Fname]" editors begins.  Returns the index or None.
    # Each &-separated piece may have only one comma (two for "Goldstone, Jr., Louis"); a ", and" list is OK too.
    for m in re.finditer(r"(?<!\S)[A-Z][\w'.\-]*,\s?[A-Z]", s):
        rest=s[m.start():]
        if re.search(r",\s*and\s", rest):
            return m.start()
        if all(len(p.split(",")) == 2 or re.search(r",\s*(?:Jr|Sr|II|III|IV)\.?,", p) for p in re.split(r"\s*&\s*", rest) if "," in p):
            return m.start()
    return None


def _NormalizeEditors(pf: ParsedFilename, text: str, knownNames: KnownNames|None) -> list[str]:
    text=text.strip(" ,|-")
    if text == "":
        return []
    text=re.sub(r"[()\[\]]", "", text)
    for word in ("maybe", "probably", "et al"):           # "Wetzel, George maybe", "Lupoff, Dick et al"
        if re.search(rf"\b{word}\b", text):
            pf.Notes.append(word)
            text=re.sub(rf"\s*\b{word}\b\.?", "", text).strip()
    text=re.sub(r",(?=\S)", ", ", text)                                     # "Howard,RobertI." -> "Howard, RobertI."
    text=re.sub(r"(?<=[a-z])(?=[A-Z]\.)", " ", text)                        # "RobertI." -> "Robert I."
    text=re.sub(r"(?<![A-Za-z])(?!Mac)([A-Z][a-z]{2,})(?=[A-Z][a-z]{2,})", r"\1 ", text)   # "EdwinaHarvey" -> "Edwina Harvey"

    if re.search(r",\s*and\s", text):
        pieces=re.split(r",\s*(?:and\s+)?|\s*&\s*", text)                    # "Ellern, Ellern, and Klassen"
    else:
        pieces=re.split(r"\s*&\s*|\s+and\s+", text)

    names: list[str]=[]
    for p in pieces:
        p=p.strip(" ,")
        if p == "" or re.fullmatch(r"x+", p, flags=re.IGNORECASE):
            continue
        if "," not in p:
            p=re.sub(r"^([A-Z][a-z]{2,})\.\s+(?=[A-Z][a-z])", r"\1, ", p)    # A typo'd "Rowe. Dave"
        parts=[x.strip() for x in p.split(",")]
        if len(parts) == 2 and parts[1]:
            lastWords=parts[0].split()
            if len(lastWords) > 1 and knownNames is not None and not knownNames.IsKnown(parts[1].split()+lastWords):
                # Words before a known name's last name are a title: "Suburban Harvest Blish, Virginia"
                for j in range(1, len(lastWords)):
                    if knownNames.IsKnown(parts[1].split()+lastWords[j:]):
                        pf.Notes.append(" ".join(lastWords[:j]))
                        parts[0]=" ".join(lastWords[j:])
                        break
            if len(parts[0].split()) > 2:
                pf.Flags.append("check editor")
            p=f"{parts[1]} {parts[0]}"                                       # "Lname, Fname"
        elif len(parts) == 3 and re.fullmatch(r"(?:Jr|Sr|II|III|IV)\.?", parts[1]):
            p=f"{parts[2]} {parts[0]}, {parts[1]}"                           # "Goldstone, Jr., Louis"
        elif len(parts) == 1 and knownNames is not None and knownNames.IsReversed(p.split()):
            pf.Flags.append(f"reversed {p}")
            p=" ".join(p.split()[::-1])                                     # "Ellington Dick" -> "Dick Ellington"
        names.append(p)

    # "J. and J. Ryan": a bare initial shares the last editor's surname
    if len(names) > 1 and len(names[-1].split()) > 1:
        surname=names[-1].split()[-1]
        names=[n+" "+surname if re.fullmatch(r"(?:[A-Z]\.\s?)+", n) else n for n in names]
    # "Stocks, Del & Don": a bare first name shares the first editor's surname
    if len(names) > 1 and text.count(",") == 1 and "," in pieces[0] and len(names[0].split()) > 1:
        surname=names[0].split()[-1]
        names=[names[0]]+[n+" "+surname if len(n.split()) == 1 else n for n in names[1:]]
    return names


#==================================================================================
# Run over a list of filenames and write a tab-separated report next to it
def main(argv: list[str]) -> None:
    if len(argv) < 2:
        print("Usage: python FilenameParser.py <file of filenames> [<file of known fan names>]")
        return
    knownNames=KnownNames.Load(argv[2]) if len(argv) > 2 else None
    from Settings import Settings
    Settings().Load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "FanzinesEditor settings.txt"))
    apas=Settings().Get("apas")      # FE's list of APAs

    with open(argv[1], encoding="utf-8") as f:
        filenames=[x.strip() for x in f if x.strip().lower().endswith(".pdf")]

    outpath=os.path.splitext(argv[1])[0]+" -- decoded.txt"
    cols=["Filename", "Display Text", "Series", "Issue", "Whole", "Vol", "Num", "Month", "Day", "Year", "Editor", "Mailing", "Country", "Notes", "Credits", "Flags"]
    counts: dict[str, int]={}
    with open(outpath, "w", encoding="utf-8") as f:
        f.write("\t".join(cols)+"\n")
        for fn in filenames:
            pf=ParseFilename(fn, apas=apas, knownNames=knownNames)
            row=[pf.Filename, pf.DisplayText, pf.Series, pf.Issue, pf.Whole, pf.Vol, pf.Num, pf.Month, pf.Day, pf.Year,
                 pf.Editor, pf.Mailing, pf.Country, "; ".join(pf.Notes), "; ".join(pf.Credits), "; ".join(pf.Flags)]
            f.write("\t".join(row)+"\n")
            for name, val in zip(cols, row):
                if val:
                    counts[name]=counts.get(name, 0)+1

    print(f"{len(filenames)} filenames decoded into {outpath}")
    for name in cols[2:]:
        print(f"  {name:12} {counts.get(name, 0)}")


if __name__ == "__main__":
    main(sys.argv)
