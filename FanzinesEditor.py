from __future__ import annotations

import os
import wx
import wx.grid
import sys
import re
import html
import threading
import time
import traceback

from FTP import FTP, Lock

from FTPLog import FTPLog
from WxDataGrid import DataGrid, GridDataSource, ColDefinitionsList, GridDataRowClass, ColDefinition, IsEditable
from WxHelpers import OnCloseHandling3, ProgressMessage2, ProgressMessage, ModalDialogManager, GuardReentry, SetWindowIcon, RestoreWindowPlacement
from HelpersPackage import ExtractInvisibleTextInsideFanacComment, ConvertHTMLishCharacters, PyiResourcePath
from HelpersPackage import InsertHTMLUsingFanacStartEndCommentPair, UnicodeToHtml, StripSpecificTag, Int0, TimestampFilename, ReadList, Pluralize
from Log import LogOpen, LogClose, LogError
from Log import Log as RealLog
from Settings import Settings
from FanacFanzinesHelpers import ReadClassicFanzinesTable

from FanzineIndexPageEdit import FanzineIndexPageWindow, ClassicFanzinesDate, Tagit, SetHeaderLogo, PdfLibraryMissing, PdfLibraryMissingMessage
from FanzineIndexPageEdit import LocalRootMissing, LocalRootMissingMessage, PDF_HEADER_VERSION, FIP_FORMAT_VERSION
from BringUpToDateProgress import BringUpToDateProgress
from FanzineNames import FanzineNames
from GenGUIClass import FanzinesGridGen
from GenLogDialogClass import LogDialog
from ClassicFanzinesLine import ClassicFanzinesLine
from MasterTags import MasterTags


# The logs are started afresh each time FE starts, so keep the last session's as "... (previous).txt". After a problem
# that needed a restart, they're the only record of what happened.
def KeepPreviousLogs(homedir: str) -> None:
    for name in ("Log -- FanzinesEditor.txt", "Log (Errors) -- FanzinesEditor.txt"):
        path=os.path.join(homedir, name)
        if os.path.exists(path):
            try:
                os.replace(path, os.path.join(homedir, name.replace(".txt", " (previous).txt")))
            except OSError:
                pass        # (E.g. another copy of FE has it open: then it's simply overwritten, as it always was)


# If FE stops responding -- Edie, 2026-10-19: "it's cycling", with nothing in the logs -- write what every thread is doing
# to the logs, so we can see where it's stuck or looping. A timer on the main window marks it as responding every second;
# a background thread checks. While a progress message is up it waits longer (progressLimit), since uploading a big PDF
# keeps FE busy, too -- but not forever: Edie, 2026-11-13, a PDF whose preparation never finished, and nothing in the logs.
class HangWatchdog:
    def __init__(self, owner: wx.Window, limit: float=10.0, progressLimit: float=60.0, beat: float=1.0, poll: float=2.0, maxDumps: int=6) -> None:
        self._limit, self._progressLimit, self._poll, self._maxDumps=limit, progressLimit, poll, maxDumps
        self._lastBeat=time.monotonic()
        self._stopped=False
        self._timer=wx.Timer(owner)
        owner.Bind(wx.EVT_TIMER, self._Beat, self._timer)
        self._timer.Start(int(beat*1000))
        threading.Thread(target=self._Watch, name="HangWatchdog", daemon=True).start()

    def Stop(self) -> None:
        self._stopped=True
        try:
            self._timer.Stop()
        except Exception:
            pass        # (Its window may already be gone)

    def _Beat(self, event) -> None:
        self._lastBeat=time.monotonic()

    def _Watch(self) -> None:
        hungSince=None
        dumps=0
        lastDump=0.0
        while not self._stopped:
            time.sleep(self._poll)
            now=time.monotonic()
            limit=self._progressLimit if ProgressMessage._progressMessageDlg is not None else self._limit
            if now-self._lastBeat < limit:
                if hungSince is not None:
                    LogError(f"Watchdog: FanzinesEditor is responding again, after {now-hungSince:.0f} s")
                    hungSince=None
                    dumps=0
                continue
            if self._stopped:
                continue
            if hungSince is None:
                hungSince=self._lastBeat
            if dumps < self._maxDumps and now-lastDump >= limit:
                dumps+=1
                lastDump=now
                LogError(f"Watchdog: FanzinesEditor hasn't responded for {now-hungSince:.0f} s. What each thread is doing:\n"+self.Stacks())

    # Every thread's call stack, the main thread's first
    @staticmethod
    def Stacks() -> str:
        names={t.ident: t.name for t in threading.enumerate()}
        frames=sorted(sys._current_frames().items(), key=lambda x: x[0] != threading.main_thread().ident)
        return "\n".join(f"--- thread {names.get(ident, ident)}:\n"+"".join(traceback.format_stack(frame)) for ident, frame in frames)


# For users upgrading from an older release: if a settings/state file is on disk only under an
# older name -- one differing just in case (e.g. "...State.json"), or an explicit old name passed
# in (e.g. the former "...positions.json") -- rename it to the current name so their saved data
# carries over.  A no-op once a file with the current name exists.
def _UseCanonicalFilename(path: str, *oldNames: str) -> None:
    folder, want=os.path.split(str(path))
    folder=folder or "."
    try:
        here=os.listdir(folder)
    except OSError:
        return
    if want in here:
        return
    for old in [*oldNames, *(n for n in here if n.lower() == want.lower())]:
        old=os.path.basename(str(old))
        src=os.path.join(folder, old)
        if old != want and os.path.exists(src):
            try:
                os.rename(src, src+".tmp~")
                os.rename(src+".tmp~", os.path.join(folder, want))
            except OSError:
                pass
            return


def main():

    # Initialize wx
    app=wx.App(False)

    # Set up LogDialog
    # global g_LogDialog
    # g_LogDialog=LogDialog(None)
    # g_LogDialog.Show()

    # showLogWindow=Settings().Get("Show log window", False)
    # if showLogWindow:
    #     g_LogDialog.Destroy()
    #     g_LogDialog=None

    homedir=os.getcwd()
    KeepPreviousLogs(homedir)
    LogOpen(os.path.join(homedir, "Log -- FanzinesEditor.txt"), os.path.join(homedir, "Log (Errors) -- FanzinesEditor.txt"))

    # Uncaught exceptions in event handlers would otherwise be printed to stderr -- which is lost in the
    # windowed exe -- while the app keeps running in a half-done state ("wonky"). Log them and tell the user.
    def LogUncaughtException(exctype, value, tb):
        import traceback
        txt="".join(traceback.format_exception(exctype, value, tb))
        Log("Uncaught exception:\n"+txt, isError=True, Flush=True)
        try:
            if wx.GetApp() is not None:
                # Give the box an explicit parent: a parentless modal can open behind the main window, where it
                # is invisible but still blocks every other window -- which looks exactly like the app hanging.
                wx.MessageBox(f"An internal error occurred:\n\n{value}\n\nDetails were written to the log files. "
                              f"FanzinesEditor will try to continue, but if things seem wrong, it is safest to restart it.",
                              "FanzinesEditor internal error", parent=wx.GetApp().GetTopWindow())
        except Exception:
            pass        # Never let the error reporter itself blow up
    sys.excepthook=LogUncaughtException
    Log(f"Open Logfile {os.path.join(homedir, 'Log -- FanzinesEditor.txt')}")
    Log(f"{homedir=}")
    Log(f"{sys.executable=}")

    # Carry a user's saved settings/window state over from an older release's filename (a case
    # change, or the window state's former name "FanzinesEditor positions.json").
    _UseCanonicalFilename(os.path.join(homedir, "FanzinesEditor settings.txt"))
    _UseCanonicalFilename(os.path.join(homedir, "FanzinesEditor state.json"), "FanzinesEditor positions.json")

    # Load the global settings dictionary
    Log(f"Settings().Load({os.path.join(homedir, 'FanzinesEditor settings.txt')})")
    Settings().Load(os.path.join(homedir, "FanzinesEditor settings.txt"), MustExist=True)
    Log(Settings().Dump())
    Settings("FanzinesEditor state.json").Load(os.path.join(homedir, "FanzinesEditor state.json"), MustExist=True, SuppressMessageBox=True)
    Log(Settings("FanzinesEditor state.json").Dump())

    # Load the PDF page-header logo once. It is stamped onto uploaded PDFs' headers (see FanzineIndexPageEdit).
    # A missing or unreadable file is non-fatal -- headers simply carry no logo.
    try:
        with open(PyiResourcePath("Fanac logo for pdf headers.jpg"), "rb") as f:
            SetHeaderLogo(f.read())
    except Exception as e:
        Log(f"Main: could not load 'Fanac logo for pdf headers.jpg'; PDF headers will have no logo: {e}", isError=True)

    # Uploading PDFs needs PyMuPDF. If this copy of FE was built without it, say so now rather than at the first upload.
    if PdfLibraryMissing():
        Log(f"Main: {PdfLibraryMissingMessage}", isError=True)
        wx.MessageBox(f"PDFs cannot be uploaded: {PdfLibraryMissingMessage}. Everything else will work.",
                      "FanzinesEditor", wx.OK|wx.ICON_WARNING)

    # Allow turning off of routine FTP logging
    FTP.g_dologging=Settings().Get("FTP Logging", False)

    FTP().LoggingOff()
    #FTP().LoggingOn()

    id=Settings().Get("ID")
    rootDir="/fanzines"
    if Settings().IsTrue("Test mode"):
        rootDir="/"+Settings().Get("Test Root Directory", rootDir)

    # Initialize logging of activities
    FTPLog().Init(id, f"{rootDir}/FanzinesEditor Log.txt")

    if not os.path.exists("FTP Credentials.json"):
        msg=f"Unable to find file 'FTP Credentials.json' file.\nExpected to find it in {os.getcwd()}"
        Log(msg, isCritical=True)


    if not FTP().OpenConnection("FTP Credentials.json"):
        Log("Main: OpenConnection('FTP Credentials.json' failed")
        Log("Unable to open connection to FTP server fanac.org", isCritical=True)


    # Attempt to establish a lock on the Fanzines directories
    lockEstablished=False
    if id is not None:
        oldLockid, oldLockdate=Lock().GetLock(rootDir)
        rslt=Lock().SetLock(rootDir, id)
        if rslt == "":
            lockEstablished=True
            if oldLockid not in ("", id):
                # SetLock silently takes over someone else's lock once it's 12 hours old -- but people leave FE running for days
                wx.MessageBox(f"'{oldLockid}' locked the fanzines on {oldLockdate}. That lock has expired and is now yours, "
                              f"but {oldLockid} may still have FanzinesEditor open.\n\nThe list of fanzines is safe either way, "
                              f"but avoid both editing the same fanzine at the same time.", "Lock taken over", wx.OK|wx.ICON_INFORMATION)
        else:
            dlg=wx.MessageDialog(None, f"Unable to establish a lock for id '{id}' in directory '{rootDir}' because: \n{rslt}. \n\n Do you wish to proceed, anyway? ", "Continue (and risk disaster)?", wx.YES_NO|wx.ICON_QUESTION)
            result=dlg.ShowModal()
            dlg.Destroy()
            if result == wx.ID_YES:
                lockEstablished=True

    if lockEstablished:
        # Initialize the GUI
        window=FanzinesEditorWindow(None)

        # Run the event loop -- unless the window couldn't be set up (it has said why), when we just close down
        if window.failure:
            window.Destroy()
        else:
            watchdog=HangWatchdog(window)
            app.MainLoop()
            watchdog.Stop()

    Lock().ReleaseLock(rootDir, id)

    LogClose()
    sys.exit(0)


#------------------------------------------------------------------------------
g_LogDialog: LogDialog|None=None
def Log(text: str, isError: bool=False, noNewLine: bool=False, Print=True, Clear=False, Flush=False, timestamp=False, isWarning=False, isCritical=False) -> None:
    RealLog(text, isError=isError, noNewLine=noNewLine, Print=Print, Clear=Clear, Flush=Flush, timestamp=timestamp, isWarning=isWarning, isCritical=isCritical)
    if g_LogDialog is not None:
        if not text.endswith("\n"):
            text=text+"\n"
        g_LogDialog.textLogWindow.AppendText(text)


#==========================================================================================================
# Fully decode HTML character entities, peeling repeated over-escaping (e.g. '&amp;amp;#225;' -> 'á').
# Historically each download/upload cycle of the Classic page re-escaped the fanzine names ('&#225;' ->
# '&amp;#225;' -> ...), so decoding to a fixpoint both reads correct data and repairs escalated entries.
# (Tags such as <br> are left alone; only character entities are decoded.)
def DecodeHtmlEntitiesFully(s: str) -> str:
    for _ in range(4):
        t=html.unescape(s)
        if t == s:
            break
        s=t
    return s


#==========================================================================================================
# Read the classic fanzine list on fanac.org and return a list of all *fanzine directory names*
def GetClassicFanzinesList() -> list[ClassicFanzinesLine]|None:
    html=None
    if Settings().IsTrue("Test mode"):
        testRootDirectory=Settings().Get("Test Root directory")
        if testRootDirectory != "":
            testRootDirectory="/"+testRootDirectory
            # If there is a test directory, try loading from there, first
            html=FTP().GetFileAsString(testRootDirectory, "Classic_Fanzines.html")
    if html is None:
        # If we're not in test mode or if that failed (or there wasn't one) load from the default
        html=FTP().GetFileAsString("/fanzines", "Classic_Fanzines.html")
    if html is None:
        LogError(f"Unable to download 'Classic_Fanzines.html' because: {FTP().LastMessage}")

        return None

    rows=ReadClassicFanzinesTable(html)
    if rows is None:        # (The file came back, but has no table of fanzines in it -- e.g. it was truncated)
        LogError("GetClassicFanzinesList(): 'Classic_Fanzines.html' has no table of fanzines in it")
        return None

    rowtable: list[list[str]]=[]
    for row in rows[1:]:    # row[0] is the column headers, and for this file the columns are hard-coded, so they can be ignored.
        srow=str(row)
        if "<form action=" in srow[:30]:  # I don't know where this line is coming from (it shows up as the last row, but does not appear on the website!)>
            continue

        # Parse a row into columns
        # Drop everything before the first <td>
        loc=srow.lower().find("<td>")
        if loc >= 0:
            srow=srow[loc:]
        # Break the remainder into section bounced by <td...> and </td> plus whatever's left

        cells=[]
        while True:
            colpat=r"<td.*?>(.*?)</td>"
            m=re.search(colpat, srow, flags=re.IGNORECASE | re.DOTALL)
            if m is None:
                if len(srow) > 0:
                    cells.append(srow)
                break
            cells.append(m.groups()[0])
            srow=re.sub(colpat, "", srow, count=1, flags=re.IGNORECASE | re.DOTALL)

        #Log(str(cols))
        rowtable.append(cells)

    # Process each of the columns
    namelist: list[ClassicFanzinesLine]=[]
    for row in rowtable:
        if len(row) == 0:
            continue
        if "<form action=" in row[0]:    # I don't know where this is coming from (this shows up as the last row, but does not appear on the website)>
            continue

        # Remove class='right' and class='left' as this is just noise for our purposes
        def RemoveClassRightLeft(s: str) -> str:
            # We need to deal with either kind of quote and also should not leave double spaces behind due to the removal.
            return re.sub(r"class=[\'\"](right|left)[\'\"]", "", s)
        # Do a strip() and then if the entry is nothing but whitespace and HTML that amounts to whitespace, remove it all
        def DStrip(s: str) -> str:
            s=s.strip()
            ss=re.sub(r"\s|<br>|</br>|<br/>|<td>", "", s, flags=re.IGNORECASE)
            if len(ss) == 0:
                return ""
            return s

        row=[DStrip(RemoveClassRightLeft(x)) for x in row]

        cfl=ClassicFanzinesLine()
        # Column 0
        # This is the blue dot.  No information here, it seems.

        # Column 1
        # <td sorttable_customkey="1940S ONE SHOTS"><a href="1940s_One_Shots/"><strong>1940s One Shots</strong></a></td>
        # This cell is of one of two possible formats:
        # (1) '<a href="Zed-Nielsen_Hayden/"><strong>Zed</strong></a>'
        # This is the typical case with URL and text
        # (2) '<a href="Zed/"><strong>Zed, The </strong></a><br/> Die Zeitschrift Fur Vollstandigen Unsinn'
        # In a few cases, the fanzine has a list of alternative names following.
        if row[1] != "":
            m=re.search(r'<a href=[\'\"]?([^>]+?)/?[\'\"]?>(.+)</a>(.*)$', row[1], flags=re.DOTALL|re.IGNORECASE)
            if m is None:
                Log(f"GetFanzineList() Failure: column 1 (Name and URL), {row[1]=}")
                Log(f"                {row=}")
                continue

            url=m.group(1).strip()
            # The names are stored HTML-escaped on the page; decode them to Unicode here. (The upload
            # re-escapes them, so failing to decode here escalates the escaping on every cycle.)
            cfl.Name=FanzineNames(DecodeHtmlEntitiesFully(StripSpecificTag(m.group(2), "strong", Number=5)),
                                  DecodeHtmlEntitiesFully(m.group(3)))
            m=re.match(r"https://fanac.org/fanzines([a-zA-Z 0-9\-]*?)/(.*)$", url, flags=re.IGNORECASE)
            if m is not None:
                url=m.group(2)
            cfl.ServerDir=StripSpecificTag(url, "strong")

        # Column 2: Editor
        if row[2] != "":
            cfl.Editors=DecodeHtmlEntitiesFully(ConvertHTMLishCharacters(row[2].strip()))
            # Strip trailing semicolon which otherwise looks like a second, blank editor
            if len(cfl.Editors) > 0 and cfl.Editors[-1] == ";":
                cfl.Editors=cfl.Editors[:-1]

        # Column 3: Dates
        if row[3] != "":
            cfl.Dates=DecodeHtmlEntitiesFully(ConvertHTMLishCharacters(row[3].strip()))

        # Column 4: Type
        if row[4] != "":
            cfl.Type=row[4].strip()

        # Column 5: Issues
        if row[5] != "":
            cfl.Issues=row[5].strip()

        # Column 6: Flag
        if len(row) < 7:
            row.append("")      # This column is optional, but it's easier to process if we add it on as blank
        if row[6] != "":
            m=re.search(r'<x class="complete">Complete</x>', row[6], flags=re.IGNORECASE)
            if m is not None:
                cfl._complete=True

            cfl.Updated=ClassicFanzinesDate()
            val=ExtractInvisibleTextInsideFanacComment(row[6], "updated")
            if len(val) > 0:
                cfl.Updated=val

            cfl.DuplicateCopy=False
            val=ExtractInvisibleTextInsideFanacComment(row[6], "duplicate")
            if val == "yes":
                cfl.DuplicateCopy=True

            val=ExtractInvisibleTextInsideFanacComment(row[6], "created")
            if len(val) > 0:
                cfl.Created=val

            cfl.DonePdfVersion=Int0(ExtractInvisibleTextInsideFanacComment(row[6], "donepdf"))
            cfl.DoneFipVersion=Int0(ExtractInvisibleTextInsideFanacComment(row[6], "donefip"))
            cfl.TriedPdfVersion=Int0(ExtractInvisibleTextInsideFanacComment(row[6], "triedpdf"))

        if cfl.Updated is None: # Look for an invisible Updated flag somewhere in the row
            cfl.Updated=ClassicFanzinesDate(ExtractInvisibleTextInsideFanacComment(str(row), "updated"))

        # When we create the classic list, we add fanzines with more than one title in multiple places and mark all but one as duplicate.
        # We only want one entry for each fanzine, so we skip appending the duplicates.
        if not cfl.DuplicateCopy:
            namelist.append(cfl)
            #Log(f"{row[1]=}    {cfl.ServerDir=}    {cfl.Name=}")
        #Log(str(row))

    return namelist


def PutClassicFanzineList(fanzinesList: list[ClassicFanzinesLine], rootDir: str) -> bool:
    if not os.path.exists("Template - Classic_Fanzines.html"):
        LogError(f"PutFanzineIndexPage() can't find 'Template - Classic_Fanzines.html' at {os.path.curdir}")
        return False
    with open("Template - Classic_Fanzines.html", encoding="utf-8") as f:
        output=f.read()

    # There is a single entry for each fanzine, including ones with multiple titles. We want to create an entry for each title.
    # The strategy will be to duplicate any ClassicFanzinesLine with multiple names, marking the extras as duplicate so they are ignored when doing the GetFanzinesList
    duplicatelist=[]
    for fanzine in fanzinesList:
        duplicatelist.append(fanzine)
        if len(fanzine.Name.Othernames) > 0:
            # Duplicate the fanzine's entry, swapping each of the other names in turn as the main name
            for i in range(len(fanzine.Name.Othernames)):
                fz=fanzine.Deepcopy()
                if fz.Name.SwapMainNameAndOtherName(i):
                    fz.DuplicateCopy=True
                    duplicatelist.append(fz)

    duplicatelist.sort(key=lambda x:x.DisplayNameSort)

    insert=""
    for fanzine in duplicatelist:
        # <!-- fanac.table start -->
        # <TR VALIGN="top">
        # <TD><IMG SRC="blue.gif" HEIGHT="14" WIDTH="21" ALT="[BB]"></TD>
        # <!-- LINK="Aberration/ Aberration" -->
        # <!-- TYPE="Genzine" -->
        # <TD sorttable_customkey="ABERRATION"><A HREF="Aberration/"><STRONG>Aberration</STRONG></A></TD>
        # <TD sorttable_customkey="MOOMAW, KENT">Kent Moomaw</TD>
        # <TD sorttable_customkey="19570000">1957-1957</TD>
        # <TD>Genzine</TD>
        # <TD CLASS="right" sorttable_customkey="00003">3 </TD>
        # <TD><X CLASS="complete">Complete</X></TD>
        # </TR>
        # <!-- fanac.table end -->
        row='<TR VALIGN="top">\n'
        row+='<TD><IMG SRC="blue.gif" HEIGHT="14" WIDTH="21" ALT="[BB]"></TD>\n'
        row+=f'<TD sorttable_customkey="{fanzine.DisplayNameSort}"><A HREF="{fanzine.ServerDir}/"><STRONG>{UnicodeToHtml(fanzine.Name.MainName)}</STRONG></A>'
        if len(fanzine.Name.Othernames) > 0:
            row+="<br>"+fanzine.Name.OthernamesAsHTML
        row+=f'</TD>'
        row+=f'<TD sorttable_customkey="{fanzine.EditorsSort}">{UnicodeToHtml(fanzine.Editors)}</TD>\n'
        row+=f'<TD sorttable_customkey="{fanzine.DatesSort}">{fanzine.Dates}</TD>\n'
        row+=f'<TD>{fanzine.Type}</TD>\n'
        row+=f'<TD CLASS="right" sorttable_customkey="{fanzine.IssuesSort}">{fanzine.Issues}</TD>\n'

        updatedFlag=fanzine.Updated.DaysAgo() < Int0(Settings().Get("How old is updated", 90))
        newFlag=fanzine.Created.DaysAgo() < Int0(Settings().Get("How old is new", 90))

        flags=("n" if newFlag else "")+("u" if updatedFlag else "")+("c" if fanzine.Complete else "")

        # A single flag goes on the cell's first line; multiple flags get one line each.
        match flags:
            case "":
                row+=f'<TD sorttable_customkey="zzzz"><BR>&nbsp;<br>\n'
            case "c":
                row+=f'<TD sorttable_customkey="complete"><X CLASS="complete">Complete</X><br>\n'
            case "u":
                row+=f'<TD sorttable_customkey="updated"><X CLASS="updated">Updated</X><br>\n'
            case "n":
                row+=f'<TD sorttable_customkey="new"><X CLASS="new">New</X><br>\n'
            case "uc":
                row+=f'<TD sorttable_customkey="complete+updated"><X CLASS="complete">Complete</X><br><X CLASS="updated">Updated</X><br>\n'
            case "nc":
                row+=f'<TD sorttable_customkey="complete+new"><X CLASS="complete">Complete</X><br><X CLASS="new">New</X><br>\n'
            case "nu":
                row+=f'<TD sorttable_customkey="new+updated"><X CLASS="updated">Updated</X><br><X CLASS="new">New</X><br>\n'
            case "nuc":
                row+=f'<TD sorttable_customkey="complete+updated+new"><X CLASS="complete">Complete</X><br><X CLASS="updated">Updated</X><br><X CLASS="new">New</X><br>\n'

        flu=""
        if fanzine.Updated is not None:
            flu=str(fanzine.Updated)
        row+=f'<!-- fanac-updated {flu} -->\n'

        flu=""
        if fanzine.Created is not None:
            flu=str(fanzine.Created)
        row+=f'<!-- fanac-created {flu} -->\n'

        # When a fanzine is entered more than once (e.g., due to multiple names) al but one must be ignored
        row+=f'<!-- fanac-duplicate {"yes" if fanzine.DuplicateCopy else "no"} -->\n'

        # The header version all the fanzine's PDFs have reached (only once known, so the list is otherwise unchanged)
        if fanzine.DonePdfVersion > 0:
            row+=f'<!-- fanac-donepdf {fanzine.DonePdfVersion} -->\n'
        # ...and the format version its page was last written in
        if fanzine.DoneFipVersion > 0:
            row+=f'<!-- fanac-donefip {fanzine.DoneFipVersion} -->\n'
        # ...and, if its PDFs aren't all up to date, the version under which Bring Up to Date has tried all the rest
        if fanzine.TriedPdfVersion > 0:
            row+=f'<!-- fanac-triedpdf {fanzine.TriedPdfVersion} -->\n'

        row+=f'</TD></TR>\n'
        insert+=row

    temp=InsertHTMLUsingFanacStartEndCommentPair(output, "table", insert)
    if temp == "":
        LogError(f"Could not InsertUsingFanacComments('table')")
        return False
    output=temp

    insert=f"Updated {ClassicFanzinesDate().Now()}"
    temp=InsertHTMLUsingFanacStartEndCommentPair(output, "updated", insert)
    if temp == "":
        LogError(f"Could not InsertUsingFanacComments('updated')")
        return False
    output=temp

    with ModalDialogManager(ProgressMessage2, f"Uploading 'Classic_Fanzines.html'", parent=None):
        ret=FTP().BackupServerFile(f"/{rootDir}/Classic_Fanzines.html")

        if not ret:
            Log(f"Could not make a backup copy: {rootDir}/{TimestampFilename('Classic_Fanzines.html')}because {FTP().LastMessage}")
            return False

        ret=FTP().PutFileAsString(f"/{rootDir}", "Classic_Fanzines.html", output, create=True)
        if not ret:
            Log(f"Could not FTP().PutFileAsString: /{rootDir}/Classic_Fanzines.html because {FTP().LastMessage}")
            return False
    FTPLog().AppendItemVerb("upload Classic_Fanzines succeeded", f"{Tagit("RootDir", rootDir)}", Flush=True)
    return True


#==========================================================================================================
class FanzinesEditorWindow(FanzinesGridGen):
    def __init__(self, parent):
        FanzinesGridGen.__init__(self, parent)

        SetWindowIcon(self, PyiResourcePath("FanzinesEditor.ico"))   # Bundled into the exe; harmless no-op if missing or bad

        self.failure=False      # Set if the window couldn't be set up (the list of fanzines couldn't be downloaded)
        self._dataGrid: DataGrid=DataGrid(self.wxGrid)
        self.Datasource=FanzinesPage()      # Note that this is an empty instance
        self._fanzinesList: list[ClassicFanzinesLine]=[]        # This holds the linear list of fanzines that gets folded into the rectangular grid
        # This session's changes to the list, by lower-cased server directory (None=deleted). The upload applies just
        # these to the list as it is on the server then, so it doesn't overwrite changes other sessions made meanwhile.
        self._listChanges: dict[str, ClassicFanzinesLine|None]={}

        # Position the window on the screen it was on before at the size it was before
        tlwp=Settings("FanzinesEditor state.json").Get("Top Level Window Position")
        tlws=Settings("FanzinesEditor state.json").Get("Top Level Window Size")
        RestoreWindowPlacement(self, tlwp, tlws)        # (On a visible screen, even if that one's gone)

        # Load the server->local directory table
        s2LDir=Settings().Get("Server To Local Table Name")
        if s2LDir is None:
            s2LDir="ServerToLocalTable.txt"
            Settings().Put("Server To Local Table Name", s2LDir)

        # It's what fills in each fanzine's Local Directory, so on a new computer it must be copied over from the old one.
        # (Missing, it used to crash FE; empty, it quietly exited.)
        if len(ReadList(s2LDir)) == 0:
            LogError(f"The server-to-local table {os.path.abspath(s2LDir)} is missing or empty")
            wx.MessageBox(f"FanzinesEditor can't start: its table of each fanzine's local folder name,\n\n    {os.path.abspath(s2LDir)}\n\n"
                          f"is missing or empty.\n\nIf this is a new computer, copy {os.path.basename(s2LDir)} there from the "
                          f"FanzinesEditor folder on the old computer, then start FanzinesEditor again.",
                          "FanzinesEditor", wx.OK|wx.ICON_ERROR)
            self.failure=True
            return
        if not Settings("ServerToLocal").Load(s2LDir):
            LogError(f"Can't open/read {os.getcwd()}/{s2LDir}")
            exit(999)

        # Uploaded files are filed in folders under the local root folder. Say now if it's missing (Upload refuses until it's there).
        root=LocalRootMissing()
        if root != "":
            LogError(f"The Local Directory Root Path {root} is not a folder on this computer")
            wx.MessageBox(LocalRootMissingMessage(root)+"\n\nUntil then, fanzines can be edited but not uploaded.", "FanzinesEditor", wx.OK|wx.ICON_WARNING)

        # Figure out the server directory
        self.RootDir="fanzines"
        if Settings().IsTrue("Test mode"):
            self.RootDir=Settings().Get("Test Root Directory", self.RootDir)

        # The list of fanzines, then the master list of tags. (Both under the one progress message: a second one opened
        # straight after the first, while this window wasn't yet shown, crashed FE with an access violation.)
        with ModalDialogManager(ProgressMessage2, "Downloading main fanzine page", parent=self) as pm:
            cfllist=GetClassicFanzinesList()
            tagsLoaded=False
            if cfllist is not None and len(cfllist) > 0:
                pm.Update("Downloading the master list of tags")
                tagsLoaded=MasterTags().Load(f"/{self.RootDir}")
        if cfllist is None or len(cfllist) == 0:
            # Without the list there is nothing to edit. Say so, and let main() close down -- rather than carry on with
            # a window that is never shown, leaving FE running invisibly (and holding the lock) with no way to quit it.
            wx.MessageBox("The list of fanzines (Classic_Fanzines.html) could not be downloaded from the server, so "
                          "FanzinesEditor cannot start. Check the connection and try again; the log has the details.",
                          "FanzinesEditor", wx.OK|wx.ICON_ERROR)
            self.failure=True
            return
        # Without the master list of tags, FE can't start: an upload of a list read as empty would wipe the server's.
        if not tagsLoaded:
            wx.MessageBox(f"The master list of tags ({MasterTags.Filename}) could not be read from the server, so "
                          f"FanzinesEditor cannot start. Check the connection and try again; the log has the details.",
                          "FanzinesEditor", wx.OK|wx.ICON_ERROR)
            self.failure=True
            return

        cfllist.sort(key=lambda cfl: cfl.ServerDir.casefold())
        self._fanzinesList=cfllist      # Update the linear list of fanzines
        self.Datasource.FanzineList=self._fanzinesList      # Update the rectangular grid of fanzine server directories

        self._dataGrid.HideRowLabels()
        self._dataGrid.HideColLabels()

        # Add a visble flag if we're in test mode
        self.m_TestMode.SetLabelText("")
        if Settings().IsTrue("Test mode"):
            self.m_TestMode.SetLabelText(f"Test Mode: {self.RootDir}")


        self.MarkAsSaved()
        self.RefreshWindow()

        self.Show(True)
        self.Raise()    # Bring the window to the top
        self.tSearch.SetFocus()     # Put the focus/cursor in the search box (after Show, so it actually takes)


    @property
    def Datasource(self) -> FanzinesPage:       
        return self._Datasource
    @Datasource.setter
    def Datasource(self, val: FanzinesPage):
        self._Datasource=val
        self._dataGrid.Datasource=val


    def OnClosePressed( self, event ):
        self.OnClose(event)

    def OnExitPressed( self, event ):
        self.OnClose(event)

    def OnClose(self, event):
        # Offer Exit Anyway / Upload and Exit / Cancel when the list has unsaved changes (added/deleted fanzines).
        changed=" and ".join(([] if len(self._listChanges) == 0 else ["the list of fanzines"])+(["the master list of tags"] if MasterTags().Edited else []))
        choice=OnCloseHandling3(event, self.NeedsSaving(), f"{changed[:1].upper()}{changed[1:]} {'have' if ' and ' in changed else 'has'} been changed but not yet uploaded.")
        if choice == "cancel":
            return
        if choice == "upload":
            self.OnUploadPressed(event)
            if self.NeedsSaving():      # Upload failed -- keep the window open so the changes aren't lost
                return

        self.MarkAsSaved()  # Uploaded, or the user chose to discard the changes

        # Save the window's position
        pos=self.GetPosition()
        Settings("FanzinesEditor state.json").Put("Top Level Window Position", (pos.x, pos.y))
        size=self.GetSize()
        Settings("FanzinesEditor state.json").Put("Top Level Window Size", (size.width, size.height))

        self.Destroy()
        LogClose()
        # sys.exit(1)


    def UpdateNeedsSavingFlag(self):       
        s="Editing Fanzines "
        if self.NeedsSaving():
            s=s+" *"        # Add on a change marker if needed
        self.SetTitle(s)


    def RefreshWindow(self, DontRefreshGrid: bool=False)-> None:
        self.UpdateNeedsSavingFlag()
        if not DontRefreshGrid:
            try:
                # Not the old selection: a search changes which fanzine is where, so it would mark some other fanzine (or a
                # cell past the end of a shorter list -- Edie's "invalid row index", 2026-10-19)
                self.wxGrid.ClearSelection()
                self._dataGrid.RefreshWxGridFromDatasource(RetainSelection=False)
            except Exception as e:
                # Redrawing the list can fail inside wx: Edie, 2026-10-19, typing in the search box, got "GetRowPos(): invalid
                # row index", and the list then never redrew. Log what's needed to find why, then redraw it afresh -- without
                # the old cursor and selection, which may point at rows the new list doesn't have. If even that fails, the
                # error goes on to the internal-error message as before.
                g=self.wxGrid
                blocks=[(tl.Row, br.Row) for tl, br in zip(g.GetSelectionBlockTopLeft(), g.GetSelectionBlockBottomRight())]
                LogError(f"RefreshWindow: the list of fanzines could not be redrawn: {type(e).__name__}: {e}\n"
                         f"    search={self.tSearch.GetValue()!r}  fanzines shown={len(self.Datasource.FanzineList)}  "
                         f"datasource rows={self.Datasource.NumRows}  grid rows={g.GetNumberRows()}  "
                         f"cursor=({g.GetGridCursorRow()},{g.GetGridCursorCol()})  selected rows={list(g.GetSelectedRows())}  "
                         f"selected blocks={blocks}  batch={g.GetBatchCount()}  frozen={g.IsFrozen()}")
                while g.GetBatchCount() > 0:
                    g.EndBatch()
                while g.IsFrozen():
                    g.Thaw()
                g.ClearSelection()
                self._dataGrid.RefreshWxGridFromDatasource(RetainSelection=False, RetainCursorPos=False)


    # ----------------------------------------------
    # The list's changes have been uploaded -- or the user chose to discard them
    def MarkAsSaved(self):
        self._listChanges={}
        self.UpdateNeedsSavingFlag()


    # Only real changes count. (Comparing the displayed grid with what was saved made a search look like a change.)
    # Tags added to the master list (from a fanzine's Edit Tags) count, too: they're uploaded along with the list.
    def NeedsSaving(self):
        return len(self._listChanges) > 0 or MasterTags().Edited


    def OnSearchText(self, event):       
        self.SearchFanzineList()


    def OnSearchTextChar(self, event: wx.KeyEvent):
        if event.GetKeyCode() != 13:
            event.Skip()
            return
        # A Return was pressed.  If the list of fanzines is down to 1, treat this as a request to open it.  (Otherwise, just process normally.)
        if len(self.Datasource._fanzineList) != 1:
            event.Skip()
            return

        self.clickedColumn=0
        self.clickedRow=0
        self.clickType="auto"
        self.OpenClickedCell(0, 0)


    def SearchFanzineList(self):       
        searchtext=self.tSearch.GetValue()
        fanzinelist=self._fanzinesList      # An empty search box shows them all (it used to leave the last search's list)
        if searchtext != "":
            fanzinelist=[x for x in self._fanzinesList if searchtext.casefold().replace("_", " ") in x.ServerDir.casefold().replace("_", " ") or searchtext.casefold() in x.Name.MainName.casefold()]
        self.Datasource.FanzineList=fanzinelist
        self.RefreshWindow()


    def OnClearSearch( self, event ):       
        self.Datasource.FanzineList=self._fanzinesList
        self.tSearch.SetValue("")
        self.RefreshWindow()


    @GuardReentry
    def OnAddNewFanzine(self, event):

        # Pass the FULL list of server directories (not self.Datasource.ServerDirs, which reflects only the
        # currently-displayed rows and so would miss duplicates while a search filter is active).
        with FanzineIndexPageWindow(None, ExistingFanzinesServerDirs=[x.ServerDir for x in self._fanzinesList]) as fsw:
            fsw.ShowModal()

            # Rows may have been moved to other fanzines (possibly newly created ones) from within the dialog;
            # update or add their list entries.
            changed=False
            for cfl in fsw.MovedTargetCFLs:
                self.MergeCFLIntoList(cfl)
                changed=True

            reconnected=""
            if fsw._uploaded:
                FTPLog().AppendItemVerb("New Fanzine", f"{Tagit("FanzineName", fsw.CFL.Name.MainName)}", Flush=True)
                # A new fanzine has been added.
                self.MergeCFLIntoList(fsw.CFL)
                changed=True
            elif fsw._reconnected:
                # Instead, a fanzine already on the server, but missing from the list, goes back on it
                FTPLog().AppendItemVerb("Reconnect Fanzine", f"{Tagit("FanzineName", fsw.CFL.Name.MainName)} {Tagit("ServerDir", fsw.CFL.ServerDir)}", Flush=True)
                self.MergeCFLIntoList(fsw.CFL)
                changed=True
                reconnected=fsw.CFL.ServerDir

        self.UpdateNeedsSavingFlag()    # (Tags may have been added to the master list)
        if not changed:
            return
        self._fanzinesList.sort(key=lambda cfl: cfl.ServerDir.casefold())
        self.Datasource.FanzineList=self._fanzinesList
        self.SearchFanzineList()
        self.RefreshWindow()

        # A fanzine put back on the list is opened for editing, as though it had been chosen from the list
        if reconnected != "":
            self.OpenFanzine(reconnected)


    # Update the list entry for this CFL's server directory, or add it if it isn't in the list (e.g. a fanzine
    # newly created by Move to Different Fanzine from within another fanzine's dialog).
    def MergeCFLIntoList(self, cfl: ClassicFanzinesLine) -> None:
        hits=[i for i, x in enumerate(self._fanzinesList) if x.ServerDir.lower() == cfl.ServerDir.lower()]
        if hits:
            # A fanzine index page only knows its creation date while the fanzine is being created, so the CFL from
            # uploading an existing fanzine has none. Keep the list entry's date rather than letting the replacement
            # blank it -- it would be written back as "January 01, 1900", which also drops the "New" flag.
            if cfl._created is None:
                cfl._created=self._fanzinesList[hits[0]]._created
            # Likewise an upload which changed nothing leaves the Updated date unset: keep the entry's (FE-13)
            if cfl._updated is None:
                cfl._updated=self._fanzinesList[hits[0]]._updated
            self._fanzinesList[hits[0]]=cfl
        else:
            self._fanzinesList.append(cfl)
        self._listChanges[cfl.ServerDir.lower()]=cfl


    def OnGridCellLeftClick( self, event ):
        row=event.GetRow()
        if row > self.Datasource.NumRows-1:
            return
        col=event.GetCol()
        if col > self.Datasource.NumCols-1:
            return
        loc=row*self.Datasource.NumCols+col
        if loc >= len(self.Datasource._fanzineList):
            return
        cfl=self.Datasource._fanzineList[loc]
        self.CFLText.Label=f"{cfl}"
        self._dataGrid.OnGridCellLeftClick(event)


    #-------------------
    def OnGridCellDoubleClick(self, event):       
        self._dataGrid.SaveClickLocation(event, "double")
        self.OpenClickedCell(event.Col, event.Row)


    @GuardReentry
    def OpenClickedCell(self, icol: int, irow: int):
        self.OpenFanzine(self._Datasource.Rows[irow][icol])


    #-------------------
    # A right-click on the list pops up what can be done to the fanzine clicked on: grayed out on an empty cell
    def OnGridCellRightClick(self, event):
        self._dataGrid.SaveClickLocation(event, "right")
        self._popupFanzine=self.FanzineAt(event.GetRow(), event.GetCol())
        for mi in self.m_FanzinesPopup.GetMenuItems():
            mi.Enable(self._popupFanzine != "")
        self.PopupMenu(self.m_FanzinesPopup)


    # A right-click on the window outside the list: there's no fanzine for the menu to act on, so no menu
    def FanzinesGridGenOnContextMenu(self, event):
        pass


    # The fanzine (its server directory) in a cell of the list, or "" if the cell is empty or outside the list
    def FanzineAt(self, irow: int, icol: int) -> str:
        if 0 <= irow < self.Datasource.NumRows and 0 <= icol < self.Datasource.NumCols:
            return self.Datasource.Rows[irow][icol]
        return ""


    def OnPopupOpenFanzine(self, event):
        self.OpenClickedCell(self._dataGrid.clickedColumn, self._dataGrid.clickedRow)


    def OnPopupDeleteFanzine(self, event):
        self.DeleteFanzine(self._popupFanzine)


    # Open a fanzine's index page for editing, and update the list from whatever was uploaded there
    def OpenFanzine(self, serverDir: str) -> None:
        with FanzineIndexPageWindow(None, serverDir=serverDir) as fipw:
            if fipw.failure:
                wx.MessageBox(f"Unable to load {serverDir}", caption="Loading Fanzine Index page", parent=self)
                Log(f"FanzineIndexPageWindow('{serverDir}') failed")
                return
            fipw.ShowModal()

        self.UpdateNeedsSavingFlag()    # (Tags may have been added to the master list)
        # The edit may have updated some of the parameters -- and rows may have been moved to other fanzines
        # (possibly newly created ones) whose list entries also need updating or adding.
        # (We can't use icol/irow to locate the entry -- they're meaningless if a search was active -- so we
        # match on the server directory, which is unique.)
        changed=False
        if fipw.CFL is not None:
            self.MergeCFLIntoList(fipw.CFL)
            changed=True
        for cfl in fipw.MovedTargetCFLs:
            self.MergeCFLIntoList(cfl)
            changed=True
        if changed:
            # Display the updated fanzines list
            self._fanzinesList.sort(key=lambda cfl: cfl.ServerDir.casefold())
            self.Datasource.FanzineList=self._fanzinesList
            self.SearchFanzineList()
            self.RefreshWindow()

    #-------------------
    # Upload the fanzines list to the classic fanzine page
    @GuardReentry
    def OnUploadPressed( self, event ):
        # Tags added to the master list this session go up first
        if MasterTags().Edited:
            with ModalDialogManager(ProgressMessage2, f"Uploading '{MasterTags.Filename}'", parent=self):
                tagsUploaded=MasterTags().Upload(f"/{self.RootDir}")
            if not tagsUploaded:
                wx.MessageBox("The master list of tags could not be uploaded (the log has the details), so nothing was "
                              "uploaded. Your changes are still pending: try the upload again later.", "Upload failed",
                              wx.OK|wx.ICON_WARNING, parent=self)
                return
            self.UpdateNeedsSavingFlag()
            if len(self._listChanges) == 0:
                return      # (The list itself hasn't changed)

        # FE is often left running for days, and other sessions may have uploaded the list since this one read it. So
        # don't write our copy over theirs: re-read the list from the server and apply just this session's changes.
        with ModalDialogManager(ProgressMessage2, "Downloading main fanzine page", parent=self):
            fresh=GetClassicFanzinesList()
        if fresh is None or len(fresh) == 0:
            wx.MessageBox("The list of fanzines could not be read from the server, so it was not uploaded. Your changes "
                          "are still pending: try the upload again later.", "Upload failed", wx.OK|wx.ICON_WARNING, parent=self)
            return
        # The upload writes back the whole list as just read, so a list which wasn't read completely would lose the
        # fanzines missing from it. Other sessions may have deleted a few, but not this many: stop rather than risk it.
        allowance=max(10, len(self._fanzinesList)//20)
        if len(fresh) < len(self._fanzinesList)-allowance:
            Log(f"OnUploadPressed: the list read from the server has {len(fresh)} fanzines, but this session has "
                f"{len(self._fanzinesList)}; not uploading", isError=True)
            wx.MessageBox(f"The list of fanzines just read from the server has only {len(fresh)} fanzines, but this session "
                          f"has {len(self._fanzinesList)} -- far fewer than other sessions' deletions could explain, so it "
                          f"probably wasn't read completely. To be safe, nothing was uploaded, and your changes are still "
                          f"pending. Try the upload again later; if this keeps happening, check Classic_Fanzines.html on "
                          f"the server.", "Upload stopped", wx.OK|wx.ICON_WARNING, parent=self)
            return
        for serverDir, cfl in self._listChanges.items():
            hits=[i for i, x in enumerate(fresh) if x.ServerDir.lower() == serverDir]
            if cfl is None:
                for i in reversed(hits):
                    del fresh[i]
            elif hits:
                # The server's list is where creation dates live, so keep its date unless it's missing or was wiped (FE-1)
                if fresh[hits[0]]._created is not None and fresh[hits[0]]._created.Date.year > 1900:
                    cfl._created=fresh[hits[0]]._created
                if cfl._updated is None:        # (This session didn't change the fanzine: keep its Updated date)
                    cfl._updated=fresh[hits[0]]._updated
                fresh[hits[0]]=cfl
            else:
                fresh.append(cfl)
        fresh.sort(key=lambda cfl: cfl.ServerDir.casefold())

        success=PutClassicFanzineList(fresh, self.RootDir)
        self.Raise()    # Bring the window to the top
        self.tSearch.SetFocus()     # And put the focus/cursor in the search box
        if not success:
            wx.MessageBox("The list of fanzines could not be uploaded (the log has the details). Your changes are still "
                          "pending: try the upload again later.", "Upload failed", wx.OK|wx.ICON_WARNING, parent=self)
            return

        # Show the list as it now is on the server, including other sessions' changes
        self._fanzinesList=fresh
        self.Datasource.FanzineList=self._fanzinesList
        self.SearchFanzineList()
        self.RefreshWindow()
        self.MarkAsSaved()

        # Refresh our lock's timestamp, so it expires 12 hours after we last did something rather than after we started
        # (SetLock leaves someone else's unexpired lock alone)
        id=Settings().Get("ID")
        if id is not None:
            Lock().SetLock(f"/{self.RootDir}", id)

    # ------------------
    def OnDeleteFanzineClicked( self, event):
        row=self._dataGrid.clickedRow
        col=self._dataGrid.clickedColumn
        type=self._dataGrid.clickType
        if row is None or col is None or type is None:
            wx.MessageBox("No fanzine selected for deletion.", parent=self)
            return
        if type == "left":
            self.DeleteFanzine(self._dataGrid.Datasource.Rows[row][col])


    # Ask, then take a fanzine off the list (by its server directory)
    def DeleteFanzine(self, selectedFanzine: str) -> None:
        dlg=wx.MessageDialog(self, f"Really delete {selectedFanzine}?", "Delete fanzine?", wx.YES_NO|wx.ICON_QUESTION)
        result=dlg.ShowModal()
        dlg.Destroy()
        if result == wx.ID_YES:
            self._fanzinesList=[x for x in self._fanzinesList if x.ServerDir != selectedFanzine]
            self._listChanges[selectedFanzine.lower()]=None
            self._fanzinesList.sort(key=lambda cfl: cfl.ServerDir.casefold())
            searchtext=self.tSearch.GetValue()
            fanzinelist=self._fanzinesList
            if searchtext != "":
                fanzinelist=[x for x in self._fanzinesList if searchtext.casefold().replace("_", " ") in x.ServerDir.casefold().replace("_", " ") or searchtext.casefold() in x.Name.MainName.casefold()]
            self.Datasource.FanzineList=fanzinelist
            self.RefreshWindow()


    # ------------------
    # Bring every fanzine the Classic list says is behind up to date: its PDFs' headers (PDF_HEADER_VERSION) and its page's
    # format (FIP_FORMAT_VERSION). A fanzine the list says is up to date is skipped without its page being read, so a run
    # that's stopped part way can simply be started again later. This window is disabled while it runs, under a progress
    # window which can pause or stop it once the file in progress is done. The list goes up at the end, recording it all.
    @GuardReentry
    def OnBringUpToDateClicked(self, event):
        stale=[c for c in self._fanzinesList if self.IsStale(c)]
        if len(stale) == 0:
            hopeless=sum(1 for c in self._fanzinesList if c.DonePdfVersion < PDF_HEADER_VERSION)
            wx.MessageBox(f"All {len(self._fanzinesList)} fanzines are up to date"+
                          (f", except for {Pluralize(hopeless, 'fanzine')} with PDFs which an earlier run found couldn't be brought "
                           f"up to date (Bring Page Up to Date on its page tries them again)." if hopeless else "."), "Bring Up to Date", parent=self)
            return
        with wx.MessageDialog(self, f"{len(stale)} of the {len(self._fanzinesList)} fanzines are not up to date. Bring them up to date "
                                    f"now?\n\nFor each one, every PDF whose header isn't up to date is downloaded, re-done and uploaded again, "
                                    f"and the page itself is re-written if need be. That can take hours. It can be paused, or stopped "
                                    f"and started again later: it carries on where it left off.", "Bring Up to Date",
                              wx.YES_NO|wx.ICON_QUESTION) as dlg:
            if dlg.ShowModal() != wx.ID_YES:
                return
        self.BringFanzinesUpToDate(stale)


    # Whether Bring Up to Date has work to do on a fanzine. (One whose PDFs have all been tried under this version, leaving
    # only ones which can't be done, isn't tried again.)
    @staticmethod
    def IsStale(c: ClassicFanzinesLine) -> bool:
        return (c.DonePdfVersion < PDF_HEADER_VERSION and c.TriedPdfVersion < PDF_HEADER_VERSION) or c.DoneFipVersion < FIP_FORMAT_VERSION


    # The right-click menu's Bring Up to Date: the same, for just the fanzine clicked on
    @GuardReentry
    def OnPopupBringFanzineUpToDate(self, event):
        hits=[c for c in self._fanzinesList if c.ServerDir == self._popupFanzine]
        if len(hits) == 0:
            wx.MessageBox(f"'{self._popupFanzine}' isn't on the list of fanzines.", "Bring Up to Date", parent=self)
            return
        entry=hits[0]
        if not self.IsStale(entry):
            if entry.DonePdfVersion < PDF_HEADER_VERSION:
                msg=(f"'{entry.ServerDir}' is up to date, except for PDFs which an earlier run found couldn't be brought up to date "
                     f"(Bring Page Up to Date on its page tries them again).")
            else:
                msg=f"'{entry.ServerDir}' is already up to date."
            wx.MessageBox(msg, "Bring Up to Date", parent=self)
            return
        with wx.MessageDialog(self, f"Bring '{entry.ServerDir}' up to date now?\n\nEvery PDF whose header isn't up to date is downloaded, "
                                    f"re-done and uploaded again, and the page itself is re-written if need be.", "Bring Up to Date",
                              wx.YES_NO|wx.ICON_QUESTION) as dlg:
            if dlg.ShowModal() != wx.ID_YES:
                return
        self.BringFanzinesUpToDate([entry])


    # Bring the given fanzines (Classic list entries) up to date under a progress window, then upload the list and report
    def BringFanzinesUpToDate(self, stale: list[ClassicFanzinesLine]) -> None:
        problems: list[str]=[]
        brought=0       # Fanzines now completely up to date
        ctl=BringUpToDateProgress(self, "Bring Up to Date")
        ctl.Show()
        try:
            with wx.WindowDisabler(ctl):
                for i, entry in enumerate(stale):
                    ctl.SetFanzinesRemaining(len(stale)-i)
                    if ctl.Checkpoint():
                        break
                    ctl.Update(f"Reading {entry.ServerDir}")
                    ctl.LogItem(entry.ServerDir)
                    # A fanzine which goes wrong in an unexpected way (e.g. a garbled page can make the parser raise rather than
                    # fail) is reported and skipped, so it can't stop the run before the list is uploaded
                    fipw=None
                    try:
                        fipw=FanzineIndexPageWindow(None, serverDir=entry.ServerDir)
                        if fipw.failure:
                            problems.append(f"{entry.ServerDir}: its page could not be read")
                            continue
                        problems.extend(fipw.BringUpToDate(ctl, entry))
                        if fipw.CFL is not None:
                            self.MergeCFLIntoList(fipw.CFL)
                            if fipw.CFL.DonePdfVersion >= PDF_HEADER_VERSION and fipw.CFL.DoneFipVersion >= FIP_FORMAT_VERSION:
                                brought+=1
                    except Exception as e:
                        import traceback
                        LogError(f"OnBringUpToDateClicked: {entry.ServerDir}: {type(e).__name__}: {e}\n{traceback.format_exc()}")
                        problems.append(f"{entry.ServerDir}: it was skipped because of an unexpected error ({type(e).__name__}: {e})")
                        ctl.LogItem(f"    skipped: unexpected error ({type(e).__name__})")
                    finally:
                        if fipw is not None:
                            fipw.Destroy()
            stopped=ctl.QuitRequested
        finally:
            ctl.Destroy()

        # Record it all on the Classic list
        if self.NeedsSaving():
            self.OnUploadPressed(None)
        if len(stale) == 1:
            done=f"'{stale[0].ServerDir}' {'is now' if brought else 'is not yet fully'} up to date."
        else:
            done=f"{brought} of the {len(stale)} fanzines which weren't up to date now are."
        msg=f"{'Stopped part way. ' if stopped else ''}{done}{' Start Bring Up to Date again to carry on.' if stopped else ''}"
        if self.NeedsSaving():
            msg+="\n\nThe list of fanzines could not be uploaded, so this isn't recorded on it yet: upload it before closing."
        if problems:
            msg+=f"\n\n{Pluralize(len(problems), 'problem')} (the log has them all):\n"+"\n".join(problems[:20])+("\n..." if len(problems) > 20 else "")
            Log("Bring Up to Date problems:\n"+"\n".join(problems), isError=True)
        wx.MessageBox(msg, "Bring Up to Date", wx.OK|(wx.ICON_WARNING if problems else wx.ICON_INFORMATION), parent=self)


#=============================================================
# An individual file to be listed under a convention
# This is a single row
class FanzinesPageRow(GridDataRowClass):

    def __init__(self, cells: list[str]):
        GridDataRowClass.__init__(self)
        self._cells: list[str]=cells
        self._isText=False

    def __str__(self):
        return str(self._cells)

    def __len__(self):
        return len(self._cells)

    def __hash__(self):
        return sum([(i+1)*hash(x) for i, x in enumerate(self._cells)])

    def Extend(self, s: list[str]) -> None:
        self._cells.extend(s)

    # Make a deep copy of a FanzineTableRow
    def Copy(self) -> FanzinesPageRow:
        ftr=FanzinesPageRow([])
        ftr._cells=list(self._cells)        # (A copy of the list: sharing it, a change to the copy changed the original)
        return ftr

    # We multiply the cell has by the cell index (+1) so that moves right and left also change the signature
    def Signature(self) -> int:
        return self.__hash__()

    @property
    def Cells(self) -> list[str]:
        return self._cells
    @Cells.setter
    def Cells(self, newcells: list[str]):
        self._cells=newcells

    @property
    def CanDeleteColumns(self) -> bool:
        return False

    # This deletes a single column from the datasource.
    # It must be implemented here because WxDataGrid doesn't understand the details of the DataSource
    def DelCol(self, icol: int) -> None:
        del self._cells[icol]


    def __getitem__(self, index: int | slice) -> str | list[str]:
        if isinstance(index, int):
            return self._cells[index]
        if isinstance(index, slice):
            return self._cells[index]
            #return self._cells(self.List[index])
        raise KeyError

    def __setitem__(self, index: str | int | slice, value: str | int | bool) -> None:
        if isinstance(index, int):
            self._cells[index]=value
            return
        raise KeyError

    @property
    def IsEmptyRow(self) -> bool:
        return all([cell.strip() == "" for cell in self._cells])

    @property
    def IsTextRow(self) -> bool:
        return self._isText
    @IsTextRow.setter
    def IsTextRow(self, val: bool) -> None:
        self._isText=val

#####################################################################################################
#####################################################################################################

class FanzinesPage(GridDataSource):
    def __init__(self):
        GridDataSource.__init__(self)
        self._numCols=5
        self._colDefs: ColDefinitionsList=ColDefinitionsList([])
        for i in range(self._numCols):
            self._colDefs.append(ColDefinition("", IsEditable=IsEditable.Yes))
        self._rows: list[FanzinesPageRow]=[]
        self._gridDataRowClass=FanzinesPageRow
        #self._daysForUpdatedFlag=Settings().Get("How old is old", 90)

        self._fanzineList:list[ClassicFanzinesLine]=[]

    def __hash__(self):
        return sum([hash(x)*(i+1) for i, x in enumerate(self._fanzineList)])


    def Signature(self) -> int:        
        return self.__hash__()

    # Inherited from GridDataSource
    @property
    def Rows(self) -> list[FanzinesPageRow]:        
        return self._rows
    @Rows.setter
    def Rows(self, rows: list) -> None:        
        self._rows=rows

    @property
    def NumRows(self) -> int:        
        numcells=len(self._fanzineList)
        if numcells%self._numCols == 0:
            return numcells//self._numCols
        return numcells//self._numCols+1

    @property
    def FanzineList(self) -> list[ClassicFanzinesLine]:
        return self._fanzineList
    @FanzineList.setter
    def FanzineList(self, val: list[ClassicFanzinesLine]) -> None:
        self._fanzineList=val

        # Now distribute the 1-D fanzine list into the 2-D grid
        self._rows=[]
        for i in range(len(val)):
            row=i//self._numCols
            col=i%self._numCols
            if col == 0:
                self._rows.append(self._gridDataRowClass(self._numCols*[""]))
            self._rows[row][col]=val[i].ServerDir


    # The flat list of server-directory names currently shown in the grid (derived from the displayed rows)
    @property
    def ServerDirs(self) -> list[str]:
        serverdirs=[]
        for row in self._rows:
            for cell in row:
                if len(cell) > 0:
                    serverdirs.append(cell)
        return serverdirs


    def __getitem__(self, index: int) -> FanzinesPageRow:
        return self.Rows[index]

    def __setitem__(self, index: int, val: ClassicFanzinesLine) -> None:
        self._fanzineList[index]=val
    def CanAddColumns(self) -> bool:        
        return False

    def CanMoveColumns(self) -> bool:     
        return False             # Override if columns can't be moved


    def InsertEmptyRows(self, insertat: int, num: int=1) -> None:        
        for i in range(num):
            ftr=ClassicFanzinesLine()
            self._fanzineList.insert(insertat+i, ftr)


if __name__ == "__main__":
    main()