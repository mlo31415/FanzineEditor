from __future__ import annotations

import os
import posixpath
import wx
import wx.grid
import re
import shutil
import webbrowser
from datetime import datetime
from math import floor, ceil
import tempfile
import time
from collections.abc import Callable
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup
import bs4
import pyperclip

from FTPLog import FTPLog
from GenGUIClass import FanzineIndexPageEditGen
from ClassicFanzinesLine import ClassicFanzinesLine, ClassicFanzinesDate
from DeltaTracker import DeltaTracker
from FanzineNames import FanzineNames
from FanzineDateTime import FanzineDate, InterpretRelativeWords
from FanzineIndexPageTableRow import FanzineIndexPageTableRow
from FanzineIndexPageOrdering import AnalyzeOrdering as AnalyzeFIPOrdering, ParseMessyNumber
from MasterTags import MasterTags, SplitTags
from FilenameParser import ParseFilename, KnownNames, ApaSpellings, ApaAlternation
from ApaListings import ApaListings
from EditTagsDialog import EditTagsDialog

from FTP import FTP

from WxDataGrid import DataGrid, Color, GridDataSource, ColDefinition, ColDefinitionsList, IsEditable
from WxHelpers import OnCloseHandling3, ProcessChar, GuardReentry, SetWindowIcon, RestoreWindowPlacement
from WxHelpers import ModalDialogManager, ProgressMessage2
from HelpersPackage import IsInt, Int0, Int, ZeroIfNone, RemoveTopLevelHTMLTags, RegularizeBRTags, Pluralize, PyiResourcePath
from HelpersPackage import SortMessyNumber, SortTitle, SortPersonsName
from HelpersPackage import  FindLinkInString, FindIndexOfStringInList, FindIndexOfStringInList2, FindAndReplaceSingleBracketedText, FindAndReplaceBracketedText
from HelpersPackage import InsertBetweenHTMLComments, RemoveHyperlinkContainingPattern, CanonicizeColumnHeaders, RemoveArticles
from HelpersPackage import MakeFancyLink, RemoveFancyLink, WikiUrlnameToWikiPagename, SplitOnSpansOfLineBreaks
from HelpersPackage import SearchAndReplace, RemoveAllHTMLLikeTags, TurnPythonListIntoWordList, StripSpecificTag, RemoveHyperlink
from HelpersPackage import InsertHTMLUsingFanacStartEndCommentPair, ExtractHTMLUsingFanacStartEndCommentPair, SplitListOfNamesOnPattern
from HelpersPackage import  ExtractInvisibleTextInsideFanacComment, TimestampFilename, InsertInvisibleTextInsideFanacComment, ExtractHTMLUsingFanacTagCommentPair
from HelpersPackage import RemoveAccents, ExtractTrailingSequenceNumber
from PDFHelpers import GetPdfPageCount, AddStdMetadata, AddPdfPageHeader
from HtmlHelpersPackage import HtmlEscapesToUnicode, UnicodeToHtmlEscapes, ConvertHTMLEscapes
from Log import Log, LogError
from Settings import Settings
from FanzineDateTime import MonthNameToInt

# The FANAC logo stamped into uploaded PDFs' page headers. Loaded once at startup (see main() in FanzinesEditor) and held
# here as raw image bytes; None means no logo (the file is missing or unreadable), and the headers are stamped without one.
_g_headerLogo: bytes|None=None

# The version of the PDF page header and metadata spec. Each PDF's row records the version it was last stamped under
# (FanzineIndexPageTableRow.HeaderVersion), and each fanzine's entry on the Classic list the version all its PDFs have
# reached (ClassicFanzinesLine.DonePdfVersion). Bump this when the header or metadata changes enough that the PDFs already
# on fanac.org should be re-done: Bring Page Up to Date then re-does exactly those whose version is lower.
PDF_HEADER_VERSION=1

# The version of the fanzine index page's format (Template - Fanzine Index Page.html and PutFanzineIndexPage). Each fanzine's
# entry on the Classic list records the version its page was last written in (ClassicFanzinesLine.DoneFipVersion). Bump this
# when the template or the way the page is written changes enough that the pages on fanac.org should be re-written: the main
# window's Bring Up to Date then re-writes every page written in an earlier version.
FIP_FORMAT_VERSION=1

def SetHeaderLogo(data: bytes|None) -> None:
    global _g_headerLogo
    _g_headerLogo=data


# What Move to Different Fanzine's MoveRowFilesOnServer did, so the move can afterwards be finished (FinishMovedFiles,
# once the source page no longer links the originals) or undone (UndoMovedFiles)
class MovedFiles:
    def __init__(self) -> None:
        self.Copied: list[str]=[]                   # Files put into the target directory
        self.Originals: list[str]=[]                # Their originals in this fanzine's directory, to be deleted at the end
        self.Moves: list[tuple[str, str]]=[]        # (from, to) of each file, for the log

# Background color for rows that are out of order (a valid ordering exists, but the rows aren't in it)
gColorMisordered=wx.Colour(255, 255, 200)   # Light yellow

# Background color for a Display Text that may be a mis-spelled fanzine name (see _AnalyzeSpelling)
gColorMisspelling=wx.Colour(230, 220, 245)   # Light purple

# Text color for a Mailing which FE proposes from the APA listings, and the user has yet to accept
gColorProposed=wx.Colour(225, 95, 0)   # Orange


# Optimal string alignment distance (Damerau-Levenshtein where an adjacent transposition costs one edit).
def _SpellEditDistance(a: str, b: str) -> int:
    la, lb=len(a), len(b)
    if la == 0: return lb
    if lb == 0: return la
    prev2=None
    prev=list(range(lb+1))
    for i in range(1, la+1):
        cur=[i]+[0]*lb
        for j in range(1, lb+1):
            cost=0 if a[i-1] == b[j-1] else 1
            cur[j]=min(prev[j]+1, cur[j-1]+1, prev[j-1]+cost)
            if i > 1 and j > 1 and a[i-1] == b[j-2] and a[i-2] == b[j-1]:
                cur[j]=min(cur[j], prev2[j-2]+1)   # transposition
        prev2, prev=prev, cur
    return prev[lb]


_SpellMonths=(r"jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|jun(e)?|jul(y)?|aug(ust)?|"
              r"sep(t(ember)?)?|oct(ober)?|nov(ember)?|dec(ember)?|spring|summer|fall|autumn|winter")

# Reduce a Display Text to the bare fanzine name by stripping a trailing sequence number and/or a trailing
# date (month/season + year, or a bare year), then normalizing. Deliberately fuzzy: consistency across the
# list matters more than perfection, because the names are then compared by frequency and edit distance.
def _SpellBaseName(s: str) -> str:
    s=(s or "").strip()
    for _ in range(3):
        before=s
        s=re.sub(r"[\s,(\-–]*((19|20)\d\d)\)?\s*$", "", s).strip()                             # trailing 4-digit year
        s=re.sub(r"[\s,(\-–]*(\d{1,2}/)+\s*$", "", s).strip()      # slash-date remnant after the year strip: "... 12/28/" or "... 08/"
        s=re.sub(r"[\s,(\-–]*(" + _SpellMonths + r")\.?\)?\s*$", "", s, flags=re.IGNORECASE).strip()  # trailing month/season
        pre, _v, _n, _suf=ExtractTrailingSequenceNumber(s)                                     # trailing #/Vn#n/roman/number
        if pre.strip() and pre.strip() != s:
            s=pre.strip()
        if s == before:
            break
    # Digits carry no spelling information, and issue numbers/dates can sit ANYWHERE in the display text
    # (e.g. "APA-L 51 Table of Contents"). Collapse every digit run to '#' so texts that differ only in
    # numbers reduce to the same base name; without this no repeated name can emerge as known-correct.
    s=re.sub(r"\d+", "#", s)
    return re.sub(r"\s+", " ", RemoveAccents(s)).strip().lower()


# Flag rows whose Display Text fanzine name looks mis-spelled: a base name that occurs exactly once and is a
# small edit away from a name that is either repeated in the list or is one of the page's declared names.
# Returns the set of flagged row indices. Conservative: 1-2 edits and no more than ~1/3 of the name's length.
def _AnalyzeSpelling(rows, nameCol: int, declaredNames: list[str],
                     minCount: int=2, maxEdits: int=2, minLen: int=4) -> set[int]:
    baseByRow: dict[int, str]={}
    freq: dict[str, int]={}
    for i, r in enumerate(rows):
        if not r.IsNormalRow:
            continue
        dt=r[nameCol] if nameCol < len(r.Cells) else ""
        base=_SpellBaseName(dt)
        if len(base) < minLen:
            continue
        baseByRow[i]=base
        freq[base]=freq.get(base, 0)+1

    # Canonical (known-correct) names: those repeated in the list, plus the page's declared name(s).
    canon={b for b, c in freq.items() if c >= minCount}
    for dn in declaredNames:
        nd=re.sub(r"\d+", "#", dn or "")        # Same digit normalization as _SpellBaseName
        nd=re.sub(r"\s+", " ", RemoveAccents(nd)).strip().lower()
        if len(nd) >= minLen:
            canon.add(nd)
    if not canon:
        return set()

    flagged: set[int]=set()
    for i, base in baseByRow.items():
        if base in canon or freq[base] >= minCount:
            continue                    # a known name, or one that repeats -> treat as correct
        for c in canon:
            d=_SpellEditDistance(base, c)
            if 1 <= d <= maxEdits and d <= max(1, round(len(c)/3)):
                flagged.add(i)
                break
    return flagged

# Create default column headers
gStdColHeaders: ColDefinitionsList=ColDefinitionsList([
    ColDefinition("Filename", Type="str", IsEditable=IsEditable.Maybe),
    ColDefinition("Display Text", Type="str"),
    ColDefinition("Link", Type="url"),
    ColDefinition("Text", Type="required str"),
    # Only column 0 is the display text, and it's named that outright.  "Issue" and "Title" are here so that a
    # *later* column of either name keeps it: without an entry they fall through to the "(unrecognized)" default
    # below, and ColNamesToColDefs would publish the page's own column as "(Issue)".
    ColDefinition("Issue", Type="str"),
    ColDefinition("Title", Type="str"),
    ColDefinition("Whole", Type="int", Width=75),
    ColDefinition("WholeNum", Type="int", Width=75, Preferred="Whole"),
    ColDefinition("Vol", Type="int", Width=50),
    ColDefinition("Volume", Type="int", Width=50, Preferred="Vol"),
    ColDefinition("Num", Type="int", Width=50),
    ColDefinition("Number", Type="int", Width=50, Preferred="Num"),
    ColDefinition("Month", Type="month", Width=75),
    ColDefinition("Day", Type="day", Width=50),
    ColDefinition("Year", Type="year", Width=50),
    ColDefinition("Pages", Type="int", Width=50),
    ColDefinition("PDF", Type="str", Width=50),
    ColDefinition("Notes", Type="str", Width=120),
    ColDefinition("Scanned", Type="str", Width=100),
    ColDefinition("Scan", Type="str", Width=100, Preferred="Scanned"),
    ColDefinition("Scanned By", Type="str", Width=100, Preferred="Scanned"),
    ColDefinition("Country", Type="str", Width=50),
    ColDefinition("Editor", Type="str", Width=75),
    ColDefinition("Author", Type="str", Width=75),
    ColDefinition("Mailing", Type="str", Width=75),
    ColDefinition("Repro", Type="str", Width=75)
])


def Tagit(tag: str, contents: str) -> str:
    contents=contents.strip()
    if contents == "":
        return ""
    return f"<{tag}>{contents}</{tag}>"

def ColSelect(row: FanzineIndexPageTableRow, coldefs: ColDefinitionsList, colname: str) -> str:
    if colname in coldefs:
        return row.Cells[coldefs.index(colname)]

    colname=CanonicizeColumnHeaders(colname)
    if colname in coldefs:
        return row.Cells[coldefs.index(colname)]

    for i, coldef in enumerate(coldefs):
        if CanonicizeColumnHeaders(coldef.Name).lower() == colname.lower():
            return row.Cells[i]     # (Not coldefs.index(colname): that name isn't in the list, so it would raise)

    return ""


def Editors(row: FanzineIndexPageTableRow, coldefs: ColDefinitionsList, editor: str) -> str:
    issueEd=ColSelect(row, coldefs, "editor")
    if len(issueEd) > 0:
        return issueEd
    return editor

# Format a Month+Day+Year set of columns into a useable date: "July 4, 1978", "July 1978" or "1978"
def DateFmt(row: FanzineIndexPageTableRow, coldefs: ColDefinitionsList) -> str:
    s=ColSelect(row, coldefs, "month").strip()
    d=""
    if len(s) > 0:
        d=ColSelect(row, coldefs, "day").strip()
        if len(d) > 0:
            s+=" "+d
    y=ColSelect(row, coldefs, "year").strip()
    if len(y) > 0:
        s+=(", " if len(d) > 0 else " ")+y
    return s.strip()

def IssueNumber(row: FanzineIndexPageTableRow, coldefs: ColDefinitionsList) -> str:
    issue=ColSelect(row, coldefs, "whole")
    if len(issue) > 0:
        return issue
    vol=ColSelect(row, coldefs, "vol")
    num=ColSelect(row, coldefs, "num")
    s=num
    if len(vol) > 0:
        s=vol+"."+s

    return s



def SpecialNameFormatToHtmlFancylink(val: str|None) ->str|None:
    if val is None:
        return None

    # "Uncredited" is not linked
    if "uncredited" in val.lower() or "various" in val.lower():
        return val

    # If "|" present, input format is <fancyName|displayName>
    if "|" in val:
        fancyName, displayName = val.split("|", 1)
        return MakeFancyLink(fancyName, displayName)

    return MakeFancyLink(val)


def HtmlFancylinkToSpecialNameFormat(val: str) -> str:
    return WikiUrlnameToWikiPagename(val)


#####################################################################################
# Background tint marking the row a drag-and-drop would land above (see _UpdateDragHighlight).
gColorDragHighlight=wx.Colour(198, 224, 255)   # light blue, distinct from the grid's pink/yellow/purple colors

_ROW_DRAG_THRESHOLD=5   # pixels of vertical movement before a press-inside-a-selection becomes a row drag


# Bridges files dragged from a file-explorer window onto the issues grid to the window's drop handler.
class _GridFileDropTarget(wx.FileDropTarget):
    def __init__(self, win):
        super().__init__()
        self._win=win
    def OnDropFiles(self, x: int, y: int, filenames: list[str]) -> bool:
        return self._win._OnFilesDropped(x, y, filenames)
    def OnDragOver(self, x: int, y: int, defResult):
        # Fired continuously during the drag: tint the row the files would be inserted above.
        self._win._UpdateDragHighlight(x, y)
        return defResult
    def OnLeave(self):
        self._win._ClearDragHighlight()


_NEW_ROW_LABEL_COLOUR=wx.Colour(190, 235, 190)     # Pale green: the row-number cell of a row added since the page was opened or uploaded

# Draws a row-number cell with a tinted background (the number itself is drawn afterwards, as usual)
class _NewRowLabelRenderer(wx.grid.GridRowHeaderRendererDefault):
    def DrawBorder(self, grid, dc, rect):
        dc.SetBrush(wx.Brush(_NEW_ROW_LABEL_COLOUR))
        dc.SetPen(wx.TRANSPARENT_PEN)
        dc.DrawRectangle(rect)
        super().DrawBorder(grid, dc, rect)

# The grid asks this which renderer to use for each row-number cell: the tinted one for a row flagged IsNew.
# It replaces the grid table's attribute provider, so it must be installed before any cell attributes are set,
# and the window must keep a reference to it (if Python frees it, the program crashes without a message).
class _NewRowAttrProvider(wx.grid.GridCellAttrProvider):
    def __init__(self, win):
        super().__init__()
        self._win=win
        self._renderer=_NewRowLabelRenderer()
    def GetRowHeaderRenderer(self, row: int):
        rows=self._win.Datasource.Rows
        if 0 <= row < len(rows) and rows[row].IsNew:
            return self._renderer
        return super().GetRowHeaderRenderer(row)


class FanzineIndexPageWindow(FanzineIndexPageEditGen):
    def __init__(self, parent, serverDir: str= "", ExistingFanzinesServerDirs: list[str]|None=None) -> None:
        FanzineIndexPageEditGen.__init__(self, parent)

        SetWindowIcon(self, PyiResourcePath("FanzinesEditor.ico"))   # Bundled into the exe; harmless no-op if missing or bad

        # A note in the toolbar, after Close, saying why Upload is grayed out (Windows shows no tooltips on disabled buttons)
        self.tUploadNote=wx.StaticText(self.m_toolBarTop, wx.ID_ANY, "")
        self.m_toolBarTop.InsertControl(self.m_toolBarTop.GetToolPos(self.bClose.GetId())+1, self.tUploadNote)
        self.m_toolBarTop.Realize()

        # A right-click on the dialog's background pops the menu up too (see FanzineIndexPageEditGenOnContextMenu); so does one on a label
        for child in self.GetChildren():
            if isinstance(child, wx.StaticText):
                child.Bind(wx.EVT_RIGHT_DOWN, self.FanzineIndexPageEditGenOnContextMenu)

        self.failure=True

        # We save the existing list of server directories in lowercase for case-insensitive comparison -- Windows dir names are not case-sensitive.
        self._existingFanzinesServerDirsLowerCase=set()
        if ExistingFanzinesServerDirs is not None:
            self._existingFanzinesServerDirsLowerCase={x.lower() for x in ExistingFanzinesServerDirs}   # Create a set since all we do is membership tests

        # CreatingNewFanzineSeries == True means this FIP is newly created and has not yet been uploaded.
        # We can tell because an existing fanzine must be opened by supplying a server directory, while for a new fanzine, the server directory must be the empty string
        # Some fields are editable only for new fanzines (which will be in new server directories, allowing some things to be set for the first time.).
        serverDir=serverDir.strip()
        self.CreatingNewFanzineSeries=serverDir == ""
        # Note: throughout __init__ we use ChangeValue() rather than SetValue() -- SetValue fires the control's
        # EVT_TEXT handler as if the user had typed, and each of those handlers triggers an expensive
        # RefreshWindow/re-analysis. On a 600+ row page that cascade added several seconds to the load.
        self.tServerDirectory.ChangeValue(serverDir)

        # Figure out the root directory which depends on whether we are in test mode or not
        self.RootDir="fanzines"
        if Settings().IsTrue("Test mode"):
            self.RootDir=Settings().Get("Test Root Directory", self.RootDir)

        # Add a visble flag if we're in test mode
        self.m_TestMode.SetLabelText("")
        if Settings().IsTrue("Test mode"):
            self.m_TestMode.SetLabelText(f"Test Mode: {self.RootDir}")

        # A list of changes to the file stored on the website which will need to be made upon upload.
        self.deltaTracker=DeltaTracker()

        self._AllowFanzineNameEdit=False
        self._allowManualEditOfServerDirectoryName=self.CreatingNewFanzineSeries        # Is the user allowed to edit the fanzine name? On pressing the edit button, can be true even when not a new fanzine.
        self._manualEditOfServerDirectoryNameBegun=False
        self._allowManualEntryOfLocalDirectoryName=self.CreatingNewFanzineSeries
        self._manualEditOfLocalDirectoryNameBegun=False
        self._uploaded=False
        self._reconnected=False     # Set if, instead of creating a new fanzine, an existing page is to go back on the list (self.CFL)
        # The fanzine's type as published on fanac.org: its PDFs' headers and metadata were made for it (None for a new fanzine)
        self._publishedFanzineType: str|None=None

        # Used to communicate with the fanzine list editor.  It is set to None, but is filled in with a CFL when something is uploaded.
        self.CFL: ClassicFanzinesLine|None=None

        # CFLs of fanzines that rows were moved TO by "Move to Different Fanzine" (possibly newly created here).
        # The main fanzines-list window collects these when this dialog closes and updates/adds its list entries.
        self.MovedTargetCFLs: list[ClassicFanzinesLine]=[]
        # If set, called once after a successful upload. Used by "Move to Different Fanzine" to make a move into
        # a not-yet-created fanzine permanent only when that new fanzine is actually uploaded.
        self.PostUploadCallback=None

        # The most recent ordering analysis (pink/yellow verdicts). Recomputed by RefreshWindow; consulted by the cell colorer.
        self._orderingAnalysis=None
        # Re-analyzing + recoloring after a row move/paste is O(n^2), so we debounce it: each move (re)starts
        # this single-shot timer, and we recolor only once the user pauses. This coalesces both rapid taps and
        # held-key auto-repeat (a key-up trigger can't -- rapid taps each fire their own key-up).
        self._moveRefreshTimer=wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.OnMoveRefreshTimer, self._moveRefreshTimer)
        self._recolorSnapCursor=False       # When the debounced recolor fires, should it snap the cursor to the selection? (Only after row moves.)
        self._lastColoredDates=None         # The Dates value at the last recolor; a change means the Year column needs recoloring (range check)
        self._spellNameCol: int=1       # The column checked for mis-spelled fanzine names (normally Display Text)

        self._dataGrid: DataGrid=DataGrid(self.wxGrid, ColorSingleCellByValue=self.ColorSingleCellByValueOverride)
        self.Datasource=FanzineIndexPage()

        # Tint the row number of each row added since the page was opened or last uploaded (see _NewRowAttrProvider)
        self._newRowAttrProvider=_NewRowAttrProvider(self)
        self.wxGrid.GetTable().SetAttrProvider(self._newRowAttrProvider)

        # Dynamic per-cell tooltips: when the mouse hovers a colored (problem) cell, explain the problem.
        # This is runtime-only (wxFormBuilder can't do dynamic cell tooltips), so it lives here in the subclass.
        self._tooltipCell=None      # The (row, col) the tooltip currently describes, to avoid flicker
        self.wxGrid.GetGridWindow().Bind(wx.EVT_MOTION, self.OnGridMotion)

        # Accept PDFs dragged in from a file-explorer window: they are added exactly like "Add New Issues",
        # inserted just above the row they are dropped on (see _OnFilesDropped). Keep a reference to the
        # drop target so the Python object isn't garbage-collected out from under the C++ side.
        self._fileDropTarget=_GridFileDropTarget(self)
        self.wxGrid.GetGridWindow().SetDropTarget(self._fileDropTarget)
        self._dragHighlightRow=None     # the grid row currently tinted to show a drag-drop target, or None

        # Drag rows up/down to reorder them (alongside the arrow-key reorder). Two entry points: a drag that
        # starts on an UNSELECTED row fires EVT_GRID_CELL_BEGIN_DRAG (EnableDragCell) and moves that one row;
        # a drag that starts INSIDE the current selection is caught in _OnGridLeftDown -- we consume the click
        # so the grid can't collapse the selection -- and detected by a movement threshold in _OnRowDragMotion.
        # The drop target is shown with the same row highlight as the file-drop feature, and a timer
        # auto-scrolls the grid while the cursor is held near a top/bottom edge.
        # (The grid window's EVT_MOTION is also bound to the tooltip handler above; this handler is bound
        # later so it runs first, owns the events during a drag, and Skip()s otherwise so tooltips still work.)
        self._rowDragBlock=None          # (top, bottom) of the block being actively dragged, or None
        self._armedDragBlock=None        # (top, bottom) grabbed inside a selection on left-down, pending a drag
        self._armedDragStartY=0
        self._armedDragRow=0
        self.wxGrid.EnableDragCell(True)
        self.wxGrid.Bind(wx.grid.EVT_GRID_CELL_BEGIN_DRAG, self._OnRowBeginDrag)
        _gw=self.wxGrid.GetGridWindow()
        _gw.Bind(wx.EVT_LEFT_DOWN, self._OnGridLeftDown)
        _gw.Bind(wx.EVT_MOTION, self._OnRowDragMotion)
        _gw.Bind(wx.EVT_LEFT_UP, self._OnRowDragEnd)
        self._dragScrollTimer=wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._OnDragScrollTick, self._dragScrollTimer)

        # Get the default PDF directory
        self.PDFSourcePath=Settings().Get("PDF Source Path", os.getcwd())
        #self.LocalDirectoryRoot=Settings().Get("Local Directory Root", ".")

        # Position the window on the screen it was on before (or on a visible one, if that one's gone)
        tlwp=Settings("FanzinesEditor state.json").Get("Index Page Window Position")
        tlws=Settings("FanzinesEditor state.json").Get("Index Page Window Size")
        RestoreWindowPlacement(self, tlwp, tlws)

        self._savedSignature=0   # We need this member. MarkAsSaved() will initialize it

        if self.CreatingNewFanzineSeries:
            # New directory: Do basic setup.
            # Create default column headers
            self._Datasource.ColDefs=ColDefinitionsList([
                gStdColHeaders["Filename"],
                gStdColHeaders["Display Text"],
                gStdColHeaders["Whole"],
                gStdColHeaders["Vol"],
                gStdColHeaders["Number"],
                gStdColHeaders["Month"],
                gStdColHeaders["Day"],
                gStdColHeaders["Year"],
                gStdColHeaders["Pages"],
                gStdColHeaders["Notes"]
            ])

        else:
            # This is an existing directory
            # Load the fanzine index page
            with ModalDialogManager(ProgressMessage2,f"Downloading Fanzine Index Page: '{serverDir}'", parent=parent):
                self.failure=False
                if not self.Datasource.GetFanzineIndexPage(serverDir):
                    self.failure=True
                    return
            self._publishedFanzineType=self.Datasource.FanzineType

            # Now load the fanzine issue data
            #self._dataGrid.HideRowLabels()
            self._dataGrid.Grid.SetRowLabelSize(40)

            self._dataGrid.NumCols=self.Datasource.NumCols
            if self._dataGrid.NumRows > self.Datasource.NumRows:
                self._dataGrid.DeleteRows(self.Datasource.NumRows, self._dataGrid.NumRows-self.Datasource.NumRows)
            else:
                self._dataGrid.AppendRows(self.Datasource.NumRows)

            # Add the various values into the dialog. (ChangeValue, not SetValue: see note above.)
            self.tCredits.ChangeValue(self.Datasource.Credits)
            self.tDates.ChangeValue(self.Datasource.Dates)
            self.tEditors.ChangeValue(self.Datasource.Editors)
            self.tFanzineName.ChangeValue(self.Datasource.Name.MainName)
            self.tOthernames.ChangeValue((self.Datasource.Name.OthernamesAsStr("\n")))
            if self.Datasource.FanzineType in self.chFanzineType.Items:
                self.chFanzineType.SetSelection(self.chFanzineType.Items.index(self.Datasource.FanzineType))
            if self.Datasource.Significance in self.chSignificance.Items:
                self.chSignificance.SetSelection(self.chSignificance.Items.index(self.Datasource.Significance))
            iOrder=self.rbOrdering.FindString(self.Datasource.Ordering)
            if iOrder != wx.NOT_FOUND:
                self.rbOrdering.SetSelection(iOrder)
            self.tClubname.ChangeValue(self.Datasource.Clubname)
            self.tLocaleText.ChangeValue(self.Datasource.LocaleAsText)
            self.ShowTags()
            self.tTopComments.ChangeValue(self.Datasource.TopComments)

            self.cbComplete.SetValue(self.Datasource.Complete)      # (A checkbox SetValue does not fire events)

            self.tServerDirectory.ChangeValue(serverDir)
            self.tServerDirectory.Disable()

            self.localDir=Settings("ServerToLocal").Get(self.ServerDir)
            if self.localDir is not None:
                self.tLocalDirectory.ChangeValue(self.localDir)
                self.tLocalDirectory.Disable()
            # An existing fanzine with no local directory on record can be given one: it's typed into the box, and
            # saved in the server-to-local table when the page is closed
            self._allowManualEntryOfLocalDirectoryName=(self.localDir or "").strip() == ""

        if self.LocalDirectoryRequired:
            self.tLocalDirectory.SetToolTip(f"The name of this fanzine's folder in {Settings().Get('Local Directory Root Path', default='')}. "
                                            f"Uploaded PDFs are moved into it, and the folder is created if it's not there yet.")

        self.ProposeMailings()      # (Before MarkAsSaved(), so that adding a Mailing column to show them in isn't a change to the page)
        self.MarkAsSaved()
        self.RefreshWindow()        # This does the (single) full grid load: analyses + RefreshWxGridFromDatasource
        self.Raise()        # Bring the window to the top
        self.failure=False



    @property
    def Datasource(self) -> FanzineIndexPage:   
        return self._Datasource
    @Datasource.setter
    def Datasource(self, val: FanzineIndexPage):
        self._Datasource=val
        self._dataGrid.Datasource=val


    # This is cleaned of things like (uncredited)
    @property
    def Editors(self) -> str:
        eds=self.tEditors.GetValue()
        if eds.lower() == "(uncredited)" or eds.lower() == "uncredited":
            return ""
        return eds

    @property
    def ServerDir(self) -> str:
        return self.tServerDirectory.GetValue()

    # The local directory name is only used to file uploaded PDFs under the "Local Directory Root Path", so it is
    # needed for an upload only on a machine where that is set. (Elsewhere, nothing is moved after uploading.)
    @property
    def LocalDirectoryRequired(self) -> bool:
        return Settings().Get("Local Directory Root Path", default="") != ""


    # Look at information available and color buttons and fields accordingly.
    def EnableDialogFields(self):                      
        # See also UpdateDialogComponentEnabledStatus

        # Some things are turned on for both editing an old FIP and creating a new one
        self.tEditors.SetEditable(True)
        self.tDates.SetEditable(True)
        self.chFanzineType.Enabled=True
        self.chSignificance.Enabled=True
        self.tTopComments.SetEditable(True)
        self.tLocaleText.SetEditable(True)
        self.cbComplete.Enabled=True
        self.wxGrid.Enabled=True

        # tServerDirectory is only enabled when creating a new one (which lasts only until it is uploaded -- then it's an old one)
        self.tServerDirectory.SetEditable(self.CreatingNewFanzineSeries)

        # The Upload button is enabled only if sufficient information is present
        self.bUpload.Enabled=False
        if len(self.tServerDirectory.GetValue()) > 0 and (len(self.tLocalDirectory.GetValue()) > 0 or not self.LocalDirectoryRequired) and len(self.tFanzineName.GetValue()) > 0:
            # This is definitely not enough!!
            self.bUpload.Enabled=True
        self.ShowWhyUploadIsDisabled()

        self.tFanzineName.Enabled=self.CreatingNewFanzineSeries or self._AllowFanzineNameEdit
        self.tFanzineName.SetEditable(True)

        # On an old directory, we always have a target defined, so we can always add new issues
        self.bAddNewIssues.Enable(True)



    def OnClose(self, event):
        # If a cell edit is still open, commit it first and update the title's change marker, so the
        # needs-saving state the warning tests is the same one the title displays.
        self.wxGrid.SaveEditControlValue()
        self.UpdateNeedsSavingFlag()
        # Offer Exit Anyway / Upload and Exit / Cancel when there are unsaved changes.
        choice=OnCloseHandling3(event, self.NeedsSaving(), "This fanzine index page has been changed but not yet uploaded.")
        if choice == "cancel":
            return
        if choice == "upload":
            self.OnUpload(event)
            if self.NeedsSaving():      # Upload failed or was cancelled -- keep the window open so the changes aren't lost
                return
        self.MarkAsSaved()      # Uploaded, or the user chose to discard the changes
        self._moveRefreshTimer.Stop()   # Don't let a pending debounced recolor fire after the window is gone

        # Save the local directory name/server dir name correspondences table -- but only if this fanzine's entry has
        # changed, so that routine closes don't pile up identical timestamped backups of it
        s2LDirFilename=Settings().Get("Server To Local Table Name")
        Settings("ServerToLocal").Load(s2LDirFilename)
        serverDir=self.tServerDirectory.GetValue().strip()
        localDir=self.tLocalDirectory.GetValue().strip()
        if (Settings("ServerToLocal").Get(serverDir) or "") != localDir:
            shutil.copyfile(s2LDirFilename, TimestampFilename(s2LDirFilename))        # Make a timestamped backup copy of the table
            Settings("ServerToLocal").Put(serverDir, localDir)      # (Put saves the table)

        # Save the window's position
        pos=self.GetPosition()
        Settings("FanzinesEditor state.json").Put("Index Page Window Position", (pos.x, pos.y))
        size=self.GetSize()
        Settings("FanzinesEditor state.json").Put("Index Page Window Size", (size.width, size.height))

        self.EndModal(wx.OK)


    # ----------------------------------------------
    # The filenames already used by this page's issues (lower-cased), optionally leaving out one row.
    # Two issues must never share a filename: they would share one file on the server, so uploading either one
    # silently overwrites the other (and only index.html is backed up). Compared case-insensitively: names that
    # differ only in case are almost certainly a mistake, and couldn't both live in one Windows folder anyway.
    def FilenamesInUse(self, exceptRow: FanzineIndexPageTableRow|None=None) -> set[str]:
        return {r[0].strip().lower() for r in self.Datasource.Rows if r is not exceptRow and r.IsNormalRow and IsLocalFilename(r[0])}


    # Split files about to be added into those whose names are free and those that clash with an issue already on
    # the page (or with an earlier file in the same batch). Returns (accepted, clashes).
    def SplitOffFilenameClashes(self, files: list[str]) -> tuple[list[str], list[str]]:
        inUse=self.FilenamesInUse()
        accepted: list[str]=[]
        clashes: list[str]=[]
        for f in files:
            name=os.path.basename(f).strip().lower()
            if name in inUse:
                clashes.append(f)
            else:
                accepted.append(f)
                inUse.add(name)
        return accepted, clashes


    def ReportFilenameClashes(self, clashes: list[str]) -> None:
        wx.MessageBox("These files were not added, because an issue on this page already uses the same filename -- "
                      "uploading them would overwrite that issue's file on the server:\n\n"+
                      "\n".join(os.path.basename(f) for f in clashes)+
                      "\n\nTo replace an issue's file, right-click its filename and choose Replace w/new PDF.",
                      "Some files were not added", wx.OK|wx.ICON_INFORMATION, parent=self)


    @GuardReentry
    def OnAddNewIssues(self, event):

        # Call the File Open dialog to select PDF files
        with wx.FileDialog(self,
                           message="Select PDF files to add",
                           defaultDir=self.PDFSourcePath,
                           wildcard="PDF files (*.pdf)|*.pdf",
                           style=wx.FD_OPEN | wx.FD_MULTIPLE | wx.FD_FILE_MUST_EXIST | wx.STAY_ON_TOP) as dlg:

            if dlg.ShowModal() != wx.ID_OK:
                return  # Quit unless OK was pressed.

            files=dlg.GetPaths()        # Full paths (GetFilenames() gives just the names, without their folder)

        if len(files) == 0:     # Should never happen as there's no way to return from dlg w/o selecting pdfs or hitting cancel.  But just in case...
            return

        # The files come back with '//' as the separator which gives troubel downstream. Fix it.
        files=[file.replace("\\", "/") for file in files]

        # Leave out any file whose name an issue on this page already uses: its upload would overwrite that file
        files, clashes=self.SplitOffFilenameClashes(files)
        if len(files) == 0:
            self.ReportFilenameClashes(clashes)
            return

        # We have a list of file names and need to add them to the fanzine index page
        # Start by removing any already-existing empty trailing rows from the datasource
        while self.Datasource.Rows:
            last=self.Datasource.Rows.pop()
            if any([cell != "" for cell in last.Cells]):
                self.Datasource.Rows.append(last)
                break

        # Sort the new files by name and add them to the rows at the bottom, and add them to the changelist
        files.sort()
        oldNrows=self.Datasource.NumRows
        self.Datasource.AppendEmptyRows(len(files))
        for i, file in enumerate(files):
            irow=oldNrows+i
            self.Datasource.Rows[irow].FileSourcePath=files[i]
            self.Datasource.Rows[irow][0]=os.path.basename(files[i])
            self.deltaTracker.Add(file, row=self.Datasource.Rows[irow])
        self.FillInFromFilenames(self.Datasource.Rows[oldNrows:])
        self.ProposeMailings()

        # Add a PDF column (if needed) and fill in the PDF column and page counts
        self.FillInPDFColumn()
        self.FillInPagesColumn()

        # self._dataGrid.RefreshWxGridFromDatasource(RetainSelection=False)
        self._dataGrid.RefreshWxGridFromDatasource()
        self.RefreshWindow()

        if clashes:
            self.ReportFilenameClashes(clashes)


    # ----------------------------------------------
    # Handle files dragged from a file-explorer window onto the issues grid. PDFs are added exactly as
    # "Add New Issues" does, inserted just ABOVE the row they were dropped on -- pushing that row and
    # everything below it down. (A drop below the last row, or on an empty grid, appends at the end.)
    # Non-PDF items are skipped. Returns True if anything was added.
    def _OnFilesDropped(self, x: int, y: int, filenames: list[str]) -> bool:
        try:
            self._ClearDragHighlight()      # The drag is over; remove the target-row tint
            accepted=[f for f in filenames if os.path.isfile(f) and os.path.splitext(f)[1].lower() == ".pdf"]
            skipped=[f for f in filenames if f not in accepted]
            if not accepted:
                if filenames:
                    wx.MessageBox("None of the dropped items is a PDF file.", "Nothing added", wx.OK|wx.ICON_INFORMATION, parent=self)
                return False
            accepted.sort()
            accepted=[f.replace("\\", "/") for f in accepted]       # Backslash separators give trouble downstream

            # Leave out any file whose name an issue on this page already uses: its upload would overwrite that file
            accepted, clashes=self.SplitOffFilenameClashes(accepted)
            if not accepted:
                self.ReportFilenameClashes(clashes)
                return False

            # Remove any trailing empty rows (as Add New Issues does), then compute the insertion point:
            # just above the row the files were dropped on; YToRow() returns wx.NOT_FOUND when the drop is
            # below the last row (or the grid is empty) -> append at the end.
            while self.Datasource.Rows and self.Datasource.Rows[-1].IsEmptyRow:
                self.Datasource.Rows.pop()
            _, uy=self.wxGrid.CalcUnscrolledPosition(x, y)
            row=self.wxGrid.YToRow(uy)
            insertAt=self.Datasource.NumRows if row == wx.NOT_FOUND else min(row, self.Datasource.NumRows)

            self.Datasource.InsertEmptyRows(insertAt, len(accepted))
            for i, path in enumerate(accepted):
                newrow=self.Datasource.Rows[insertAt+i]
                newrow.FileSourcePath=path
                newrow[0]=os.path.basename(path)
                self.deltaTracker.Add(path, row=newrow)
            self.FillInFromFilenames(self.Datasource.Rows[insertAt:insertAt+len(accepted)])
            self.ProposeMailings()

            # Add a PDF column (if needed) and fill in the PDF column and page counts
            self.FillInPDFColumn()
            self.FillInPagesColumn()

            self._dataGrid.RefreshWxGridFromDatasource()
            self.RefreshWindow()

            if skipped:
                wx.MessageBox(f"Added {len(accepted)} PDF(s). Skipped (not PDFs):\n"+
                              "\n".join(os.path.basename(s) for s in skipped), "Some files skipped", wx.OK|wx.ICON_INFORMATION, parent=self)
            if clashes:
                self.ReportFilenameClashes(clashes)
            return True
        except Exception as e:
            import traceback
            LogError(f"_OnFilesDropped: failed to add dropped files: {e}\n{traceback.format_exc()}")
            return False


    # ----------------------------------------------
    # During a file drag over the grid, tint the row the files would be inserted ABOVE (i.e. the row that a
    # drop would push down) so the user sees the target.
    # Only repaints when the hovered row changes (OnDragOver fires continuously). Cosmetic only -- it touches
    # cell background color, never data; _ClearDragHighlight restores the row's proper colors.
    def _UpdateDragHighlight(self, x: int, y: int) -> None:
        try:
            _, uy=self.wxGrid.CalcUnscrolledPosition(x, y)
            row=self.wxGrid.YToRow(uy)
            if row == wx.NOT_FOUND:                  # past the last row -> the files land below the last row
                row=self.Datasource.NumRows-1
            if row == self._dragHighlightRow:
                return
            self._ClearDragHighlight()               # reset the previously-tinted row
            if 0 <= row < self.Datasource.NumRows:
                for col in range(self.wxGrid.GetNumberCols()):
                    self._dataGrid.SetCellBackgroundColor(row, col, gColorDragHighlight)
                self.wxGrid.ForceRefresh()
                self._dragHighlightRow=row
        except Exception:
            pass    # a hover hint is never worth disrupting the drag

    # ----------------------------------------------
    # Remove the drag hover tint, restoring the row's normal colors.
    def _ClearDragHighlight(self) -> None:
        r=self._dragHighlightRow
        self._dragHighlightRow=None
        if r is not None and 0 <= r < self.Datasource.NumRows:
            self._dataGrid.RefreshWxGridFromDatasource(StartRow=r, EndRow=r)
            self.wxGrid.ForceRefresh()

    # ----------------------------------------------
    # ----- Drag rows up/down to reorder them -----
    # Left-down: if it lands INSIDE the current selection, grab the block to drag -- consume the event so the
    # grid can't collapse the selection, and arm a drag that _OnRowDragMotion starts once the mouse moves.
    # Otherwise let the grid select normally (a drag on an unselected row starts via begin-drag = one row).
    def _OnGridLeftDown(self, event) -> None:
        self._armedDragBlock=None
        try:
            _, uy=self.wxGrid.CalcUnscrolledPosition(*event.GetPosition())
            row=self.wxGrid.YToRow(uy)
            if row >= 0:
                # The selection may be whole rows (row-label clicks, the keyboard-move flow) or a cell block
                # (rubber-band selection) -- HasSelection()/LocateSelection() only see the latter, so check both.
                selrows=self.wxGrid.GetSelectedRows()
                if selrows:
                    top, bottom=min(selrows), max(selrows)
                elif self._dataGrid.HasSelection():
                    top, _l, bottom, _r=self._dataGrid.LocateSelection()
                else:
                    top, bottom=-1, -2
                if top <= row <= bottom:
                    self._armedDragBlock=(top, bottom)
                    self._armedDragStartY=uy
                    self._armedDragRow=row
                    return          # consumed: selection preserved, no rubber-band, no begin-drag
        except Exception:
            self._armedDragBlock=None
        event.Skip()

    # begin-drag fires only for a drag started on a row NOT in the selection (its left-down was Skipped, so the
    # grid selected that single row) -> drag just that row.
    def _OnRowBeginDrag(self, event) -> None:
        startRow=event.GetRow()
        if 0 <= startRow < self.Datasource.NumRows:
            self._StartRowDrag((startRow, startRow))

    def _StartRowDrag(self, block) -> None:
        self._rowDragBlock=block
        self._dataGrid.SelectRows(block[0], block[1])
        self._dragScrollTimer.Start(60)     # auto-scroll while the cursor is held near a top/bottom edge

    def _EndRowDrag(self) -> None:
        self._rowDragBlock=None
        self._dragScrollTimer.Stop()
        self._ClearDragHighlight()

    # While dragging (or while armed and awaiting the movement threshold), mark the row the block would be
    # inserted ABOVE. We own these events (no Skip) so the grid does not rubber-band-select.
    def _OnRowDragMotion(self, event) -> None:
        if self._rowDragBlock is not None:
            if not event.LeftIsDown():      # button released off the grid -> abandon the move
                self._EndRowDrag()
                event.Skip()
                return
            self._UpdateDragHighlight(*event.GetPosition())
            return
        if self._armedDragBlock is not None and event.LeftIsDown():
            _, uy=self.wxGrid.CalcUnscrolledPosition(*event.GetPosition())
            if abs(uy-self._armedDragStartY) > _ROW_DRAG_THRESHOLD:
                block=self._armedDragBlock
                self._armedDragBlock=None
                self._StartRowDrag(block)
                self._UpdateDragHighlight(*event.GetPosition())
            return          # consumed the down -> own these events even before the threshold
        event.Skip()        # not our gesture: let the tooltip motion handler (bound earlier) see it

    # Drop: move the block just ABOVE the row under the cursor (append at the end past the last row).
    def _OnRowDragEnd(self, event) -> None:
        armed=self._armedDragBlock is not None
        self._armedDragBlock=None
        block=self._rowDragBlock
        if block is None:
            if not armed:                   # not our gesture
                event.Skip()
            else:                           # pressed inside the selection but never dragged -> a plain click:
                self._dataGrid.SelectRows(self._armedDragRow, self._armedDragRow)    # collapse to that row (Explorer-style)
            return
        self._EndRowDrag()
        # Let the grid see the button release too. A drag that began on an unselected row was started by the
        # grid itself (EVT_GRID_CELL_BEGIN_DRAG), so swallowing the mouse-up leaves the grid believing a drag
        # is still under way -- and holding the mouse capture that goes with it.
        event.Skip()
        try:
            top, bottom=block
            count=bottom-top+1
            _, uy=self.wxGrid.CalcUnscrolledPosition(*event.GetPosition())
            row=self.wxGrid.YToRow(uy)
            ins=self.Datasource.NumRows if row == wx.NOT_FOUND else row      # the block lands ABOVE this row
            if top <= ins <= bottom+1:
                return          # dropped onto (or right below) the block itself -> no move
            newrow=ins if ins < top else ins-count                          # account for the removed block
            if newrow != top:
                self._dataGrid.MoveRows(top, count, newrow)
                # Repaint only the span that changed, then do the delta re-analysis/recolor (cheap; also
                # updates the needs-saving flag). A full RefreshWindow here would cost 1-2s on a large page.
                lo=min(top, newrow)
                hi=max(bottom, newrow+count-1)
                self._dataGrid.RefreshWxGridFromDatasource(StartRow=lo, EndRow=hi)
                self._dataGrid.SelectRows(newrow, newrow+count-1)            # keep the moved block selected
                self.RecolorGrid()
                self.wxGrid.ForceRefresh()
        except Exception as e:
            import traceback
            LogError(f"_OnRowDragEnd: row move failed: {e}\n{traceback.format_exc()}")

    # While a row drag hovers near the top/bottom edge, scroll the grid so off-screen rows become reachable.
    # Motion events stop firing when the cursor is held still, so a timer drives the scrolling.
    def _OnDragScrollTick(self, event) -> None:
        if self._rowDragBlock is None:
            self._dragScrollTimer.Stop()
            return
        gw=self.wxGrid.GetGridWindow()
        pt=gw.ScreenToClient(wx.GetMousePosition())
        h=gw.GetClientSize().height
        if pt.y < 24:
            self.wxGrid.ScrollLines(-1)
        elif pt.y > h-24:
            self.wxGrid.ScrollLines(1)
        else:
            return
        self._UpdateDragHighlight(pt.x, pt.y)   # re-evaluate the target row after the scroll


    #--------------------------
    # Allow user to change the fanzine's name
    def OnEditFanzineNameClicked(self, event):
        self.tFanzineName.Enabled=True
        self._AllowFanzineNameEdit=True


    #--------------------------
    # Fill in newly-added issues' empty cells from what their filenames say (see FilenameParser): Display Text, issue
    # numbers, date, editors, APA mailing and country. Only columns the page already has are filled, and a cell that
    # already holds something is left alone.  The page gives hints:
    #   - the editors at the top of the page help pick out editors' names in the filename;
    #   - if the page's other issues write their date into the Display Text ("Fanzine Name XYZ March 2009"), so does the new one;
    #   - with no Mailing column, an APA mailing gets one, added just left of Notes.
    def FillInFromFilenames(self, rows: list[FanzineIndexPageTableRow]) -> None:
        apas=Settings().Get("apas")     # FE's list of APAs (an entry may add other spellings: "APA45|APA-45")
        knownNames=KnownFanNames(self)
        pageEditors=[x.strip() for line in self.Datasource.Editors.split("\n") for x in line.split("|")       # "fancyName|displayName"
                     if x.strip() != "" and not re.search(r"uncredited|various", x, flags=re.IGNORECASE)]
        headers=[CanonicizeColumnHeaders(h) for h in self.Datasource.ColHeaders]
        dateStyle=self._DateInDisplayTextStyle(headers.index("Display Text"), {id(r) for r in rows}) if "Display Text" in headers else ""
        for row in rows:
            try:
                pf=ParseFilename(row[0], apas=apas, knownNames=knownNames, pageEditors=pageEditors)
            except Exception as e:
                LogError(f"FillInFromFilenames(): could not decode '{row[0]}': {e}")
                continue
            displayText=pf.DisplayText
            if dateStyle != "" and pf.Year != "":
                date=pf.Year
                if dateStyle != "Y" and pf.Month != "":
                    date=f"{pf.Month} {pf.Day}, {pf.Year}" if dateStyle == "MDY" and pf.Day != "" else f"{pf.Month} {pf.Year}"
                displayText=f"{displayText} {date}".strip()
            values={"Display Text": displayText, "Whole": pf.Whole, "Volume": pf.Vol, "Number": pf.Num, "Month": pf.Month,
                    "Day": pf.Day, "Year": pf.Year, "Editor": pf.Editor, "Mailing": pf.Mailing, "Country": pf.Country}
            if "Whole" not in headers and pf.Num == "":
                values["Number"]=pf.Whole       # A page with no Whole column numbers its issues in Number
            filled=[]
            if pf.Mailing != "" and "Mailing" not in headers:
                # The page has no Mailing column: add one just left of Notes (or at the right end, if there's no Notes column)
                self.Datasource.InsertColumn2(headers.index("Notes") if "Notes" in headers else len(headers), gStdColHeaders["Mailing"])
                headers=[CanonicizeColumnHeaders(h) for h in self.Datasource.ColHeaders]
                filled.append("(new Mailing column)")
            for name, val in values.items():
                if val != "" and name in headers and row[headers.index(name)].strip() == "":
                    row[headers.index(name)]=val
                    filled.append(f"{name}={val}")
            Log(f"FillInFromFilenames('{row[0]}'): filled {', '.join(filled) or 'nothing'}"+
                (f"; notes: {'; '.join(pf.Notes)}" if pf.Notes else "")+(f"; flags: {'; '.join(pf.Flags)}" if pf.Flags else ""))


    #--------------------------
    # Look up the issues whose Mailing cell is empty in the APA listings, and propose what's found there: it's shown in the cell,
    # in orange, but isn't part of the page until the user accepts it (OnPopupAcceptMailings). If there's something to
    # propose and the page has no Mailing column, one is added just left of Notes.
    # By default all the rows are looked up. The caller must refresh the grid.
    def ProposeMailings(self, rows: list[FanzineIndexPageTableRow]|None=None) -> None:
        listings=KnownApaListings(self)
        if listings is None:
            return
        ds=self.Datasource
        if rows is None:
            rows=ds.Rows
        iMailing=ds.ColHeaderIndex("mailing")
        # (A Collection's issues don't go by its name)
        seriesNames=[] if IsCollection(ds.FanzineType) else [ds.Name.MainName]+list(ds.Name.Othernames or [])
        for row in rows:
            row.ProposedMailing, row.ProposedMailingWhy="", ""
            if not row.IsNormalRow or row.MailingRejected or (iMailing != -1 and row[iMailing].strip() != ""):
                continue
            row.ProposedMailing, row.ProposedMailingWhy=listings.FindMailings(row[1], seriesNames,
                ColSelect(row, ds.ColDefs, "whole"), ColSelect(row, ds.ColDefs, "vol"), ColSelect(row, ds.ColDefs, "num"),
                Editors(row, ds.ColDefs, ds.Editors), ColSelect(row, ds.ColDefs, "month"), ColSelect(row, ds.ColDefs, "year"))
        if iMailing == -1 and any(row.ProposedMailing != "" for row in rows):
            iNotes=ds.ColHeaderIndex("notes")
            ds.InsertColumn2(iNotes if iNotes != -1 else ds.NumCols, gStdColHeaders["Mailing"])


    # Is there a proposed mailing showing in this row's Mailing cell?
    def HasProposedMailing(self, row: FanzineIndexPageTableRow) -> bool:
        iMailing=self.Datasource.ColHeaderIndex("mailing")
        return row.ProposedMailing != "" and iMailing != -1 and row[iMailing].strip() == ""


    # The rows whose proposed mailing is selected (or, with nothing selected, was right-clicked)
    def SelectedProposedMailings(self) -> list[FanzineIndexPageTableRow]:
        iMailing=self.Datasource.ColHeaderIndex("mailing")
        if self._dataGrid.HasSelection():
            return [row for i, row in enumerate(self.Datasource.Rows) if self.HasProposedMailing(row) and self.wxGrid.IsInSelection(i, iMailing)]
        irow=self._dataGrid.clickedRow
        if self._dataGrid.clickedColumn == iMailing and 0 <= irow < self.Datasource.NumRows and self.HasProposedMailing(self.Datasource.Rows[irow]):
            return [self.Datasource.Rows[irow]]
        return []


    #--------------------------
    # Do the page's issues (other than the rows in exclude, by id) write their date into their Display Text, and how?
    # "" if not (most don't have a year in it); "Y" for a year alone; "MY" for "March 2009"; "MDY" for "March 15, 2009".
    def _DateInDisplayTextStyle(self, iDisplay: int, exclude: set[int]) -> str:
        texts=[r[iDisplay] for r in self.Datasource.Rows
               if id(r) not in exclude and not r.IsTextRow and not r.IsLinkRow and r[iDisplay].strip() != ""]
        withYear=[t for t in texts if re.search(r"\b(?:1[89]|20)\d\d\b", t)]
        if len(withYear) == 0 or 2*len(withYear) <= len(texts):
            return ""
        months=r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|Spring|Summer|Fall|Autumn|Winter)[a-z]*\.?"
        withMonth=[t for t in withYear if re.search(rf"\b{months}", t, flags=re.IGNORECASE)]
        if 2*len(withMonth) <= len(withYear):
            return "Y"
        withDay=[t for t in withMonth if re.search(rf"\b{months}\s+\d{{1,2}}\b|\b\d{{1,2}}\s+{months}", t, flags=re.IGNORECASE)]
        return "MDY" if 2*len(withDay) > len(withMonth) else "MY"


    #--------------------------
    # Check the rows to see if any of the files is a pdf
    # If a pdf is found possibly add a PDF column and fill the PDF column in for those rows.
    def FillInPDFColumn(self) -> None:
        iPdf=self.AddOrDeletePDFColumnIfNeeded()
        if iPdf != -1:
            for i, row in enumerate(self.Datasource.Rows):
                if row.IsTextRow or row.IsLinkRow:   # Ignore text and URL rows
                    continue

                filename=row[0]
                if filename.lower().endswith(".pdf"):
                    row[iPdf]="PDF"


    #--------------------------
    # Check the rows to see if any of the files are a pdf
    # If a pdf is found possibly add a PDF column and fill the PDF column in for those rows.
    def FillInPagesColumn(self) -> None:                
        iPages=self.Datasource.ColHeaderIndex("pages")

        if iPages == -1:
            # We need to add a Pages column
            iNotes=self.Datasource.ColHeaderIndex("notes")
            if iNotes == -1:
                LogError("We need to add a Pages column right before the Notes column, but can't find a Notes column, either. Will ignore, but you really ought to add a Pages column!")
                return
            self.Datasource.InsertColumn2(iNotes, ColDefinition("Pages"))      # (Before Notes, as on the site's pages)
            iPages=self.Datasource.ColHeaderIndex("pages")
        # Look through the rows and for each PDF which does not have a page count, add the page count
        for i, row in enumerate(self.Datasource.Rows):
            if row[iPages].strip() == "":   # Don't bother with rows that already have page counts
                # Col 0 always contains the filename. If it's a PDF, get its pagecount and fill in that cell
                filename=row[0]
                if filename.lower().endswith(".pdf"):
                    if row.FileSourcePath != "":
                        pages=GetPdfPageCount(row.FileSourcePath)
                        if pages is not None:
                            self.Datasource.Rows[i][iPages]=str(pages)


    #--------------------------------------------------
    # Decide if we need to have a PDF column and, if so, where it is
    #   If there are no PDF issues, return -1
    #   If all the issue are PDFs, delete the PDF column and return -1
    #   If we still have some non-PDF issues,
    #       Check to see if there is a PDF column.
    #           If not, add one as the far right column
    #           If there is, if necessary, move the column to the far right
    #       Return the index of the column containing the PDF flags or -1 if there is none.
    def AddOrDeletePDFColumnIfNeeded(self) -> int:              
        # Are any or all of the files PDFs?  (We must exclude text lines, empty lines and URL lines)
        noPDFs=not any([row[0].lower().endswith(".pdf") for row in self.Datasource.Rows if row.IsNormalRow])
        allPDFs=all([row[0].lower().endswith(".pdf") for row in self.Datasource.Rows if row.IsNormalRow])
        ipdfcol=self.Datasource.ColHeaderIndex("pdf")

        # We need do nothing in two cases: There are no PDFs or everything is a PDF and there is no PDF column
        # Then return -1
        if allPDFs and ipdfcol == -1:   # If all the lines are PDFs and there is no column labelled PDF, we need do nothing
            return -1
        if noPDFs:      # If there are no PDFs, we need do nothing. (We choose to leave a PDF column is one is already present.)
            return -1

        # If they are all PDFs and there is a PDF column, it is redundant and should be removed
        if allPDFs and ipdfcol != -1:
            self.Datasource.DeleteColumn(ipdfcol)
            return -1

        # OK, there are *some* PDFs.

        # If there is a PDF column, and it is the extreme right column, we're done.
        if ipdfcol == self.Datasource.NumCols-1:
            # We have a PDF column and it is on the right.  All's well. Just return its index.
            return ipdfcol

        # Is there no PDF column, we add one on the right.
        if ipdfcol == -1:
            # Add one on the right and return its index
            self.Datasource.InsertColumn2(self.Datasource.NumCols, ColDefinition("PDF"))
            return self.Datasource.NumCols-1

        # So we have one, but it is in the wrong place, we move it to be the extreme right column
        self.Datasource.MoveColumns(self.Datasource.ColHeaderIndex("pdf"), 1, self.Datasource.NumCols-1)
        return self.Datasource.NumCols-1


    #------------------
    # The only columns *always* present are the Issue name/link, Year, Pages and Notes columns.
    # Other columns will be deleted if they are completely empty and there is more than one row defined.
    # The Mailing column (if any) will be automatically moved to the left of the Notes column.
    def StandardizeColumns(self) -> None:               

        # Standardize the column names
        for cd in self.Datasource.ColDefs:
            cd.Name=CanonicizeColumnHeaders(cd.Name.strip())

        # First look to see if we should be deleting empty columns
        if self.Datasource.NumRows > 1:
            # Look for empty columns to delete
            # We work from the right (high index) to the left to preserve indexes in the event of deletion
            for icol in reversed(range(self.Datasource.NumCols)):
                # Is this a protected column?
                if icol == 0 or icol == 1:      # We never mess with the 1st two columns
                    continue
                if self.Datasource.ColHeaders[icol] in ["Year", "Pages", "Notes"]:
                    continue
                if self.Datasource.ColHeaders[icol] == "Mailing" and any(self.HasProposedMailing(row) for row in self.Datasource.Rows):
                    continue
                # Nope. Check if it's am empty column
                numFilled=len([1 for x in self.Datasource.Rows if len(x[icol].strip()) > 0])
                if numFilled == 0:
                    self.Datasource.DeleteColumn(icol)

        # Make sure that any Mailing column is to the left of the Notes column
        iMailing=FindIndexOfStringInList2(self.Datasource.ColHeaders, "Mailing")
        if iMailing is not None:
            iNotes=FindIndexOfStringInList2(self.Datasource.ColHeaders, "Notes")
            if iNotes is not None:      # This should never fail!
                if iMailing > iNotes:
                    self.Datasource.MoveColumns(iMailing, 1, iNotes)

        self.RefreshWindow()


    #------------------
    # Is there already a directory of this name on the server? (Checked under the active root, and under the real root as
    # well when running in test mode.) Used to keep a new fanzine from being uploaded over an existing directory.
    # Returns (it exists, its index page if that can be put on the list of fanzines, else why not).
    def ExistingServerDir(self, dirname: str) -> tuple[bool, FanzineIndexPage|None, str]:
        realRoot=Settings().Get("Root directory", "fanzines")
        roots=[self.RootDir]+([realRoot] if self.RootDir.lower() != realRoot.lower() else [])
        found=[r for r in roots if FTP().PathExists(f"/{r}/{dirname}")]
        if not found:
            return False, None, ""
        if dirname.lower() in self._existingFanzinesServerDirsLowerCase:
            return True, None, "it's already on the list of fanzines (open it from there to add to it)"
        if not any(FTP().FileExists(f"/{r}/{dirname}/index.html") for r in found):
            return True, None, "it has no index page (index.html), so there's no fanzine there to put on the list"
        page=FanzineIndexPage()
        try:
            readable=page.GetFanzineIndexPage(dirname)
        except Exception as e:      # (A garbled page can make the parser raise rather than fail)
            LogError(f"ExistingServerDir: reading /{dirname}/index.html raised {type(e).__name__}: {e}")
            readable=False
        if not readable:
            return True, None, "its index page (index.html) couldn't be read, so it can't be put on the list"
        return True, page, ""


    # The new fanzine's directory already holds a readable index page that isn't on the list of fanzines. Offer to put that
    # fanzine back on the list instead: if the user agrees, what was entered here is set aside and the window closes, and
    # the main window adds the existing fanzine to the list (self.CFL, with self._reconnected set) and opens its page.
    def ConnectExistingPage(self, page: FanzineIndexPage) -> None:
        cfl=CFLFromPage(page, self.ServerDir)
        issues=sum(1 for row in page.Rows if row.IsNormalRow and row[0].strip() != "")
        about=", ".join(x for x in (page.Dates.strip(), Pluralize(issues, "issue"),
                                    "ed. "+page.Editors.replace("\n", ", ") if page.Editors.strip() else "") if x)
        with wx.MessageDialog(self, f"There is already a directory named '{self.ServerDir}' on the server. It holds the index page "
                                    f"of a fanzine that isn't on the list of fanzines:\n\n    {page.Name.MainName}  ({about})\n\n"
                                    f"Put that fanzine back on the list instead? Nothing you've entered here would be uploaded: "
                                    f"this window would close, and that fanzine's page would open for editing. (Upload the list "
                                    f"of fanzines afterwards to make it permanent.)",
                              "Fanzine already on the server", wx.YES_NO|wx.NO_DEFAULT|wx.ICON_QUESTION) as dlg:
            dlg.SetYesNoLabels("Put it on the list", "Choose another name")
            if dlg.ShowModal() != wx.ID_YES:
                return
        Log(f"ConnectExistingPage: '{self.ServerDir}' ({page.Name.MainName}) is to go back on the list; this window's entries are set aside")
        self.CFL=cfl
        self._reconnected=True
        self.MarkAsSaved()
        self.EndModal(wx.OK)


    #------------------
    # Upload the current FanzineIndexPage (including any added fanzines) to the server
    @GuardReentry
    def OnUpload(self, event):
        Log("OnUpload pressed")

        # Uploaded files are filed under the local root folder, so it must exist (on a new computer it may not yet)
        root=LocalRootMissing()
        if root != "":
            wx.MessageBox(LocalRootMissingMessage(root)+"\n\nNothing has been uploaded.", "Upload stopped", wx.OK|wx.ICON_WARNING, parent=self)
            return

        # A NEW fanzine must never overwrite an existing directory's index page. The pink warning in the
        # dialog is advisory only, and it only knows the fanzines list (which may be search-filtered, and
        # doesn't include directories that aren't on the Classic list) -- so ask the server itself.
        # A directory that's there already may hold a fanzine's page which has dropped off the list: offer to put that back
        # on the list instead.
        if self.CreatingNewFanzineSeries:
            with ModalDialogManager(ProgressMessage2, f"Checking the server for '{self.ServerDir}'", parent=self):
                exists, page, problem=self.ExistingServerDir(self.ServerDir)
            if exists:
                Log(f"OnUpload: blocked creation of new fanzine over existing directory '{self.ServerDir}' ({problem or 'a readable page'})")
                if problem != "":
                    wx.MessageBox(f"There is already a directory named '{self.ServerDir}' on the server, but {problem}.\n\n"
                                  f"Please select another name.", "Cannot create fanzine", parent=self)
                    return
                self.ConnectExistingPage(page)
                return

        # Check the dates to make sure that the dated issues all fall into the date range given for the fanzine
        # Date range should be of the form yyyy-yyyy with question marks abounding
        d1, d2=self.DateRange
        # Now check this against all the years in the rows.
        icol=self.Datasource.ColHeaderIndex("year")
        failed=False
        if icol != -1:
            for row in self.Datasource.Rows:
                year=row[icol]
                # Remove question marks and interpret the rest
                year=year.replace("?", "")
                year=Int0(year)
                if year > 0:  # Ignore missing years
                    if year < d1 or year > d2:
                        failed=True
                        break
            if failed:
                dlg=wx.MessageDialog(self, "Warning: One or more of the years in the table are outside the date range given for this fanzine. Continue the upload?", "Date Range Warning",
                                     wx.YES_NO|wx.ICON_QUESTION)
                result=dlg.ShowModal()
                dlg.Destroy()
                if result != wx.ID_YES:
                    return

        # Save the fanzine's values to return to the main fanzines page.
        cfl=ClassicFanzinesLine()
        # The Issues count is of the issues a reader can open: issue rows linking to a PDF, or (old-style pages) to an html
        # page. Text, link and empty rows, and issue rows with no file, aren't counted.
        cfl.Issues=sum(1 for row in self.Datasource.Rows if row.IsNormalRow and row[0].strip() != "")
        cfl.Editors=self.tEditors.GetValue().replace("\n", "<br>")
        cfl.ServerDir=self.tServerDirectory.GetValue()
        cfl.Name=FanzineNames(self.tFanzineName.GetValue(), self.tOthernames.GetValue())
        cfl.Dates=self.tDates.GetValue()
        cfl.Type=self.chFanzineType.Items[self.chFanzineType.GetSelection()]
        cfl.Clubname=self.tClubname.GetValue()
        cfl.Complete=self.cbComplete.GetValue()
        # The fanzine is flagged Updated on the Classic list only if this upload changes something. Left unset, the list
        # keeps the fanzine's previous Updated date (see MergeCFLIntoList), so re-uploading a page as it was doesn't
        # mark it as updated for the next 90 days.
        if self.CreatingNewFanzineSeries or self.NeedsSaving() or len(self.deltaTracker.Deltas) > 0:
            cfl.Updated=datetime.now()
        if self.CreatingNewFanzineSeries:
            cfl.Created=datetime.now()      # We only update the created time when were actually creating something...
        cfl.TopComments=self.tTopComments.GetValue()
        cfl.Country=self.tLocaleText.GetValue()

        # A Mailing column with nothing in it isn't uploaded: delete it. (Done after the Updated decision above, since
        # removing an empty column alone isn't a change worth flagging on the Classic list.) One showing proposed mailings
        # stays in the grid: PutFanzineIndexPage() leaves it out of the page.
        iMailing=self.Datasource.ColHeaderIndex("mailing")
        if iMailing != -1 and all(row[iMailing].strip() == "" and row.ProposedMailing == "" for row in self.Datasource.Rows):
            Log("OnUpload: deleting the empty Mailing column")
            self.Datasource.DeleteColumn(iMailing)
            self._dataGrid.RefreshWxGridFromDatasource()

        # If every row that isn't a link or text row is marked PDF, the PDF column tells the reader nothing and isn't
        # uploaded: delete it. (Like the Mailing deletion above, done after the Updated decision so removing a redundant
        # column alone isn't flagged as a change on the Classic list.)
        iPdf=self.Datasource.ColHeaderIndex("pdf")
        if iPdf != -1 and all(row[iPdf].strip() != "" for row in self.Datasource.Rows if row.IsNormalRow):
            Log("OnUpload: deleting the redundant PDF column (every issue row is a PDF)")
            self.Datasource.DeleteColumn(iPdf)
            self._dataGrid.RefreshWxGridFromDatasource()

        # We may need to move the files
        localDirectoryRootPath=Settings().Get("Local Directory Root Path", default="")
        localDirectoryPath=""
        localDirectoryName=self.tLocalDirectory.GetValue()
        moveFilesAfterUploading=False
        Log(f"{localDirectoryRootPath=}")
        Log(f"{localDirectoryPath=}")
        Log(f"{localDirectoryName=}")

        # If a local directory root path exists, then we will move files there once they are uploaded
        if localDirectoryRootPath != "":
            moveFilesAfterUploading=True
            localDirectoryPath=localDirectoryRootPath+"/"+localDirectoryName

            # If this is a new fanzine, create the local directory if necessary
            if self.CreatingNewFanzineSeries:
                if not os.path.exists(localDirectoryPath):
                    Log(f"mkdir({localDirectoryPath})")
                    os.mkdir(localDirectoryPath)


        Log("About to start ModalDialogManager")
        with ModalDialogManager(ProgressMessage2, f"Uploading FanzineIndexPage {self.ServerDir}", parent=self) as pm:
            Log(f"Uploading Fanzine Index Page: {self.ServerDir}")
            self.failure=False

            # During the test phase, we have a bogus root directory and the fanzine's directory may noy yet have an index file to be backed up.
            # So, when we edit a new fanzine, we copy it from the true root to the bogus root, giving us an index file to back up.
            # This will go away when we dispense with the bogus root.
            # (A new fanzine has no page on the real root to copy)
            if self.RootDir.lower() != "fanzines" and not self.CreatingNewFanzineSeries:
                if not FTP().FileExists(f"/{self.RootDir}/{self.ServerDir}/index.html"):    # Check to see if the bogus root already has an index file
                    # If not, copy the existing index.htl file on /fanzines/ in to the test root.
                    # Note that this will create the server directory if it does not already exist.
                    if not FTP().CopyFile(f"/fanzines/{self.ServerDir}", f"/{self.RootDir}/{self.ServerDir}", "index.html", Create=True):
                        wx.MessageBox(f"Attempt to copy index.html from /fanzines/{self.ServerDir} to /{self.RootDir}/{self.ServerDir} failed with error message {FTP().LastMessage}.", parent=self)

            # Make a dated backup copy of the existing index page
            ret=FTP().BackupServerFile(f"/{self.RootDir}/{self.ServerDir}/index.html")
            if not ret:
                why=FTP().LastMessage       # (Reading it clears it)
                Log(f"Could not make a backup copy: {self.RootDir}/{self.ServerDir}/{TimestampFilename('index.html')} because {why}")
                self.failure=True
                wx.MessageBox(f"The upload stopped before changing anything, because the existing index page could not be "
                              f"backed up ({why}).\n\nNothing has been changed on the server, so you can simply try again.",
                              "Upload stopped", wx.OK|wx.ICON_WARNING, parent=self)
                return
            FTPLog().AppendItemVerb("backup index.html", f"{Tagit("RootDir", self.RootDir)} {Tagit("ServerDir", self.ServerDir)}", Flush=True)

            pm.Update(f"Uploading new Fanzine Index Page: {self.ServerDir}")

            # Move the uploaded file from where it is on disk into the fanzine's local directory, under the filename
            # it has on the server (which differs from its name on disk if it was renamed after being added).
            # Returns "" on success, else what went wrong. The upload has already succeeded by then, so a failure here
            # (e.g. the file is still open in a PDF viewer) mustn't stop it -- it's reported at the end.
            # (A same-named file already in the folder is simply replaced, as it has been on the server.)
            def MoveToLocalDirectory(sourcefile: str, localdirpath: str, filename: str) -> str:
                if filename is None or filename == "":
                    return ""  # Nothing to do here, move along...
                try:
                    # if the target directory does not exist, create it
                    if not os.path.exists(localdirpath):
                        os.makedirs(localdirpath)
                    Log(f"MoveToLocalDirectory({sourcefile}, {localdirpath}, {filename})")
                    shutil.move(sourcefile, localdirpath+"/"+filename)
                    Log(f"shutil.move({sourcefile}, {localdirpath+"/"+filename})")
                except Exception as e:
                    LogError(f"MoveToLocalDirectory({sourcefile}, {localdirpath}, {filename}) failed: {e}")
                    return f"{filename} ({e})"
                return ""

            # Do renames on the server, remembering each in 'renamed'. Returns "" or why it stopped.
            def DoRenames(renames: list, renamed: list) -> str:
                for delta in renames:
                    oldserverpathfile=f"/{self.RootDir}/{self.ServerDir}/{delta.OldFilename}"
                    newserverpathfile=f"/{self.RootDir}/{self.ServerDir}/{delta.Row[0]}"
                    pm.Update(f"Renaming {oldserverpathfile} as {newserverpathfile}")
                    if not FTP().Rename(oldserverpathfile, newserverpathfile):
                        return f"'{delta.OldFilename}' could not be renamed to '{delta.Row[0]}' ({FTP().LastMessage})"
                    delta.Uploaded=True
                    renamed.append(delta)
                return ""

            # Put back renames made in this run: the live page still links the old names. Returns the ones which
            # couldn't be put back (whose links on the live page are now broken).
            def UndoRenames(renamed: list) -> list[str]:
                notUndone=[]
                uploadedNames={d.Row[0].strip().lower() for d in self.deltaTracker.Deltas if d.Verb in ("add", "replace") and d.Uploaded}
                for delta in reversed(renamed):
                    if delta.OldFilename.strip().lower() in uploadedNames:
                        continue    # A new file now has the old name, so leave this one where the page will want it
                    if FTP().Rename(f"/{self.RootDir}/{self.ServerDir}/{delta.Row[0]}", f"/{self.RootDir}/{self.ServerDir}/{delta.OldFilename}"):
                        delta.Uploaded=False        # Still to be done
                    else:
                        LogError(f"OnUpload: could not undo the rename of '{delta.OldFilename}' to '{delta.Row[0]}': {FTP().LastMessage}")
                        notUndone.append(f"'{delta.Row[0]}' (was '{delta.OldFilename}')")
                return notUndone

            # Now execute the delta list, in an order which never leaves the live page linking to a file that isn't
            # on the server:
            #   1. Uploads (add/replace). These can't break the live page: a new file just isn't linked yet, and a
            #      same-name replacement only changes what an existing link serves. If any fails, stop after them.
            #   2. Renames. These DO break the live page, which still links the old names, so if one fails -- or the
            #      page can't then be published -- the renames made in this run are undone.
            #   3. Publish the index page.
            #   4. Deletes, once the published page no longer links those files. A failed one just leaves an unlinked
            #      file on the server.
            # Whatever doesn't complete stays pending, so the user can fix the problem and upload again.
            self.failure=False
            Log("Begin delta processing.")
            self._abortUploadRequested=False    # Set when the user answers No to continuing after a failed file upload
            stopReason=""               # Why the upload stopped before publishing the page, if it did
            renamed: list=[]            # Renames made on the server in this run
            notUndone: list[str]=[]     # ...of which, ones that couldn't be undone
            localProblems: list[str]=[] # Uploaded files that couldn't be filed in the local directory
            deleteProblems: list[str]=[]
            self._headerProblems: list[str]=[]  # Uploaded PDFs whose page header couldn't be added (UpdateAndUpload fills it)
            stalePdfs: list[str]=[]     # PDFs on fanac.org whose header and metadata were made for the type before a Collection change
            try:
                # A rename away from a name which a new file is about to be uploaded under must be done first, or the
                # upload would overwrite the file being renamed
                uploads=[d for d in self.deltaTracker.Deltas if d.Verb in ("add", "replace") and not d.Uploaded]
                uploadNames={d.Row[0].strip().lower() for d in uploads}
                renames=[d for d in self.deltaTracker.Deltas if d.Verb == "rename" and not d.Uploaded]
                stopReason=DoRenames([d for d in renames if d.OldFilename.strip().lower() in uploadNames], renamed)

                # 1. Uploads
                for delta in uploads if stopReason == "" else []:
                    # Add a new file to the server or Replace a file already on server.  (We ignore the old file. It gets overwritten if the filename is the same or just left otherwise.)
                    if delta.Row is None:       # (Can't happen: an add or replace always has its row. Left pending, it stops the upload.)
                        LogError(f"OnUpload: a pending {delta.Verb} has no row")
                        continue
                    sourceFilename=delta.Row[0]     # Need to allow for edits in col 0 after add, but before upload
                    # Note that we pass in cfl and Row because the row is likely to have been updated after the DeltaAdd is created, and we want to capture those updates
                    delta.Uploaded=self.UpdateAndUpload(delta.Row, sourceFilename, editors=cfl.Editors, mainName=cfl.Name.MainName, country=cfl.Country,
                                                        fanzineType=cfl.Type, clubname=cfl.Clubname, pm=pm)
                    if not delta.Uploaded:
                        if self._abortUploadRequested:
                            break       # The user answered No to "Continue uploading the remaining files?"
                        continue
                    if moveFilesAfterUploading:
                        problem=MoveToLocalDirectory(delta.Row.FileSourcePath, localDirectoryPath, sourceFilename)
                        if problem != "":
                            localProblems.append(problem)

                    # (Logged only once the file really is on the server)
                    text=f'{Tagit("IssueName", delta.Row[1])} ' + \
                                    f'{Tagit("ServerDir", self.ServerDir)} ' +\
                                    f'{Tagit("RootDir", self.RootDir)} ' +\
                                    f'{Tagit("issuenum", IssueNumber(delta.Row, self.Datasource.ColDefs))} '+\
                                    f'{Tagit("date", DateFmt(delta.Row, self.Datasource.ColDefs))} '+\
                                    f'{Tagit("fanzinename", self.Datasource.Name.MainName)} '+\
                                    f'{Tagit("editor", Editors(delta.Row, self.Datasource.ColDefs, self.Editors))} '+\
                                    f'{Tagit("fanzinetype", self.Datasource.FanzineType)} '+\
                                    f'{Tagit("clubname", self.Datasource.Clubname)} '+\
                                    f'{Tagit("SourcePath", delta.SourcePath)} '+\
                                    f'{Tagit("SourceFilename", sourceFilename)} '
                    if delta.Verb == "replace":
                        text+=f"{Tagit("Oldname", delta.OldFilename)}"
                    FTPLog().AppendItemVerb(delta.Verb, text, Flush=True)

                failed=[d for d in uploads if not d.Uploaded]
                if stopReason == "" and failed:
                    stopReason=f"{Pluralize(len(failed), 'file')} could not be uploaded"

                # 2. Renames
                if stopReason == "":
                    stopReason=DoRenames([d for d in renames if not d.Uploaded], renamed)

                # 3. Publish the page
                if stopReason == "":
                    Log(f"Datasource.PutFanzineIndexPage({self.RootDir}, {self.ServerDir})")
                    if not self.Datasource.PutFanzineIndexPage(self.RootDir, self.ServerDir):
                        stopReason="the index page itself could not be uploaded"
            except Exception as e:
                # Whatever went wrong, don't leave renames applied under a page that still links the old names
                import traceback
                LogError(f"OnUpload: {e}\n{traceback.format_exc()}")
                stopReason=f"of an unexpected error ({e})"

            if stopReason != "":
                notUndone=UndoRenames(renamed)
                FTPLog().AppendItemVerb("upload FIP partial ended", f"{Tagit("RootDir", self.RootDir)} {Tagit("ServerDir", self.ServerDir)}", Flush=True)
                self.failure=True
                Log(f"Upload stopped: {stopReason}\n")
            else:
                # 4. Deletes: the page just published no longer links these files -- unless a new file was uploaded
                # or renamed under the same name, which has already replaced the old one and mustn't be deleted
                inUse=self.FilenamesInUse()
                for delta in [d for d in self.deltaTracker.Deltas if d.Verb == "delete" and not d.Uploaded]:
                    filenameOnServer=(delta.ServerFilename or "").strip()
                    if filenameOnServer == "" or filenameOnServer.lower() in inUse:
                        delta.Uploaded=True     # Nothing on the server to delete
                        continue
                    serverpathfile=f"/{self.RootDir}/{self.ServerDir}/{filenameOnServer}"
                    pm.Update(f"Deleting {serverpathfile} from server")
                    delta.Uploaded=FTP().DeleteFile(serverpathfile)
                    if not delta.Uploaded:
                        deleteProblems.append(f"{filenameOnServer} ({FTP().LastMessage})")
                        continue
                    FTPLog().AppendItemVerb("delete", f'{Tagit("ServerDirName", delta.ServerDirName)} {Tagit("ServerFilename", delta.ServerFilename)}  '+
                                                f'{Tagit("fanzinename", self.Datasource.Name.MainName)}'+
                                                f'{Tagit("fanzinetype", self.Datasource.FanzineType)}'+
                                                f'{Tagit("clubname", self.Datasource.Clubname)}'+
                                                f"{Tagit("IssueName", delta.Row[1])}  {Tagit("RootDir", self.RootDir)}", Flush=True)

                # The renames are logged only now that they're final (an undone rename didn't happen)
                for delta in renamed:
                    FTPLog().AppendItemVerb("rename", f'{Tagit("Oldname", delta.OldFilename)} {Tagit("IssueName", delta.Row[1])} '+
                                                f'{Tagit("fanzinename", self.Datasource.Name.MainName)}'+
                                                f'{Tagit("fanzinetype", self.Datasource.FanzineType)}'+
                                                f'{Tagit("clubname", self.Datasource.Clubname)}'+
                                                f'{Tagit("Newname", delta.Row[0])} {Tagit("ServerDirName", delta.ServerDirName)} {Tagit("RootDir", self.RootDir)}', Flush=True)

                Log("All uploads succeeded.")
                FTPLog().AppendItemVerb("upload FIP succeeded", f"{Tagit("RootDir", self.RootDir)} {Tagit("ServerDir", self.ServerDir)}", Flush=True)

                # The Classic list records how far up to date the page's PDFs now are, and that the page is in the current format
                cfl.DonePdfVersion=self.Datasource.PdfsDoneVersion()
                cfl.DoneFipVersion=FIP_FORMAT_VERSION
                self.CFL=cfl

                # A change of type to or from Collection decides whether the fanzine's name is in its PDFs' headers and
                # metadata, so the PDFs already on fanac.org (all but the ones just uploaded) are now out of date
                oldType, newType=self._publishedFanzineType, self.Datasource.FanzineType
                if oldType is not None and IsCollection(oldType) != IsCollection(newType):
                    justUploaded={d.Row[0].strip().lower() for d in uploads if d.Uploaded}
                    stalePdfs=[f for f in (self.RowServerFilename(r) for r in self.Datasource.Rows)
                               if f.lower().endswith(".pdf") and f.lower() not in justUploaded]
                self._publishedFanzineType=newType

                self._uploaded=True
                self.MarkAsSaved()

                # Once a new fanzine has been uploaded, the server and local directories are no longer changeable
                self.CreatingNewFanzineSeries=False
                self._allowManualEditOfServerDirectoryName=False
                self._manualEditOfServerDirectoryNameBegun=False
                # The local directory stays typeable as long as it's empty (it's locked once it has a name), as when the page was loaded
                self._allowManualEntryOfLocalDirectoryName=self.tLocalDirectory.GetValue().strip() == ""
                self._manualEditOfLocalDirectoryNameBegun=False
                self._AllowFanzineNameEdit=False

                self.UpdateDialogComponentEnabledStatus()

            FTPLog.Flush()

            # Keep whatever didn't get done, to be retried on the next upload
            oldDeltas=self.deltaTracker
            self.deltaTracker=DeltaTracker()
            for delta in oldDeltas.Deltas:
                if not delta.Uploaded:
                    self.deltaTracker.Deltas.append(delta)

        # Report what went wrong, if anything, now that the progress message has gone
        if stopReason != "":
            msg=f"The upload stopped because {stopReason}.\n\nThe page was not published"
            if notUndone:
                msg+=(". WARNING: these files had been renamed on the server and could not be renamed back, so the live "
                      "page's links to them are broken until the next successful upload:\n"+"\n".join(notUndone))
            else:
                msg+=", so the live page is unchanged."
            msg+="\n\nEverything that didn't get done is still pending, so you can fix the problem and upload again."
            if localProblems:
                msg+=("\n\nAlso, these uploaded files could not be filed in the local directory and are still where they "
                      "were:\n"+"\n".join(localProblems))
            if self._headerProblems:
                msg+=("\n\nAlso, these files were uploaded without their page header:\n"+"\n".join(self._headerProblems))
            wx.MessageBox(msg, "Upload stopped", wx.OK|wx.ICON_WARNING, parent=self)
            return

        problems=[]
        if deleteProblems:
            problems.append("These files could not be deleted from the server. The page no longer links them, and they "
                            "will be tried again on the next upload:\n"+"\n".join(deleteProblems))
        if localProblems:
            problems.append("These uploaded files could not be filed in the local directory and are still where they "
                            "were:\n"+"\n".join(localProblems))
        if self._headerProblems:
            problems.append("These files were uploaded without their page header (the log has the details):\n"+
                            "\n".join(self._headerProblems))
        if problems:
            wx.MessageBox("The page was uploaded, but:\n\n"+"\n\n".join(problems), "Upload finished with problems", wx.OK|wx.ICON_INFORMATION, parent=self)

        if stalePdfs:
            if IsCollection(oldType):
                why=f"were made when it was a Collection, so they leave out the fanzine's name, '{self.Datasource.Name.MainName}'"
            else:
                why=f"were made when it was not a Collection, so they include the collection's name, '{self.Datasource.Name.MainName}'"
            wx.MessageBox(f"This fanzine's type has changed from {oldType or '(none)'} to {newType or '(none)'}.\n\n"
                          f"The page headers and metadata of the {Pluralize(len(stalePdfs), 'PDF')} already on fanac.org {why}.\n\n"
                          f"To bring them up to date, select all the rows and use Regenerate PDF Header.",
                          "Fanzine type changed", wx.OK|wx.ICON_INFORMATION, parent=self)

        # If someone (e.g. Move to Different Fanzine) registered work to be done after a successful upload, do it now
        if callable(self.PostUploadCallback):
            self.PostUploadCallback()


    # Update the new pdf's metadata and page header and then upload it.
    # The file is read from where it really is on disk (row.FileSourcePath) and uploaded under the row's current
    # filename. The two differ when the filename was edited after the file was added -- reading the file under
    # the edited name would fail, since nothing on disk has that name.
    def UpdateAndUpload(self, row: FanzineIndexPageTableRow, serverfilename: str, editors: str="", mainName: str="", country: str="",
                        fanzineType: str="", clubname: str="", pm: ProgressMessage2|None=None) -> bool:
        # Note that we passed in Row because the row is likely to have been updated after the DeltaAdd is created, and we want to capture those updates
        localfile=row.FileSourcePath
        _, ext=os.path.splitext(localfile)
        isPdf=ext.lower() == ".pdf"
        # If this is a PDF, we need to update the metadata and add the header. (The metadata uses the row's own Editor, if it has one.)
        if isPdf:
            pm.Update(f"Adding metadata and header to {os.path.basename(localfile)}")
            copyfilepath, headerProblem=PrepareIssuePdf(localfile, row, self.Datasource.ColDefs, self.ServerDir, editors=editors, mainName=mainName,
                                                        country=country, fanzineType=fanzineType, clubname=clubname)
            if headerProblem != "":     # It's uploaded without the header, and reported at the end
                self._headerProblems.append(f"{serverfilename} ({headerProblem})")
            if copyfilepath == "":      # It couldn't be read (SetPDFMetadata has logged why)
                if PdfLibraryMissing():
                    return self.UploadFailed(f"{os.path.basename(localfile)} could not be prepared for uploading: {PdfLibraryMissingMessage}")
                return self.UploadFailed(f"{os.path.basename(localfile)} could not be read as a PDF -- it may be missing, "
                                         f"encrypted or damaged (the log has the details)")
        else:
            copyfilepath=localfile

        serverpathfile=f"/{self.RootDir}/{self.ServerDir}/{serverfilename}"


        pm.Update(f"Uploading {os.path.basename(localfile)} as {serverfilename}")
        Log(f"FTP().PutFile({copyfilepath}, {serverpathfile})")
        if not FTP().PutFile(copyfilepath, serverpathfile, progress=UploadProgress(pm, serverfilename)):
            why=FTP().LastMessage       # (Reading it clears it)
            if isPdf:
                os.remove(copyfilepath)     # Clean up the temporary metadata-annotated copy
            return self.UploadFailed(f"{os.path.basename(localfile)} could not be uploaded ({why})")

        if isPdf:
            # If this is a PDF, then we created a temporary file when adding the metadata. Delete it now.
            os.remove(copyfilepath)
            # The file now on the server is this one: it's at the current header version if it got its header
            row.HeaderVersion=PDF_HEADER_VERSION if headerProblem == "" else 0
        return True


    # A file couldn't be uploaded: say so, and ask whether to carry on with the rest. The page won't be published
    # this time either way, but uploading the remaining files now leaves less to redo. Returns False (a failure).
    def UploadFailed(self, why: str) -> bool:
        dlg=wx.MessageDialog(self, f"{why}.\n\nThe page won't be published this time, but any remaining files can still be "
                                   f"uploaded now, leaving less to redo. Continue with the remaining files?",
                             "Continue?", wx.YES_NO|wx.ICON_QUESTION)
        result=dlg.ShowModal()
        dlg.Destroy()
        self._abortUploadRequested=result != wx.ID_YES
        return False        # The delta stays pending, so it can be retried

    # Take the date range (if any) on the Fanzine Index Page and return a years start, end tuple
    # Return 1900, 2200 for missing information
    # Should handle:
    # 1953-55
    # 1953-
    # 1950s
    # 1953?-1965?
    # 1953-present
    # And others like this.  It tries its best to make sense of the data.
    @property
    def DateRange(self) -> tuple[int, int]:
        # Pull the date range text from the dialog's dates range box
        dates=self.tDates.GetValue().lower()

        # Remove question marks and spaces, as they tell us nothing.  Then split on the hyphen
        dates=dates.replace("?", "").replace(" ", "").strip()
        if dates == "":
            return 1900, 2200   # Defaults

        #-------
        # Define a function to turn valid years into int, and to deal with 50 (=1950) and 20 (=2020)
        def YearToInt(s: str) -> int:
            d=Int0(s)
            if d == 0:
                return 0
            if d < 100:
                if d < 34:  # 01-33 --> 2001-2033
                    return 2000+d
                return 1900+d  # 34-99 --> 1934-1999
            return d

        # If there is no hyphen, we then the single date defines a range (e.g., 1953, 1950s etc)
        if "-" not in dates:
            d1=Int(dates)
            if d1 is not None:
                # It's a single numbers, so apparently, we have just a single year which defines that year as the range
                return d1, d1
            # It's something that's not a number.  Try interpreting it.
            if dates[-1] == "s":
                # This ends in "s", it must either be something like 1950s or garbage
                d1=YearToInt(dates[:-1])
                if d1 > 1900:
                    d1=10*floor(d1/10)
                return d1, d1+10    # We'll assume this is just a decade.  Maybe more subtlety later?

            # That's all the options for now.
            return 1900, 2200

        # Ok, there is a hyphen, so we need to interpret two values to be a range
        date1, date2=dates.split("-")
        # The dates should be of one of these forms:
        #       yyyy, <empty>, 1950s, present
        #       empty is interpreted as 1920 or 2100, depending on which side of the hyphen it's on
        #       present is interpreted as, well, now.
        #       something like 1950s is interpreted as the start or end of the decade depending on which side of the hyphen it's on
        d1=YearToInt(date1)
        d2=YearToInt(date2)

        if date2.lower() == "present":
            d2=datetime.now().year+1
        if len(date1) > 0 and date1[-1] == "s":
            # This ends in "s", it must either be something like 1950s or garbage
            d1=YearToInt(date1[:-1])
            if d1 > 1900:
                d1=10*floor(d1/10)

        # Now check date 2
        if len(date2) > 0 and date2[-1] == "s":
            # This ends in "s", it must either be something like 1950s or garbage.  1940s-1950s Is interpreted as 1940-1959
            d2=YearToInt(date2[:-1])
            if d2 > 1900:
                d2=10*ceil(d2/10)+9
        # Now change zero dates into 1900 and 2200, respectively, so that zero matches everything
        if d1 == 0:
            d1=1900
        if d2 == 0:
            d2=2200
        return d1, d2


    def UpdateNeedsSavingFlag(self):       
        s="Editing "+self.ServerDir
        if self.NeedsSaving():
            s=s+" *"        # Append a change marker if needed
        self.SetTitle(s)
        # Every change to the page passes through here. Repaint the row numbers so the new-row tints follow rows that
        # were added, moved or deleted (the grid's partial refreshes, e.g. of a row move, don't repaint them).
        self.wxGrid.GetGridRowLabelWindow().Refresh()


    def UpdateDialogComponentEnabledStatus(self):       # (See also EnableDialogFields)
        # The server directory can be edited iff this is a new directory
        self.tServerDirectory.Enabled=self.CreatingNewFanzineSeries

        def IsEmpty(s: str) -> bool:
            return s.strip() == ""

        # The Upload button is enabled iff certain text boxes have content and there's at least one fanzine
        enable=True
        if IsEmpty(self.tServerDirectory.GetValue()) or IsEmpty(self.tFanzineName.GetValue()) or (self.LocalDirectoryRequired and IsEmpty(self.tLocalDirectory.GetValue())):
            enable=False
        if len(self.Datasource.Rows) == 0:
            enable=False
        self.bUpload.Enabled=enable
        self.ShowWhyUploadIsDisabled()

        # The local directory text box is editable in a new directory, and in an existing one which has none on record
        self.tLocalDirectory.Enabled=len(self.tLocalDirectory.GetValue()) == 0 or self.CreatingNewFanzineSeries or self._allowManualEntryOfLocalDirectoryName

        # The Clubname label and field are shown only when the fanzine type is "Clubzine"
        showClub="Clubzine" == self.chFanzineType.Items[self.chFanzineType.GetSelection()]
        if self.tClubname.IsShown() != showClub:
            self.tClubname.Show(showClub)
            self.m_staticText1Clubname.Show(showClub)
            self.Layout()      # Reflow so the hidden controls don't leave a gap


    # If Upload is grayed out, say why in the note beside it
    def ShowWhyUploadIsDisabled(self) -> None:
        missing=[]
        if not self.bUpload.IsEnabled():
            if self.tServerDirectory.GetValue().strip() == "":
                missing.append("a Server Directory")
            if self.tFanzineName.GetValue().strip() == "":
                missing.append("a Fanzine Name")
            if self.LocalDirectoryRequired and self.tLocalDirectory.GetValue().strip() == "":
                missing.append("a Local Directory")
            if len(self.Datasource.Rows) == 0:
                missing.append("at least one row")
        note=""
        if missing:
            note="      Upload needs "+(missing[0] if len(missing) == 1 else ", ".join(missing[:-1])+" and "+missing[-1])
            if "a Local Directory" in missing:
                note+=f" -- type the name of this fanzine's folder in {Settings().Get('Local Directory Root Path', default='')}"
        if note != self.tUploadNote.GetLabel():
            self.tUploadNote.SetLabel(note)
            self.m_toolBarTop.Realize()     # Re-lay out the toolbar to fit the new text


    def RefreshWindow(self, DontRefreshGrid: bool=False)-> None:
        self._moveRefreshTimer.Stop()       # A full refresh supersedes any pending debounced recolor
        self.UpdateNeedsSavingFlag()
        self.UpdateDialogComponentEnabledStatus()
        self._RecomputeAnalyses()
        self._lastColoredDates=self.tDates.GetValue()
        if not DontRefreshGrid:
            self._dataGrid.RefreshWxGridFromDatasource()
        self.EnableDialogFields()


    # Lightweight refresh for per-keystroke handlers (the header text fields, ordinary cell edits): update the
    # dialog chrome immediately, but DEFER the O(n^2) re-analysis + recolor to the debounce timer so that typing
    # on a large page doesn't freeze the UI on every keystroke ("gray circle" hangs).
    def RefreshWindowDeferred(self) -> None:
        self.UpdateNeedsSavingFlag()
        self.UpdateDialogComponentEnabledStatus()
        self.EnableDialogFields()
        self._moveRefreshTimer.StartOnce(300)


    # Recompute the analyses and store each row's verdict ON THE ROW ITSELF (MisorderedReason, Misspelled).
    # Because the verdicts live on the row objects rather than in row-index sets, moving rows carries their
    # coloring along automatically and the display stays correct during a move burst.
    def _RecomputeAnalyses(self) -> None:
        # The ordering checks only make sense for a normally-ordered fanzine; skip them for Collection/Other.
        if self.Datasource.Ordering == "Normal":
            self._orderingAnalysis=AnalyzeFIPOrdering(self.Datasource.Rows, self.Datasource.ColDefs)
        else:
            self._orderingAnalysis=None

        # A Collection page holds unrelated titles, so the name-frequency mis-spelling heuristic doesn't apply.
        spellingFlaggedRows=set()
        if self.Datasource.Ordering != "Collection":
            try:
                self._spellNameCol=self.Datasource.ColDefs.index("Display Text")
            except Exception:
                self._spellNameCol=1
            declared=[self.Datasource.Name.MainName]+list(self.Datasource.Name.Othernames or [])
            spellingFlaggedRows=_AnalyzeSpelling(self.Datasource.Rows, self._spellNameCol, declared)

        # Transfer the (index-based, freshly-valid) results onto the row objects
        analysis=self._orderingAnalysis
        for i, row in enumerate(self.Datasource.Rows):
            if analysis is not None and i in analysis.YellowRows:
                row.MisorderedReason=analysis.RowReasons.get(i, "This row appears to be out of order relative to the others.")
            else:
                row.MisorderedReason=""
            row.Misspelled=i in spellingFlaggedRows


    # Lightweight refresh used after a row move: the row count is unchanged and the grid already shows the
    # right values and colors (the row-attached verdicts traveled with the moved rows), so just recompute the
    # analyses and recolor the few rows whose verdict actually changed.  This avoids both the full
    # RefreshWxGridFromDatasource rebuild and a whole-grid recolor, which are the slow parts on a large page.
    def RecolorGrid(self, SnapCursor: bool=True) -> None:
        self.UpdateNeedsSavingFlag()
        old={id(row): (row.MisorderedReason, row.Misspelled) for row in self.Datasource.Rows}
        self._RecomputeAnalyses()
        changed=[i for i, row in enumerate(self.Datasource.Rows)
                 if old.get(id(row)) != (row.MisorderedReason, row.Misspelled)]
        for r in changed:
            if r < self._dataGrid.NumRows:
                self._dataGrid.ColorCellsByValue(StartRow=r, EndRow=r)

        # The Dates range affects the out-of-range (pink) check on every Year cell, so if the Dates field has
        # changed since the last recolor, the Year column needs recoloring too.
        if self.tDates.GetValue() != self._lastColoredDates:
            self._lastColoredDates=self.tDates.GetValue()
            iYear=self.Datasource.ColHeaderIndex("year")
            if iYear != -1:
                self._dataGrid.ColorCellsByValue(StartCol=iYear, EndCol=iYear)

        # After a row move: the move deliberately doesn't carry the cell cursor step-by-step (doing so mid-burst
        # clears the row selection and kills auto-repeat). Now that the move has settled, put the cursor on the
        # moved block and keep the block selected, so the cursor isn't left behind at the original click position.
        # (SnapCursor is False when the recolor was triggered by typing rather than a row move.)
        if SnapCursor and self._dataGrid.HasSelection():
            top, left, bottom, _=self._dataGrid.SelectionBoundingBox()
            if top >= 0:
                cc=self.wxGrid.GetGridCursorCol()
                self.wxGrid.SetGridCursor(top, cc if cc >= 0 else max(left, 0))
                self._dataGrid.SelectRows(top, bottom)


    # ----------------------------------------------
    # Used to determine if anything has been updated
    def Signature(self) -> int:       
        return self.Datasource.Signature()


    def MarkAsSaved(self):
        self._savedSignature=self.Signature()
        for row in self.Datasource.Rows:
            row.IsNew=False     # Rows on the page as loaded or uploaded are no longer new
        self.UpdateNeedsSavingFlag()


    def NeedsSaving(self):       
        return self._savedSignature != self.Signature()


    # This method updates the local directory name by computing it from the fanzine name.  It only applies when creating a new fanzine index page
    def OnFanzineNameChar(self, event):
        # Now do routine character handling
        event.Skip()

        # Requests from Edie:
        # Suppress leading articles, eg The or A
        # Remove non-letter characters, eg apostrophes or commas
        # Local directories all in caps Server directories with first letters of words capitalized
        # Spaces around dashes suppressed (e.g. fanzine title of: Bangsund - Other Publications)
        # Ability to manually add text to the server and local directories (e.g. fanzine title: Cinder ; server directory Cinder-Williams)
        # Ability to manually delete text for the server and local directories (e.g. fanzine title: Prolapse / Relapse ; server directory Prolapse)

        # Pick up the current value of the fanzine name field
        fname, cursorloc=ProcessChar(self.tFanzineName.GetValue(), event.GetKeyCode(), self.tFanzineName.GetInsertionPoint())

        # Log(f"OnFanzineNameChar: Local directory name updated to '{fname}'")

        self.UpdateServerAndLocalDirNames(fname)


    def UpdateServerAndLocalDirNames(self, fname):
        # If this is a new fanzine, and if the user has not overridden the default server directory name by editing it himself, update the Server Directory name
        # Log(f"OnFanzineNameChar: {self.tServerDirectory.Enabled=}    {self._manualEditOfServerDirectoryNameBegun=}'")
        if self.tServerDirectory.Enabled and not self._manualEditOfServerDirectoryNameBegun:
            # Strip leading "The", etc
            sname=RemoveArticles(fname).strip()
            if len(sname) > 0:
                sname=re.sub("[^a-zA-Z0-9-]+", "_", sname)  # Replace all spans of not-listed chars with underscore
                sname=sname.replace(" ", "_")
            self.tServerDirectory.SetValue(sname)
            # Log(f"OnFanzineNameChar: Server directory name updated to '{sname}'")
        # If this is a new fanzine, and if the user has not overridden the default local directory name by editing it himself, update the Local Directory name
        # Log(f"OnFanzineNameChar: {self.tLocalDirectory.Enabled=}    {self._manualEditOfLocalDirectoryNameBegun=}'")
        if self.tLocalDirectory.Enabled and not self._manualEditOfLocalDirectoryNameBegun:
            # Strip leading "The", etc
            lname=RemoveArticles(fname).strip()
            lname=re.sub("[^a-zA-Z0-9-]+", "_", lname)  # Replace all spans of not-listed chars with underscore
            lname=lname.strip("_")  # Do not start or end names with underscores
            lname=lname.upper()
            self.tLocalDirectory.SetValue(lname)
            self.ColortLocalDirectory(lname)
            #Log(f"OnFanzineNameChar: Local directory name updated to '{lname}'")


    def OnFanzineNameText(self, event):

        self.ColorFanzineAndServerDirBoxes()

        self.Datasource.Name.MainName=self.tFanzineName.GetValue()
        Log(f"OnFanzineNameText: Fanzine name updated to '{self.Datasource.Name.MainName}'")
        self.UpdateServerAndLocalDirNames(self.Datasource.Name.MainName)
        self.RefreshWindowDeferred()
        # Note that we don't call self.Skip() so we don't use default processing for this event


    def OnServerDirectoryChar(self, event):
        Log(f"OnServerDirectoryChar: triggered")
        if not self.CreatingNewFanzineSeries:       # Don't allow editing unless we are creating a new fanzine series
            return

        fname, cursorloc=ProcessChar(self.tServerDirectory.GetValue(), event.GetKeyCode(), self.tServerDirectory.GetInsertionPoint())
        self.tServerDirectory.SetValue(fname)
        self.tServerDirectory.SetInsertionPoint(cursorloc)

        self._manualEditOfServerDirectoryNameBegun=True

        self.ColorFanzineAndServerDirBoxes()

        Log(f"OnServerDirectoryChar: updated to '{fname}'")
        return


    def OnButtonClickCopyServerDir(self, event):
        pyperclip.copy(self.tServerDirectory.GetValue())
        event.Skip()


    def OnLocalDirectoryChar( self, event ):
        Log(f"OnLocalDirectoryChar: triggered")
        # Only for a new fanzine, or an existing one with no local directory on record, can the local directory name be updated
        if not self._allowManualEntryOfLocalDirectoryName:
            return

        fname, cursorloc=ProcessChar(self.tLocalDirectory.GetValue(), event.GetKeyCode(), self.tLocalDirectory.GetInsertionPoint())
        self.tLocalDirectory.SetValue(fname)
        self.tLocalDirectory.SetInsertionPoint(cursorloc)

        # Pink warns that a folder of that name already exists -- which for an existing fanzine is just what's wanted
        if self.CreatingNewFanzineSeries:
            self.ColortLocalDirectory(fname)

        self._manualEditOfLocalDirectoryNameBegun=True
        self.UpdateDialogComponentEnabledStatus()       # Supplying a local directory may enable Upload
        self.EnableDialogFields()
        Log(f"OnLocalDirectoryChar: updated to '{fname}'")
        return


    def ColorFanzineAndServerDirBoxes(self):
        if self.CreatingNewFanzineSeries and self.ServerDir.lower() in self._existingFanzinesServerDirsLowerCase:
            self.tServerDirectory.SetBackgroundColour(Color.Pink)
            #self.tFanzineName.SetBackgroundColour(Color.Pink)
        else:
            self.tServerDirectory.SetBackgroundColour(Color.White)
            #self.tFanzineName.SetBackgroundColour(Color.White)


    # Color the field pink if this newly-entered name is an existing directory
    def ColortLocalDirectory(self, fname):

        localDirectoryRootPath=Settings().Get("Local Directory Root Path")
        if localDirectoryRootPath is None:
            return      # If there's no local directory supplied, there's nothing to do.

        coloritpink=False
        if localDirectoryRootPath != "":
            localDirectoryPath=localDirectoryRootPath+"/"+fname
            if os.path.isdir(localDirectoryPath):
                coloritpink=True
        if coloritpink:
            self.tLocalDirectory.SetBackgroundColour(Color.Pink)
        else:
            self.tLocalDirectory.SetBackgroundColour(Color.White)


    def OnOthernamesText(self, event):
        self.Datasource.Name.Othernames=self.tOthernames.GetValue().split("\n")


    def OnEditorsText(self, event):
        self.Datasource.Editors=self.tEditors.GetValue()
        # Remove trailing newline
        if len(self.Datasource.Editors) > 0 and self.Datasource.Editors[-1] == "\n":
            self.Datasource.Editors=self.Datasource.Editors[:-1]
        self.RefreshWindowDeferred()


    def OnDatesText(self, event):
        self.Datasource.Dates=self.tDates.GetValue()
        # Note: the deferred recolor also recolors the Year column when Dates has changed (the range check),
        # so this no longer needs the (very expensive) full-grid refresh it used to do on every keystroke.
        self.RefreshWindowDeferred()


    def OnFanzineTypeSelect(self, event):       
        self.Datasource.FanzineType=self.chFanzineType.GetItems()[self.chFanzineType.GetSelection()]
        if self.Datasource.FanzineType.lower() != "clubzine":   # If the fanzine type is changed to anything but clubzine, erase the clubname field
            self.Datasource.Clubname=""
            self.tClubname.SetValue("")
        self.RefreshWindow(DontRefreshGrid=True)

    def OnSignificanceSelect(self, event):
        self.Datasource.Significance=self.chSignificance.GetItems()[self.chSignificance.GetSelection()]
        self.RefreshWindow(DontRefreshGrid=True)


    def OnOrdering(self, event):
        self.Datasource.Ordering=self.rbOrdering.GetStringSelection()
        # Ordering mode gates the line-ordering checks, so refresh the grid coloring (not DontRefreshGrid)
        self.RefreshWindow()


    def OnClubname(self, event):
        self.Datasource.Clubname=self.tClubname.GetValue()
        self.RefreshWindowDeferred()


    #------------------
    def OnTopCommentsText(self, event):
        if self.Datasource.TopComments is not None and len(self.Datasource.TopComments) > 0:
            self.Datasource.TopComments=self.tTopComments.GetValue()
        else:
            self.Datasource.TopComments=self.tTopComments.GetValue().strip()

        self.RefreshWindowDeferred()

    # ------------------
    def OnCheckComplete(self, event):      
        self.Datasource.Complete=self.cbComplete.GetValue()
        Log(f"OnCheckComplete(): {self.Datasource.Complete=}")
        self.RefreshWindow(DontRefreshGrid=True)

    #------------------
    def OnLocaleText(self, event):
        self.Datasource.Locale=self.tLocaleText.GetValue().split("\n")
        self.RefreshWindowDeferred()

    #------------------
    # The tags are shown as a comma-separated list, or "(none)"
    def ShowTags(self) -> None:
        self.stTags.SetLabel(self.Datasource.Tags if self.Datasource.Tags != "" else "(none)")
        self.Layout()      # The Edit button follows the end of the list, so it moves when the list's length changes

    #------------------
    # Choose the page's tags from the master list (to which new ones may be added)
    def OnEditTags(self, event):
        with EditTagsDialog(self, SplitTags(self.Datasource.Tags), MasterTags().Tags) as dlg:     # (with: destroyed on Cancel, too)
            if dlg.ShowModal() != wx.ID_OK:
                return
            for tag in dlg.NewMasterTags:
                MasterTags().Add(tag)
            self.Datasource.Tags=", ".join(dlg.CheckedTags)
        self.ShowTags()
        self.RefreshWindow(DontRefreshGrid=True)

    #------------------
    def OnCreditsText(self, event):
        self.Datasource.Credits=self.tCredits.GetValue().strip()
        self.RefreshWindowDeferred()

    #-------------------
    def OnKeyDown(self, event):
        sigBefore=self.Signature()
        self._dataGrid.OnKeyDown(event) # Pass event to WxDataGrid to handle (may move/paste rows)
        self.UpdateNeedsSavingFlag()
        # If a key action changed the data (a row move or paste), the re-analysis + recolor is O(n^2), so don't
        # do it per keystroke. (Re)start a short debounce timer instead; we recolor once, after the user pauses.
        # The grid itself already does a cheap targeted repaint per step, so the block still moves responsively.
        if self.Signature() != sigBefore:
            # On a small page the re-analysis is a few ms, so recolor immediately -- colors stay live.
            # On a large page it's expensive, so debounce: one recolor after the user pauses.
            if self.Datasource.NumRows <= 150:
                self.RecolorGrid()
            else:
                self._recolorSnapCursor=True        # This was a row move: snap the cursor to the moved block when the recolor fires
                self._moveRefreshTimer.StartOnce(300)

    #-------------------
    def OnKeyUp(self, event):
        self._dataGrid.OnKeyUp(event) # Pass event to WxDataGrid to handle

    #-------------------
    # The debounce timer fired -- the user has paused (after moving rows or typing), so recolor once now.
    def OnMoveRefreshTimer(self, event):
        snap=self._recolorSnapCursor
        self._recolorSnapCursor=False
        self.RecolorGrid(SnapCursor=snap)

    #------------------
    def ColorSingleCellByValueOverride(self, icol: int, irow: int) -> None:

        # In normal rows and link rows, col 1 must be filled in
        if icol == 1:
            if self.Datasource.Rows[irow].IsNormalRow or self.Datasource.Rows[irow].IsLinkRow:
                if self.Datasource.Rows[irow][0].strip() != "":
                    if self.Datasource.Rows[irow][1].strip() == "":
                        self._dataGrid.SetCellBackgroundColor(irow, 1, Color.Pink)

        # The year, if filled in, must be within the range of dates specified by the FIP
        if self.Datasource.ColDefs[icol].Name == "Year":
            d1, d2=self.DateRange
            year=self.Datasource.Rows[irow][icol]
            # Remove question marks and interpret the rest
            year=year.replace("?", "")
            year=Int0(year)
            if year > 0:        # Ignore missing years
                if year < d1 or year > d2:
                    self._dataGrid.SetCellBackgroundColor(irow, icol, Color.Pink)

        # A messy-but-valid issue number (e.g. "102A", "XIV") is not an error, so undo the grid's default
        # int-type pink for it. This is a per-value test (independent of row order), so it always runs; an
        # unparseable value is left with the grid's default pink.
        if self.Datasource.ColDefs[icol].Name in ("WholeNum", "Whole", "Vol", "Volume", "Num", "Number"):
            val=self.Datasource.Rows[irow][icol].strip()
            if val != "" and ParseMessyNumber(val) is not None:
                self._dataGrid.SetCellBackgroundColor(irow, icol, Color.White)

        # Analysis coloring: a mis-ordered row (yellow) or a mis-spelled name (purple). The verdicts are stored
        # on the row object itself, so when rows are moved their coloring travels with them and remains correct
        # even mid-burst. Never paint over a pink cell.
        row=self.Datasource.Rows[irow]
        if row.MisorderedReason != "":
            if self._dataGrid.Grid.GetCellBackgroundColour(irow, icol) != Color.Pink:
                self._dataGrid.SetCellBackgroundColor(irow, icol, gColorMisordered)
        if icol == self._spellNameCol and row.Misspelled:
            if self._dataGrid.Grid.GetCellBackgroundColour(irow, icol) != Color.Pink:
                self._dataGrid.SetCellBackgroundColor(irow, icol, gColorMisspelling)

        # A proposed mailing is shown in its cell, though it isn't in the datasource. (The grid calls this each time it has
        # reloaded a cell.)
        if row.ProposedMailing != "" and icol == self.Datasource.ColHeaderIndex("mailing") and self.HasProposedMailing(row):
            self.wxGrid.SetCellValue(irow, icol, row.ProposedMailing)
            self.wxGrid.SetCellTextColour(irow, icol, gColorProposed)


    #------------------
    # As the mouse moves over the grid, show a tooltip on any colored (problem) cell explaining the problem.
    def OnGridMotion(self, event):
        event.Skip()
        grid=self.wxGrid
        x, y=grid.CalcUnscrolledPosition(event.GetX(), event.GetY())
        row=grid.YToRow(y)
        col=grid.XToCol(x)
        gw=grid.GetGridWindow()
        if row < 0 or col < 0:
            self._tooltipCell=None
            gw.UnsetToolTip()
            return
        if (row, col) == self._tooltipCell:
            return      # Still on the same cell -- leave the tooltip alone (avoids flicker)
        self._tooltipCell=(row, col)

        bg=grid.GetCellBackgroundColour(row, col)
        if bg == Color.Pink or bg == gColorMisordered or bg == gColorMisspelling or grid.GetCellTextColour(row, col) == gColorProposed:
            gw.SetToolTip(self.WhyIsCellColored(row, col) or "This cell has a problem that should be corrected.")
        else:
            gw.UnsetToolTip()


    #------------------
    # Return a human-readable explanation of why cell (irow, icol) is colored, or "" if there's nothing to say.
    # We branch on the cell's actual color: a light-yellow cell means its ROW is out of order (the cell's own
    # value is fine), while a pink cell means a problem with this specific value. Getting this wrong would, e.g.,
    # claim a valid "August" is "not a recognized month" just because its row happens to be out of order.
    def WhyIsCellColored(self, irow: int, icol: int) -> str:
        ds=self.Datasource
        if irow >= ds.NumRows or icol >= ds.NumCols:
            return ""
        analysis=self._orderingAnalysis
        bg=self.wxGrid.GetCellBackgroundColour(irow, icol)

        # An orange Mailing is a proposal (and its row may be out of order as well)
        if self.wxGrid.GetCellTextColour(irow, icol) == gColorProposed:
            why=(f"Proposed, not yet accepted: found {ds.Rows[irow].ProposedMailingWhy}.\n"
                 f"It won't be uploaded unless you right-click and choose Accept Proposed Mailing Info.")
            if ds.Rows[irow].MisorderedReason != "":
                why+=f"\n\n{ds.Rows[irow].MisorderedReason}"
            return why

        # A light-yellow cell only means the row is out of order -- the cell's own value is not the problem.
        # The reason is stored on the row itself, so it stays attached to the right row across moves.
        if bg == gColorMisordered:
            if ds.Rows[irow].MisorderedReason != "":
                return ds.Rows[irow].MisorderedReason
            return "This row appears to be out of order relative to the others."

        # A light-purple Display Text cell is a suspected mis-spelled fanzine name.
        if bg == gColorMisspelling:
            return "Possible mis-spelling"

        # Otherwise the cell is pink: a problem with this specific value.
        row=ds.Rows[irow]
        val=row[icol].strip() if icol < len(row.Cells) else ""
        name=ds.ColDefs[icol].Name
        ctype=ds.ColDefs[icol].Type

        # 1) The ordering analyzer's own pinks (contradiction / unparseable number) carry the most specific reason
        if analysis is not None and (irow, icol) in analysis.PinkCells:
            return analysis.CellReasons.get((irow, icol), "This value is inconsistent with the others.")

        # 2) A real link with no display text
        if icol == 1 and (row.IsNormalRow or row.IsLinkRow) and row[0].strip() != "" and val == "":
            return "This issue has a link but no display text to show for it."

        # 3) Value-based problems (the cell is pink, so the value really is bad)
        if val != "":
            if name == "Month":
                return f'"{val}" is not a recognized month.'
            if name == "Year":
                if not IsInt(val):
                    return f'"{val}" is not a valid year.'
                y=int(val)
                if y < 1926 or y > 2050:
                    return f'"{val}" is not a plausible year.'
                d1, d2=self.DateRange
                if y < d1 or y > d2:
                    return f"The year {val} is outside this fanzine's stated date range ({self.tDates.GetValue().strip()})."
            if name == "Day":
                return f'"{val}" is not a valid day of the month (1-31).'
            if ctype in ("date", "date range"):
                return "This date cannot be interpreted."
            if ctype == "int":
                return f'"{val}" is not a number.'
            if ctype == "required str":
                return "This field is required."

        return ""

    #------------------
    # Handle a change to a cell.  This is not done for each character entered, but only at the end.
    def OnGridCellChanged(self, event):       
        # If the change is to col 0 -- the URL -- then we need to queue a Delta so the change actually gets made. Save the old name.
        oldURL=""
        if event.GetCol() == 0:
            oldURL=self.Datasource.Rows[event.GetRow()][0]

        irow=event.GetRow()
        icol=event.GetCol()

        # Typing over or erasing a proposed mailing does away with it. (Done first, since the grid reloads the cell.)
        iMailing=self.Datasource.ColHeaderIndex("mailing")
        if icol == iMailing and irow < self.Datasource.NumRows:
            self.Datasource.Rows[irow].ProposedMailing=""
            self.Datasource.Rows[irow].MailingRejected=True

        self._dataGrid.OnGridCellChanged(event)  # Pass event handling to WxDataGrid

        # Any other change to an issue may change which mailing it was in
        if iMailing != -1 and icol != iMailing:
            self.ProposeMailings([self.Datasource.Rows[irow]])
            self._dataGrid.RefreshWxGridFromDatasource(StartRow=irow, EndRow=irow)

        # If needed, queue the Delta
        if icol == 0 and self.Datasource.Rows[irow].IsNormalRow:
            # If we are changing the cell's text from one filename to another, we do a rename of the file on the server.
            # But if we are inserting a link to somewhere else, the old file is left where it is, and isn't uploaded
            newurl=self.Datasource.Rows[irow][icol]
            if IsLocalFilename(newurl):
                # Two issues can't share a filename -- they would share one file on the server -- so put the old one back
                if newurl.strip().lower() in self.FilenamesInUse(exceptRow=self.Datasource.Rows[irow]):
                    self.Datasource.Rows[irow][icol]=oldURL
                    self._dataGrid.RefreshWxGridFromDatasource(StartRow=irow, EndRow=irow)
                    # (Shown once this handler has returned, rather than from inside the grid's cell-change processing)
                    wx.CallAfter(wx.MessageBox, f"'{newurl}' is already the filename of another issue on this page, so the "
                                 f"change was undone: two issues sharing a filename would share one file on the server.",
                                 "Filename already in use", wx.OK|wx.ICON_INFORMATION, parent=self)
                    return
                if IsLocalFilename(oldURL):
                    self.deltaTracker.Rename(oldURL, newurl, serverDirName=self.ServerDir, row=self.Datasource.Rows[irow])
            else:
                row=self.Datasource.Rows[irow]
                pending=self.PendingUploadName(row)
                if pending != "":
                    # Its PDF hasn't been uploaded yet: put the filename back until the user has decided (asked once this
                    # handler has returned, as above)
                    row[icol]=oldURL
                    self._dataGrid.RefreshWxGridFromDatasource(StartRow=irow, EndRow=irow)
                    wx.CallAfter(self.LinkRowAfterAsking, row, newurl, pending)
                    return
                self.deltaTracker.Forget(row)
                row.FileSourcePath=""

        if event.GetCol() == 0:    # If the Filename changes, we may need to update the PDF and the Pages columns
            self.FillInPDFColumn()
            self.FillInPagesColumn()
            # A filename change can restructure columns (add/remove/move the PDF column), so do a full refresh
            self.RefreshWindow()
        else:
            # The grid has already updated and recolored the edited cell itself; defer the expensive
            # re-analysis + analysis recoloring so a series of cell edits doesn't freeze a large page.
            self.RefreshWindowDeferred()

    #------------------
    def OnGridCellRightClick(self, event):
        # Do generic RMB on grid processing
        self._dataGrid.OnGridCellRightClick(event, self.m_GridPopup)

        # Call the RMB handler
        self.RMBHandler(event, True)

    #--------------------------
    def OnGridEditorShown(self, event):      
        # Use Generic handling
        self._dataGrid.OnGridEditorShown(event)

    # ------------------
    def OnGridLabelLeftClick(self, event):       
        self._dataGrid.OnGridLabelLeftClick(event)

    #------------------
    def OnGridLabelRightClick(self, event):       
        # Do generic RMB on grid processing
        self._dataGrid.OnGridCellRightClick(event, self.m_GridPopup)

        # Call the RMB handler
        self.RMBHandler(event, False)


    # RMB click handling for grid and grid label clicks
    def RMBHandler(self, event, isGridCellClick: bool):

        # ---- Helper fn -----
        def Enable(name: str) -> None:
            mi=self.m_GridPopup.FindItemById(self.m_GridPopup.FindItem(name))
            if mi is not None:
                mi.Enable(True)

        # Everything else remains disabled when we're outside the defined columns: only the page-level and row-level viewing items
        if self._dataGrid.clickedColumn >= self.Datasource.NumCols or \
                self._dataGrid.clickedColumn < 0 or \
                self._dataGrid.clickedRow >= self.Datasource.NumRows:      # Click is outside populated columns, on a row number or outside the populated rows
            for mi in self.m_GridPopup.GetMenuItems():
                mi.Enable(False)
            self.EnableViewingItems()
            self.m_menuItemPopupAcceptMailings.Enable(len(self.SelectedProposedMailings()) > 0)     # (Whole rows may be selected)
            self.PopupMenu(self.m_GridPopup)
            return

        self.EnableViewingItems()
        self.m_menuItemPopupAcceptMailings.Enable(len(self.SelectedProposedMailings()) > 0)

        if self._dataGrid.HasSelection():
            Enable("Copy")
            Enable("Erase Selection")
            top, left, bottom, right=self._dataGrid.SelectionBoundingBox()
            if left == right:
                Enable("Sort on Selected Column")
            if bottom-top == 1:
                if self.Datasource.Rows[top][0].lower().endswith(".pdf") and not self.Datasource.Rows[bottom][0].lower().endswith(".pdf") or \
                    not self.Datasource.Rows[top][0].lower().endswith(".pdf") and self.Datasource.Rows[bottom][0].lower().endswith(".pdf"):
                    # Enable Merge if exactly two rows are highlighted and if exactly one of them is a PDF
                    Enable("Merge Adjacent Rows")

        # There are RMB actions which happen only for a click on col 0
        if self._dataGrid.clickedColumn == 0:
            # If cell 0 contains the URL of a PDF or an HTML page, allow it to be replaced by a PDF.
            irow=self._dataGrid.clickedRow
            if irow < self.Datasource.NumRows:
                if self.Datasource.Rows[irow].IsNormalRow:
                    Enable("Replace w/new PDF")
                # If cell 0 contains a PDF, allow it to be renamed
                if IsLocalFilename(self.Datasource.Rows[irow][0]) and ".pdf" in self.Datasource.Rows[irow][0].lower():
                    Enable("Rename PDF on Server")

        # The row-based items need a row: a column-header click has clickedRow == -1 (which would index the last row)
        if self._dataGrid.clickedRow >= 0:
            row=self.Datasource.Rows[self._dataGrid.clickedRow]
            # Any issue row can be linked to somewhere else (clicked anywhere in the row)
            if row.IsNormalRow:
                Enable("Replace URL")

            # A row whose file is a PDF can have its PDF's metadata and header regenerated (clicked anywhere in the row)
            if self.RowServerFilename(row).lower().endswith(".pdf"):
                Enable("Regenerate PDF Header")

            # A row with a hyperlink in any of its cells can have them all removed (clicked anywhere in the row)
            if any(FindLinkInString(cell)[1] != "" for cell in row.Cells):
                Enable("Clear All Links")

        # The whole page's PDFs can be brought up to date once the page is on the server
        if not self.CreatingNewFanzineSeries:
            Enable("Bring Page Up to Date")

        if not isGridCellClick:
            Enable("Sort on Selected Column") # It's a label click, so sorting on the column is always OK

        if self._dataGrid.clipboard is not None:
            Enable("Paste")

        if self._dataGrid.clickedRow != -1:
            Enable("Delete Row(s)")
            Enable("Insert a Row")
            Enable("Move to Different Fanzine")

        # We enable the Add Column to Left item if we're on a column to the left of the first -- it can be off the right and a column will be added to the right
        if self._dataGrid.clickedColumn > 1:
            Enable("Insert Column to Left")

        # We only allow a column to be deleted if the cursor is in a column with more than one highlighted cell and no highlighted cells in other columns.
        if self.Datasource.Element.CanDeleteColumns:
            top, left, bottom, right=self._dataGrid.SelectionBoundingBox()
            if right == left and bottom-top > 0:
                if self._dataGrid.clickedColumn == right:
                    Enable("Delete Column")


        # We enable the Add Column to right item if we're on any existing column
        if self._dataGrid.clickedColumn > 0:        # Can't insert columns between the 1st two
            Enable("Insert Column to Right")

        if self._dataGrid.clickedRow == -1: #Indicates we're on a column header
            Enable("Rename Column")

        if self._dataGrid.clickedRow >= 0 and self._dataGrid.clickedColumn >= 0:
            Enable("Insert a Link line")

        # We only enable Extract Scanner when we're in the Notes column and there's something to extract.
        if self.Datasource.ColDefs[self._dataGrid.clickedColumn].Preferred == "Notes":
            # We only want to enable the "Extract Scanner" item if the Notes column contains scanned by information
            for row in self.Datasource.Rows:
                if self._dataGrid.clickedColumn is not None:
                    note=row[self._dataGrid.clickedColumn].lower()
                    if "scan by" in note or \
                            "scans by" in note or \
                            "scanned by" in note or \
                            "scanning by" in note or \
                            "scanned at" in note:
                        Enable("Extract Scanner")
                        break

        if self.Datasource.ColDefs[self._dataGrid.clickedColumn].Preferred == "Date" or \
                self.Datasource.ColDefs[self._dataGrid.clickedColumn].Preferred == "Dates" or \
                self.Datasource.ColDefs[self._dataGrid.clickedColumn].Preferred == "(Date)" or \
                self.Datasource.ColDefs[self._dataGrid.clickedColumn].Preferred == "(Dates)":
            if self._dataGrid.clickedRow == -1:
                Enable("Parse Date into separate columns")

        # We only enable Extract Editor when we're in the Notes column and there's something to extract.
        if self.Datasource.ColDefs[self._dataGrid.clickedColumn].Preferred == "Notes":
            # We only want to enable the "Extract Editor" item if the Notes column contains edited by information
            for row in self.Datasource.Rows:
                if self._dataGrid.clickedColumn is not None:
                    note=row[self._dataGrid.clickedColumn].lower()
                    if "edited by" in note or \
                            "editor " in note:
                        Enable("Extract Editor")
                        break

        # If this is a cell in a column tagged as IsEditable=Maybe, enable the "allow editing" popup menu item
        if self.Datasource.ColDefs[self._dataGrid.clickedColumn].IsEditable == IsEditable.Maybe:
            Enable("Allow Editing")

        Enable("Tidy Up Columns")
        Enable("Insert a Text Line")

        if self._dataGrid.clickedColumn is not None:
            if (self.Datasource.ColHeaders[self._dataGrid.clickedColumn] == "Editor" or self.Datasource.ColHeaders[self._dataGrid.clickedColumn] == "Editors") and len(self.Editors) > 0:
                Enable("Propagate Editor")

        # Pop the menu up.
        self.PopupMenu(self.m_GridPopup)


    # Enable "Show FIP in Browser" (anywhere, once the page is on the server) and "Display PDF" (a click anywhere in a row
    # with a PDF, including its row number)
    def EnableViewingItems(self) -> None:
        self.m_menuItemPopupShowFIP.Enable(not self.CreatingNewFanzineSeries)
        irow=self._dataGrid.clickedRow
        self.m_menuItemPopupDisplayPDF.Enable(0 <= irow < self.Datasource.NumRows
                                              and self.RowServerFilename(self.Datasource.Rows[irow]).lower().endswith(".pdf"))


    # A right-click on the dialog itself (outside the grid and the text boxes): only "Show FIP in Browser" applies
    def FanzineIndexPageEditGenOnContextMenu(self, event):
        for mi in self.m_GridPopup.GetMenuItems():
            mi.Enable(False)
        self.m_menuItemPopupShowFIP.Enable(not self.CreatingNewFanzineSeries)
        self.PopupMenu(self.m_GridPopup)


    # Open the clicked row's PDF in the default PDF viewer. A PDF not yet uploaded is opened from where it was added from;
    # any other is downloaded from the server to a temp file first. (In test mode, a file only on the real site is read from there.)
    def OnPopupDisplayPDF(self, event):
        irow=self._dataGrid.clickedRow
        if irow < 0 or irow >= self.Datasource.NumRows:
            return
        row=self.Datasource.Rows[irow]
        fname=self.RowServerFilename(row)
        if not fname.lower().endswith(".pdf"):
            return

        pending=any(d.Row is row and d.Verb in ("add", "replace") and not d.Uploaded for d in self.deltaTracker.Deltas)
        if pending and row.FileSourcePath and os.path.exists(row.FileSourcePath):
            localpath=row.FileSourcePath
        else:
            # Name the temp file after the real file (minus any characters illegal in a Windows filename) so the viewer shows a sensible title
            localpath=os.path.join(tempfile.mkdtemp(), re.sub(r'[<>:"/\\|?*]', "_", fname))
            with ModalDialogManager(ProgressMessage2, f"Downloading {fname}", parent=self):
                realRoot=Settings().Get("Root directory", "fanzines")
                getDir=f"/{self.RootDir}/{self.ServerDir}"
                if self.RootDir.lower() != realRoot.lower() and not FTP().FileExists(f"{getDir}/{fname}"):
                    getDir=f"/{realRoot}/{self.ServerDir}"
                ok=FTP().GetFile(getDir, fname, localpath)
            if not ok:
                LogError(f"Display PDF: could not download '{getDir}/{fname}' ({FTP().LastMessage})")
                wx.MessageBox(f"Could not download '{fname}' from the server.", "Display PDF", wx.OK|wx.ICON_ERROR, parent=self)
                return

        try:
            os.startfile(localpath)     # Windows: open in the default PDF application
        except Exception as e:
            LogError(f"Display PDF: could not open '{localpath}': {e}")
            wx.MessageBox(f"Could not open '{fname}' in the default PDF viewer.", "Display PDF", wx.OK|wx.ICON_ERROR, parent=self)


    # Open this fanzine's index page on fanac.org in the web browser. (In test mode, the test copy if there is one, else the real one.)
    def OnPopupShowFIPInBrowser(self, event):
        if self.CreatingNewFanzineSeries:
            return
        root=self.RootDir
        realRoot=Settings().Get("Root directory", "fanzines")
        if root.lower() != realRoot.lower() and not FTP().FileExists(f"/{root}/{self.ServerDir}/index.html"):
            root=realRoot
        webbrowser.open(f"https://www.fanac.org/{quote(root, safe='')}/{quote(self.ServerDir.strip(), safe='')}/")


    # ------------------
    # Extract 'scanned by' information from the Notes column, if any
    def ExtractScannerFromNotes(self):       

        if "Notes" not in self.Datasource.ColDefs:
            return
        notesCol=self.Datasource.ColDefs.index("Notes")

        # Start by adding a Scanned column to the right of the Notes column, if needed. (We check to see if one already exists.)
        if "Scanned" not in self.Datasource.ColDefs:
            # Add the Scanned column if needed
            self._dataGrid.InsertColumnMaybeQuery(notesCol, name="Scanned")

        scannedCol=self.Datasource.ColDefs.index("Scanned")
        notesCol=self.Datasource.ColDefs.index("Notes")

        # Now parse the notes looking for scanning information
        # Scanning Info will look like one of the four prefixes (Scan by, Scanned by, Scanned at, Scanning by) followed by
        #   two capitalized words
        #   or a capitalized word, then "Mc", then a capitalized word  (e.g., "Sam McDonald")
        #   or a capitalized word, then "Mac", then a capitalized word  (e.g., "Anne MacCaffrey")
        #   or "O'Neill"
        #   or a capitalized word, then a letter followed by a period, then a capitalized word  (e.g., "John W. Campbell")
        #   or a capitalized word followed by a number

        # pattern=(
        #     r"[sS](can by|cans by|canned by|canned at|canning by) ([A-Z][a-z]+) ("   # A variation of "scanned by" followed by a first name;
        #     #   This all followed by one of these:
        #     r"(?:Mc|Mac|O')[A-Z][a-z]+|"     # Celtic names
        #     r"[A-Z]\.[A-Z][a-z]+|"   # Middle initial
        #     r"[A-Z][a-z]+|" # This needs to go last because it will ignore characters after it finds a match (with "Sam McDonald" it matches "Sam Mc")
        #     r"[0-9]+)"       # Boskone 23
        # )

        pattern=r'[sS](?:can by|cans by|canned by|canned at|canning by) ([A-Z][a-z]+ (?:Mc|Mac|O\'\s?)?[A-Z][a-z]+|[A-Z]\\.[A-Z][a-z]+|[A-Z][a-z]+|[0-9]+)'

        for i in range(self.Datasource.NumRows):
            row=self.Datasource.Rows[i]
            note=row[notesCol]
            m=re.search(pattern, note)
            if m is not None:
                # Append the matched name to scanned
                if len(row[scannedCol]) > 0:
                    row[scannedCol]+="; "     # Use a semicolon separator if there was already something there
                row[scannedCol]+=m.groups()[0]

                note=re.sub(pattern, "", note)  # Delete the matched text from the note
                note=re.sub("^([ ,]*)", "", note)          # Now remove leading and trailing spans of spaces and commas from the note.
                note=re.sub("([ ,]*)$", "", note)
                row[notesCol]=note

        # And redisplay
        self._dataGrid.RefreshWxGridFromDatasource()
        self.RefreshWindow()


    def OnPopupCopy(self, event):       
        self._dataGrid.OnPopupCopy(event) # Pass event to WxDataGrid to handle
        self.RefreshWindow(DontRefreshGrid=True)


    def OnPopupPaste(self, event):       
        self._dataGrid.OnPopupPaste(event) # Pass event to WxDataGrid to handle
        self.RefreshWindow()


    # Make the selected proposed mailings part of the page
    def OnPopupAcceptMailings(self, event):
        self.wxGrid.SaveEditControlValue()
        iMailing=self.Datasource.ColHeaderIndex("mailing")
        for row in self.SelectedProposedMailings():
            row[iMailing]=row.ProposedMailing
            row.ProposedMailing=""
        self.RefreshWindow()


    def OnPopupEraseSelection(self, event):       
        # Erasing a proposed mailing rejects it
        top, left, bottom, right=self._dataGrid.LocateSelection()
        if left <= self.Datasource.ColHeaderIndex("mailing") <= right:
            for row in self.Datasource.Rows[top:bottom+1]:
                row.ProposedMailing=""
                row.MailingRejected=True
        self._dataGrid.OnPopupEraseSelection(event) # Pass event to WxDataGrid to handle
        self.RefreshWindow()


    def OnPopupDelCol(self, event):       
        if self.Datasource.Element.CanDeleteColumns:
            self._dataGrid.DeleteSelectedColumns() # Pass event to WxDataGrid to handle
        self.RefreshWindow()


    def OnPopupDelRow(self, event):       
        # Add the deletions to the delta tracker
        top, _, bottom, _=self._dataGrid.SelectionBoundingBox()
        if top == -1 or bottom == -1:
            top=self._dataGrid.clickedRow
            bottom=self._dataGrid.clickedRow
        for irow in range(top, bottom+1):
            # (Only a file of this fanzine's own is deleted with its row: not what a link points to)
            if self.Datasource.Rows[irow].IsNormalRow and not self.Datasource.Rows[irow].IsEmptyRow and IsLocalFilename(self.Datasource.Rows[irow][0]):
                self.deltaTracker.Delete(serverDirName=self.ServerDir, row=self.Datasource.Rows[irow])

        self._dataGrid.DeleteSelectedRows() # Pass event to WxDataGrid to handle
        self.RefreshWindow()


    def OnPopupInsertRow(self, event):       
        irow=self._dataGrid.clickedRow
        # Insert an empty row just before the clicked row
        rows: list[FanzineIndexPageTableRow]=[]
        if irow > 0:
            rows=self.Datasource.Rows[:irow]
        rows.append(FanzineIndexPageTableRow(self.Datasource.ColDefs))
        rows.extend(self.Datasource.Rows[irow:])
        self.Datasource.Rows=rows
        self.RefreshWindow()


    def OnPopupRenameCol(self, event):       
        self._dataGrid.OnPopupRenameCol(event) # Pass event to WxDataGrid to handle

        # Now we check the column header to see if it is one of the standard header. If so, we use the std definition for that header
        # (We have to do this here because WxDataGrid doesn't know about header semantics.)
        icol=self._dataGrid.clickedColumn
        cd=self.Datasource.ColDefs[icol]
        if cd.Name in gStdColHeaders:
            self.Datasource.ColDefs[icol]=gStdColHeaders[cd.Name]
        self._dataGrid.RefreshWxGridFromDatasource()
        self.RefreshWindow()


    # Merge a PDF into a previously non-PDF line
    def OnPopupMergeRows(self, event):
        self.wxGrid.SaveEditControlValue()
        top, _, bottom, _=self._dataGrid.SelectionBoundingBox()
        # Merge is only active when we have two rows selected and exactly one of this is a pdf.
        # We merge the filename from the PDF row into the data of the non-PDF row.  If there is a PDF column, we merge that, too.
        # Then we delete the (former) PDF column
        pdfline=top
        oldline=bottom
        if self.Datasource.Rows[bottom][0].lower().endswith(".pdf"):
            pdfline=bottom
            oldline=top
        self.Datasource.Rows[oldline][0]=self.Datasource.Rows[pdfline][0]
        pdfcol=self.Datasource.ColHeaderIndex("PDF")
        if pdfcol != -1:
            self.Datasource.Rows[oldline][pdfcol]="PDF"
        self._dataGrid.DeleteRows(pdfline)
        self._dataGrid.Grid.ClearSelection()
        self._dataGrid.RefreshWxGridFromDatasource()
        self.RefreshWindow()


    # Replace the URL of a PDF or HTML page in the 1st column with a PDF
    def OnPopupReplace(self, event):
        # Call the File Open dialog to select a single PDF file
        with wx.FileDialog(self,
                           message="Select one PDF file to replace target's existing PDF",
                           defaultDir=self.PDFSourcePath,
                           wildcard="PDF files (*.pdf)|*.pdf",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.STAY_ON_TOP) as dlg:

            if dlg.ShowModal() != wx.ID_OK:
                return  # Quit unless OK was pressed.

            filepath=dlg.Paths

        if len(filepath) != 1:     # Should never happen as there's no way to return from dlg w/o selecting pdfs or hitting cancel.  But just in case...
            return

        irow=self._dataGrid.clickedRow
        oldfile=self.Datasource.Rows[irow][0]
        newfilepath, newfilename=os.path.split(filepath[0])
        # The replacement mustn't take a filename another issue already uses: its upload would overwrite that
        # issue's file. (Keeping this row's own filename is fine -- that's an ordinary replacement.)
        if newfilename.strip().lower() in self.FilenamesInUse(exceptRow=self.Datasource.Rows[irow]):
            wx.MessageBox(f"'{newfilename}' is already the filename of another issue on this page, so uploading it would "
                          f"overwrite that issue's file on the server. Rename the replacement file and try again.",
                          "Replacement not made", wx.OK|wx.ICON_INFORMATION, parent=self)
            return
        self.Datasource.Rows[irow][0]=newfilename
        self.Datasource.Rows[irow].FileSourcePath=filepath[0]      # Point at the replacement so its page count can be read
        self.deltaTracker.Replace(oldSourceFilename=oldfile, newfilepathname=filepath[0], serverDirName=self.ServerDir, row=self.Datasource.Rows[irow])
        self.FillInPDFColumn()
        # The replacement may have a different number of pages, so clear this row's Pages cell and recompute it
        iPages=self.Datasource.ColHeaderIndex("pages")
        if iPages != -1:
            self.Datasource.Rows[irow][iPages]=""
        self.FillInPagesColumn()
        self.RefreshWindow()

        event.Skip()


    # The name of the row's own file that's still waiting to be uploaded (just added, or a replacement), or "" if there's none
    def PendingUploadName(self, row: FanzineIndexPageTableRow) -> str:
        if any(d.Row is row and d.Verb in ("add", "replace") for d in self.deltaTracker.Deltas):
            return os.path.basename(row.FileSourcePath) or row[0].strip()
        return ""


    # A link was typed over the filename of a row whose PDF hasn't been uploaded yet: if the user agrees, make the change
    def LinkRowAfterAsking(self, row: FanzineIndexPageTableRow, url: str, name: str) -> None:
        if not any(r is row for r in self.Datasource.Rows) or not self.OKToDropPendingUpload(name):
            return
        self.deltaTracker.Forget(row)
        row[0]=url
        row.FileSourcePath=""
        self.FillInPDFColumn()
        self.RefreshWindow()


    # The row is about to link somewhere else, but its own PDF hasn't been uploaded yet -- and then won't be. Ask the user.
    def OKToDropPendingUpload(self, name: str) -> bool:
        with wx.MessageDialog(self, f"This row's PDF, '{name}', hasn't been uploaded yet.\n\nIf the row links somewhere else instead, "
                                    f"that PDF won't be uploaded. (The file on your computer is left as it is.)\n\nLink the row there anyway?",
                              "PDF not yet uploaded", wx.YES_NO|wx.NO_DEFAULT|wx.ICON_WARNING) as dlg:
            return dlg.ShowModal() == wx.ID_YES


    # Link the row to a page or file somewhere else. A link to fanac.org is stored relative to this page ("../Other/x.pdf").
    # A file of the row's own that's already on the server is left there; one still waiting to be uploaded isn't uploaded
    # (the user is asked first).
    def OnPopupReplaceURL(self, event):
        self.wxGrid.SaveEditControlValue()
        irow=self._dataGrid.clickedRow
        if irow < 0 or irow >= self.Datasource.NumRows or not self.Datasource.Rows[irow].IsNormalRow:
            return
        row=self.Datasource.Rows[irow]
        with ReplaceURLDialog(self, row[0], self.ServerDir) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            url, _=LinkFromPaste(dlg.GetValue(), self.ServerDir)
        if url == "" or url == row[0].strip():
            return
        # (A fanac.org link to a file in this fanzine's own folder comes back as its plain filename)
        if IsLocalFilename(url) and url.lower() in self.FilenamesInUse(exceptRow=row):
            wx.MessageBox(f"'{url}' is already the file of another issue on this page.", "URL not replaced", wx.OK|wx.ICON_INFORMATION, parent=self)
            return
        pending=self.PendingUploadName(row)
        if pending != "" and not self.OKToDropPendingUpload(pending):
            return
        self.deltaTracker.Forget(row)
        row[0]=url
        row.FileSourcePath=""
        self.FillInPDFColumn()
        self.RefreshWindow()


    # Rename the PDF on the server. This does not change its name locally
    def OnPopupRenamePDF(self, event):
        oldname=self.Datasource.Rows[self._dataGrid.clickedRow][0]
        with wx.TextEntryDialog(self, 'Enter the newname of the pdf: ', 'Rename a PDF on the server', value=oldname) as dlg:     # (with: destroyed on Cancel, too)
            #dlg.SetValue("Turn a cell into a link")
            if dlg.ShowModal() != wx.ID_OK:
                event.Skip()
                return
            newname=dlg.GetValue()

        if newname == "" or newname == oldname:
            event.Skip()
            return

        irow=self._dataGrid.clickedRow
        if newname.strip().lower() in self.FilenamesInUse(exceptRow=self.Datasource.Rows[irow]):
            wx.MessageBox(f"'{newname}' is already the filename of another issue on this page, so renaming this file to it "
                          f"would overwrite that issue's file on the server.", "Not renamed", wx.OK|wx.ICON_INFORMATION, parent=self)
            event.Skip()
            return
        self.Datasource.Rows[irow][0]=newname
        self.RefreshWindow()
        self.deltaTracker.Rename(oldname, newname, serverDirName=self.ServerDir, row=self.Datasource.Rows[irow])

        event.Skip()


    # ------------------
    # Move the selected row(s) -- their cells and the server files they point to -- to a different fanzine's FIP.
    # If the named fanzine already exists, the rows are added to it and both pages are uploaded immediately.
    # If it does not, a new-fanzine dialog is opened (like Add New Fanzine) pre-loaded with the rows and the server
    # directory name; the move becomes permanent only when the user uploads it. Either way the target dialog is
    # left open so the user can continue editing.
    @GuardReentry
    def OnPopupMoveToFanzine(self, event):
        self.wxGrid.SaveEditControlValue()

        # Identify the selected rows: the selected row range if there is one, else the clicked row
        top, _, bottom, _=self._dataGrid.SelectionBoundingBox()
        if top == -1 or bottom == -1:
            top=bottom=self._dataGrid.clickedRow
        if top < 0 or top >= self.Datasource.NumRows:
            return
        bottom=min(bottom, self.Datasource.NumRows-1)
        movedRows=[self.Datasource.Rows[i] for i in range(top, bottom+1) if not self.Datasource.Rows[i].IsEmptyRow]
        if len(movedRows) == 0:
            return

        # Rows with changes not yet uploaded can't be moved: their files aren't on the server yet
        movedIds={id(r) for r in movedRows}
        if any(delta.Row is not None and id(delta.Row) in movedIds for delta in self.deltaTracker.Deltas):
            wx.MessageBox("Some of the selected rows have changes which have not yet been uploaded. "
                          "Upload this page first, then move them.", "Move to Different Fanzine", parent=self)
            return

        # Ask for the target fanzine's server directory
        dlg=wx.TextEntryDialog(self, "New Fanzine's Server Directory Name?", "Move to Different Fanzine")
        ok=dlg.ShowModal() == wx.ID_OK
        targetDir=dlg.GetValue().strip()
        dlg.Destroy()
        if not ok or targetDir == "":
            return      # Cancel -- or OK with nothing entered -- just closes the dialog

        if targetDir.lower() == self.ServerDir.lower():
            wx.MessageBox("That is this fanzine's own directory.", "Move to Different Fanzine", parent=self)
            return

        # Check the server to see whether the target fanzine already exists (same lookup order as page loading).
        # The probes are FTP round-trips, so show a progress message rather than silently freezing the UI.
        realRoot=Settings().Get("Root directory", "fanzines")
        with ModalDialogManager(ProgressMessage2, f"Checking the server for {targetDir}", parent=self):
            exists=FTP().FileExists(f"/{self.RootDir}/{targetDir}/index.html")
            if not exists and self.RootDir.lower() != realRoot.lower():
                exists=FTP().FileExists(f"/{realRoot}/{targetDir}/index.html")

        if exists:
            # ---- Existing fanzine: move the rows and files, upload both pages, leave the target dialog open ----
            fipw=FanzineIndexPageWindow(None, serverDir=targetDir)
            if fipw.failure:
                wx.MessageBox(f"Unable to load {targetDir}", "Move to Different Fanzine", parent=self)
                fipw.Destroy()
                return

            # Check for filename collisions in the target before doing anything permanent
            renames=self.ResolveTargetFilenameCollisions(movedRows, targetDir)
            if renames is None:
                fipw.Destroy()
                return      # The user declined a rename: the whole move is aborted; nothing has been changed

            self.CopyRowsIntoTarget(fipw, movedRows, renames)
            fipw.RefreshWindow()        # Make the appended rows visible in the target dialog

            moved, why=self.MoveRowFilesOnServer(movedRows, targetDir, renames, fipw)
            if moved is None:
                wx.MessageBox(f"The move was stopped because {why}. Any files already copied to {targetDir} have been removed, "
                              f"so nothing has been changed.", "Move to Different Fanzine", parent=self)
                fipw.Destroy()
                return

            fipw.OnUpload(None)
            if not fipw._uploaded:
                self.UndoMovedFiles(moved)
                wx.MessageBox(f"The upload of {targetDir} failed, so the move has been undone (the files copied there have "
                              f"been removed). Neither index page has been changed.", "Move to Different Fanzine", parent=self)
                fipw.Destroy()
                return

            if self.RemoveMovedRowsAndUploadSource(movedRows):
                self.FinishMovedFiles(moved)
            else:
                wx.MessageBox(f"The issues have been added to {targetDir}, but this page could not be uploaded, so it still lists "
                              f"them too. Their files are in both places, so both pages' links work; upload this page again to "
                              f"finish (the original files will then be left unused on the server).",
                              "Move to Different Fanzine", parent=self)

            fipw.ShowModal()        # Leave the target dialog open for further editing
            if fipw.CFL is not None:
                self.MovedTargetCFLs.append(fipw.CFL)
            fipw.Destroy()

        else:
            # ---- New fanzine: open a new-fanzine dialog pre-loaded; the move happens when the user uploads it ----
            fipw=FanzineIndexPageWindow(None, ExistingFanzinesServerDirs=list(self._existingFanzinesServerDirsLowerCase))
            fipw.tServerDirectory.ChangeValue(targetDir)
            fipw._manualEditOfServerDirectoryNameBegun=True     # Typing the fanzine name must not overwrite the directory name
            self.CopyRowsIntoTarget(fipw, movedRows, {})
            fipw._dataGrid.RefreshWxGridFromDatasource()
            fipw.RefreshWindow()

            # The move becomes permanent only when the new fanzine is successfully uploaded. If the user just
            # closes the dialog without uploading, nothing has changed anywhere.
            def FinishMove() -> None:
                fipw.PostUploadCallback=None                        # Run only once
                actualTarget=fipw.ServerDir                         # The user may have edited the directory name
                moved, why=self.MoveRowFilesOnServer(movedRows, actualTarget, {}, fipw)
                if moved is None:
                    # (The new fanzine's page has already been uploaded, listing the moved issues)
                    wx.MessageBox(f"{actualTarget} has been created, but the move was stopped because {why}, and the files "
                                  f"already copied there have been removed. So {actualTarget}'s page lists issues whose files "
                                  f"aren't there; this page is unchanged. Delete those rows from {actualTarget}, or fix the "
                                  f"problem and move them again.", "Move to Different Fanzine", parent=fipw)
                    return
                if self.RemoveMovedRowsAndUploadSource(movedRows):
                    self.FinishMovedFiles(moved)
                else:
                    wx.MessageBox(f"The issues have been added to {actualTarget}, but this page could not be uploaded, so it "
                                  f"still lists them too. Their files are in both places, so both pages' links work; upload "
                                  f"this page again to finish (the original files will then be left unused on the server).",
                                  "Move to Different Fanzine", parent=fipw)
            fipw.PostUploadCallback=FinishMove

            fipw.ShowModal()
            if fipw.CFL is not None:
                self.MovedTargetCFLs.append(fipw.CFL)
            fipw.Destroy()


    # The server filename a row points to, or "" if it has none (text rows, link rows, external URLs, empty)
    @staticmethod
    def RowServerFilename(row: FanzineIndexPageTableRow) -> str:
        if not row.IsNormalRow or not IsLocalFilename(row.Cells[0]):
            return ""
        return row.Cells[0].strip()


    # Check each moved row's file for a name collision in the target directory, offering an Explorer-style
    # rename ("name (1).ext") for each collision. Returns {id(row): newname} (possibly empty), or None if the
    # user declined a rename, which aborts the whole move. Nothing here changes the server.
    # The FTP probing is done first, under a progress message (it's a set of server round-trips which would
    # otherwise silently freeze the UI); the user is asked about any collisions afterwards.
    def ResolveTargetFilenameCollisions(self, movedRows: list[FanzineIndexPageTableRow], targetDir: str) -> dict|None:
        realRoot=Settings().Get("Root directory", "fanzines")

        def ExistsInTarget(fn: str) -> bool:
            if FTP().FileExists(f"/{self.RootDir}/{targetDir}/{fn}"):
                return True
            return self.RootDir.lower() != realRoot.lower() and FTP().FileExists(f"/{realRoot}/{targetDir}/{fn}")

        # Phase 1: probe the server for collisions and compute a free alternative name for each
        collisions: list=[]     # (row, fname, proposed newname)
        with ModalDialogManager(ProgressMessage2, f"Checking {targetDir} for filename collisions", parent=self) as pm:
            for row in movedRows:
                fname=self.RowServerFilename(row)
                if fname == "":
                    continue
                pm.Update(f"Checking {fname}")
                if not ExistsInTarget(fname):
                    continue
                base, ext=os.path.splitext(fname)
                n=1
                newname=f"{base} ({n}){ext}"
                while ExistsInTarget(newname):
                    n+=1
                    newname=f"{base} ({n}){ext}"
                collisions.append((row, fname, newname))

        # Phase 2: ask the user about each collision
        renames: dict={}
        for row, fname, newname in collisions:
            dlg=wx.MessageDialog(self, f"'{fname}' already exists in {targetDir}.\n\nRename the incoming file to '{newname}'?",
                                 "Filename collision", wx.YES_NO|wx.ICON_QUESTION)
            rslt=dlg.ShowModal()
            dlg.Destroy()
            if rslt != wx.ID_YES:
                return None
            renames[id(row)]=newname
        return renames


    # Copy the moved rows' cells into the target FIP's datasource, adding columns to the target as needed.
    # Columns 0 and 1 (filename and display text) are structural on every page and are copied positionally;
    # the rest are matched by canonicized column name.
    def CopyRowsIntoTarget(self, fipw: FanzineIndexPageWindow, movedRows: list[FanzineIndexPageTableRow], renames: dict) -> None:
        targetds=fipw.Datasource
        colmap={0: 0, 1: 1}
        for i, cd in enumerate(self.Datasource.ColDefs):
            if i < 2:
                continue
            name=CanonicizeColumnHeaders(cd.Name)
            ti=targetds.ColHeaderIndex(name)
            if ti == -1:
                newcd=gStdColHeaders[name] if name in gStdColHeaders else ColDefinition(cd.Name, Type=cd.Type, Width=cd.Width)
                targetds.InsertColumn2(targetds.NumCols, newcd)
                ti=targetds.NumCols-1
            colmap[i]=ti

        # Drop any trailing empty rows from the target, then append the moved rows
        while targetds.Rows and targetds.Rows[-1].IsEmptyRow:
            targetds.Rows.pop()

        for row in movedRows:
            newrow=FanzineIndexPageTableRow(targetds.ColDefs)
            for si, ti in colmap.items():
                if si < len(row.Cells):
                    newrow[ti]=row.Cells[si]
            newrow.IsTextRow=row.IsTextRow
            newrow.IsLinkRow=row.IsLinkRow
            if id(row) in renames:
                newrow[0]=renames[id(row)]
            targetds.Rows.append(newrow)


    # Re-do the metadata and page header of the selected rows' PDFs on the server, from the page as it is now -- e.g. after the
    # fanzine's or an issue's name or date has changed, or for a PDF uploaded before FanzinesEditor added headers.
    def OnPopupRegeneratePDFHeader(self, event):
        self.wxGrid.SaveEditControlValue()
        top, _, bottom, _=self._dataGrid.SelectionBoundingBox()
        if top == -1 or bottom == -1:
            top=bottom=self._dataGrid.clickedRow
        if top < 0 or top >= self.Datasource.NumRows:
            return
        bottom=min(bottom, self.Datasource.NumRows-1)
        rows=[r for r in self.Datasource.Rows[top:bottom+1] if self.RowServerFilename(r).lower().endswith(".pdf")]
        if len(rows) == 0:
            return

        # A row with changes not yet uploaded doesn't match its file on the server (which may not even be there yet)
        pendingIds={id(delta.Row) for delta in self.deltaTracker.Deltas if delta.Row is not None}
        if any(id(r) in pendingIds for r in rows):
            wx.MessageBox("Some of the selected rows have changes which have not yet been uploaded. "
                          "Upload this page first, then regenerate their headers.", "Regenerate PDF Header", parent=self)
            return

        self.RestampRowsAndReport(rows, "Regenerate PDF Header")


    # Re-do the metadata and page header of every one of this fanzine's PDFs whose header version is below PDF_HEADER_VERSION,
    # leaving the rest alone. Uploading the page afterwards records their versions, and with them the fanzine's on the Classic list.
    def OnPopupBringPageUpToDate(self, event):
        self.wxGrid.SaveEditControlValue()
        pdfRows=[r for r in self.Datasource.Rows if self.RowServerFilename(r).lower().endswith(".pdf")]
        stale=[r for r in pdfRows if r.HeaderVersion < PDF_HEADER_VERSION]
        if len(stale) == 0:
            wx.MessageBox(f"The {Pluralize(len(pdfRows), 'PDF')} on this page {'is' if len(pdfRows) == 1 else 'are'} already up to date.",
                          "Bring Page Up to Date", parent=self)
            return

        # A row with changes not yet uploaded doesn't match its file on the server (which may not even be there yet)
        pendingIds={id(delta.Row) for delta in self.deltaTracker.Deltas if delta.Row is not None}
        if any(id(r) in pendingIds for r in stale):
            wx.MessageBox("Some of this page's PDFs have changes which have not yet been uploaded. "
                          "Upload this page first, then bring it up to date.", "Bring Page Up to Date", parent=self)
            return

        with wx.MessageDialog(self, f"{len(stale)} of the {Pluralize(len(pdfRows), 'PDF')} on this page {'is' if len(stale) == 1 else 'are'} not up to date. "
                                    f"Re-do {'its' if len(stale) == 1 else 'their'} metadata and page header now?\n\n"
                                    f"Each one is downloaded, updated and uploaded again, so this may take a while.",
                              "Bring Page Up to Date", wx.YES_NO|wx.ICON_QUESTION) as dlg:
            if dlg.ShowModal() != wx.ID_YES:
                return
        self.RestampRowsAndReport(stale, "Bring Page Up to Date")


    # Re-do the metadata and page header of these rows' PDFs (this fanzine's own, already on the server), recording each one's
    # header version, then say how it went
    def RestampRowsAndReport(self, rows: list[FanzineIndexPageTableRow], title: str) -> None:
        versionsBefore=[r.HeaderVersion for r in rows]
        failures: list[str]=[]
        headerProblems: list[str]=[]
        with ModalDialogManager(ProgressMessage2, "Regenerating PDF headers", parent=self) as pm:
            for i, r in enumerate(rows):
                fname=self.RowServerFilename(r)
                pm.Update(f"Regenerating the metadata and header of {fname}"+(f" ({i+1} of {len(rows)})" if len(rows) > 1 else ""))
                problemsBefore=len(headerProblems)
                why=self.RestampPdfOnServer(r, fname, self, self.ServerDir, fname, headerProblems)
                if why != "":
                    Log(f"RestampRowsAndReport: {why}", isError=True)
                    failures.append(why)
                    continue
                r.HeaderVersion=PDF_HEADER_VERSION if len(headerProblems) == problemsBefore else 0
                FTPLog().AppendItemVerb("regenerate pdf header", f"{Tagit('Filename', fname)} {Tagit('ServerDir', self.ServerDir)} "
                                                                 f"{Tagit('RootDir', self.RootDir)}", Flush=True)

        done=len(rows)-len(failures)-len(headerProblems)
        msg=f"The metadata and page header of {Pluralize(done, 'PDF')} {'was' if done == 1 else 'were'} regenerated."
        if headerProblems:
            msg+=("\n\nThese got new metadata, but their page header could not be added (the log has the details):\n"+
                  "\n".join(headerProblems))
        if failures:
            msg+="\n\nThese could not be regenerated:\n"+"\n".join(failures)
        if [r.HeaderVersion for r in rows] != versionsBefore:
            msg+="\n\nUpload this page to record which of its PDFs are now up to date."
            self.RefreshWindow(DontRefreshGrid=True)        # (The page now needs uploading)
        wx.MessageBox(msg, title, wx.OK|(wx.ICON_WARNING if failures or headerProblems else wx.ICON_INFORMATION), parent=self)


    # The main window's Bring Up to Date, for this fanzine (whose window is never shown): re-do its PDFs whose header version
    # is below PDF_HEADER_VERSION, then re-write its page if that changed any of their versions, or if the page was written in
    # an earlier format than FIP_FORMAT_VERSION. Nothing on the page has changed, so it keeps its Updated date. entry is the
    # fanzine's entry on the Classic list. ctl is the walk's progress window (BringUpToDateProgress); after each PDF, the walk
    # stops if the user has asked it to. Sets self.CFL to the fanzine's entry for the Classic list, recording how far up to
    # date it now is (None if the page couldn't be re-written). Returns what went wrong, if anything.
    # A PDF which can't be brought up to date however often it's tried (it isn't on the server, isn't a readable PDF, or
    # can't take a header) stays below PDF_HEADER_VERSION. So that later runs don't try them all again, once every one of the
    # PDFs has been tried under this version with no failure which trying again might fix, the list records that
    # (TriedPdfVersion), and later runs leave the fanzine's PDFs alone until PDF_HEADER_VERSION goes up.
    def BringUpToDate(self, ctl, entry: ClassicFanzinesLine) -> list[str]:
        problems: list[str]=[]
        stale=[r for r in self.Datasource.Rows if self.RowServerFilename(r).lower().endswith(".pdf") and r.HeaderVersion < PDF_HEADER_VERSION]
        if entry.TriedPdfVersion >= PDF_HEADER_VERSION:
            stale=[]        # (All tried already: what's left can't be done)
        versionsBefore=[r.HeaderVersion for r in stale]
        triedAll=True       # Every stale PDF tried, with no failure which might go away if tried again
        for i, r in enumerate(stale):
            ctl.SetPdfsRemaining(len(stale)-i)
            fname=self.RowServerFilename(r)
            ctl.Update(f"{self.ServerDir}/{fname}")
            headerProblems: list[str]=[]
            why=self.RestampPdfOnServer(r, fname, self, self.ServerDir, fname, headerProblems)
            if why != "":
                Log(f"BringUpToDate: {why}", isError=True)
                problems.append(f"{self.ServerDir}: {why}")
                if not self.RestampFailureIsPermanent:
                    triedAll=False
            else:
                r.HeaderVersion=PDF_HEADER_VERSION if len(headerProblems) == 0 else 0
                problems.extend(f"{self.ServerDir}: {x}" for x in headerProblems)
                FTPLog().AppendItemVerb("regenerate pdf header", f"{Tagit('Filename', fname)} {Tagit('ServerDir', self.ServerDir)} "
                                                                 f"{Tagit('RootDir', self.RootDir)}", Flush=True)
                ctl.LogItem(f"    {fname}"+("" if len(headerProblems) == 0 else " (metadata only: its header couldn't be added)"))
            if ctl.Checkpoint():
                triedAll=triedAll and i == len(stale)-1     # (Stopped with PDFs not yet tried)
                break
        ctl.SetPdfsRemaining(0)

        rewritten=False
        if [r.HeaderVersion for r in stale] != versionsBefore or entry.DoneFipVersion < FIP_FORMAT_VERSION:
            ctl.Update(f"Uploading {self.ServerDir}'s page")
            if not FTP().BackupServerFile(f"/{self.RootDir}/{self.ServerDir}/index.html"):
                problems.append(f"{self.ServerDir}: its page could not be backed up, so it wasn't re-written ({FTP().LastMessage})")
                self.CFL=None
                return problems
            # A page with no Updated date of its own gets the Classic list's for it, rather than today's
            if not (isinstance(self.Datasource.Updated.Date, datetime) and self.Datasource.Updated.Date.year > 1900) and entry._updated is not None:
                self.Datasource.Updated=entry.Updated
            if not self.Datasource.PutFanzineIndexPage(self.RootDir, self.ServerDir, keepUpdated=True):
                problems.append(f"{self.ServerDir}: its page could not be uploaded")
                self.CFL=None
                return problems
            FTPLog().AppendItemVerb("bring FIP up to date", f"{Tagit('RootDir', self.RootDir)} {Tagit('ServerDir', self.ServerDir)}", Flush=True)
            self.MarkAsSaved()
            rewritten=True

        cfl=CFLFromPage(self.Datasource, self.ServerDir)
        cfl._updated=None       # (The fanzine hasn't changed: the Classic list keeps its own Updated date)
        cfl.DoneFipVersion=FIP_FORMAT_VERSION if rewritten else entry.DoneFipVersion
        if cfl.DonePdfVersion < PDF_HEADER_VERSION:     # (Once they're all up to date there's nothing to record)
            cfl.TriedPdfVersion=PDF_HEADER_VERSION if triedAll else entry.TriedPdfVersion
        self.CFL=cfl
        return problems


    # The fanzine-level values that go into its PDFs' metadata and page headers, taken from this dialog as the upload takes them
    def PdfFanzineInfo(self) -> dict:
        return dict(editors=self.tEditors.GetValue().replace("\n", "<br>"),
                    mainName=FanzineNames(self.tFanzineName.GetValue(), self.tOthernames.GetValue()).MainName,
                    country=self.tLocaleText.GetValue(),
                    fanzineType=self.chFanzineType.Items[self.chFanzineType.GetSelection()],
                    clubname=self.tClubname.GetValue())


    # Re-do the metadata and page header of one of this fanzine's PDFs which is already on the server: download it, prepare
    # a new copy for the fanzine 'target' describes (this one, or the one it's being moved to), and upload that copy as
    # targetDir/newname. In test mode a file which is only on the real site is read from there -- the real site is never
    # changed. Returns "" on success, else what went wrong. A header which couldn't be added goes into headerProblems.
    def RestampPdfOnServer(self, row: FanzineIndexPageTableRow, fname: str, target: FanzineIndexPageWindow, targetDir: str, newname: str,
                           headerProblems: list[str]) -> str:
        # Set when it fails in a way which trying again won't fix (the file isn't there, or isn't a readable PDF)
        self.RestampFailureIsPermanent=False
        realRoot=Settings().Get("Root directory", "fanzines")
        getDir=f"/{self.RootDir}/{self.ServerDir}"
        if not FTP().FileExists(f"{getDir}/{fname}"):
            if self.RootDir.lower() == realRoot.lower() or not FTP().FileExists(f"/{realRoot}/{self.ServerDir}/{fname}"):
                self.RestampFailureIsPermanent=True
                return f"{fname} is not on the server"
            getDir=f"/{realRoot}/{self.ServerDir}"
        fd, localpath=tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        copyfilepath=""
        try:
            if not FTP().GetFile(getDir, fname, localpath):
                return f"{fname} could not be downloaded ({FTP().LastMessage})"
            copyfilepath, headerProblem=PrepareIssuePdf(localpath, row, self.Datasource.ColDefs, targetDir, **target.PdfFanzineInfo())
            if copyfilepath == "":
                if PdfLibraryMissing():
                    return f"{fname} could not be prepared: {PdfLibraryMissingMessage}"
                self.RestampFailureIsPermanent=True
                return f"{fname} could not be read as a PDF (the log has the details)"
            if headerProblem != "":
                headerProblems.append(f"{newname} ({headerProblem})")
            # (In test mode a target fanzine which is only on the real site has no test directory yet)
            if not FTP().SetDirectory(f"/{self.RootDir}/{targetDir}", Create=True):
                return f"the directory /{self.RootDir}/{targetDir} could not be created ({FTP().LastMessage})"
            if not FTP().PutFile(copyfilepath, f"/{self.RootDir}/{targetDir}/{newname}"):
                return f"{newname} could not be uploaded ({FTP().LastMessage})"
            return ""
        finally:
            for f in (localpath, copyfilepath):
                try:
                    if f != "" and os.path.exists(f):
                        os.remove(f)
                except Exception as e:
                    Log(f"RestampPdfOnServer: could not delete temporary file {f}: {e}")


    # Copy the moved rows' files on the server from this fanzine's directory into the target's. A PDF is re-done for the
    # target fanzine on the way (its metadata and page header name the fanzine it's in); if that can't be done, it's copied
    # as it is, and listed as having an out-of-date header. Nothing is deleted here: the originals stay until this page has
    # been uploaded without them (FinishMovedFiles), so both live pages always link files that exist.
    # In test mode a file may exist only under the real root; it is then copied from there (the real root is never changed).
    # Returns (what was done, "") -- or, if a file couldn't be copied, (None, why) after removing the copies already made.
    def MoveRowFilesOnServer(self, movedRows: list[FanzineIndexPageTableRow], targetDir: str, renames: dict,
                             target: FanzineIndexPageWindow) -> tuple[MovedFiles|None, str]:
        realRoot=Settings().Get("Root directory", "fanzines")
        moved=MovedFiles()
        headerProblems: list[str]=[]
        why=""
        with ModalDialogManager(ProgressMessage2, f"Moving files to {targetDir}", parent=self) as pm:
            for row in movedRows:
                fname=self.RowServerFilename(row)
                if fname == "":
                    continue
                newname=renames.get(id(row), fname)
                src=f"/{self.RootDir}/{self.ServerDir}/{fname}"
                dst=f"/{self.RootDir}/{targetDir}/{newname}"
                pm.Update(f"Moving {fname}")
                srcHere=FTP().FileExists(src)
                if not srcHere and self.RootDir.lower() == realRoot.lower():
                    why=f"{fname} is not on the server"
                    break
                copied=False
                if fname.lower().endswith(".pdf"):
                    problem=self.RestampPdfOnServer(row, fname, target, targetDir, newname, headerProblems)
                    copied=problem == ""
                    if not copied:
                        Log(f"MoveRowFilesOnServer: {problem}; copying {fname} without updating it", isError=True)
                        headerProblems.append(f"{newname} ({problem})")
                if not copied:
                    fromDir=f"/{self.RootDir}/{self.ServerDir}" if srcHere else f"/{realRoot}/{self.ServerDir}"
                    copied=FTP().CopyAndRenameFile(fromDir, fname, f"/{self.RootDir}/{targetDir}", newname, Create=True)
                if not copied:
                    why=f"{fname} could not be copied to {targetDir} ({FTP().LastMessage})"
                    break
                moved.Copied.append(dst)
                if srcHere:
                    moved.Originals.append(src)
                moved.Moves.append((src, dst))

            if why != "":
                Log(f"MoveRowFilesOnServer: {why}", isError=True)
                self.UndoMovedFiles(moved)
                return None, why

        if headerProblems:
            wx.MessageBox("The files were moved, but the page headers of these PDFs could not be updated for their new fanzine "
                          "(the log has the details):\n\n"+"\n".join(headerProblems),
                          "Move to Different Fanzine", wx.OK|wx.ICON_INFORMATION, parent=self)
        return moved, ""


    # Undo MoveRowFilesOnServer: delete the copies it made in the target directory (whose page doesn't link them)
    def UndoMovedFiles(self, moved: MovedFiles) -> None:
        for dst in moved.Copied:
            if not FTP().DeleteFile(dst):
                Log(f"UndoMovedFiles: could not delete the copy {dst} (it's unused): {FTP().LastMessage}", isError=True)
        moved.Copied=[]


    # Finish a move once this page has been uploaded without the moved rows: delete the originals, which nothing links now
    def FinishMovedFiles(self, moved: MovedFiles) -> None:
        for src in moved.Originals:
            if not FTP().DeleteFile(src):
                Log(f"FinishMovedFiles: could not delete {src} (it's no longer linked, so it's just unused): {FTP().LastMessage}", isError=True)
        for src, dst in moved.Moves:
            FTPLog().AppendItemVerb("move file", f"{Tagit('From', src)} {Tagit('To', dst)}", Flush=True)


    # Remove the moved rows from this page and upload it. Note that no delete-deltas are queued: the files were
    # copied to the target's directory, and the originals are deleted by FinishMovedFiles once this succeeds.
    # Returns True if the page was uploaded.
    def RemoveMovedRowsAndUploadSource(self, movedRows: list[FanzineIndexPageTableRow]) -> bool:
        movedIds={id(r) for r in movedRows}
        self.Datasource.Rows=[r for r in self.Datasource.Rows if id(r) not in movedIds]
        self.RefreshWindow()
        self.OnUpload(None)
        self.RefreshWindow()
        return not self.NeedsSaving()       # (A successful upload marks the page as saved)


    # Clear links in the selected row
    def OnPopupClearAllLinks(self, event):
        row=self.Datasource.Rows[self._dataGrid.clickedRow]
        for i, col in enumerate(row.Cells):
            before, link, target, aft=FindLinkInString(col)
            if link != "":
                row[i]=before+target+aft

        self._dataGrid.RefreshWxGridFromDatasource()
        self.RefreshWindow()


    # Insert a link line (a row which is just a link) above the clicked row
    def OnPopupInsertLinkLine(self, event):
        irow=self._dataGrid.clickedRow
        icol=self._dataGrid.clickedColumn
        if irow == -1 or icol == -1:
            event.Skip()
            return

        # Ask before inserting anything, so that Cancel leaves the page as it was
        with wx.TextEntryDialog(self, 'URL:', 'Insert a Link line') as dlg:     # (with: destroyed on Cancel, too)
            if dlg.ShowModal() != wx.ID_OK:
                event.Skip()
                return
            # Any form of link is accepted -- even a pasted HTML link, whose text is then offered as the text to show
            url, linktext=LinkFromPaste(dlg.GetValue(), self.ServerDir, decode=False)
        if url == "":
            event.Skip()
            return
        with wx.TextEntryDialog(self, 'Enter the text to be shown for the link: ', 'Insert a Link line', value=linktext or url) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                event.Skip()
                return
            text=dlg.GetValue().strip() or url

        if irow > self.Datasource.NumRows:
            self._dataGrid.ExpandDataSourceToInclude(irow, 0)   # If we're inserting past the end of the datasource, insert empty rows as necessary to fill in between
        self._dataGrid.InsertEmptyRows(irow, 1)     # Insert the new empty row
        row=self.Datasource.Rows[irow]

        # A link row is written to the page from just two cells -- the URL (col 0) and the text shown (col 1) -- and is
        # displayed that way, too, so those are the cells to fill in and allow editing of
        row[0]=url
        row[1]=text
        row.IsLinkRow=True
        for icol in (0, 1):
            self._dataGrid.AllowCellEdit(irow, icol)
        self._dataGrid.RefreshWxGridFromDatasource()
        self.RefreshWindow()


    # Sort a mailing column.  They will typically be an APA name follwoed by a mailing number, sometimes sollowed by a letter
    @staticmethod
    def MailingSort(h: str) -> int:
        if len(h.strip()) == 0:
            return 0
        # First, strip the surrounding HTML
        h=RemoveHyperlink(h)
        m=re.match(r"^[ a-zA-Z0-9-]* ([0-9]+)[a-zA-Z]?\s*$", h)
        if m:
            return Int0(m.groups()[0])
        return 0


    def OnPopupSortOnSelectedColumn(self, event):
        self.wxGrid.SaveEditControlValue()
        # We already know that only a single column is selected because that's the only time this menu item is enabled and can be called
        col=self._dataGrid.clickedColumn
        colname=self.Datasource.ColDefs[col].Name
        rows=self.Datasource.Rows

        if colname.lower() == "mailing":
            # An APA mailing column: sort by the mailing number (including the proposed ones)
            rows.sort(key=lambda x: self.MailingSort(x[col] or x.ProposedMailing))
        elif all([(x[col] == "" or IsInt(x[col])) for x in rows]):
            # A pure-integer column (e.g. Year, Pages): straight numeric sort
            rows.sort(key=lambda x: Int0(x[col]))
        elif all([(x[col] == "" or MonthNameToInt(x[col]) is not None) for x in rows]):
            # A month column: chronological, not alphabetical
            rows.sort(key=lambda x: ZeroIfNone(MonthNameToInt(x[col])))
        elif colname in ("WholeNum", "Whole", "Vol", "Volume", "Num", "Number"):
            # A (possibly messy) issue-number column: 102A, roman numerals, decimals, ...
            rows.sort(key=lambda x: SortMessyNumber(x[col]))
        elif colname in ("Editor", "Editors", "Author", "Authors"):
            # A person-name column: sort by last name, case-insensitively
            rows.sort(key=lambda x: SortPersonsName(x[col]).lower())
        else:
            # Any other text column: alphabetical, ignoring leading articles (A / An / The)
            rows.sort(key=lambda x: SortTitle(x[col]))
        self.RefreshWindow()


    # ------------------
    def OnPopupInsertText(self, event):
        irow=self._dataGrid.clickedRow
        if irow > self.Datasource.NumRows:
            self._dataGrid.ExpandDataSourceToInclude(irow, 0)   # If we're inserting past the end of the datasource, insert empty rows as necessary to fill in between
        self._dataGrid.InsertEmptyRows(irow, 1)     # Insert the new empty row
        self.Datasource.Rows[irow].IsTextRow=True
        self._dataGrid.Grid.SetCellSize(irow, 0, 1, self._dataGrid.NumCols)
        for icol in range(self._dataGrid.NumCols):
            self._dataGrid.AllowCellEdit(irow, icol)
        self.RefreshWindow()


    def OnPopupInsertColLeft(self, event):       
        self._dataGrid.OnPopupInsertColLeft(event) # Pass event to WxDataGrid to handle
        self.RefreshWindow()

    def OnPopupInsertColRight(self, event):       
        self._dataGrid.OnPopupInsertColRight(event) # Pass event to WxDataGrid to handle
        self.RefreshWindow()

    def OnPopupExtractScanner(self, event):       
        self.wxGrid.SaveEditControlValue()
        self.ExtractScannerFromNotes()
        self.RefreshWindow()

    def OnPopupTidyUpColumns(self, event):       
        self.wxGrid.SaveEditControlValue()
        self.ExtractApaMailings()
        self.FillInPDFColumn()
        self.FillInPagesColumn()
        self.StandardizeColumns()
        self.RefreshWindow()


    def OnPopupAllowEditing(self, event):       
        self.wxGrid.SaveEditControlValue()
        self._dataGrid.AllowCellEdit(self._dataGrid.clickedRow, self._dataGrid.clickedColumn)
        self.RefreshWindow()


    # Run through the rows and columns and look at the Notes column  If an APA mailing note is present,
    # move it to a "Mailing" column (which may need to be created).  Remove the text from the Notes column.
    # Find the Notes column. If there is none, we're done.
    def ExtractApaMailings(self):       
        if "Notes" not in self._Datasource.ColHeaders:
            return
        notescol=self._Datasource.ColHeaders.index("Notes")

        # Collect the mailing into in this until later when we have a chance to put it in its own column
        # Only if we determine that a mailing exists will be try to add it to the mailings column (perhaps creating it, also.)
        mailings=[""]*len(self._Datasource.Rows)

        # Look through the rows and extract mailing info, if any
        # We're looking for things like [for/in] <apa> nnn. Parhaps, more than one separated by commas or ampersands
        spellings=ApaSpellings(Settings().Get("apas"))      # Every spelling of each APA -> the name the Mailing column writes
        if len(spellings) == 0:
            LogError(f"ExtractApaMailings() could not read apa list from settings.txt")
            return
        # Now turn this into a pattern
        patapas=ApaAlternation(spellings)
        for i, row in enumerate(self._Datasource.Rows):
            note=row[notescol]
            #note=RemoveHyperlink(note)  # Some apa mailing entries are hyperlinked and those hyperlinks are a nuisance.  WQe now add them automatically, so they can go for now.

            # Run through the list of APAs, looking for in turn the apa name followed by a number and maybe a letter
            # Sometimes the apa name will be preceded by "in" or "for"
            # Sometimes the actual apa mailing name will be the text of a hyperlink
            mailingPat=fr"({patapas})\s+([0-9]+[a-zA-Z]?)"  # Matches APA 123X

            # First look for a mailing name inside a hyperlink and, if found, remove the hyperlink
            note=RemoveHyperlinkContainingPattern(note, mailingPat, repeat=True, flags=re.IGNORECASE)

            while True:
                # With any interfering hyperlink removed, look for the mailing spec
                pat=rf"(?:for|in|)?\s*{mailingPat}\s*(pm|postmailing)?(,|&)?"
                m=re.search(pat, note, flags=re.IGNORECASE)
                if m is None:
                    break

                # We found a mailing.  Add it to the temporary list of mailings and remove it from the mailings column
                if mailings[i]:
                    mailings[i]+=" & "
                mailings[i]+=spellings.get(m.groups()[0].lower(), m.groups()[0])+" "+m.groups()[1]
                if m.groups()[2]:
                    mailings[i]+= " postmailing"
                note=re.sub(pat, "", note, count=1, flags=re.IGNORECASE).strip()  # Remove the matched text

            if mailings[i]:     # We don't update the notes column unless we found a mailing
                row[notescol]=note


        # If any mailings were found, we need to put them into their new column (and maybe create the new column as well.)
        if any([m for m in mailings]):

            # Append a mailing column if needed
            if "Mailing" not in self._Datasource.ColHeaders:
                self._Datasource.InsertColumnHeader(-1, gStdColHeaders["Mailing"])
                # Append an empty cell to each row
                for row in self._Datasource.Rows:
                    row.Extend([""])

            # And move the mailing info
            mailcol=self._Datasource.ColHeaders.index("Mailing")
            for i, row in enumerate(self._Datasource.Rows):
                if mailings[i]:
                    if row[mailcol]:
                        row[mailcol]+=" & "
                    row[mailcol]+=mailings[i]


    # Run through the rows and columns and look at the Notes column  If an editor note is present,
    # move it to a "Editors" column (which may need to be created).  Remove the text from the Notes column.
    def OnPopupExtractEditor(self, event):  
        self.wxGrid.SaveEditControlValue()

        # Find the Notes column. If there is none, we're done.
        if "Notes" not in self._Datasource.ColHeaders:
            return
        notescol=self._Datasource.ColHeaders.index("Notes")

        # Look through the rows and extract mailing info, if any
        # We're looking for things like Edited by/Editor nnn
        editors=[""]*len(self._Datasource.Rows)  # Collect the editor into in this until later when we have a chance to put it in its own column
        for i, row in enumerate(self._Datasource.Rows):
            # Look for 'edited by xxx' or 'edited: xxx'
            # xxx can be one of three patterns:
            #       Aaaa Bbbb
            #       Aaaa B Cccc
            #       Aaaa B. Cccc
            pat=r"[eE](ditor|dited by|d\.?):?\s*([A-Z][a-zA-Z]+\s+[A-Z]?[.]?\s*[A-Z][a-zA-Z]+)\s*"
            m=re.search(pat, row[notescol])
            if m is not None:
                # We found an editor.
                eds=m.groups()[1]
                locs=m.regs[0]
                r=row[notescol]
                r=r.replace(r[locs[0]:locs[1]], "")
                if len(r) > 0:
                    pat=r"\s*(and|&|,)\s*([A-Z][a-zA-Z]+\s+[A-Z]?[.]?\s*[A-Z][a-zA-Z]+)\s*"
                    r=r[locs[0]:]   # Want to search for co-editors only following the 1st editor which we just excised
                    m=re.search(pat, r)
                    if m is not None:
                        eds+=" & "+m.groups()[1]
                        locs=m.regs[0]
                        r=r.replace(r[locs[0]:locs[1]], "")

                editors[i]=eds
                row[notescol]=r

                row[notescol]=re.sub(pat, "", row[notescol]).strip()


        # If any editors were found, we need to put them into their new column (and maybe create the new column as well.)
        if any([m for m in editors]):

            # Append an editor column if needed
            if "Editor" not in self._Datasource.ColHeaders:
                self._Datasource.InsertColumnHeader(-1, gStdColHeaders["Editor"])
                # Append an empty cell to each row
                for row in self._Datasource.Rows:
                    row.Extend([""])

            # And move the editor info
            edcol=self._Datasource.ColHeaders.index("Editor")
            for i, row in enumerate(self._Datasource.Rows):
                if editors[i]:
                    if row[edcol]:
                        row[edcol]+=" & "
                    row[edcol]+=editors[i]

        self.RefreshWindow()


    def OnPopupParseDates( self, event ):
        self.wxGrid.SaveEditControlValue()

        dateCol=self._dataGrid.clickedColumn
        if "date" not in self.Datasource.ColDefs[dateCol].Preferred.lower():
            return

        yearcol=self.Datasource.ColHeaderIndex("Year")
        if yearcol == -1:
            self.Datasource.InsertColumn2(dateCol+1, "Year")
        daycol=self.Datasource.ColHeaderIndex("Day")
        if daycol == -1:
            self.Datasource.InsertColumn2(dateCol+1, "Day")
        monthcol=self.Datasource.ColHeaderIndex("Month")
        if monthcol == -1:
            self.Datasource.InsertColumn2(dateCol+1, "Month")
        # The columns to the left of Date might have been shuffled, so get them again
        yearcol=self.Datasource.ColHeaderIndex("Year")
        daycol=self.Datasource.ColHeaderIndex("Day")
        monthcol=self.Datasource.ColHeaderIndex("Month")
        
        # Now extract the date
        for i, row in enumerate(self._Datasource.Rows):
            date=row[dateCol]
            if len(date) == 0:
                continue  # Skip empty dates

            dt=FanzineDate().Match(date)
            if dt.IsEmpty():
                continue

            # Don't overwrite existing m/d/y data
            if len(row[daycol]) == 0:
                row[daycol]=str(dt.Day)
            if len(row[monthcol]) == 0:
                row[monthcol]=dt.MonthName
            if len(row[yearcol]) == 0:
                row[yearcol]=str(dt.Year)

        self.RefreshWindow()


    # If there is an editors column and if editors have been specific for the whole run, replace all blank cells in the editors column with the series' editors.
    def OnPopupPropagateEditor(self, event):  
        self.wxGrid.SaveEditControlValue()

        if len(self.Editors) == 0:
            return

        editorscol=FindIndexOfStringInList(self._Datasource.ColHeaders, ["Editor", "Editors"])
        if editorscol is None:
            return

        # Go through the cells in the Editors column and fill in any which are empty with the contents of tEditors
        for row in self._Datasource.Rows:
            if row[editorscol] is None or len(row[editorscol].strip()) == 0:
                eds=self.Editors
                if "\n" in eds:
                    eds=" / ".join([x.strip() for x in eds.split("\n")])
                row[editorscol]=eds

        self.RefreshWindow()


#*******************************************
# Take a list of column names and generate a list of ColDefs
def ColNamesToColDefs(headers: list[str]) -> ColDefinitionsList:
    colDefs: ColDefinitionsList=ColDefinitionsList([])
    for i, header in enumerate(headers):
        # First cannonicize the header
        # Only the first column holds the link's display text: it's the column the row's <a href=...>text</a> gets
        # split out of.  A later column called "Issue" or "Title" is an ordinary column of the page's own, and
        # renaming it here would publish the new name to the website -- which is how Spectator came by a second
        # column headed "Display Text".  So leave those alone.
        if i == 0 and header.lower() in ("issue", "title"):
            header="Display Text"   # Display text is unique to Fanzines Index Page??  (A few pages use "Title")
        elif header.lower() not in ("issue", "title"):
            header=CanonicizeColumnHeaders(header)

        if header in gStdColHeaders:
            scd=gStdColHeaders[gStdColHeaders.index(header)]
        else:
            header=header.strip("(").strip(")")     # Remove existing parens so when we add one back. there's just one.
            scd=ColDefinition(f"({header})", Type="str", Width=75)  # The default when it's unrecognizable

        colDefs.append(scd)
    return colDefs


#####################################################################################################
#####################################################################################################
# FanzineIndexPage -- the data model for a single fanzine's index page (one fanzine series).
#
# PAGE FORMAT VERSIONS
# --------------------
# A fanzine index page on the server is an HTML file (index.html) whose format has evolved.
# The version is recorded in an invisible HTML comment: <!-- fanac fanzine index page V<x> -->
# and is read back by GetFanzineIndexPage() via ExtractInvisibleTextInsideFanacComment(..., "fanzine index page V").
#
#   Version ""   -- Legacy "Jack" pages. No version tag. Free-form HTML: the data lives in
#                   <h1>/<h2> topmatter, a <fanac-type> locale block, and the 3rd <table>.
#                   Parsed by GetFanzineIndexPageOld() (BeautifulSoup-based, tolerant of messiness).
#                   May carry a single "Date" column (split into Month/Day/Year on load) and the
#                   obsolete "Alphabetize Individually" keyword (mapped to FanzineType "Collection").
#   Version "2"  -- First generation of FanzinesEditor-written pages. Structured: all fields are
#                   delimited by fanac HTML comment pairs (header/name/eds/dates/type/club/loc/
#                   topcomments/table-headers/table-rows/scan/created/updated). Parsed by
#                   GetFanzineIndexPageNew().
#   Version "2.1"-- Same structure as V2, but (starting mid-December 2024) guarantees that
#                   ampersands in issue URLs are encoded correctly. This is the version we WRITE.
#
# READ vs WRITE
# -------------
# Reads may encounter any of the three versions; GetFanzineIndexPage() dispatches on the tag.
# Writes are always emitted as V2.1 (see PutFanzineIndexPage(), which sets the tag to "2.1" and
# percent-encodes '#' and '&' in hrefs). So opening any older page and re-uploading migrates it forward.
#
# THE V2 AMPERSAND FIXUP (load-bearing -- do not remove casually)
# --------------------------------------------------------------
# V2 pages mis-encoded the '&' in URLs (e.g. a file like "Laurel & Hardy.pdf"). When a page is
# read as V2 (self._version == "2"), GetFanzineIndexPageNew() normalizes "&amp;" back to "&" in
# each row's URL so the link matches the real filename on the server. V2.1+ pages skip this.
# Because every save rewrites the page as V2.1 with correct encoding, this branch only matters the
# first time a genuine V2 page is opened; getting it wrong corrupts issue links, so leave it intact.
#####################################################################################################

# A page's editors were once written one per line (<br>), and are now a comma-separated list. A comma inside one editor's
# entry isn't a separator, though: "Harry Warner, Jr." and "Lee Hoffman, et al" (both on the Classic list) keep the piece
# after the comma.
def SplitEditorList(s: str) -> list[str]:
    eds=[]
    for line in s.split("<br>"):
        for piece in line.split(","):
            piece=piece.strip()
            if len(eds) > 0 and re.fullmatch(r"(jr|sr|ii|iii|iv|et al)\.?", piece, flags=re.IGNORECASE):
                eds[-1]+=", "+piece
            elif piece != "":
                eds.append(piece)
    return eds


class FanzineIndexPage(GridDataSource):
    def __init__(self):
        GridDataSource.__init__(self)
        self._colDefs: ColDefinitionsList=ColDefinitionsList([])
        self._fanzineList: list[FanzineIndexPageTableRow]=[]
        self._gridDataRowClass=FanzineIndexPageTableRow
        self._specialTextColor: Color|None=None
        self.TopComments: str=""
        self._locale: list[str]=[]
        self._name: FanzineNames=FanzineNames()
        self._clubname: str=""
        self._betterScanNeeded: bool=False
        self._Editors: str=""
        self._version: str=""
        self.Dates: str=""
        self.Significance: str="Unclassified"
        self.Ordering: str="Normal"     # Row-ordering mode: "Normal", "Collection", or "Other". Ordering checks run only for "Normal".
        self.FanzineType: str=""
        self.Complete=False     # Is this fanzine series complete?
        self.Credits=""         # Who is to be credited for this affair?
        self.Tags: str=""       # The page's tags, comma-separated. (What the tags are is not yet defined.)
        self.Updated: ClassicFanzinesDate=ClassicFanzinesDate("Long, long ago")
        self.Created: ClassicFanzinesDate=ClassicFanzinesDate("Long, long ago")


    def Signature(self) -> int:        
        s=0
        if self._colDefs is not None:
            s+=self._colDefs.Signature()
        s+=hash(f"{self._name};{self.TopComments.strip()};{' '.join(self.Locale).strip()}")
        s+=hash(f"{self.TopComments.strip()};{self.Significance}")
        s+=hash(f"{self.Name.MainName};{self.Editors};{self.Dates};{self.FanzineType};{self.Clubname};{self.Credits};{self.Ordering};{self.Complete};{self.Tags}")
        s+=sum([x.Signature()*(i+1) for i, x in enumerate(self._fanzineList)])
        s+=hash(tuple(x.HeaderVersion for x in self._fanzineList))     # A re-stamped PDF needs the page uploaded to record it
        s+=hash(self._specialTextColor)
        return s


    # The header version every one of this fanzine's own PDFs has been brought to: the lowest of theirs (0 if any hasn't been
    # stamped since FE began recording it). With no PDFs of its own, the page is trivially up to date.
    def PdfsDoneVersion(self) -> int:
        return min([x.HeaderVersion for x in self._fanzineList if FanzineIndexPageWindow.RowServerFilename(x).lower().endswith(".pdf")],
                   default=PDF_HEADER_VERSION)


    # Inherited from GridDataSource
    @property
    def Rows(self) -> list[FanzineIndexPageTableRow]:        
        return self._fanzineList
    @Rows.setter
    def Rows(self, rows: list) -> None:        
        self._fanzineList=rows


    @property
    def NumRows(self) -> int:        
        return len(self._fanzineList)

    def __getitem__(self, index: int) -> FanzineIndexPageTableRow:        
        return self.Rows[index]

    def __setitem__(self, index: int, val: FanzineIndexPageTableRow) -> None:        
        self._fanzineList[index]=val


    @property
    def SpecialTextColor(self) -> Color|None:        
        return self._specialTextColor
    @SpecialTextColor.setter
    def SpecialTextColor(self, val: Color|None) -> None:        
        self._specialTextColor=val


    def __str__(self) -> str:
        return str(self.Updated)


    def CanAddColumns(self) -> bool:        
        return True


    def InsertEmptyRows(self, insertat: int, num: int=1) -> None:        
        for i in range(num):
            ftr=FanzineIndexPageTableRow(self._colDefs)
            self._fanzineList.insert(insertat+i, ftr)


    @property
    def Name(self) -> FanzineNames:
        return self._name
    @Name.setter
    def Name(self, val: FanzineNames) -> None:
        assert isinstance(val, FanzineNames)
        self._name=val


    @property
    def Locale(self) -> list[str]:
        return self._locale
    @Locale.setter
    def Locale(self, val: list[str]|str) -> None:
        if isinstance(val, str):
            val=[val]
        self._locale=val
    @property
    def LocaleAsText(self) -> str:
        return "\n".join(self._locale)

    @property
    def Clubname(self) -> str:
        if self.FanzineType.lower() == "clubzine":
            return self._clubname.strip()
        return ""
    @Clubname.setter
    def Clubname(self, val: str) -> None:
        # We want to ignore leading spaces or a leading hyphen
        val=val.strip()
        if len(val) > 0 and val[0] == "-":
            val=val[1:].strip()
        self._clubname=val


    @property
    def TextAndHrefCols(self) -> tuple[int, int]:
        return self._colDefs.index("Display Text"), self._colDefs.index("Link")


    @staticmethod
    def SelectNonNavigableStrings(soupstuff) -> list:        
        return [x for x in soupstuff if not isinstance(x, bs4.element.NavigableString)]


    # Download a fanzine index page fanac.org/fanzines/URL and fill in the class
    def GetFanzineIndexPage(self, url: str) -> bool:
        fanzineServerDir=""
        testRootDirectory=Settings().Get("Test Root directory")
        html=None
        if Settings().IsTrue("Test mode"):
            if testRootDirectory != "":
                # If there is a test directory, try loading from there, first
                fanzineServerDir=f"/{testRootDirectory}/{url}"
                html=FTP().GetFileAsString(fanzineServerDir, "index.html", TestLoad=True)
        if html is None:
            # If we're not in test mode or if that failed (or there wasn't one) load from the default server directory
            fanzineServerDir=f"/{Settings().Get("Root directory")}/{url}"
            html=FTP().GetFileAsString(fanzineServerDir, "index.html")
        if html is None:
            LogError(f"Unable to download 'index.html' from '{url}' because {FTP().LastMessage}")
            return False

        # Remove the &amp;amp;amp;amp;amp;... that has crept in to some pages.
        while "&amp;amp;" in html:
            html=html.replace("amp;amp;", "amp;")
            Log(f"redundant 'amp;'s removed from {url}")

        # This is the tag that marks a new-style page and its version.
        # e.g., <!-- fanac fanzine index page V1.0-->
        # Version " " -- old (Jack) pages
        # Version "2" -- The first batch of FanzinesEditor pages
        # Version "2.1" -- starting mid-December 2024, pages where we have guaranteed that ampersands in URLs are correctly written
        self._version=ExtractInvisibleTextInsideFanacComment(html, "fanzine index page V").strip()
        if self._version == "":
            success=self.GetFanzineIndexPageOld(html)
        else:
            success=self.GetFanzineIndexPageNew(html)

        if not success:
            return False

        # The "Updated <date>" line at the bottom of the page, as PutFanzineIndexPage writes it -- or, on an older page, written
        # without its comments: then it's the last "Updated <date>" on the page. (The date was once looked for between
        # <!--updated--> comments, which no page has, so a page's own date was never read.)
        updated=ExtractHTMLUsingFanacStartEndCommentPair(html, "updated").strip().removeprefix("Updated").strip()
        if updated == "":
            dates=re.findall(r"Updated\s+([A-Z][a-z]+\s+\d{1,2},\s+\d{4})", html)
            updated=dates[-1] if dates else ""
        try:
            self.Updated=ClassicFanzinesDate(updated)
        except Exception:
            self.Updated=ClassicFanzinesDate("Long, long ago")

        # Get the signatures of each line to later use to see if the line has been updated.
        for row in self.Rows:
            row.SavedSignature=row.Signature()

        return True

    # Dunno why this keeps croping up in some of the html...
    def RemoveA0C2Crap(self, s: str) -> str:
        x=s.replace("\xc2\xa0", " ").replace(u"\u00A0", " ")
        x=x.replace("0xa0", " ").replace("0xc2", " ")
        return x


    def GetFanzineIndexPageOld(self, html: str) -> bool:
        soup=BeautifulSoup(html, 'html.parser')
        body=soup.findAll("body")
        if len(body) == 0:
            LogError("GetFanzineIndexPageOld(): the page has no <body> -- it isn't a Fanzine Index Page and can't be edited with FanzinesEditor.")
            return False
        bodytext=str(body)

        bodytext=self.RemoveA0C2Crap(bodytext)
        _, bodytext=SearchAndReplace(r"(<script>.+?</script>)", bodytext, "", ignorenewlines=True)

        # A standard old-style FIP has (at least) three tables: the topmatter, a spacer, and the issue table.
        # Special pages (e.g. the APA_Mailings hub) don't -- they aren't FIPs and can't be edited here.
        tables=body[0].findAll("table")
        if len(tables) < 3:
            LogError(f"GetFanzineIndexPageOld(): this page has {len(tables)} table(s) where a Fanzine Index Page has at least 3. "
                     f"It isn't a standard FIP and can't be edited with FanzinesEditor.")
            return False
        top=tables[0]
        theTable=tables[2]
        #bottom=tables[3]

        locale=""
        localeStuff=body[0].findAll("fanac-type")
        if len(localeStuff) > 0:
            localeStuff=str(localeStuff[0])
            _, localeStuff=SearchAndReplace(r"(</?fanac-type>)", localeStuff, "")
            _, locale=SearchAndReplace(r"(</?h2/?>)", localeStuff, "")

        # Check for the (now obsolete) Alphabetize Individually flag
        # If we find it set, we set the type choice to "Collection".  We never write out an FIP with the Alphabetize Individually flag set
        m=re.search(r"<!-- Fanac-keywords: (.*?) -->", str(body[0]), flags=re.DOTALL|re.MULTILINE|re.IGNORECASE)
        if m is not None:
            if len(m.groups()[0]) > 10:     # Arbitrary, since the keyword should be "Alphabetize Individually", but has been added by hand so might be mosta nyhting
                self.FanzineType="Collection"

        name=FanzineNames()
        editors=""
        dates=""
        fanzinetype=""
        # Extract the fanzine Name, Editors, Dates and Type
        if len(top.findAll("td")) > 1:
            topmatter=top.findAll("td")[1]
            # This looks like:
            # '<td border="none" class="fmz"><h1 class="sansserif">Apollo<br/><h2>Joe Hensley <br/> Lionel Innman<br/><h2>1943 - 1946<br/><br/>Genzine</h2></h2></h1></td>'
            # Split it first by <h[12].
            topmattersplit=re.split(r"</?h[12]/?>", str(topmatter))
            name.IntepretOldHeader(topmattersplit[0])

            for i, stuff in enumerate(topmattersplit):
                stuff=re.sub(r"</?br/?>", "\n", stuff)
                _, stuff=SearchAndReplace(r"(<.*?>)", stuff, "")        # Replace all HTML <xxxx> with empty string
                topmattersplit[i]=stuff
            topmattersplit=[x.replace("\n\n", "\n").removesuffix("\n") for x in topmattersplit if x != ""]
            if len(topmattersplit) == 0:
                LogError(f"Malformed top matter on page.")
            # Editors can be separated by "\n", "'", ";" and other stuff.  Split on spans of these characters
            editors=SplitListOfNamesOnPattern(topmattersplit[1], r", and |,|/|;|and |&|\n|<br>")
            dates, fanzinetype=topmattersplit[2].replace("&nbsp;", " ").replace("&NBSP;", " ").split("\n")

        # We look for a block of free-form comments.  It should lie between the <fanac-type>...</fanac-type> block and the start of the rows table.
        loc=html.find("</fanac-type>")
        if loc != -1:
            locend=html.find("<TABLE", loc)
            if locend != -1:
                s=html[loc+len("</fanac-type>"):locend]
                s=s.replace("<p>", "\n")
                s=RemoveAllHTMLLikeTags(s)
                self.TopComments=s.strip()

        # Now interpret the table to generate the column headers and data rows
        theRows=theTable.findAll("tr")
        headers: list[str]=[]
        if len(theRows) > 0:
            row0=theRows[0].findAll("th")
            if len(row0) > 0:
                headers=[RemoveAllHTMLLikeTags(str(x)) for x in row0]

        # And construct the grid
        # Column #1 is always a link to the fanzine, and we split this into two parts, the URL and the display text
        # We prepend a URL column before the Issue column. This will hold the filename which is the URL for the link
        self._colDefs=ColDefinitionsList([ColDefinition("Link", 100, "url", IsEditable.Maybe)])
        self._colDefs.append(ColNamesToColDefs(headers))

        # Get the column number of the Mailing column, if any.
        iMailingCol=None
        if "Mailing" in self._colDefs:
            iMailingCol=self._colDefs.index("Mailing")

        if len(theRows) > 1:
            for thisrow in theRows[1:]:
                Log(f"Row: {thisrow}")

                cols=thisrow.findAll("td")

                # We treat column 0 specially, extracting its hyperref and turning it into two
                cols0=str(cols[0])
                cols0=self.RemoveA0C2Crap(cols0)
                _, url, text, _=FindLinkInString(cols0, KeepScheme=True)   # See the note at the V2 reader's call
                url=HtmlEscapesToUnicode(url, isURL=True)
                if url == "" and text == "":
                    cols0=RemoveAllHTMLLikeTags(cols0)
                    row=["", HtmlEscapesToUnicode(cols0)]
                else:
                    row=[url, HtmlEscapesToUnicode(text)]

                cols=[RegularizeBRTags(str(x)) for x in cols[1:]]   # Turn all <br/> and </br> to <br>
                cols=[RemoveTopLevelHTMLTags(x, LeaveLinks=True) for x in cols]     # Remove non-link HTML
                cols=[x if x.strip().lower() != "<br>" else "" for x in cols]   # Remove all <br> (old FIPs sometimes has this in blank cells)
                # Hold the cells as plain text, exactly as the V2 reader does, because they are escaped again
                # on write: anything left as markup here would be written out as literal text, and an escape
                # left undecoded would gain another "amp;" on every cycle.
                cols=[HtmlEscapesToUnicode(RemoveAllHTMLLikeTags(x)) for x in cols]

                # We treat the Mailing column (if present) specially by removing the hyperlink to the issue -- it will be returned when it is loaded back to the server.
                if iMailingCol is not None:
                    cols[iMailingCol-2]=RemoveAllHTMLLikeTags(cols[iMailingCol-2])      # The -2 is because the first two columns were handled separately, above.

                row.extend(cols)
                self.Rows.append(FanzineIndexPageTableRow(self._colDefs, row) )

        credits=""
        loc=bodytext.rfind("</table>")
        if loc >= 0:
            lasttext=bodytext[loc+len("</table>"):]
            lasttext=re.split(r"</?br/?", lasttext)
            lasttext=[RemoveAllHTMLLikeTags(x) for x in lasttext]
            lasttext=[x.replace(r"/n", "").replace("\n", "") for x in lasttext]
            lasttext=[x for x in lasttext if len(x) > 0]
            if len(lasttext) == 2:
                credits=lasttext[0]

        # Some old FIPs have a Date column: Try to split it up into Day+Month+Year
        datecol=max(self.ColHeaderIndex("Date"), self.ColHeaderIndex("(Date)"))
        if datecol != -1:
            # OK, first try to add Day, Month and Year cols
            if self.ColHeaderIndex("Year") == -1:
                self.InsertColumn2(datecol, gStdColHeaders["Year"])
            if self.ColHeaderIndex("Day") == -1:
                self.InsertColumn2(datecol, gStdColHeaders["Day"])
            if self.ColHeaderIndex("Month") == -1:
                self.InsertColumn2(datecol, gStdColHeaders["Month"])

            datecol=max(self.ColHeaderIndex("Date"), self.ColHeaderIndex("(Date)"))     # The inserts will shuffle columns, so need to re-evaluate this
            daycol=self.ColHeaderIndex("Day")
            monthcol=self.ColHeaderIndex("Month")
            yearcol=self.ColHeaderIndex("Year")
            for row in self.Rows:
                if row[datecol] != "":
                    date=FanzineDate().Match(row[datecol])
                    d=InterpretRelativeWords(date.DayText)
                    if d is None:
                        d=date.DayText
                    row[daycol]=d
                    row[monthcol]=date.MonthText
                    row[yearcol]=date.YearText



        Log(f"GetFanzinePageOld():")
        Log(f"     {credits=}")
        Log(f"     {dates=}")
        Log(f"     {editors=}")
        Log(f"     {fanzinetype=}")
        Log(f"     {locale=}")
        Log(f"     {name.MainName=}")
        # These fields are all escaped again by PutFanzineIndexPage, so decode them here. Without this,
        # converting an old page to V2.1 double-escapes every one of them that contains an "&".
        name.MainName=HtmlEscapesToUnicode(name.MainName)
        name.Othernames=[HtmlEscapesToUnicode(x) for x in name.Othernames]
        self.Credits=HtmlEscapesToUnicode(credits)
        self.Dates=HtmlEscapesToUnicode(dates)
        self.Editors=[HtmlEscapesToUnicode(x) for x in editors] if isinstance(editors, list) else HtmlEscapesToUnicode(editors)
        self.FanzineType=fanzinetype
        self.Locale=locale
        self._name=name

        return True


    @property
    def Editors(self):
        return self._Editors
    @Editors.setter
    def Editors(self, val: str|list):
        # Editors are stored canonically as a single newline-separated string (one editor per line).
        # Some callers (the old/new page loaders) hand us a list, so normalize it here -- this lets
        # consumers like PutFanzineIndexPage rely on self.Editors being a string (it does .split("\n")).
        if isinstance(val, list):
            val="\n".join(val)
        self._Editors=val



    def GetFanzineIndexPageNew(self, html: str) -> bool:

        def CleanUnicodeText(s: str) -> str:
            return HtmlEscapesToUnicode(RemoveFancyLink(s)).strip()

        #html2=CleanUnicodeText(html)        #TODO: What's this all about?

        html=self.RemoveA0C2Crap(html)

        # Update the version number
        html=InsertInvisibleTextInsideFanacComment(html, "fanzine index page V", "2.1")   # Version being written.  self._version is what was read.

        # f"{self.Name.MainName}<BR><H2>{self.Editors}<BR><H2>{self.Dates}<BR><BR>{self.FanzineType}"
        topstuff=ExtractHTMLUsingFanacStartEndCommentPair(html, "header")
        if topstuff == "":
            LogError(f"GetFanzineIndexPageNew() failed: ExtractHTMLUsingFanacComments('header')")
            return False

        self.Name.MainName=CleanUnicodeText(ExtractHTMLUsingFanacTagCommentPair(topstuff, "name"))
        other=ExtractHTMLUsingFanacTagCommentPair(topstuff, "other")
        other=[CleanUnicodeText(x) for x in [y for y in SplitOnSpansOfLineBreaks(other)]]
        self.Name.Othernames=other
        self.Editors=[CleanUnicodeText(x) for x in SplitEditorList(RemoveHyperlink(ExtractHTMLUsingFanacTagCommentPair(topstuff, "eds"), repeat=True))]
        self.Dates=ExtractHTMLUsingFanacTagCommentPair(topstuff, "dates")
        self.Complete="complete" in ExtractHTMLUsingFanacTagCommentPair(topstuff, "complete").lower()
        self.FanzineType=ExtractHTMLUsingFanacTagCommentPair(topstuff, "type")
        self.Clubname=CleanUnicodeText(ExtractHTMLUsingFanacTagCommentPair(topstuff, "club"))
        self.Tags=CleanUnicodeText(ExtractHTMLUsingFanacTagCommentPair(topstuff, "tags")).removeprefix("Tags:").strip()

        self.Significance=ExtractInvisibleTextInsideFanacComment(html, "sig")
        self.Ordering=ExtractInvisibleTextInsideFanacComment(html, "ordering") or "Normal"      # Absent on pre-feature pages -> Normal

        # f"<H2>{TurnPythonListIntoWordList(self.Locale)}</H2>"
        self.Locale=CleanUnicodeText(ExtractHTMLUsingFanacTagCommentPair(html, "loc"))
        if self.Locale == "":
            Log(f"GetFanzineIndexPageNew(): ExtractHTMLUsingFanacComments('Locale') -- No locale found")
        # Remove the <h2>s that tend to decorate it

        comments=ExtractHTMLUsingFanacStartEndCommentPair(html, "topcomments")
        if comments is not None:
            self.TopComments=comments.replace("<br>", "\n")

        # Now interpret the table to generate the column headers and data rows
        headers=ExtractHTMLUsingFanacStartEndCommentPair(html, "table-headers")
        if headers == "":
            LogError(f"GetFanzineIndexPageNew() failed: ExtractHTMLUsingFanacComments('table-headers')")
            return False
        # Interpret the column headers
        # f "\n<TR>\n<TH>{self.ColHeaders[1]}</TH>\n"...insert+=f"<TH>{header}</TH>\n" (repeats)..."</TR>\n"
        headers=re.findall(r"<TH>(.+?)</TH>", headers, flags=re.DOTALL|re.MULTILINE|re.IGNORECASE)
        self._colDefs=ColNamesToColDefs(headers)
        # In a normal row, column #1 is always a link to the fanzine, and so for every row, we split this into two parts,
        # the URL and the display text.
        # We prepend a URL column before the Issue column. This will hold the filename which is the URL for the link
        self._colDefs=ColDefinitionsList([ColDefinition("Link", 100, "url", IsEditable.Maybe)])+self._colDefs

        self.Created=ClassicFanzinesDate(ExtractInvisibleTextInsideFanacComment(html, "created"))
        # (The page's Updated date is read by GetFanzineIndexPage, for old and new pages alike)

        # Now the rows
        rows=ExtractHTMLUsingFanacStartEndCommentPair(html, "table-rows")
        rows=re.findall(r"<TR>(.+?)</TR>", rows, flags=re.DOTALL|re.MULTILINE|re.IGNORECASE)
        if rows == "":
            LogError(f"GetFanzineIndexPageNew() failed: ExtractHTMLUsingFanacComments('table-rows')")
            return False
        # Interpret the rows
        for row in rows:

            # First look for a link row
            # This starts with colspan= and is followed by <a href="col 0">col 1</a></TD>
            m=re.match(r'<TD colspan=\"[0-9]+\">(<a href=\"(.*?)">(.*?)</a>)</TD>', row, flags=re.DOTALL|re.MULTILINE|re.IGNORECASE)
            if m is not None:
                fipr=FanzineIndexPageTableRow(self._colDefs)
                fipr.Cells[0]=m.groups()[1]
                fipr.Cells[1]=HtmlEscapesToUnicode(m.groups()[2])    # The display text is written escaped, so decode it here
                fipr.IsLinkRow=True
                self.Rows.append(fipr)
                continue

            # Next look for a row which is a pure text row
            # We detect the colspan= which merges all the row's cells into one, and since it isn't a link row, it's a text row
            m=re.match(r'<TD colspan=\"[0-9]+\">(.*?)</TD>', row, flags=re.DOTALL|re.MULTILINE|re.IGNORECASE)
            if m is not None:
                fipr=FanzineIndexPageTableRow(self._colDefs)
                contents=StripSpecificTag(m.groups()[0], "b")
                # Decode *all* escapes, not just the handful ConvertHTMLEscapes knows: the text is written
                # through UnicodeToHtmlEscapes, so anything left undecoded here (e.g. "&eacute;") would pick
                # up another "amp;" on each cycle.
                contents=HtmlEscapesToUnicode(contents)
                fipr.Cells[0]=contents

                fipr.IsTextRow=True
                self.Rows.append(fipr)
                continue

            # OK, it's a regular row.

            # The final "column" is actually a comment containing an updated datetime for the row. (It really isn't a table column at all.)
            # It may or may not exist.  If it exists, save it for later use.
            updated=""
            m=re.search(".*(<!-- Up: [0-9 -]*-->)", row)
            if m is not None:
                updated=m.groups()[0]
            # So may a hidden <!--hv=N-->: the header version the row's PDF was last stamped under
            headerVersion=0
            m=re.search(r"<!--hv=([0-9]+)-->", row)
            if m is not None:
                headerVersion=int(m.groups()[0])

            rowsfound=re.findall(r"<TD(:?.*?)>(.*?)</TD>", row, flags=re.DOTALL|re.MULTILINE|re.IGNORECASE)
            cols=[x[1] for x in rowsfound]

            # We treat the web page's column 0 specially, extracting its hyperref and display name and showing them as two column in FanzinesEditor
            # The first col is complicated, because it needs to have URLs which match the actual filename on the server. This is only an issue the first time we write a V2.1 or later FIP.
            # Expand the first col in the FIP into two columns for display
            cols0=str(cols[0])
            # KeepScheme: the href is stored in the cell and written straight back out on upload, so dropping
            # the scheme here would silently turn the "https://host/..." the user typed into "//host/...".
            # (That is what the old gostak.org.uk special case existed to undo, for one domain.)
            _, url, text, _=FindLinkInString(cols0, KeepScheme=True)

            # The display text is HTML, so decode its escapes. (This subsumes the old special case for pages
            # carrying "&amp;nbsp;": it decodes to a non-breaking space, which is written back out as "&nbsp;".)
            text=HtmlEscapesToUnicode(text)
            if self._version == "2":
                url=HtmlEscapesToUnicode(url, isURL=True).replace("&amp;", "&")
            else:
                url=HtmlEscapesToUnicode(url, isURL=True)
            if url == "" and text == "":
                # No link in the first cell, so its whole contents become the display text. Decode it like any
                # other cell: leaving it raw would make an all-"&nbsp;" (i.e. empty) row look like a row whose
                # only non-empty cell is this one, which FanzineIndexPageTableRow reads as a text row.
                cols=["", HtmlEscapesToUnicode(cols0)]+cols[1:]
            else:
                cols=[url, text]+cols[1:]

            if cols is not None:
                # Remove HTML tags from the columns, then decode the escapes in what's left (the cells are
                # written back out through UnicodeToHtmlEscapes, so this keeps read and write symmetric)
                row=cols[:2]+[HtmlEscapesToUnicode(RemoveAllHTMLLikeTags(str(x))) for x in cols[2:]]
                fipr=FanzineIndexPageTableRow(self._colDefs, row)
            else:
                fipr=FanzineIndexPageTableRow(self._colDefs)
                fipr.IsTextRow=True

            fipr.UpdatedComment=updated
            fipr.HeaderVersion=headerVersion
            self.Rows.append(fipr)

        self.Credits=HtmlEscapesToUnicode(ExtractHTMLUsingFanacStartEndCommentPair(html, "scan"))   # Written escaped, so decode

        # Log(f"GetFanzinePageNew():")
        # Log(f"     {self.Credits=}")
        # Log(f"     {self.Dates=}")
        # Log(f"     {self.Editors=}")
        # Log(f"     {self.FanzineType=}")
        # Log(f"     {self.Clubname=}")
        # Log(f"     {self.Locale=}")
        # Log(f"     {self.Name.MainName=}")

        return True


    # Turn any mailing info into hyperlinks to the mailing on fanac.org
    def ProcessAPALinks(self, cell: str) -> str:
        if len(cell) == 0:
            return ""

        mailings=cell.replace(",", "&").replace(";", "&").split("&")     # It may be of the form 'FAPA 103 PM, OMPA 32 & SAPS 76A'
        out=[]
        for mailing in mailings:
            mailing=mailing.strip()
            if len(mailing) == 0:
                continue
            # Split mailing titles like FAPA 103A into an apa name and the mailing number (which may have trailing characters '30A')
            m=re.match(r"([a-zA-Z'1-9_\- ]*)\s+([0-9]+[a-zA-Z]*)\s*(pm|postmailing)?$", mailing, flags=re.IGNORECASE)
            if m is not None:
                apa=m.groups()[0]
                number=m.groups()[1]
                pm=m.groups()[2]
                if pm:
                    pm=" "+pm
                else:
                    pm=""
                out.append(f'<a href="https://fanac.org/fanzines/APA_Mailings/{apa}/{number}.html">{apa} {number}</a>{pm}')
        return ", ".join(out)


    # Using the fanzine index page template, create a page and upload it.
    # This puts a Version 2.1 page
    # keepUpdated keeps the page's "Updated" date (if it has one): for re-writing a page whose contents haven't changed.
    def PutFanzineIndexPage(self, root: str, url: str, keepUpdated: bool=False) -> bool:

        # A Mailing column with nothing in it but proposed mailings isn't part of the page: write the page without it
        iMailing=self.ColHeaderIndex("mailing")
        if iMailing != -1 and any(row.ProposedMailing != "" for row in self.Rows) and all(row[iMailing].strip() == "" for row in self.Rows):
            cdef=self.ColDefs[iMailing]
            self.DeleteColumn(iMailing)
            try:
                return self.PutFanzineIndexPage(root, url, keepUpdated=keepUpdated)
            finally:
                self.InsertColumn2(iMailing, cdef)

        # Get the Fanzine Index Page template
        if not os.path.exists("Template - Fanzine Index Page.html"):
            LogError(f"PutFanzineIndexPage() can't find ';'Template - Fanzine Index Page.html' at {os.path.curdir}")
            return False
        with open("Template - Fanzine Index Page.html", encoding="utf-8") as f:
            output=f.read()

        # Insert the <head> matter: <meta name="description"...> and <title>
        edlist=", ".join([x for x in self.Editors.split("\n")])
        names=[self.Name.MainName]
        names.extend(self.Name.Othernames)
        namelist=", ".join(names)
        content=f'{namelist}, {edlist}, {self.Dates.strip()}, {self.FanzineType.strip()}'
        if self.Clubname != "":
            content+=f", {self.Clubname}"
        meta=f'meta name="description" content="{content}"'
        output=FindAndReplaceSingleBracketedText(output, "meta name=", f"<{UnicodeToHtmlEscapes(meta)}>")

        output, rslt=FindAndReplaceBracketedText(output, "title", f"<title>{UnicodeToHtmlEscapes(self.Name.MainName)}</title>", caseInsensitive=True)

        output=InsertBetweenHTMLComments(output, "name", UnicodeToHtmlEscapes(self.Name.MainName))
        output=InsertBetweenHTMLComments(output, "other", self.Name.OthernamesAsHTML)
        output=InsertBetweenHTMLComments(output, "eds", ", ".join([SpecialNameFormatToHtmlFancylink(UnicodeToHtmlEscapes(x.strip())) for x in self.Editors.split("\n") if x.strip() != ""]))
        output=InsertBetweenHTMLComments(output, "dates", UnicodeToHtmlEscapes(self.Dates.strip()))
        output=InsertBetweenHTMLComments(output, "complete", "(Complete)" if self.Complete else "")
        output=InsertBetweenHTMLComments(output, "type", self.FanzineType.strip())
        output=InsertBetweenHTMLComments(output, "club", f" - {UnicodeToHtmlEscapes(self.Clubname)}" if self.Clubname != "" else "")
        output=InsertBetweenHTMLComments(output, "loc", TurnPythonListIntoWordList(self.Locale))
        output=InsertBetweenHTMLComments(output, "tags", f"Tags: {UnicodeToHtmlEscapes(self.Tags)}" if self.Tags != "" else "")     # No tags: no line

        output=InsertInvisibleTextInsideFanacComment(output, "sig", self.Significance)
        output=InsertInvisibleTextInsideFanacComment(output, "ordering", self.Ordering)

        #insert=UnicodeToHtmlEscapes(self.TopComments).replace("\n", "<br>")
        insert=self.TopComments.replace("\n", "<br>")
        temp=InsertHTMLUsingFanacStartEndCommentPair(output, "topcomments", insert.strip())
        if temp == "":
            LogError(f"PutFanzineIndexPage({url}) failed: InsertHTMLUsingFanacComments('topcomments')")
            return False
        output=temp
        # Half a line between the top comments, if there are any, and the row of buttons (a line of text is about 1.2em)
        output=InsertBetweenHTMLComments(output, "topcommentsgap", '<div style="height:0.6em"></div>' if insert.strip() != "" else "")

        keywords=""     # Not currently being used
        temp=InsertInvisibleTextInsideFanacComment(output, "keywords", keywords)
        if temp == "":
            LogError(f"PutFanzineIndexPage({url}) failed: InsertInvisibleTextUsingFanacComments('fanac-keywords')")
            return False
        output=temp

        # Now interpret the table to generate the column headers and data rows
        # The 1st col is the URL, and it gets mixed with the 2nd to form an Href.
        insert="\n<TR>\n"
        if len(self.ColHeaders) < 2:
            LogError(f"PutFanzineIndexPage({url}) failed: {len(self.ColHeaders)=}")
            return False
        insert+=f"<TH>Issue</TH>\n"
        for header in self.ColHeaders[2:]:
            insert+=f"<TH>{header}</TH>\n"
        insert+="</TR>\n"
        temp=InsertHTMLUsingFanacStartEndCommentPair(output, "table-headers", insert)
        if temp == "":
            LogError(f"PutFanzineIndexPage({url}) failed: InsertHTMLUsingFanacComments('table-headers')")
            return False
        output=temp

        # Now the rows:
        # Accumulate the table lines in <insert>
        insert=""
        namelessFiles=[]        # Rows which have a file but no Display Text.  See the warning after the loop.
        for row in self.Rows:

            if row.IsEmptyRow:
                insert+=f"\n<TR>"
                for i in range(self.NumCols-1):
                    insert+=f"<TD>&nbsp;</TD>\n"
                insert+=f"</TR>\n"
                continue

            if row.IsTextRow:
                # If the row is an anchor for an in-page href, we need to detect it and handle it correctly.
                contents=row.Cells[0]
                if not re.match(r"<a name=.*>", contents, flags=re.IGNORECASE):
                    contents=UnicodeToHtmlEscapes(contents)
                insert+=f'\n<TR><TD colspan="{self.NumCols}"><b>{contents}</b></TD></TR>'
                continue

            if row.IsLinkRow:
                insert+=f'\n<TR><TD colspan="{self.NumCols}"><a href="{row.Cells[0]}">{UnicodeToHtmlEscapes(row.Cells[1])}</a></TD></TR>'
                continue

            # OK, it's an ordinary row
            # Unfortunately, some legacy ordinary rows don't have a file to point to -- they're just place holders.
            # We must handle them specially.
            # Format cols 0 and 1 into a single column for the website
            insert+=f"\n<TR>"
            href=row.Cells[0].replace("#", "%23").replace("&", "%26").strip()
            if href != "":
                # A row with a file but no Display Text writes <a href="xxx.pdf"></A> -- a link with nothing to click
                # on.  We don't invent a name for it (that would silently put made-up text on the website), but we do
                # say which rows need one, because downstream readers can't tell such a row from a broken page.
                if row.Cells[1].strip() == "":
                    namelessFiles.append(row.Cells[0].strip())
                insert+=f'\n<TD><a href="{href}">{UnicodeToHtmlEscapes(row.Cells[1])}</A></TD>\n'
            else:
                insert+=f'\n<TD>{UnicodeToHtmlEscapes(row.Cells[1])}</TD>\n'
            # And now the rest
            for i, cell in enumerate(row.Cells[2:]):
                if self.ColHeaders[i+2].lower() == "mailing":
                    insert+=f"<TD CLASS='left'>{self.ProcessAPALinks(cell)}</TD>\n"   # This generates its own HTML from plain text
                else:
                    insert+=f"<TD CLASS='left'>{UnicodeToHtmlEscapes(cell)}</TD>\n"

            # Record the update date of this line
            if row.SavedSignature != row.Signature():
                # We have to update the updated comment before appending it
                row.UpdatedComment=f"<!-- Up: {datetime.now():%Y-%m-%d}-->"
            insert+=row.UpdatedComment+"\n"
            # The header version its PDF was stamped under. (Not part of the row's Signature: re-stamping doesn't change what
            # the row says, so it mustn't make the row look updated.) Only stamped rows have one, so other pages are unchanged.
            if row.HeaderVersion > 0:
                insert+=f"<!--hv={row.HeaderVersion}-->\n"
            insert+=f"</TR>\n"

        if len(namelessFiles) > 0:
            LogError(f"PutFanzineIndexPage({url}): {Pluralize(len(namelessFiles), 'row')} with a file but no Display Text:"
                     f" {', '.join(namelessFiles)}.  The page will show a link with nothing to click on.")

        # Insert the accumulated table lines into the template
        temp=InsertHTMLUsingFanacStartEndCommentPair(output, "table-rows", insert)
        if temp == "":
            LogError(f"PutFanzineIndexPage({url}) failed: InsertHTMLUsingFanacComments('table-rows')")
            return False
        output=temp

        temp=InsertHTMLUsingFanacStartEndCommentPair(output, "scan", UnicodeToHtmlEscapes(self.Credits))
        # Different test because we don't always have a credit in the file.
        if len(temp) > 0:
            output=temp

        # Update the updated text at the bottom of the page
        updated=ClassicFanzinesDate().Now()
        if keepUpdated and isinstance(self.Updated.Date, datetime) and self.Updated.Date.year > 1900:
            updated=str(self.Updated)
        temp=InsertHTMLUsingFanacStartEndCommentPair(output, "updated", f"Updated {updated}")
        if temp == "":
            LogError(f"Could not InsertUsingFanacComments('updated')")
        else:
            output=temp

        ret=FTP().PutFileAsString(f"/{root}/{url}", "index.html", output, create=True)
        if not ret:
            LogError(f"Could not FTP().PutFileAsString FIP '/{root}/{url}/index.html' because {FTP().LastMessage}")

        return ret



# Is PyMuPDF, the PDF library that the metadata and headers need, missing from this copy of FE? An exe built without it
# can't upload PDFs at all -- and without this check every PDF would be reported as unreadable.
def PdfLibraryMissing() -> bool:
    try:
        import fitz
        return False
    except ImportError:
        return True

PdfLibraryMissingMessage="this copy of FanzinesEditor is missing PyMuPDF, the PDF library it needs, and must be rebuilt"


# The folder that uploaded files are filed under ("Local Directory Root Path"), if it's set but isn't a folder on this
# computer -- e.g. on a new computer it hasn't been created yet. Otherwise "".
def LocalRootMissing() -> str:
    root=Settings().Get("Local Directory Root Path", default="")
    return root if root != "" and not os.path.isdir(root) else ""

def LocalRootMissingMessage(root: str) -> str:
    return (f"FanzinesEditor files each uploaded PDF in its fanzine's folder inside\n\n    {root}\n\nbut that folder doesn't exist "
            f"on this computer.\n\nIf this is a new computer, create that folder and copy your fanzine folders into it from the old "
            f"computer. Or, if they're somewhere else on this computer, change \"Local Directory Root Path\" in\n\n    {Settings().Dictpath}\n\n"
            f"to that folder and restart FanzinesEditor.")


# A fanzine's entry for the Classic list, made from its index page as it is on the server: used to put a page that has
# dropped off the list back on it. Counted and filled in as an upload fills them in from the dialog.
def CFLFromPage(page: FanzineIndexPage, serverDir: str) -> ClassicFanzinesLine:
    cfl=ClassicFanzinesLine()
    cfl.Issues=sum(1 for row in page.Rows if row.IsNormalRow and row[0].strip() != "")
    cfl.Editors=page.Editors.replace("\n", "<br>")
    cfl.ServerDir=serverDir
    cfl.Name=page.Name
    cfl.Dates=page.Dates
    cfl.Type=page.FanzineType
    cfl.Clubname=page.Clubname
    cfl.Complete=page.Complete
    cfl.TopComments=page.TopComments
    cfl.Country=page.LocaleAsText
    # The page's own dates, if it has them (older pages don't: then the list shows neither "New" nor "Updated")
    def Known(d: ClassicFanzinesDate) -> bool:
        return isinstance(d.Date, datetime) and d.Date.year > 1900
    if Known(page.Created):
        cfl.Created=page.Created
    if Known(page.Updated):
        cfl.Updated=page.Updated
    cfl.DonePdfVersion=page.PdfsDoneVersion()
    return cfl


# Does a row's Link cell name one of this fanzine's own files? Only a plain filename does (a filename can't contain "/" or
# ":"). Anything else -- "../Other/x.pdf", "https://..." -- links elsewhere, and must never be renamed, deleted, moved or
# re-stamped as if it were in this fanzine's folder: "../Other/x.pdf" would reach into another fanzine's.
def IsLocalFilename(link: str) -> bool:
    link=link.strip()
    return link != "" and "/" not in link and ":" not in link


# A link to somewhere on fanac.org, as the relative link it's stored as on a fanzine's page: from the page for serverDir,
# "https://fanac.org/fanzines/Other/x.pdf" is "../Other/x.pdf". Other links are returned as they are. For an issue row,
# escapes are decoded as reading a page decodes them, so the cell shows what it will be once the page has been uploaded and
# reloaded; a link line's link is read and written exactly as it is, so it's left encoded (decode=False).
def RelativeFanacLink(url: str, serverDir: str, decode: bool=True) -> str:
    url=HtmlEscapesToUnicode(url.strip(), isURL=True) if decode else url.strip()
    m=re.match(r"^(?:https?:)?//(?:www\.)?fanac\.org(?=[/?#]|$)(/[^?#]*)?(.*)$", url, flags=re.IGNORECASE)
    if m is None:
        return url
    path=m.group(1) or "/"
    rel=posixpath.relpath(path, f"/fanzines/{serverDir}")
    if path.endswith("/"):
        rel="./" if rel == "." else rel+"/"
    return rel+m.group(2)


# Whatever the user pasted as a link -- a URL, one missing its "https://" ("www.x.org/...", "fanac.org/..."), or an HTML link
# '<a href="URL">text</a>' -- as (the link to store, the link's text if it came with any). Links to fanac.org are made
# relative, as RelativeFanacLink does.
def LinkFromPaste(pasted: str, serverDir: str, decode: bool=True) -> tuple[str, str]:
    pasted=pasted.strip()
    url, text=pasted, ""
    m=re.search(r"""href\s*=\s*(["'])(.*?)\1""", pasted, flags=re.IGNORECASE|re.DOTALL) or re.search(r"""href\s*=\s*([^\s>"']+)""", pasted, flags=re.IGNORECASE)
    if m is not None:
        url=m.groups()[-1].replace("&amp;", "&").strip()        # (In HTML, an href's "&" is written "&amp;")
        t=re.search(r"<a\b[^>]*>(.*?)</a>", pasted, flags=re.IGNORECASE|re.DOTALL)
        if t is not None:
            text=HtmlEscapesToUnicode(RemoveAllHTMLLikeTags(t.group(1))).strip()
    if re.match(r"^(?:www\.|(?:www\.)?fanac\.org(?:[/?#]|$))", url, flags=re.IGNORECASE):
        url="https://"+url
    return RelativeFanacLink(url, serverDir, decode=decode), text


# Where Replace URL's Browse button opens the web browser: at the link in the box (a relative one is resolved against the
# fanzine's page on fanac.org), or, with nothing in the box, at fanac.org's fanzines.
def BrowseTarget(url: str, serverDir: str) -> str:
    url=url.strip()
    if url == "":
        return "https://fanac.org/fanzines/"
    if re.match(r"^https?:", url, flags=re.IGNORECASE):
        return url
    if url.startswith("//"):
        return "https:"+url
    return urljoin(f"https://fanac.org/fanzines/{serverDir}/", url.replace("#", "%23").replace("&", "%26"))     # (Escaped as the page writes it)


# The Replace URL dialog:  New URL: <box> <Browse>   <OK> <Cancel>
class ReplaceURLDialog(wx.Dialog):
    def __init__(self, parent, url: str, serverDir: str) -> None:
        wx.Dialog.__init__(self, parent, title="Replace URL")
        self._serverDir=serverDir
        self.tURL=wx.TextCtrl(self, value=url, size=(520, -1))
        bBrowse=wx.Button(self, label="Browse...")
        bBrowse.SetToolTip("Open the URL in the box -- or, if it's empty, fanac.org's fanzines -- in your web browser, "
                           "to find the page you want and copy its address into the box")
        bBrowse.Bind(wx.EVT_BUTTON, self.OnBrowse)
        line=wx.BoxSizer(wx.HORIZONTAL)
        line.Add(wx.StaticText(self, label="New URL:"), 0, wx.ALIGN_CENTER_VERTICAL|wx.RIGHT, 8)
        line.Add(self.tURL, 1, wx.ALIGN_CENTER_VERTICAL|wx.RIGHT, 8)
        line.Add(bBrowse, 0, wx.ALIGN_CENTER_VERTICAL)
        sizer=wx.BoxSizer(wx.VERTICAL)
        sizer.Add(line, 0, wx.EXPAND|wx.ALL, 12)
        sizer.Add(self.CreateStdDialogButtonSizer(wx.OK|wx.CANCEL), 0, wx.EXPAND|wx.LEFT|wx.RIGHT|wx.BOTTOM, 12)
        self.SetSizerAndFit(sizer)
        self.CentreOnParent()
        # Defer focus/select until the dialog is actually shown; doing it here (before ShowModal) sets focus on
        # a not-yet-visible window, which fails at the Win32 level ("SetFocus failed with error 0x57").
        wx.CallAfter(self.tURL.SetFocus)
        wx.CallAfter(self.tURL.SelectAll)

    def GetValue(self) -> str:
        return self.tURL.GetValue().strip()

    def OnBrowse(self, event) -> None:
        webbrowser.open(BrowseTarget(self.GetValue(), self._serverDir))


# Does the issue's name already begin with the fanzine's name? (E.g. "Quandry 13" for Quandry.) The names are compared
# as whole words, ignoring case, punctuation and a leading (or trailing ", The") article.
def IssueNameBeginsWithFanzineName(mainName: str, issueName: str) -> bool:
    def Words(s: str) -> str:
        return " ".join(re.sub(r"[\W_]+", " ", RemoveArticles(s.strip()).casefold()).split())
    series, issue=Words(mainName), Words(issueName)
    return series == "" or issue == series or issue.startswith(series+" ")


# The PDF's title: "{fanzine}: {issue}" -- or just the issue's name when it already begins with the fanzine's name, e.g.
# "Quandry 13" rather than "Quandry: Quandry 13".
def PDFTitle(mainName: str, issueName: str) -> str:
    if issueName.strip() == "":
        return mainName.strip()
    if IssueNameBeginsWithFanzineName(mainName, issueName):
        return issueName.strip()
    return f"{mainName.strip()}: {issueName.strip()}"


# The header stamped on the first page of an uploaded PDF, as the format string and items AddPdfPageHeader takes (a URL
# item becomes a link whose text is the item after it). It links readers who arrive at the PDF directly -- e.g. from a
# search engine -- back up to the fanzine's index page and to fanac.org/fanzines. Both the fanzine's name and the issue's
# link to the fanzine's index page, and as in the title the fanzine's name is left off when the issue's begins with it:
#   [Quandry 13] (September 1951)  --  from [fanac.org/fanzines]
#   [Clubby News]: [Bulletin 4] (1980)  --  from [fanac.org/fanzines]
def PDFHeader(mainName: str, issueName: str, serverDir: str, date: str) -> tuple[str, list]:
    fipURL=f"https://www.fanac.org/fanzines/{quote(serverDir.strip(), safe='')}/"
    if issueName.strip() == "":
        fmt, items="{}", [fipURL, mainName.strip()]
    elif IssueNameBeginsWithFanzineName(mainName, issueName):
        fmt, items="{}", [fipURL, issueName.strip()]
    else:
        fmt, items="{}: {}", [fipURL, mainName.strip(), fipURL, issueName.strip()]
    if date.strip() != "":
        fmt+=" ({})"
        items.append(date.strip())
    fmt+="  --  from {}"
    items+=["https://www.fanac.org/fanzines/", "fanac.org/fanzines"]
    return fmt, items


# A Collection page gathers separate, unrelated fanzines (e.g. "1980s One Shots"), so its name is never part of an issue's
# PDF title, header or metadata: Acrylic, in 1980s One Shots, is just "Acrylic".
def IsCollection(fanzineType: str) -> bool:
    return fanzineType.strip().lower() == "collection"


# The list of people's names from Fancy 3, which helps FilenameParser recognize editors in a new issue's filename. It's the
# file named by the "Fancy 3 names file" setting (made by FancyAnalyzer as Reports\Peoples names.txt), read the first time
# it's needed. Without it, filenames are still decoded, just with less help on editors' names; the user is told (once) how to fix it.
_knownFanNames: KnownNames|None=None
_knownFanNamesRead: bool=False

def KnownFanNames(parent: wx.Window|None=None) -> KnownNames|None:
    global _knownFanNames, _knownFanNamesRead
    if not _knownFanNamesRead:
        _knownFanNamesRead=True
        path=Settings().Get("Fancy 3 names file", "Peoples names.txt")
        try:
            _knownFanNames=KnownNames.Load(path)
            Log(f"KnownFanNames(): read {path}")
        except OSError as e:
            LogError(f"KnownFanNames(): could not read the Fancy 3 names file '{path}' ({e}), so new issues' filenames will be decoded without it")
            wx.MessageBox(f"FE could not read the list of people's names from Fancyclopedia:\n\n    {os.path.abspath(path)}\n\n"
                          f"The new issues' cells are still filled in from their filenames, but editors' names will be recognized less well "
                          f"(e.g., a surname alone won't be expanded to the full name, and names written last-name-first may not be turned round).\n\n"
                          f"To fix it, either:\n"
                          f"  - copy 'Peoples names.txt' (FancyAnalyzer makes it, in its Reports folder) to the place shown above, or\n"
                          f"  - in '{os.path.abspath('FanzinesEditor settings.txt')}', set the 'Fancy 3 names file=' line to where the file is.\n\n"
                          f"Then restart FE. (This warning is shown once per session.)",
                          "Names list not found", wx.OK|wx.ICON_WARNING, parent=parent)
    return _knownFanNames


# The lists of what was in each APA's mailings, from the files in the "APA listings" setting (None if there are none). They're
# read when first needed.
_apaListings: ApaListings|None=None
_apaListingsRead: bool=False

def KnownApaListings(parent: wx.Window|None=None) -> ApaListings|None:
    global _apaListings, _apaListingsRead
    if _apaListingsRead:
        return _apaListings
    _apaListingsRead=True
    paths=Settings().Get("APA listings", [])
    while len(paths) > 0:
        _apaListings=ApaListings(paths, Settings().Get("apas"))
        if not _apaListings.Problems:
            break
        problems="\n\n".join(_apaListings.Problems)
        LogError(f"KnownApaListings(): could not use these APA listings:\n{problems}")
        settingsFile=Settings().Dictpath
        with wx.MessageDialog(parent, f"FE could not use these APA listings:\n\n{problems}\n\n"
                                      f"To fix it, correct the file, or the 'APA listings' line in '{settingsFile}', and press Retry. "
                                      f"Or continue without: FE then proposes no mailings from these files until it's restarted.",
                              "Problem with APA listings", wx.YES_NO|wx.ICON_WARNING) as dlg:
            dlg.SetYesNoLabels("Retry", "Continue without")
            if dlg.ShowModal() != wx.ID_YES:
                break
        # The settings file may have been corrected, so read its list of files again. (Only that: the other settings stay as they are.)
        try:
            Settings("Settings re-read").Load(settingsFile)
            paths=Settings("Settings re-read").Get("APA listings", [])
        except ValueError as e:
            LogError(f"KnownApaListings(): could not understand '{settingsFile}', so the same files are tried again: {e}")
    return _apaListings


# The fanzine issue's editors for its PDF's author and header, as "Ed 1, Ed 2": the people in the issue's own Editor cell
# if it has any, otherwise the fanzine series' editors; "" if uncredited.
# Names are separated by "/" (as in Editor cells: "Avedon Carol / Rob Hansen"), <br> or a new line.
# "various" (e.g. "various", "Various Editors") names nobody. In an issue's own cell it's just dropped, leaving any named
# people. Among the series' editors it means they didn't all edit every issue, so none of them is used.
def PDFEditors(row: FanzineIndexPageTableRow, colNames: ColDefinitionsList, editors: str) -> str:
    def Names(s: str) -> list[str]:
        return [" ".join(x.split()) for x in re.split(r"<br\s*/?>|\n|/", s, flags=re.IGNORECASE) if x.strip() != ""]
    def Various(name: str) -> bool:
        return re.search(r"\bvarious\b", name, flags=re.IGNORECASE) is not None

    names=Names(ColSelect(row, colNames, "editor"))
    if names:
        names=[x for x in names if not Various(x)]
    else:
        names=Names(editors)
        if any(Various(x) for x in names):
            names=[]
    eds=", ".join(names)
    if eds.lower() in ("(uncredited)", "uncredited"):     # (An issue marked uncredited doesn't get the series' editors either)
        return ""
    return eds


# Make the copy of an issue's PDF which gets uploaded: fanac.org's metadata and the page header linking back to the fanzine.
# Returns (the copy's path, or "" if the PDF can't be read; why the header couldn't be added, or "").
# A PDF whose header can't be added is still worth uploading, so that's for the caller to report rather than a failure.
# A progress callback for FTP().PutFile: every so often it shows how much of the file has been sent. The progress bar only moves
# when the message is updated, so without this it sat still for the whole of a big upload (Edie, 2026-11-20: "unnerving").
_uploadProgressInterval=0.5     # Seconds between updates (the tests set it to 0)

def UploadProgress(pm: ProgressMessage2, filename: str) -> Callable[[int, int], None]:
    last=time.monotonic()
    def Progress(sent: int, size: int) -> None:
        nonlocal last
        if time.monotonic()-last >= _uploadProgressInterval:
            last=time.monotonic()
            pm.Update(f"Uploading {filename}: {sent/1e6:.1f} of {size/1e6:.1f} MB")
    return Progress


def PrepareIssuePdf(pdfPathFilename: str, row: FanzineIndexPageTableRow, colNames: ColDefinitionsList, serverDir: str, editors: str="",
                    mainName: str="", country: str="", fanzineType: str="", clubname: str="") -> tuple[str, str]:
    copyfilepath=SetPDFMetadata(pdfPathFilename, row, colNames, editors=editors, mainName=mainName, country=country,
                                fanzineType=fanzineType, clubname=clubname)
    if copyfilepath == "":
        return "", ""

    fmt, items=PDFHeader("" if IsCollection(fanzineType) else mainName, row.Cells[colNames.index("Display Text")], serverDir, DateFmt(row, colNames))
    eds=PDFEditors(row, colNames, editors)
    try:
        AddPdfPageHeader(copyfilepath, fmt, items, logo=_g_headerLogo, subline=f"ed: {eds}" if eds != "" else None)
    except Exception as e:
        LogError(f"PrepareIssuePdf: could not add the page header to {pdfPathFilename}: {type(e).__name__}: {e}")
        return copyfilepath, f"{type(e).__name__}: {e}"
    return copyfilepath, ""


# Make a copy of the PDF in the temporary directory, with fanac.org's metadata, for uploading.
# Returns the copy's path, or "" if the file can't be read or the copy can't be written (missing, encrypted, damaged...);
# the caller tells the user.
def SetPDFMetadata(pdfPathFilename: str, row: FanzineIndexPageTableRow, colNames: ColDefinitionsList, editors: str="", mainName: str="",
                   country: str="", fanzineType: str="", clubname: str="") -> str:
    def Join(items: list[str], sep: str) -> str:
        return sep.join(x.strip() for x in items if x.strip() != "")       # (Leaving out the empty ones)

    issueName=row.Cells[colNames.index("Display Text")]
    if IsCollection(fanzineType):       # Neither the collection's name nor "Collection" describes the fanzine itself
        mainName, fanzineType="", ""

    author=PDFEditors(row, colNames, editors)
    subject=Join(["Fanzine", mainName, fanzineType, clubname if fanzineType.lower() == "clubzine" else "", "fan history", "fanac.org"], "; ")
    keywords=Join([mainName, DateFmt(row, colNames), ColSelect(row, colNames, "mailing"), country,
                   "fanac.org", "fan history", "science fiction fanzine"], ", ")

    # AddStdMetadata also removes any XMP metadata (e.g. a scanner's "Scan0001" title, which many viewers would show
    # in preference to ours) and saves the file compacted
    fd, newfilepath=tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    try:
        shutil.copyfile(pdfPathFilename, newfilepath)
        ok=AddStdMetadata(newfilepath, title=PDFTitle(mainName, issueName), author=author, subject=subject, keywords=keywords)
    except Exception as e:
        LogError(f"SetPDFMetadata: {pdfPathFilename}: {type(e).__name__}: {e}")
        ok=False
    if not ok:
        LogError(f"SetPDFMetadata: Unable to add metadata to {pdfPathFilename}")
        try:
            os.remove(newfilepath)
        except Exception:
            pass
        return ""
    return newfilepath