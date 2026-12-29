from __future__ import annotations

# Read lists of what was in each mailing of an APA (e.g. ANZAPA-Ortlieb-26.csv and SFPA-26.csv), and work out from them which
# mailing(s) a fanzine issue was in.  FE uses this to propose text for empty Mailing cells: see ProposeMailings() in
# FanzineIndexPageEdit.
#
# The files are the "APA listings" setting in FE's settings file.  Each is a CSV with one row per fanzine and at least these
# columns (in any order, and in upper or lower case; others are ignored):
#   title           The fanzine's title, ending in its issue number if it has one: "BONZER 1", "Doxa V4 No 1", "Spartacus no 53"
#   1st Editor      Also "Editor 2", "Editor 3" and "Editor 4", if there are any
#   apa             The name of the APA: one of the "apas" setting's
#   mailing         The number of the mailing
#   Mailing date    10/15/61, Sep-61, "Fall (August) 1937", or Excel's number for a date (17349).  May be blank.
# The issue number may instead be in columns of its own, as in the list of FAPA made from Robert Lichtman's:
#   Vol, No         The volume and number, in digits or Roman numerals
#   Issue #         The whole number
# Editors may be written "Warner, Harry, Jr." as well as "Harry Warner, Jr."
#
# An issue is taken to be the one listed if the title, the issue number and an editor's last name agree, and the mailing's
# date fits the issue's.  Anything doubtful is left out: it's better to propose nothing than something wrong.

import csv
import os
import re
from collections import Counter
from datetime import datetime, timedelta

from FanzineDateTime import MonthNameToInt
from FilenameParser import ApaSpellings
from HelpersPackage import RemoveAccents
from Log import Log


# The columns every file must have
gRequiredColumns=["title", "1st Editor", "apa", "mailing", "Mailing date"]

# A mailing may come this many months before an issue's date (issues are sometimes dated late) or after it
gMonthsBefore=4
gMonthsAfter=12
gMonthsAfterUnnumbered=6        # Without a number, next year's issue of an annual would fit as well


# One fanzine in one mailing
class ApaListing:
    def __init__(self, title: str, vol: str, lastNames: set[str], apa: str, mailing: str) -> None:
        self.Title=title            # As listed
        self.Vol=vol
        self.LastNames=lastNames
        self.Apa=apa
        self.Mailing=mailing


# Titles are compared ignoring case, accents, punctuation and a leading (or ", The") article
def TitleKey(title: str) -> str:
    s=RemoveAccents(title).lower().replace("&", " and ")
    s=re.sub(r"['’`]", "", s)
    s=re.sub(r"[^a-z0-9]+", " ", s).strip()
    return re.sub(r"^(?:the|an?) (?=.)|(?<=.) the$", "", s)


# Issue numbers are compared ignoring case and leading zeros, and however a double issue is written: "47/48", "47 & 48", "47-48"
# (A number in parentheses comes out of Excel negative: "(1)" -> "-1".)
def NumberKey(num: str) -> str:
    return re.sub(r"\s*[/&-]\s*", "-", num.strip()).lstrip("#-").lstrip("0").lower()


# A volume or number from a column of its own, in digits or Roman numerals.  "" if it's something else (they can be whimsical).
def SerialKey(num: str) -> str:
    num=num.replace(" ", "").upper()
    if re.fullmatch(r"\d+[A-Z]?", num):
        return NumberKey(num)
    if num == "" or not re.fullmatch(r"(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})", num):
        return ""
    values=[{"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}[c] for c in num]
    return str(sum(-v if v < after else v for v, after in zip(values, values[1:]+[0])))


# Split "Doxa V4 No 1" into its title, volume and number, all as keys.  (Volume and number are "" if there aren't any.)
def SplitTitle(title: str) -> tuple[str, str, str]:
    m=re.match(r"(.*?)[\s,]*(?:\bv(?:ol)?\.?\s*(\d+)[\s,]*)?(?:(?:#|(?<![a-z])no?\.?)\s*|(?<![a-z0-9.]))(\d+(?:\.\d+)?[a-z]?)$", title.strip(), flags=re.IGNORECASE)
    if m is None or TitleKey(m[1]) == "":
        return TitleKey(title), "", ""
    return TitleKey(m[1]), NumberKey(m[2] or ""), NumberKey(m[3])


# The last names of the people in a list of editors, lowercase: "Nicki Lynch / Guy H. Lillian III" -> {"lynch", "lillian"}
# The lists mark some names with symbols (e.g. "Joe Celko*"), which are dropped.
def LastNames(editors: str) -> set[str]:
    names: set[str]=set()
    for name in re.split(r"[/&,;\n]|<br>|\band\b", editors, flags=re.IGNORECASE):
        name=name.split("|")[-1]        # "fancyName|displayName"
        name=re.sub(r"\(.*?\)", " ", RemoveAccents(name).lower())
        words=[w for w in re.sub(r"[^a-z' -]", " ", name).split() if w not in ("jr", "sr", "ii", "iii", "iv")]
        if words and words[-1] not in ("various", "uncredited", "editors", "others", "al", "waitlisters"):
            names.add(words[-1])
    return names


# The last names in one of a list's editor columns, which may have a name last-name-first: "Warner, Harry, Jr."
def _ListedLastNames(editor: str) -> set[str]:
    m=re.match(r"([^\s,]+),\s*(?!(?:jr|sr|ii|iii|iv)\b)", editor.strip(), flags=re.IGNORECASE)
    return LastNames(m[1] if m is not None else editor)


# A listing's mailing date as a count of months, or None if it's blank or can't be understood
def _MailingMonth(date: str) -> int|None:
    date=date.strip()
    if re.fullmatch(r"\d{5}", date):       # Excel's count of days
        day=datetime(1899, 12, 30)+timedelta(days=int(date))
        return 12*day.year+day.month
    m=re.match(r"(\d+)/\d+/(\d\d|\d{4})$", date)
    if m is not None:
        month, year=int(m[1]), int(m[2])
    else:
        m=re.match(r"(.*\D)(\d\d|\d{4})$", date)
        if m is None:
            return None
        # There may be both a season and a month: "Fall (August) 1937".  Believe the month.
        words=[w for w in re.findall(r"[a-z]+", m[1].lower()) if MonthNameToInt(w) is not None]
        words.sort(key=lambda w: w[:3] in ("spr", "sum", "fal", "aut", "win"))
        if not words:
            return None
        month, year=MonthNameToInt(words[0]), int(m[2])
    if year < 100:
        year+=1900 if year > 30 else 2000
    return 12*year+month


# The first and last months an issue's date could mean, or None if there's no usable year
def _IssueMonths(month: str, year: str) -> tuple[int, int]|None:
    if not re.fullmatch(r"\d{4}", year.strip()):
        return None
    y=12*int(year)
    m=MonthNameToInt(month)
    if m is None or month.strip().lower().startswith("win"):        # (Winter may be either end of the year)
        return y+1, y+12
    return y+m, y+m


class ApaListings:
    def __init__(self, paths: list[str], apas: list[str]|None) -> None:
        self.Problems: list[str]=[]         # The files which couldn't be used: for each, its name, where it is and what's wrong
        self._listings: dict[tuple[str, str], list[ApaListing]]={}      # (title key, number key) -> what's listed under it
        self._mailingMonths: dict[str, dict[int, int]]={}               # APA -> mailing number -> its date in months
        spellings=ApaSpellings(apas)
        for path in paths:
            try:
                self._Read(path, spellings)
            except FileNotFoundError:
                self._AddProblem(path, "Can't find the file." if os.path.isdir(os.path.dirname(os.path.abspath(path))) else "Can't find the folder.")
            except PermissionError:
                self._AddProblem(path, "Can't open the file: Windows won't allow it. (Is it open in Excel?)")
            except OSError as e:
                self._AddProblem(path, f"Can't open the file: {e.strerror}.")
            except (UnicodeDecodeError, csv.Error):
                self._AddProblem(path, "Can't read the file: it isn't a CSV file in UTF-8. (In Excel, save it as 'CSV UTF-8 (Comma delimited)'.)")


    def _AddProblem(self, path: str, problem: str) -> None:
        folder, name=os.path.split(os.path.abspath(path))
        self.Problems.append(f"File: {name}\nLocation: {folder}\n{problem}")


    def _Read(self, path: str, spellings: dict[str, str]) -> None:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader=csv.DictReader(f, restval="")
            columns=list(reader.fieldnames or [])
            reader.fieldnames=[col.strip().lower() for col in columns]
            rows=list(reader)
        if not columns:
            self._AddProblem(path, "The file is empty.")
            return
        missing=[col for col in gRequiredColumns if col.lower() not in reader.fieldnames]
        if missing:
            def Quoted(cols: list[str]) -> str:
                return ", ".join(f'"{col}"' for col in cols)
            self._AddProblem(path, "".join(f'Can\'t find a column named "{col}".\n' for col in missing)+
                                   f"Columns needed: {Quoted(gRequiredColumns)}\n"
                                   f"Columns in the file's first line: {Quoted([col for col in columns if col.strip() != ''])}")
            return
        dates: dict[tuple[str, str], Counter]={}        # (APA, mailing) -> the dates its rows give (None if blank), and how often
        spoiled=0
        for row in rows:
            mailing=row["mailing"].strip()
            if NumberKey(mailing) == "":        # (SFPA's list has a mailing 0, for the fanzines which led up to the first one)
                continue
            if re.fullmatch(r"\d{5,}", mailing):        # Excel has turned something like "10/11" into a date
                spoiled+=1
                continue
            apa=spellings.get(row["apa"].strip().lower(), row["apa"].strip())
            lastNames=set().union(*(_ListedLastNames(row.get(col) or "") for col in ("1st editor", "editor 2", "editor 3", "editor 4")))
            title, vol, num=SplitTitle(row["title"])
            keys=[(title, vol, num)]
            # If the issue number is in columns of its own, the issue is listed under both its whole number and its volume and number
            whole=NumberKey(re.sub(rf"^{re.escape(apa)}\s+", "", row.get("issue #", "").strip(), flags=re.IGNORECASE))       # ("FAPA 57")
            vol, num=SerialKey(row.get("vol", "")), SerialKey(row.get("no", ""))
            if whole != "" or num != "":
                keys=[(TitleKey(row["title"]), v, n) for v, n in (("", whole), (vol, num)) if n != ""]
            for title, vol, num in keys:
                self._listings.setdefault((title, num), []).append(ApaListing(row["title"].strip(), vol, lastNames, apa, mailing))
            dates.setdefault((apa, mailing), Counter())[_MailingMonth(row["mailing date"])]+=1
        # A mailing's date is the one most of its rows give, so that a stray row can't mislead us: ANZAPA's list has a single
        # row of mailing 46 (1976) dated 1992, and the rest of them blank
        for (apa, mailing), counts in dates.items():
            month=counts.most_common(1)[0][0]
            if month is not None and mailing.isdigit():
                self._mailingMonths.setdefault(apa, {})[int(mailing)]=month
        for months in self._mailingMonths.values():
            self._DropMisdatedMailings(months)
        Log(f"ApaListings: read {len(rows)} rows from {path}"+(f"; ignored {spoiled} whose mailing number is an Excel date" if spoiled else ""))


    # Mailings come in order, so one whose date doesn't fit between its neighbours' is misdated (Lichtman has FAPA 104 in 1953,
    # between 103 and 105 in 1963).  Drop its date: _MonthOfMailing() will then estimate it.
    @staticmethod
    def _DropMisdatedMailings(months: dict[int, int]) -> None:
        order=sorted(months)
        misdated=[n for before, n, after in zip(order, order[1:], order[2:])
                  if months[before] <= months[after] and not months[before]-2 <= months[n] <= months[after]+2]
        for n in misdated:
            del months[n]


    # When was this mailing, in months?  If the list doesn't date it, estimate from the nearest mailings before and after
    # which are dated.  None if there's no telling.
    def _MonthOfMailing(self, apa: str, mailing: str) -> float|None:
        months=self._mailingMonths.get(apa, {})
        m=re.match(r"\d+", mailing)
        if m is None:
            return None
        n=int(m[0])
        if n in months:
            return months[n]
        before=max((x for x in months if x < n), default=None)
        after=min((x for x in months if x > n), default=None)
        if before is None or after is None:
            return None
        return months[before]+(months[after]-months[before])*(n-before)/(after-before)


    # Work out which mailing(s) an issue was in.  Returns the text for its Mailing cell ("FAPA 147 & ANZAPA 65") and the listed
    # titles it came from, or ("", "") if it isn't listed or there's any doubt.
    #   displayText         The issue's Display Text: "Apollo 14", "Apollo 14 March 1946", or some other title altogether
    #   seriesNames         The names of the fanzine series
    #   whole, vol, num     The issue's number, as far as the page gives it in columns of its own
    #   editors             The issue's editors, or the series' if it has none of its own
    def FindMailings(self, displayText: str, seriesNames: list[str], whole: str, vol: str, num: str, editors: str, month: str, year: str) -> tuple[str, str]:
        # The Display Text may have the issue's date at the end
        texts=[displayText]
        if year.strip() != "":
            texts.append(re.sub(rf"[\s,(]+(?:[a-z]+\.?\s+(?:\d+,\s*)?)?{re.escape(year.strip())}\)?$", "", displayText.strip(), flags=re.IGNORECASE))

        seriesKeys={TitleKey(name) for name in seriesNames}-{""}
        keys: set[tuple[str, str]]=set()
        volKeys: set[tuple[str, str]]=set()     # Those which count only if the volume agrees, too
        for text in texts:
            title, textVol, textNum=SplitTitle(text)
            number=NumberKey(whole) or NumberKey(num) or textNum
            vol=vol or textVol
            keys.add((title, number))
            # An issue which goes by one of the series' names may be listed under another of them
            if title in seriesKeys and number != "":
                keys|={(key, number) for key in seriesKeys}
        # An issue with both a whole number and a volume and number may be listed under the latter
        if NumberKey(whole) != "" and NumberKey(vol) != "" and NumberKey(num) not in ("", NumberKey(whole)):
            volKeys={(title, NumberKey(num)) for title, number in keys}-keys

        lastNames=LastNames(editors)
        issueMonths=_IssueMonths(month, year)
        found: dict[str, dict[str, str]]={}         # APA -> mailing -> title as listed
        for title, number in keys|volKeys:
            for listing in self._listings.get((title, number), []):
                if listing.LastNames.isdisjoint(lastNames):
                    continue
                if listing.Vol != "" and NumberKey(vol) != "" and listing.Vol != NumberKey(vol):
                    continue
                if (title, number) in volKeys and listing.Vol == "":
                    continue
                mailingMonth=self._MonthOfMailing(listing.Apa, listing.Mailing)
                if issueMonths is None or mailingMonth is None:
                    if number == "":        # With neither a number nor a date, the title alone isn't enough to go on
                        continue
                elif not issueMonths[0]-gMonthsBefore <= mailingMonth <= issueMonths[1]+(gMonthsAfter if number != "" else gMonthsAfterUnnumbered):
                    continue
                found.setdefault(listing.Apa, {})[listing.Mailing]=listing.Title

        # If more than one of an APA's mailings fits, there's no telling which is right
        sure=[(apa, *list(mailings.items())[0]) for apa, mailings in found.items() if len(mailings) == 1]
        return " & ".join(f"{apa} {mailing}" for apa, mailing, _ in sure), ", ".join(f"'{title}' in {apa} {mailing}" for apa, mailing, title in sure)
