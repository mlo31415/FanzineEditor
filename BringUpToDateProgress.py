from __future__ import annotations

import time
import wx

from WxHelpers import SetWindowIcon
from HelpersPackage import PyiResourcePath


# The progress window for Bring Up to Date (adapted from ConEditor's). The walk runs on the main thread; this window
# stays responsive because the walk calls Update() before each slow step and Checkpoint() after each PDF and each
# fanzine, and both pump the event queue (so the Pause/Quit buttons register). The buttons only set flags; the walk
# acts on them at its next Checkpoint -- after the file in progress has finished -- so a file is never left half-done.
#
# It duck-types WxHelpers.ProgressMessage2 (an Update(msg, delay) method), so the code that re-stamps PDFs reports here
# instead of opening progress messages of its own.
class BringUpToDateProgress(wx.Dialog):

    def __init__(self, parent, title: str) -> None:
        super().__init__(parent, title=title, size=(640, 460), style=wx.DEFAULT_DIALOG_STYLE|wx.RESIZE_BORDER)
        SetWindowIcon(self, PyiResourcePath("FanzinesEditor.ico"))

        self._start: float=time.monotonic()
        self._paused: bool=False
        self._quit: bool=False

        outer=wx.BoxSizer(wx.VERTICAL)
        status=wx.BoxSizer(wx.VERTICAL)
        self._elapsedText=wx.StaticText(self, label="Elapsed: 0:00:00")
        status.Add(self._elapsedText, 0, wx.ALL, 2)
        self._fanzinesText=wx.StaticText(self, label="Fanzines remaining: -")
        status.Add(self._fanzinesText, 0, wx.ALL, 2)
        self._pdfsText=wx.StaticText(self, label="PDFs remaining on this page: -")
        status.Add(self._pdfsText, 0, wx.ALL, 2)
        self._nowText=wx.StaticText(self, label="Now: -")
        status.Add(self._nowText, 0, wx.ALL, 2)
        # Acknowledges a Pause/Quit the moment it's pressed (it takes effect when the file in progress finishes)
        self._stateText=wx.StaticText(self, label="")
        f=self._stateText.GetFont()
        f.MakeBold()
        self._stateText.SetFont(f)
        self._stateText.SetForegroundColour(wx.Colour(180, 80, 0))
        status.Add(self._stateText, 0, wx.ALL, 2)
        outer.Add(status, 0, wx.EXPAND|wx.ALL, 8)

        # The scrolling log of what has been done
        self._log=wx.TextCtrl(self, style=wx.TE_MULTILINE|wx.TE_READONLY|wx.TE_DONTWRAP)
        outer.Add(self._log, 1, wx.EXPAND|wx.LEFT|wx.RIGHT, 8)

        btns=wx.BoxSizer(wx.HORIZONTAL)
        self._pauseButton=wx.Button(self, label="Pause")
        self._quitButton=wx.Button(self, label="Quit")
        btns.Add(self._pauseButton, 0, wx.ALL, 6)
        btns.Add(self._quitButton, 0, wx.ALL, 6)
        outer.Add(btns, 0, wx.ALIGN_RIGHT|wx.ALL, 4)

        self.SetSizer(outer)
        self._pauseButton.Bind(wx.EVT_BUTTON, self.OnPause)
        self._quitButton.Bind(wx.EVT_BUTTON, self.OnQuit)
        self.Bind(wx.EVT_CLOSE, self.OnQuit)     # The window's X means "quit after the current file"


    def OnPause(self, event) -> None:
        if self._quit:
            return
        self._paused=not self._paused
        if self._paused:
            self._pauseButton.SetLabel("Resume")
            self._SetState("Pausing -- will take effect when the current file finishes")
        else:
            self._pauseButton.SetLabel("Pause")
            self._SetState("Resuming...")

    def OnQuit(self, event) -> None:
        if self._quit:
            return
        self._quit=True
        self._paused=False          # (Unblock the pause loop, so the walk can wind down and save)
        self._pauseButton.Enable(False)
        self._quitButton.SetLabel("Quitting...")
        self._quitButton.Enable(False)
        self._SetState("Quitting -- will stop and save when the current file finishes")

    def _SetState(self, text: str) -> None:
        self._stateText.SetLabel(text)
        self._stateText.Update()    # Repaint it now, not at the next idle

    @property
    def QuitRequested(self) -> bool:
        return self._quit

    # A permanent line in the log
    def LogItem(self, text: str) -> None:
        self._log.AppendText(text+"\n")

    # What's happening right now. (Named Update so this can stand in for ProgressMessage2.)
    def Update(self, msg: str, delay: float=0) -> None:
        self._nowText.SetLabel("Now: "+msg)
        self._RefreshElapsed()
        self._Pump()

    def SetFanzinesRemaining(self, n: int) -> None:
        self._fanzinesText.SetLabel(f"Fanzines remaining: {n}")

    def SetPdfsRemaining(self, n: int) -> None:
        self._pdfsText.SetLabel(f"PDFs remaining on this page: {n}")

    def _RefreshElapsed(self) -> None:
        secs=int(time.monotonic()-self._start)
        self._elapsedText.SetLabel(f"Elapsed: {secs//3600}:{(secs%3600)//60:02d}:{secs%60:02d}")

    # Process pending events (button clicks, repaints). Harmless with no event loop running (tests).
    def _Pump(self) -> None:
        try:
            wx.SafeYield(self, onlyIfNeeded=True)
        except Exception:
            pass

    # Called by the walk after each PDF and each fanzine: lets the buttons register, waits here while paused, and returns
    # True if the user has asked to quit (the walk then stops taking on new work, and saves what it has done).
    def Checkpoint(self) -> bool:
        self._RefreshElapsed()
        self._Pump()
        if self._paused and not self._quit:
            self._SetState("Paused -- press Resume to continue.")
            while self._paused and not self._quit:
                self._RefreshElapsed()
                self._Pump()
                wx.MilliSleep(100)
            if not self._quit:
                self._SetState("")
        return self._quit
