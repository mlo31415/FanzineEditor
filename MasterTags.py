from __future__ import annotations

from FTP import FTP
from Log import Log, LogError


#==========================================================================================================
# The master list of tags which a fanzine index page may carry. It's kept on the server at the fanzines root (next to
# Classic_Fanzines.html) in "Master Tags List.txt" as a comma-separated list (a tag can't contain a comma).
# It's read when FE starts. During a session, tags can be added to it (never removed: that's done by editing the file
# by hand), and it's uploaded along with the list of fanzines.
# Use it as MasterTags(): every instance shares the one list.
class MasterTags:
    Filename="Master Tags List.txt"
    _tags: list[str]=[]
    _added: list[str]=[]       # The tags this session has added (what an upload adds to the server's list)
    _edited: bool=False

    # Read the list from the server's root directory (e.g. "/fanzines"), creating an empty one if there is none.
    # Return False if it could be neither read nor created.
    def Load(self, rootDir: str) -> bool:
        MasterTags._edited=False
        MasterTags._added=[]
        if not FTP().FileExists(f"{rootDir}/{MasterTags.Filename}"):
            Log(f"MasterTags.Load(): there is no {rootDir}/{MasterTags.Filename}, so an empty one is being created")
            MasterTags._tags=[]
            if not FTP().PutFileAsString(rootDir, MasterTags.Filename, ""):
                LogError(f"MasterTags.Load(): could not create {rootDir}/{MasterTags.Filename} because: {FTP().LastMessage}")
                return False
            return True

        s=FTP().GetFileAsString(rootDir, MasterTags.Filename)
        if s is None:
            LogError(f"MasterTags.Load(): could not read {rootDir}/{MasterTags.Filename} because: {FTP().LastMessage}")
            return False
        MasterTags._tags=UniqueTags(SplitTags(s))
        Log(f"MasterTags.Load(): {len(MasterTags._tags)} tags read")
        return True


    # Upload the list to the server's root directory. Return False if that failed.
    # FE is often left running for days, and other sessions -- or a hand edit -- may have changed the server's list since
    # this one read it. So don't write our copy over theirs: re-read it and add just the tags this session has added.
    def Upload(self, rootDir: str) -> bool:
        server: list[str]=[]
        if FTP().FileExists(f"{rootDir}/{MasterTags.Filename}"):
            s=FTP().GetFileAsString(rootDir, MasterTags.Filename)
            if s is None:
                LogError(f"MasterTags.Upload(): could not re-read {rootDir}/{MasterTags.Filename} because: {FTP().LastMessage}")
                return False
            server=SplitTags(s)
        merged=UniqueTags(server+MasterTags._added)
        if not FTP().PutFileAsString(rootDir, MasterTags.Filename, ", ".join(merged)):
            LogError(f"MasterTags.Upload(): could not upload {rootDir}/{MasterTags.Filename} because: {FTP().LastMessage}")
            return False
        MasterTags._tags=merged
        MasterTags._added=[]
        MasterTags._edited=False
        return True


    # The tags, in alphabetical order
    @property
    def Tags(self) -> list[str]:
        return list(MasterTags._tags)

    # Has a tag been added since the list was read or uploaded?
    @property
    def Edited(self) -> bool:
        return MasterTags._edited
    @Edited.setter
    def Edited(self, val: bool) -> None:
        MasterTags._edited=val

    # Tags are matched ignoring case and surrounding spaces. Return the master list's spelling of a tag, or None.
    def Find(self, tag: str) -> str|None:
        for x in MasterTags._tags:
            if x.casefold() == tag.strip().casefold():
                return x
        return None

    def Contains(self, tag: str) -> bool:
        return self.Find(tag) is not None

    def Add(self, tag: str) -> None:
        tag=tag.strip()
        if tag == "" or "," in tag or self.Contains(tag):
            return
        MasterTags._tags.append(tag)
        MasterTags._tags.sort(key=lambda x: x.casefold())
        MasterTags._added.append(tag)
        MasterTags._edited=True


# Turn a comma-separated list of tags into a list, dropping blanks
def SplitTags(s: str) -> list[str]:
    return [x.strip() for x in s.split(",") if x.strip() != ""]


# One of each tag (ignoring case: the first spelling is kept), in alphabetical order
def UniqueTags(tags: list[str]) -> list[str]:
    unique: list[str]=[]
    for tag in tags:
        if tag.casefold() not in [x.casefold() for x in unique]:
            unique.append(tag)
    return sorted(unique, key=lambda x: x.casefold())
