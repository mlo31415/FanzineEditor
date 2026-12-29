r"""
Tier 1 tests for FanzinesEditor: run after every change. About a minute, no network, nothing outside a temporary folder.

    venv12\Scripts\python.exe tests\tier1.py

Runs against a fake FTP server in memory (fakeftp.py), seeded with real fanzine index pages (tests/fixtures) and a
Classic list written by FE itself. Results: tests/results/tier1.txt. Exit code 0 if everything passed.
"""
from __future__ import annotations

import csv
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness
from harness import Dialogs, MakePdf, PdfFacts

harness.Setup(1)

import wx
import wx.grid
import fakeftp
import FanzineIndexPageEdit as FIP
from ApaListings import ApaListings, LastNames, SplitTitle
import FanzinesEditor as FE
from ClassicFanzinesLine import ClassicFanzinesLine, ClassicFanzinesDate
from DeltaTracker import DeltaTracker
from FanzineIndexPageTableRow import FanzineIndexPageTableRow
from FanzineNames import FanzineNames
from FilenameParser import ParseFilename, KnownNames, ApaSpellings
from Settings import Settings
from WxDataGrid import ColDefinitionsList, ColDefinition

R=harness.Results("tier1")
TMP=harness.TMP
T=harness.TEST_ROOT
FIXTURE_DIRS={"Apollo": "Apollo", "Innuendo": "Innuendo", "Australian_SF_News": "Australian SF News"}


# ======================================================================================================================
# A fresh fake server, seeded with the fixture pages (under the real root, as on the live site), a small PDF for every
# PDF those pages link, and a Classic list written by FE's own PutClassicFanzineList.
def FreshServer() -> fakeftp.FakeServer:
    harness.Server=fakeftp.Install()
    S=harness.Server
    S.Put(f"/{T}/FanzinesEditor Log.txt", "")       # (The test root exists, with its log)
    for d in FIXTURE_DIRS:
        html=open(os.path.join(harness.FIXTURES_DIR, f"{d}.html"), encoding="utf-8").read()
        S.Put(f"/fanzines/{d}/index.html", html)
        for name in set(re.findall(r'href="([^"/:#?]+\.pdf)"', html, flags=re.IGNORECASE)):
            S.Put(f"/fanzines/{d}/{name}", open(MakePdf(os.path.join(TMP, "seed.pdf"), f"{d} {name}"), "rb").read())
    PutClassicList(0)
    Dialogs.Clear()
    return S


def MakeCfl(serverDir: str, name: str) -> ClassicFanzinesLine:
    c=ClassicFanzinesLine()
    c.ServerDir=serverDir
    c.Name=FanzineNames(name, "")
    c.Editors="Someone"
    c.Dates="1943-1946"
    c.Type="Genzine"
    c.Issues="3"
    c.Created=ClassicFanzinesDate("March 3, 2020")
    c.Updated=ClassicFanzinesDate("March 3, 2020")
    return c


def PutClassicList(extra: int, root: str="fanzines") -> None:
    """Write a Classic list with the fixture fanzines plus 'extra' made-up ones, using FE's own writer."""
    cfls=[MakeCfl(d, name) for d, name in FIXTURE_DIRS.items()]+[MakeCfl(f"Extra_{i:03}", f"Extra {i:03}") for i in range(extra)]
    FE.PutClassicFanzineList(cfls, root)


from harness import OpenPage, AddRow, EditFilename, Upload, MoveRows, Regenerate as RegenerateRow


def Page(d: str) -> str:
    return harness.Server.GetText(f"/{T}/{d}/index.html") or ""


def Files(d: str, root: str=T) -> list[str]:
    return harness.Server.Listing(f"/{root}/{d}")


def ServerPdf(path: str) -> dict:
    local=os.path.join(TMP, "downloaded.pdf")
    with open(local, "wb") as f:
        f.write(harness.Server.Get(path))
    return PdfFacts(local)


def Pdf(name: str, text: str="Test page", **kw) -> str:
    return MakePdf(os.path.join(TMP, name), text, **kw)


# ======================================================================================================================
def PureFunctions() -> None:
    R.Section("Dates, titles, headers")
    cd=ColDefinitionsList([ColDefinition(x) for x in ("Link", "Display Text", "Month", "Day", "Year")])
    for cells, want in ((["", "", "July", "4", "1978"], "July 4, 1978"), (["", "", "July", "", "1978"], "July 1978"),
                        (["", "", "", "", "1978"], "1978"), (["", "", "", "4", "1978"], "1978"), (["", "", "", "", ""], "")):
        got=FIP.DateFmt(FanzineIndexPageTableRow(cd, cells), cd)
        R.Check(got == want, f"DateFmt {cells[2:]} -> {want!r}", f"got {got!r}")
    cd2=ColDefinitionsList([ColDefinition(x) for x in ("Link", "Display Text", "Mo.", "Year")])
    try:
        got=FIP.ColSelect(FanzineIndexPageTableRow(cd2, ["", "", "July", "1978"]), cd2, "month")
    except Exception as e:
        got=f"{type(e).__name__}"
    R.Check(got == "July", "ColSelect finds a column only by its canonical name ('Mo.' for month)", f"got {got!r}")

    # Only column 0 holds the link's display text.  A later column named Issue or Title belongs to the page, and
    # renaming it here would publish the new name (Spectator has a published column headed "Display Text").
    for headers, wantNames, wantLabels, why in (
            (["Issue", "Editor", "Year"], ["Display Text", "Editor", "Year"], ["Display Text", "Editor", "Year"],
             "column 0 named Issue is the display text"),
            (["Title", "Editor", "Year"], ["Display Text", "Editor", "Year"], ["Display Text", "Editor", "Year"],
             "so is column 0 named Title, as on the old pages"),
            (["Issue", "Title", "Editor"], ["Display Text", "Title", "Editor"], ["Display Text", "Title", "Editor"],
             "but a later Title column keeps its name, and isn't labelled Display Text either"),
            (["Issue", "Issue", "Editor"], ["Display Text", "Issue", "Editor"], ["Display Text", "Issue", "Editor"],
             "a later Issue column keeps its name too (it was renamed '(Issue)' and published that way)"),
            (["Issue", "Vol", "Notes"], ["Display Text", "Volume", "Notes"], ["Display Text", "Vol", "Notes"],
             "other columns are still canonicized (Vol -> Volume, shown as 'Vol')")):
        cds=FIP.ColNamesToColDefs(headers)
        got=([c.Name for c in cds], [c.Preferred for c in cds])
        R.Check(got == (wantNames, wantLabels), why, f"got {got}")

    for series, issue, want in (("Quandry", "Quandry 13", "Quandry 13"), ("Quandry", "Q 13", "Quandry: Q 13"),
                                ("The Fantasy Rotator", "Fantasy Rotator 312", "Fantasy Rotator 312"),
                                ("MT VOID", "MT_VOID 1234", "MT_VOID 1234"), ("Fan", "Fanac 3", "Fan: Fanac 3"), ("Apollo", "", "Apollo")):
        got=FIP.PDFTitle(series, issue)
        R.Check(got == want, f"PDF title {series!r} + {issue!r} -> {want!r}", f"got {got!r}")

    root="https://www.fanac.org/fanzines/"
    fmt, items=FIP.PDFHeader("Quandry", "Quandry 13", "Quandry", "September 1951")
    R.Check(fmt == "{} ({})  --  from {}" and items == [root+"Quandry/", "Quandry 13", "September 1951", root, "fanac.org/fanzines"],
            "header: issue named after the fanzine -> one name, linked", f"{fmt!r} {items}")
    fmt, items=FIP.PDFHeader("Clubby News", "Bulletin 4", "Clubby_News", "")
    R.Check(fmt == "{}: {}  --  from {}" and items[:4] == [root+"Clubby_News/", "Clubby News", root+"Clubby_News/", "Bulletin 4"],
            "header: issue with its own name -> both names, both linked; no date, no parentheses", f"{fmt!r} {items}")


def PdfWork() -> None:
    R.Section("PDF metadata and headers (local files)")
    cd=ColDefinitionsList([ColDefinition(x) for x in ("Link", "Display Text", "Editor", "Month", "Day", "Year", "Mailing")])
    row=FanzineIndexPageTableRow(cd, ["x.pdf", "Rabanos 67", "", "January", "27", "1966", "Apa-L 67"])
    src=Pdf("meta.pdf", xmpTitle="Scan0001")
    copy=FIP.SetPDFMetadata(src, row, cd, editors="Fred Patten<br>Bruce Pelz", mainName="Rabanos", country="US", fanzineType="Apazine")
    f=PdfFacts(copy)
    md=f["metadata"]
    R.Check(md["title"] == "Rabanos 67", "title leaves off the fanzine name the issue name begins with", md["title"])
    R.Check(md["author"] == "Fred Patten, Bruce Pelz", "author: the fanzine's editors, <br> -> comma (no Editor in the row)", md["author"])
    R.Check(md["subject"] == "Fanzine; Rabanos; Apazine; fan history; fanac.org", "subject", md["subject"])
    R.Check(md["keywords"] == "Rabanos, January 27, 1966, Apa-L 67, US, fanac.org, fan history, science fiction fanzine", "keywords", md["keywords"])
    R.Check(f["xmp"] == "", "the scanner's XMP metadata (title 'Scan0001') is removed")
    os.remove(copy)

    bad=os.path.join(TMP, "bad.pdf")
    open(bad, "wb").write(b"%PDF-1.4\nthis is not really a pdf\n")
    import fitz
    enc=os.path.join(TMP, "enc.pdf")
    d=fitz.open(Pdf("plain.pdf"))
    d.save(enc, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="secret")
    d.close()
    for path, what in ((bad, "damaged"), (enc, "encrypted"), (os.path.join(TMP, "missing.pdf"), "missing")):
        try:
            got=FIP.SetPDFMetadata(path, row, cd, mainName="X")
        except Exception as e:
            got=f"raised {type(e).__name__}"
        R.Check(got == "", f"{what} PDF: refused cleanly", f"got {got!r}")

    copy, problem=FIP.PrepareIssuePdf(src, row, cd, "Rabanos", editors="Fred Patten", mainName="Rabanos")
    f=PdfFacts(copy)
    R.Check(problem == "" and f["hasHeader"] and "Rabanos 67 (January 27, 1966)" in f["header"], "header stamped on page 1", f["header"])
    R.Check(f["links"] == ["https://www.fanac.org/fanzines/Rabanos/", "https://www.fanac.org/fanzines/"], "header links", str(f["links"]))
    srcHeight=PdfFacts(src)["height"]
    title=[s for s in f["spans"] if s[0] == 11]
    eds=[s for s in f["spans"] if s[0] == 9]
    R.Check(len(eds) == 1 and eds[0][5] == "ed: Fred Patten" and abs(eds[0][1]-title[0][1]) < 0.1 and eds[0][2] >= title[0][4],
            "editor line: 9 point, below the title, starting where the title starts", f"{eds} {title[:1]}")
    R.Check(f["height"]-srcHeight == 33, "the editor line adds only 5 points to the header (28 -> 33)", f"{f['height']-srcHeight}")
    from PDFHelpers import AddPdfPageHeader
    AddPdfPageHeader(copy, "{}  --  from {}", ["https://www.fanac.org/fanzines/B/", "Replacement Header", "https://www.fanac.org/fanzines/", "fanac.org/fanzines"],
                     logo=FIP._g_headerLogo)
    f=PdfFacts(copy)
    R.Check("Replacement Header" in f["header"] and "Rabanos" not in f["header"] and "Fred" not in f["header"] and "\x00" not in f["header"],
            "a replaced header is readable, and the old one's text (editor line too) is gone", f["header"])
    R.Check(f["height"]-srcHeight == 28, "replacing it with a header without an editor line shrinks the page back to +28", f"{f['height']-srcHeight}")
    os.remove(copy)

    # Edie, 2026-11-13: a 370-page PDF exported from Excel (124,400 objects) froze FE for many minutes in the save's duplicate-object
    # merging (garbage=3 or 4). A made-up PDF doesn't reproduce the slowness, so check the setting instead.
    saves=[]
    realSave=fitz.Document.save
    def RecordSave(self, *a, **k):
        saves.append(k.get("garbage", 0))
        return realSave(self, *a, **k)
    fitz.Document.save=RecordSave
    try:
        copy, problem=FIP.PrepareIssuePdf(src, row, cd, "Rabanos", editors="Fred Patten", mainName="Rabanos")
    finally:
        fitz.Document.save=realSave
    R.Check(problem == "" and len(saves) == 2 and all(g < 3 for g in saves), "preparing a PDF never uses the slow duplicate merging (garbage 3 or 4)", str(saves))
    os.remove(copy)

    many="Terry Carr\nDave Rike\nRon Ellik\nBob Pavlat\nBill Rotsler\nBjo Trimble\nTed White\nWalt Willis\nBob Shaw"
    copy, problem=FIP.PrepareIssuePdf(src, row, cd, "Rabanos", editors=many, mainName="Rabanos")
    f=PdfFacts(copy)
    title=[s for s in f["spans"] if s[0] == 11]
    eds=[s for s in f["spans"] if s[0] == 9]
    R.Check(len(eds) == 1 and eds[0][5].startswith("ed: Terry Carr, Dave Rike") and eds[0][5].endswith("...") and eds[0][3] <= max(s[3] for s in title),
            "a long editor list is cut short with '...' before the title line's right end", f"{eds} title ends {max(s[3] for s in title)}")
    os.remove(copy)
    rowEd=FanzineIndexPageTableRow(cd, ["x.pdf", "Rabanos 68", "Bruce Pelz", "February", "", "1966", ""])
    copy, problem=FIP.PrepareIssuePdf(src, rowEd, cd, "Rabanos", editors="Fred Patten", mainName="Rabanos")
    eds=[s[5] for s in PdfFacts(copy)["spans"] if s[0] == 9]
    R.Check(eds == ["ed: Bruce Pelz"], "the issue's own Editor overrides the fanzine's", str(eds))
    os.remove(copy)
    for editors in ("", "(uncredited)"):
        copy, problem=FIP.PrepareIssuePdf(src, row, cd, "Rabanos", editors=editors, mainName="Rabanos")
        f=PdfFacts(copy)
        R.Check(problem == "" and f["hasHeader"] and not [s for s in f["spans"] if s[0] == 9] and f["height"]-srcHeight == 28,
                f"editors {editors!r}: no editor line, header as before (+28)", f"{f['spans']} {f['height']-srcHeight}")
        os.remove(copy)

    # A rotated first page (shared PDFHelpers; mlo, 2026-11-29): it's made upright -- looking the same -- and gets its header
    # like any other. (Before, the header's links and logo landed in the wrong place, so FE gave rotated pages no header.)
    import fitz
    import shutil
    import PDFHelpers
    def Geometry(path: str) -> tuple:
        doc=fitz.open(path)
        page=doc[0]
        band=PDFHelpers._read_extent(doc, page) or 0
        links=[fitz.Rect(l["from"]) for l in page.get_links()]
        out=(page.rotation, round(page.rect.width), round(page.rect.height), band, len(links), all(r.y1 <= band+0.5 for r in links))
        doc.close()
        return out
    for rotation in (90, 180, 270):
        src=Pdf(f"rot{rotation}.pdf", rotation=rotation)
        w0, h0=(600, 420) if rotation in (90, 270) else (420, 600)      # (The page as displayed)
        copy, problem=FIP.PrepareIssuePdf(src, row, cd, "Rabanos", mainName="Rabanos")
        f=PdfFacts(copy)
        rot, w, h, band, nlinks, inBand=Geometry(copy)
        R.Check(problem == "" and f["hasHeader"] and f["header"].startswith("Rabanos 67") and rot == 0 and (w, h) == (w0, h0+band) and nlinks == 2 and inBand
                and "Test" in f["words"],
                f"page 1 rotated {rotation}: made upright and given its header, links in the header, the page grown by just the header",
                f"{problem!r} rot={rot} {w}x{h} band={band} links={nlinks} inBand={inBand} header={f['header'][:30]!r}")
        FIP.AddPdfPageHeader(copy, *FIP.PDFHeader("Rabanos", "Rabanos 67", "Rabanos", "January 27, 1966"), logo=FIP._g_headerLogo)
        R.Check(Geometry(copy) == (rot, w, h, band, nlinks, inBand), f"  and re-stamped: just the same", str(Geometry(copy)))
        os.remove(copy)

        # A page stamped while still rotated, by the engine before this fix: re-stamping repairs it
        legacy=os.path.join(TMP, f"legacy{rotation}.pdf")
        shutil.copy(src, legacy)
        realRemoveRotation=fitz.Page.remove_rotation
        fitz.Page.remove_rotation=lambda self: None       # (The old engine laid the header out on the rotated page)
        try:
            FIP.AddPdfPageHeader(legacy, *FIP.PDFHeader("Rabanos", "Rabanos 67", "Rabanos", "January 27, 1966"), logo=FIP._g_headerLogo)
        finally:
            fitz.Page.remove_rotation=realRemoveRotation
        before=Geometry(legacy)
        FIP.AddPdfPageHeader(legacy, *FIP.PDFHeader("Rabanos", "Rabanos 67", "Rabanos", "January 27, 1966"), logo=FIP._g_headerLogo)
        rot, w, h, band, nlinks, inBand=Geometry(legacy)
        R.Check(before[0] == rotation and rot == 0 and (w, h) == (w0, h0+band) and nlinks == 2 and inBand,
                f"  a page stamped the old way while rotated {rotation}: re-stamped upright, its old links gone, nothing cut off",
                f"old: {before}  now: rot={rot} {w}x{h} band={band} links={nlinks} inBand={inBand}")
        os.remove(legacy)


def Deltas() -> None:
    R.Section("Pending changes (DeltaTracker)")
    cd=ColDefinitionsList([ColDefinition("Link"), ColDefinition("Display Text")])
    mk=lambda name: FanzineIndexPageTableRow(cd, [name, "x"])
    dt=DeltaTracker(); r=mk("Apolo03.pdf"); dt.Add("C:/s/Apolo03.pdf", row=r); r.Cells[0]="Apollo03.pdf"; dt.Rename("Apolo03.pdf", "Apollo03.pdf", row=r)
    R.Check([d.Verb for d in dt.Deltas] == ["add"], "renaming a just-added file -> only the add")
    dt=DeltaTracker(); r=mk("a.pdf"); r.Cells[0]="b.pdf"; dt.Rename("a.pdf", "b.pdf", row=r); r.Cells[0]="c.pdf"; dt.Rename("b.pdf", "c.pdf", row=r)
    R.Check(len(dt.Deltas) == 1 and dt.Deltas[0].OldFilename == "a.pdf", "renamed twice -> one rename, from the original name")
    dt=DeltaTracker(); r=mk(""); r.Cells[0]="new.pdf"; dt.Rename("", "new.pdf", row=r)
    R.Check(dt.Deltas == [], "a filename typed into an empty row queues nothing")
    dt=DeltaTracker(); r=mk("a.pdf"); r.Cells[0]="b.pdf"; dt.Rename("a.pdf", "b.pdf", row=r); r.Cells[0]="c.pdf"
    dt.Replace(oldSourceFilename="b.pdf", newfilepathname="C:/s/c.pdf", row=r)
    R.Check([d.Verb for d in dt.Deltas] == ["replace"] and dt.Deltas[0].OldFilename == "a.pdf", "rename then Replace -> one replace of the original")
    dt=DeltaTracker(); r=mk("a.pdf"); dt.Add("C:/s/a.pdf", row=r); r.Cells[0]="b.pdf"
    dt.Replace(oldSourceFilename="a.pdf", newfilepathname="C:/t/b.pdf", row=r)
    R.Check([d.Verb for d in dt.Deltas] == ["add"], "add then Replace -> just the add")


def Uploads() -> None:
    R.Section("Uploading a fanzine page")
    S=FreshServer()
    w=OpenPage("Apollo")
    a=AddRow(w, "t_a.pdf", Pdf("t_a.pdf", "first"), "Apollo 91")
    b=AddRow(w, "t_b.pdf", Pdf("t_b.pdf", "second"), "Special Supplement")
    c=AddRow(w, "t_cx.pdf", Pdf("t_cx.pdf", "third"), "Apollo 93")
    EditFilename(w, c, "t_c.pdf")        # A typo fixed before uploading (FE-2)
    Upload(w)
    R.Check({"t_a.pdf", "t_b.pdf", "t_c.pdf"} <= set(Files("Apollo")) and "t_cx.pdf" not in Files("Apollo"), "files uploaded, the corrected name only")
    R.Check(all(n in Page("Apollo") for n in ("t_a.pdf", "t_b.pdf", "t_c.pdf")), "page published")
    R.Check(any(n.startswith("index - ") for n in Files("Apollo")), "the old page was backed up first")
    R.Check(not Dialogs.Messages and not Dialogs.Questions and w.deltaTracker.Deltas == [], "no messages; nothing pending", str(Dialogs.Messages))
    fa, fb=ServerPdf(f"/{T}/Apollo/t_a.pdf"), ServerPdf(f"/{T}/Apollo/t_b.pdf")
    R.Check(fa["hasHeader"] and fa["header"].startswith("Apollo 91") and fa["metadata"]["title"] == "Apollo 91", "PDF header and title", fa["header"])
    R.Check(fb["header"].startswith("Apollo: Special Supplement") and fb["links"].count("https://www.fanac.org/fanzines/Apollo/") == 2,
            "an issue with its own name gets both names, both linked", fb["header"])
    log=S.GetText(f"/{T}/FanzinesEditor Log.txt") or ""
    R.Check(log.count("<IssueName>") >= 3, "the uploads are in the FTP log")

    R.Check("t_a.pdf" in w.FilenamesInUse() and w.SplitOffFilenameClashes(["C:/x/T_A.PDF", "C:/y/new.pdf"])[0] == ["C:/y/new.pdf"],
            "a filename already in use (any case) is held back (FE-3)")

    R.Section("Upload failures leave the live page consistent (FE-4, FE-11)")
    d=AddRow(w, "t_d.pdf", Pdf("t_d.pdf"), "Apollo 94")
    EditFilename(w, a, "t_a2.pdf")
    before=Page("Apollo")
    S.Fail("stor", lambda p: p.endswith("/t_d.pdf"))
    Upload(w)
    S.ClearFailures()
    R.Check(Page("Apollo") == before and "t_a.pdf" in Files("Apollo") and "t_a2.pdf" not in Files("Apollo"), "an upload fails: page not published, rename not done")
    R.Check(sorted(x.Verb for x in w.deltaTracker.Deltas) == ["add", "rename"] and Dialogs.Questions and Dialogs.Messages and "not published" in Dialogs.Messages[-1],
            "both still pending; the user was asked and told")
    Upload(w)
    R.Check("t_a2.pdf" in Files("Apollo") and "t_d.pdf" in Files("Apollo") and w.deltaTracker.Deltas == [], "retry completes")

    EditFilename(w, b, "t_b2.pdf")
    EditFilename(w, c, "t_c2.pdf")
    before=Page("Apollo")
    S.Fail("stor", lambda p: p.endswith(f"/{T}/Apollo/index.html"))
    Upload(w)
    S.ClearFailures()
    R.Check(Page("Apollo") == before and {"t_b.pdf", "t_c.pdf"} <= set(Files("Apollo")) and not {"t_b2.pdf", "t_c2.pdf"} & set(Files("Apollo")),
            "the page itself fails to upload: both renames undone")
    Upload(w)
    EditFilename(w, b, "t_b3.pdf")
    EditFilename(w, c, "t_c3.pdf")
    S.Fail("rename", lambda p: p.endswith("/t_c3.pdf"))
    Upload(w)
    S.ClearFailures()
    R.Check("t_b2.pdf" in Files("Apollo") and "t_b3.pdf" not in Files("Apollo"), "the second rename fails: the first is undone")
    Upload(w)

    bad=os.path.join(TMP, "t_bad.pdf")
    open(bad, "wb").write(b"%PDF-1.4\nnot really\n")
    badrow=AddRow(w, "t_bad.pdf", bad, "Apollo 95")
    AddRow(w, "t_e.pdf", Pdf("t_e.pdf"), "Apollo 96")
    before=Page("Apollo")
    Upload(w)
    R.Check(Page("Apollo") == before and "t_e.pdf" in Files("Apollo") and any("could not be read as a PDF" in q for q in Dialogs.Questions),
            "a damaged PDF: asked about, page not published, the good file still uploaded")
    w.deltaTracker.Delete(serverDirName="Apollo", row=badrow)
    w.Datasource.Rows.remove(badrow)
    Upload(w)

    R.Section("Re-using a name (FE-4 ordering)")
    old=ServerPdf(f"/{T}/Apollo/t_e.pdf")["words"]
    erow=[x for x in w.Datasource.Rows if x[0] == "t_e.pdf"][0]
    w.deltaTracker.Delete(serverDirName="Apollo", row=erow)
    w.Datasource.Rows.remove(erow)
    AddRow(w, "t_e.pdf", Pdf("t_e_new.pdf", "REPLACEMENT"), "Apollo 96")
    Upload(w)
    R.Check("t_e.pdf" in Files("Apollo") and "REPLACEMENT" in ServerPdf(f"/{T}/Apollo/t_e.pdf")["words"], "delete a row, re-add the name: the new file survives")
    EditFilename(w, d, "t_d4.pdf")
    AddRow(w, "t_d.pdf", Pdf("t_d_new.pdf", "NEWER"), "Apollo 97")
    Upload(w)
    R.Check("NEWER" not in ServerPdf(f"/{T}/Apollo/t_d4.pdf")["words"] and "NEWER" in ServerPdf(f"/{T}/Apollo/t_d.pdf")["words"],
            "rename a file away, add a new one under its old name: each keeps its own content")

    R.Section("Headers that can't be added")
    real=FIP.AddPdfPageHeader
    FIP.AddPdfPageHeader=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("simulated"))
    AddRow(w, "t_f.pdf", Pdf("t_f.pdf"), "Apollo 98")
    Upload(w)
    FIP.AddPdfPageHeader=real
    f=ServerPdf(f"/{T}/Apollo/t_f.pdf")
    R.Check("t_f.pdf" in Page("Apollo") and not f["hasHeader"] and f["metadata"]["title"] == "Apollo 98" and Dialogs.Messages and "without their page header" in Dialogs.Messages[-1],
            "the header fails: uploaded anyway with its metadata, and listed")
    AddRow(w, "t_rot.pdf", Pdf("t_rot.pdf", rotation=90), "Apollo 99")
    Upload(w)
    f=ServerPdf(f"/{T}/Apollo/t_rot.pdf")
    R.Check(f["hasHeader"] and f["rotation"] == 0 and f["header"].startswith("Apollo 99") and not (Dialogs.Messages and "without their page header" in Dialogs.Messages[-1]),
            "page 1 rotated: uploaded upright, with its header (was: no header)", f"{f['rotation']} {f['header'][:30]!r} {Dialogs.Messages[-1:]}")

    R.Section("A file's upload shows its progress (Edie, 2026-11-20: the bar sat still for a whole big upload)")
    shown=[]
    class RecordingProgress(harness._QuietProgress):
        def Update(self, message, *a, **k):
            shown.append(message)
    realProgress, realInterval=FIP.ProgressMessage2, FIP._uploadProgressInterval
    FIP.ProgressMessage2, FIP._uploadProgressInterval=RecordingProgress, 0
    try:
        AddRow(w, "t_g.pdf", Pdf("t_g.pdf", "progress"), "Apollo 100")
        Upload(w)
    finally:
        FIP.ProgressMessage2, FIP._uploadProgressInterval=realProgress, realInterval
    size=len(S.Get(f"/{T}/Apollo/t_g.pdf") or b"")
    sending=[x for x in shown if x.startswith("Uploading t_g.pdf: ")]
    R.Check(size > 8192 and len(sending) == -(-size//8192) and sending[-1] == f"Uploading t_g.pdf: {size/1e6:.1f} of {size/1e6:.1f} MB",
            "the message is updated as each block is sent, ending with the whole file", f"{size} bytes; {len(sending)} updates; last {sending[-1:]}")

    R.Section("Issue counts for the Classic list (FE-6)")
    w.Datasource.AppendEmptyRows(2)         # A text row and an empty row: neither is an issue
    w.Datasource.Rows[-2].IsTextRow=True
    w.Datasource.Rows[-2][0]="Some notes about these issues"
    Upload(w)
    want=sum(1 for x in w.Datasource.Rows if x.IsNormalRow and x[0].strip())
    R.Check(w.CFL is not None and w.CFL.Issues == str(want) and want < len(w.Datasource.Rows), f"Apollo: {want} issues, not {len(w.Datasource.Rows)} rows", w.CFL and w.CFL.Issues)
    w.Destroy()
    w=OpenPage("Australian_SF_News")
    Upload(w)
    R.Check(w.CFL is not None and w.CFL.Issues == "52", "Australian SF News: 52, counting its three html-chain issues", w.CFL and w.CFL.Issues)
    w.Destroy()


def NamelessFiles() -> None:
    """A row with a file but no Display Text writes <a href="x.pdf"></A> -- a link with nothing to click on.  Pages
    like that are on the live site (FanacAnalyzer read their raw HTML as the issue's name), so FE must say which rows
    they are rather than publish them silently or invent a name for them."""
    R.Section("A file with no Display Text is reported, not published silently")
    FreshServer()
    w=OpenPage("Apollo")
    AddRow(w, "t_n1.pdf", Pdf("t_n1.pdf", "nameless"), "")
    AddRow(w, "t_n2.pdf", Pdf("t_n2.pdf", "also nameless"), "   ")
    AddRow(w, "t_n3.pdf", Pdf("t_n3.pdf", "named"), "Apollo 99")
    logged=[]
    realLogError=FIP.LogError
    FIP.LogError=lambda s, *a, **k: logged.append(s)
    try:
        Upload(w)
    finally:
        FIP.LogError=realLogError
    page=Page("Apollo")
    said=[s for s in logged if "no Display Text" in s]
    R.Check(len(said) == 1 and "t_n1.pdf" in said[0] and "t_n2.pdf" in said[0] and "t_n3.pdf" not in said[0],
            "both rows are named in one logged error; the row which has a name isn't", said[0][:200] if said else str(logged))
    R.Check('<a href="t_n1.pdf"></A>' in page, "the row is written as it stands: no name is invented for it")
    R.Check('<a href="t_n3.pdf">Apollo 99</A>' in page, "and a row which has a Display Text is unaffected")
    w.Destroy()


def Regenerate() -> None:
    R.Section("Regenerate PDF Header")
    S=FreshServer()
    w=OpenPage("Apollo")
    real=FIP.AddPdfPageHeader
    FIP.AddPdfPageHeader=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("simulated"))
    r=AddRow(w, "t_g.pdf", Pdf("t_g.pdf"), "Apollo 91")
    Upload(w)
    FIP.AddPdfPageHeader=real
    RegenerateRow(w, r)
    f=ServerPdf(f"/{T}/Apollo/t_g.pdf")
    R.Check(f["hasHeader"] and f["header"].startswith("Apollo 91") and Dialogs.Messages and "regenerated" in Dialogs.Messages[-1], "adds the missing header", f["header"])
    r[1]="Apollo 91 (corrected)"
    RegenerateRow(w, r)
    f=ServerPdf(f"/{T}/Apollo/t_g.pdf")
    R.Check(f["header"].startswith("Apollo 91 (corrected)") and f["metadata"]["title"] == "Apollo 91 (corrected)", "picks up an edited issue name", f["header"])
    EditFilename(w, r, "t_g2.pdf")
    RegenerateRow(w, r)
    R.Check(Dialogs.Messages and "not yet been uploaded" in Dialogs.Messages[-1], "a row with a change not yet uploaded is refused")
    w.deltaTracker.Deltas.clear()
    r[0]="t_g.pdf"

    live=next(x for x in w.Datasource.Rows if x.IsNormalRow and x[0].lower().endswith(".pdf") and not x[0].startswith("t_"))
    before=S.Get(f"/fanzines/Apollo/{live[0]}")
    RegenerateRow(w, live)
    R.Check(S.Get(f"/fanzines/Apollo/{live[0]}") == before and ServerPdf(f"/{T}/Apollo/{live[0]}")["hasHeader"],
            "test mode, a file only on the real site: re-done onto the test site; the real file untouched")
    w.Destroy()


def HeaderVersions() -> None:
    R.Section("Each PDF's header version; Bring Page Up to Date; the Classic list's 'done' (mlo, 2026-11-29)")
    S=FreshServer()
    w=OpenPage("Apollo")
    current=FIP.PDF_HEADER_VERSION

    def PdfRows(win) -> list:
        return [r for r in win.Datasource.Rows if win.RowServerFilename(r).lower().endswith(".pdf")]
    def RowHtml(page: str, fname: str) -> str:
        m=re.search(rf'<TR>((?:(?!</TR>).)*href="{re.escape(fname)}"(?:(?!</TR>).)*)</TR>', page, flags=re.DOTALL|re.IGNORECASE)
        return m.group(1) if m else ""

    old=PdfRows(w)
    R.Check(len(old) > 1 and all(r.HeaderVersion == 0 for r in old) and w.Datasource.PdfsDoneVersion() == 0,
            "a page from before: none of its PDFs has a version, so it isn't up to date", str([r.HeaderVersion for r in old]))
    new=AddRow(w, "t_v1.pdf", Pdf("t_v1.pdf"), "Apollo 91")
    Upload(w)
    page=Page("Apollo")
    R.Check(new.HeaderVersion == current and f"<!--hv={current}-->" in RowHtml(page, "t_v1.pdf") and page.count("<!--hv=") == 1,
            "a PDF uploaded with its header records the version, on the page; the older rows have none", RowHtml(page, "t_v1.pdf")[-80:])
    R.Check(w.CFL is not None and w.CFL.DonePdfVersion == 0, "with older PDFs still on it, the page isn't up to date on the Classic list", w.CFL and w.CFL.DonePdfVersion)

    # Bring Page Up to Date re-does just the stale PDFs
    upBefore={r[0]: r.UpdatedComment for r in old}
    Dialogs.Clear()
    w.OnPopupBringPageUpToDate(None)
    R.Check(len(Dialogs.Questions) == 1 and f"{len(old)} of the {len(old)+1} PDFs" in Dialogs.Questions[0], "Bring Page Up to Date: asks first, saying how many are stale",
            str(Dialogs.Questions))
    R.Check(all(r.HeaderVersion == current for r in old) and ServerPdf(f"/{T}/Apollo/{old[0][0]}")["hasHeader"] and w.NeedsSaving() and Dialogs.Messages
            and "Upload this page to record" in Dialogs.Messages[-1], "re-does them, records their versions, and the page is to be uploaded", str(Dialogs.Messages[-1:]))
    Upload(w)
    page=Page("Apollo")
    R.Check(all(f"<!--hv={current}-->" in RowHtml(page, r[0]) for r in old) and all(r.UpdatedComment == upBefore[r[0]] for r in old),
            "uploaded: every PDF has its version on the page, and the rows' Up dates are unchanged (a re-stamp isn't an update)")
    R.Check(w.CFL.DonePdfVersion == current, "and the page is up to date on the Classic list", w.CFL.DonePdfVersion)
    w.Destroy()

    w=OpenPage("Apollo")
    R.Check(all(r.HeaderVersion == current for r in PdfRows(w)) and w.Datasource.PdfsDoneVersion() == current and not w.NeedsSaving(),
            "read back: the same versions, and nothing to upload")
    Dialogs.Clear()
    w.OnPopupBringPageUpToDate(None)
    R.Check(not Dialogs.Questions and Dialogs.Messages and "already up to date" in Dialogs.Messages[-1], "Bring Page Up to Date again: already up to date, nothing done",
            str(Dialogs.Messages))
    FIP.PDF_HEADER_VERSION=current+1        # A new header spec: everything is stale again
    try:
        Dialogs.Clear()
        Dialogs.Answer=wx.ID_NO
        w.OnPopupBringPageUpToDate(None)
    finally:
        Dialogs.Answer=wx.ID_YES
        FIP.PDF_HEADER_VERSION=current
    n=len(PdfRows(w))
    R.Check(Dialogs.Questions and f"{n} of the {n} PDFs" in Dialogs.Questions[0] and not w.NeedsSaving(),
            "bump PDF_HEADER_VERSION: they're all stale again (and No does nothing)", str(Dialogs.Questions))

    # A PDF which gets no header (here, it fails) isn't up to date, and holds its page back -- until it's brought up to date
    real=FIP.AddPdfPageHeader
    FIP.AddPdfPageHeader=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("simulated"))
    try:
        failed=AddRow(w, "t_vfail.pdf", Pdf("t_vfail.pdf"), "Apollo 92")
        Upload(w)
    finally:
        FIP.AddPdfPageHeader=real
    R.Check(failed.HeaderVersion == 0 and "<!--hv=" not in RowHtml(Page("Apollo"), "t_vfail.pdf") and w.CFL.DonePdfVersion == 0,
            "a PDF uploaded without its header has no version, and the page isn't up to date", w.CFL.DonePdfVersion)
    Dialogs.Clear()
    w.OnPopupBringPageUpToDate(None)
    Upload(w)
    R.Check(failed.HeaderVersion == current and ServerPdf(f"/{T}/Apollo/t_vfail.pdf")["hasHeader"] and w.CFL.DonePdfVersion == current,
            "Bring Page Up to Date gives it its header; uploaded, the page is up to date", w.CFL.DonePdfVersion)
    cfl=w.CFL
    w.Destroy()

    # The Classic list carries each fanzine's 'done' version
    m=FE.FanzinesEditorWindow(None)
    m.MergeCFLIntoList(cfl)
    Dialogs.Clear()
    m.OnUploadPressed(None)
    back={c.ServerDir: c for c in FE.GetClassicFanzinesList()}
    classic=S.GetText(f"/{T}/Classic_Fanzines.html") or ""
    R.Check(back["Apollo"].DonePdfVersion == current and back["Innuendo"].DonePdfVersion == 0 and f"<!-- fanac-donepdf {current} -->" in classic,
            "the Classic list: written for the fanzine, and read back; the others have none", f"{back['Apollo'].DonePdfVersion} {back['Innuendo'].DonePdfVersion}")
    m.Destroy()


def BringEverythingUpToDate() -> None:
    R.Section("The main window's Bring Up to Date (mlo, 2026-11-29)")
    import BringUpToDateProgress as BUTDP
    pdfV, fipV=FIP.PDF_HEADER_VERSION, FIP.FIP_FORMAT_VERSION

    class QuietProgress(BUTDP.BringUpToDateProgress):        # Never shown; optionally presses Quit at the n-th checkpoint
        quitAt=0
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.Logged: list[str]=[]
            self._checkpoints=0
        def Show(self, *a, **k): return True
        def LogItem(self, text): self.Logged.append(text)
        def Checkpoint(self):
            self._checkpoints+=1
            if QuietProgress.quitAt and self._checkpoints >= QuietProgress.quitAt:
                self.OnQuit(None)
            return self.QuitRequested
    restamped: list[str]=[]
    realRestamp=FIP.FanzineIndexPageWindow.RestampPdfOnServer
    def CountingRestamp(self, row, fname, *a, **k):
        restamped.append(f"{self.ServerDir}/{fname}")
        return realRestamp(self, row, fname, *a, **k)
    realProgress=FE.BringUpToDateProgress
    FE.BringUpToDateProgress=QuietProgress
    FIP.FanzineIndexPageWindow.RestampPdfOnServer=CountingRestamp

    def PageUpdated(html: str) -> str:
        m=re.search(r"Updated ([A-Z][a-z]+ \d{1,2}, \d{4})", html)
        return str(ClassicFanzinesDate(m.group(1))) if m else ""
    def Run(m) -> None:
        Dialogs.Clear()
        m.OnBringUpToDateClicked(None)
    try:
        S=FreshServer()
        pdfCount={d: len(set(re.findall(r'href="([^"/:#?]+\.pdf)"', S.GetText(f"/fanzines/{d}/index.html"), flags=re.IGNORECASE))) for d in FIXTURE_DIRS}
        before={d: PageUpdated(S.GetText(f"/fanzines/{d}/index.html")) for d in FIXTURE_DIRS}
        m=FE.FanzinesEditorWindow(None)
        restamped.clear()
        Run(m)
        back={c.ServerDir: c for c in FE.GetClassicFanzinesList()}
        R.Check(Dialogs.Questions and f"{len(FIXTURE_DIRS)} of the {len(FIXTURE_DIRS)} fanzines are not up to date" in Dialogs.Questions[0],
                "the list says none is up to date: asks first, saying how many", str(Dialogs.Questions))
        R.Check(len(restamped) == sum(pdfCount.values()) and len(set(restamped)) == len(restamped),
                "every PDF re-done, each once", f"{len(restamped)} of {sum(pdfCount.values())}")
        R.Check(all(Page(d).count(f"<!--hv={pdfV}-->") == pdfCount[d] for d in FIXTURE_DIRS),
                "every page re-written, recording its PDFs' versions", str({d: Page(d).count("<!--hv=") for d in FIXTURE_DIRS}))
        R.Check(all(back[d].DonePdfVersion == pdfV and back[d].DoneFipVersion == fipV for d in FIXTURE_DIRS) and not m.NeedsSaving(),
                "and the list, uploaded, says they're all up to date", str({d: (back[d].DonePdfVersion, back[d].DoneFipVersion) for d in FIXTURE_DIRS}))
        R.Check(all(PageUpdated(Page(d)) == before[d] for d in FIXTURE_DIRS if before[d]) and all(str(back[d].Updated) == "March 03, 2020" for d in FIXTURE_DIRS),
                "nothing on them changed, so the pages and the list keep their Updated dates", str({d: (before[d], PageUpdated(Page(d)), str(back[d].Updated)) for d in FIXTURE_DIRS}))
        R.Check(Dialogs.Messages and f"{len(FIXTURE_DIRS)} of the {len(FIXTURE_DIRS)} fanzines which weren't up to date now are" in Dialogs.Messages[-1],
                "and says so at the end", str(Dialogs.Messages[-1:]))
        restamped.clear()
        Run(m)
        R.Check(not Dialogs.Questions and not restamped and Dialogs.Messages and "are up to date" in Dialogs.Messages[-1],
                "again: all up to date, nothing read or done", str(Dialogs.Messages))
        FIP.FIP_FORMAT_VERSION=FE.FIP_FORMAT_VERSION=fipV+1      # A new page format: every page is to be re-written
        try:
            pages={d: Page(d) for d in FIXTURE_DIRS}
            Run(m)
            back={c.ServerDir: c for c in FE.GetClassicFanzinesList()}
            R.Check(not restamped and all(back[d].DoneFipVersion == fipV+1 for d in FIXTURE_DIRS) and all(Page(d) == pages[d] for d in FIXTURE_DIRS),
                    "bump FIP_FORMAT_VERSION: every page is re-written (no PDF re-done), and recorded", str({d: back[d].DoneFipVersion for d in FIXTURE_DIRS}))
        finally:
            FIP.FIP_FORMAT_VERSION=FE.FIP_FORMAT_VERSION=fipV
        m.Destroy()

        # Stopped part way, then started again: it carries on, re-doing nothing twice
        FreshServer()
        m=FE.FanzinesEditorWindow(None)
        restamped.clear()
        QuietProgress.quitAt=3          # After the first fanzine's first PDF or two
        try:
            Run(m)
        finally:
            QuietProgress.quitAt=0
        first=list(restamped)
        back={c.ServerDir: c for c in FE.GetClassicFanzinesList()}
        started=[d for d in FIXTURE_DIRS if any(x.startswith(d+"/") for x in first)]
        R.Check(0 < len(first) < sum(pdfCount.values()) and len(started) == 1 and Dialogs.Messages and "Stopped part way" in Dialogs.Messages[-1]
                and back[started[0]].DonePdfVersion == 0 and Page(started[0]).count("<!--hv=") == len(first) and not m.NeedsSaving(),
                "Quit: stops after the PDF in progress; what's done is recorded on its page; the fanzine isn't marked up to date",
                f"{len(first)} done in {started}; {Dialogs.Messages[-1:]}")
        restamped.clear()
        Run(m)
        back={c.ServerDir: c for c in FE.GetClassicFanzinesList()}
        R.Check(not set(first) & set(restamped) and len(first)+len(restamped) == sum(pdfCount.values())
                and all(back[d].DonePdfVersion == pdfV for d in FIXTURE_DIRS),
                "started again: carries on with the rest, re-doing none of them", f"{len(first)}+{len(restamped)} of {sum(pdfCount.values())}")
        m.Destroy()

        # A page which makes the reader raise is reported and skipped: the rest are done and the list is uploaded
        FreshServer()
        m=FE.FanzinesEditorWindow(None)
        bad=list(FIXTURE_DIRS)[0]
        realGet=FIP.FanzineIndexPage.GetFanzineIndexPage
        def RaisingGet(self, serverDir, *a, **k):
            if serverDir == bad:
                raise ValueError("garbled page")
            return realGet(self, serverDir, *a, **k)
        FIP.FanzineIndexPage.GetFanzineIndexPage=RaisingGet
        try:
            Run(m)
        finally:
            FIP.FanzineIndexPage.GetFanzineIndexPage=realGet
        back={c.ServerDir: c for c in FE.GetClassicFanzinesList()}
        R.Check(back[bad].DonePdfVersion == 0 and all(back[d].DonePdfVersion == pdfV and back[d].DoneFipVersion == fipV for d in FIXTURE_DIRS if d != bad)
                and not m.NeedsSaving() and Dialogs.Messages and f"{bad}: it was skipped because of an unexpected error" in Dialogs.Messages[-1],
                "a page whose reading raises: skipped and reported; the rest are done, and the list is uploaded",
                f"{ {d: back[d].DonePdfVersion for d in FIXTURE_DIRS} } {Dialogs.Messages[-1:]}")
        m.Destroy()

        # A page with no Updated date of its own gets the Classic list's for it (not today's)
        S=FreshServer()
        nodate=list(FIXTURE_DIRS)[1]
        S.Put(f"/fanzines/{nodate}/index.html", re.sub(r"Updated\s+[A-Z][a-z]+\s+\d{1,2},\s+\d{4}", "Updated recently",
                                                       S.GetText(f"/fanzines/{nodate}/index.html")))
        m=FE.FanzinesEditorWindow(None)
        Run(m)
        R.Check(PageUpdated(Page(nodate)) == "March 03, 2020", "a page with no Updated date of its own gets the list's when it's re-written",
                PageUpdated(Page(nodate)))
        m.Destroy()

        # PDFs which can't be done however often they're tried (missing, not a PDF) aren't tried again on later runs;
        # one which failed in a way that might go away (an upload) is
        S=FreshServer()
        dirs=list(FIXTURE_DIRS)
        pdfsOf={d: sorted(set(re.findall(r'href="([^"/:#?]+\.pdf)"', S.GetText(f"/fanzines/{d}/index.html"), flags=re.IGNORECASE))) for d in dirs}
        gone, junk, flaky=dirs[0], dirs[1], dirs[2]
        del S.Files[f"/fanzines/{gone}/{pdfsOf[gone][0]}"]
        S.Put(f"/fanzines/{junk}/{pdfsOf[junk][0]}", "this is not a PDF")
        S.Fail("stor", lambda p: p.endswith(f"/{flaky}/{pdfsOf[flaky][0]}"))
        m=FE.FanzinesEditorWindow(None)
        restamped.clear()
        Run(m)
        back={c.ServerDir: c for c in FE.GetClassicFanzinesList()}
        R.Check(back[gone].TriedPdfVersion == pdfV and back[junk].TriedPdfVersion == pdfV and back[flaky].TriedPdfVersion == 0
                and all(back[d].DonePdfVersion == 0 and back[d].DoneFipVersion == fipV for d in dirs),
                "a missing PDF and one that isn't a PDF: the list records their fanzines' PDFs as all tried; an upload failure doesn't",
                str({d: (back[d].DonePdfVersion, back[d].TriedPdfVersion) for d in dirs}))
        restamped.clear()
        Run(m)
        R.Check(restamped == [f"{flaky}/{pdfsOf[flaky][0]}"], "run again: only the one that might work now is tried again", str(restamped))
        S.ClearFailures()
        restamped.clear()
        Run(m)
        back={c.ServerDir: c for c in FE.GetClassicFanzinesList()}
        R.Check(restamped == [f"{flaky}/{pdfsOf[flaky][0]}"] and back[flaky].DonePdfVersion == pdfV and back[flaky].TriedPdfVersion == 0,
                "and once it works, that fanzine is up to date", str({d: (back[d].DonePdfVersion, back[d].TriedPdfVersion) for d in dirs}))
        restamped.clear()
        Run(m)
        R.Check(not restamped and not Dialogs.Questions and Dialogs.Messages and "except for 2 fanzines with PDFs which an earlier run found" in Dialogs.Messages[-1],
                "then nothing is left to try, and it says which are left over", str(Dialogs.Messages[-1:]))
        FIP.PDF_HEADER_VERSION=FE.PDF_HEADER_VERSION=pdfV+1      # A new header: everything is tried again
        try:
            restamped.clear()
            Run(m)
            R.Check(len(restamped) == sum(len(pdfsOf[d]) for d in dirs), "bump PDF_HEADER_VERSION: every PDF is tried again", f"{len(restamped)}")
        finally:
            FIP.PDF_HEADER_VERSION=FE.PDF_HEADER_VERSION=pdfV
        m.Destroy()

        # An ordinary upload of a page records that it's in the current format
        w=OpenPage("Apollo")
        Upload(w)
        R.Check(w.CFL is not None and w.CFL.DoneFipVersion == fipV, "uploading a page records its format version too", w.CFL and w.CFL.DoneFipVersion)
        w.Destroy()
    finally:
        FE.BringUpToDateProgress=realProgress
        FIP.FanzineIndexPageWindow.RestampPdfOnServer=realRestamp


def Moves() -> None:
    R.Section("Move to Different Fanzine (FE-25)")
    S=FreshServer()
    w=OpenPage("Apollo")
    rows={n: AddRow(w, n, Pdf(n, n) if n.endswith(".pdf") else _Html(n), f"Apollo {i}") for i, n in
          enumerate(("t_m1.pdf", "t_m2.html", "t_m3.pdf", "t_m4.pdf", "t_m5.pdf", "t_m6.pdf"), start=81)}
    Upload(w)

    def Move(*names: str) -> None:
        MoveRows(w, [rows[n] for n in names], "Innuendo")

    Move("t_m1.pdf")
    f=ServerPdf(f"/{T}/Innuendo/t_m1.pdf") if "t_m1.pdf" in Files("Innuendo") else {"links": [], "metadata": {"title": ""}}
    R.Check("t_m1.pdf" in Files("Innuendo") and "t_m1.pdf" not in Files("Apollo"), "a PDF: copied to the target, the original deleted")
    R.Check(f["links"][:1] == ["https://www.fanac.org/fanzines/Innuendo/"] and f["metadata"]["title"].startswith("Innuendo"), "re-stamped for the new fanzine", str(f["links"]))
    R.Check("t_m1.pdf" not in Page("Apollo") and "t_m1.pdf" in Page("Innuendo") and "move file" in (S.GetText(f"/{T}/FanzinesEditor Log.txt") or ""),
            "both pages updated; logged")
    Move("t_m2.html")
    R.Check("t_m2.html" in Files("Innuendo") and "t_m2.html" not in Files("Apollo") and "t_m2.html" in Page("Innuendo"), "an html page: copied, original deleted")

    realRestamp=FIP.FanzineIndexPageWindow.RestampPdfOnServer
    FIP.FanzineIndexPageWindow.RestampPdfOnServer=lambda self, *a, **k: "simulated re-stamp failure"
    Move("t_m3.pdf")
    FIP.FanzineIndexPageWindow.RestampPdfOnServer=realRestamp
    R.Check("t_m3.pdf" in Files("Innuendo") and "t_m3.pdf" not in Files("Apollo") and any("could not be updated" in m for m in Dialogs.Messages),
            "a PDF that can't be re-stamped is moved as it is, and the user is told")

    before=Page("Apollo")
    S.Fail("stor", lambda p: p.endswith("/Innuendo/t_m5.pdf"))
    Move("t_m4.pdf", "t_m5.pdf")
    S.ClearFailures()
    R.Check(not {"t_m4.pdf", "t_m5.pdf"} & set(Files("Innuendo")) and {"t_m4.pdf", "t_m5.pdf"} <= set(Files("Apollo")) and Page("Apollo") == before,
            "a copy fails part way: the copies already made are removed; nothing changed")
    R.Check(any("stopped" in m and "nothing has been changed" in m for m in Dialogs.Messages), "and the user is told")

    realOnUpload=FIP.FanzineIndexPageWindow.OnUpload
    tgtBefore, srcBefore=Page("Innuendo"), Page("Apollo")
    FIP.FanzineIndexPageWindow.OnUpload=lambda self, event: None if self.ServerDir == "Innuendo" else realOnUpload(self, event)
    Move("t_m4.pdf")
    FIP.FanzineIndexPageWindow.OnUpload=realOnUpload
    R.Check("t_m4.pdf" not in Files("Innuendo") and "t_m4.pdf" in Files("Apollo") and Page("Innuendo") == tgtBefore and Page("Apollo") == srcBefore,
            "the target page can't be uploaded: the move is undone")

    FIP.FanzineIndexPageWindow.OnUpload=lambda self, event: None if self.ServerDir == "Apollo" else realOnUpload(self, event)
    Move("t_m6.pdf")
    FIP.FanzineIndexPageWindow.OnUpload=realOnUpload
    R.Check("t_m6.pdf" in Files("Innuendo") and "t_m6.pdf" in Files("Apollo") and "t_m6.pdf" in Page("Apollo") and "t_m6.pdf" in Page("Innuendo"),
            "this page can't be uploaded afterwards: the file stays in both places, so both pages' links work")
    w.Destroy()


def _Html(name: str) -> str:
    path=os.path.join(TMP, name)
    open(path, "w", encoding="utf-8").write("<html><body>page one</body></html>")
    return path.replace("\\", "/")


def PageWindow() -> None:
    R.Section("The fanzine page window")
    FreshServer()
    w=OpenPage("Apollo")
    w._dataGrid.clickedRow, w._dataGrid.clickedColumn=2, 3
    n=w.Datasource.NumRows
    Dialogs.Clear()
    class Evt:
        def Skip(self): pass
    w.OnPopupInsertLinkLine(Evt())
    R.Check(w.Datasource.NumRows == n, "Insert a Link line, Cancel: nothing inserted (FE-9)")
    Dialogs.TextAnswers.extend(["https://example.org/x.html", "Some notes"])
    w.OnPopupInsertLinkLine(Evt())
    r=w.Datasource.Rows[2]
    R.Check(r.IsLinkRow and r[0] == "https://example.org/x.html" and r[1] == "Some notes", "Insert a Link line: URL and text in the link's own cells (FE-9)", str(r.Cells[:3]))

    for pasted, want in (("https://fanac.org/fanzines/Innuendo/Fanac%20%233.pdf", ("../Innuendo/Fanac%20%233.pdf", "")),
                         ('<a href="https://fanac.org/fanzines/Innuendo/">Innuendo &amp; more</a>', ("../Innuendo/", "Innuendo & more")),
                         ("<A HREF='https://example.org/x.php?a=1&amp;b=2'><b>X</b></A>", ("https://example.org/x.php?a=1&b=2", "X")),
                         ("www.example.org/x.html", ("https://www.example.org/x.html", "")),
                         ("fanac.org/fanzines/Innuendo/x.pdf", ("../Innuendo/x.pdf", "")),
                         ("  ../Other/x.pdf  ", ("../Other/x.pdf", ""))):
        got=FIP.LinkFromPaste(pasted, "Apollo", decode=False)
        R.Check(got == want, f"a link line accepts {pasted!r} -> {want!r}", f"got {got!r}")

    Dialogs.TextAnswers.extend(['<a href="https://fanac.org/fanzines/Innuendo/Fanac%20%233.pdf">Fanac 3</a>', "Fanac 3"])
    w.OnPopupInsertLinkLine(Evt())
    r=w.Datasource.Rows[2]
    R.Check(r.IsLinkRow and r[0] == "../Innuendo/Fanac%20%233.pdf" and r[1] == "Fanac 3", "a pasted HTML link: its URL, made relative and left encoded", str(r.Cells[:2]))
    Upload(w)
    R.Check('<a href="../Innuendo/Fanac%20%233.pdf">Fanac 3</a>' in Page("Apollo"), "and written to the page so (a link line's link isn't re-escaped)")
    w.Destroy()

    R.Section("Local directory (FE-7, FE-12)")
    table=Settings().Get("Server To Local Table Name")
    Settings("ServerToLocal").Load(table)
    harness.RemoveKey(Settings("ServerToLocal").Dict, "Innuendo")
    Settings("ServerToLocal").Save()        # (the temporary copy)
    w=OpenPage("Innuendo")
    R.Check(w.bUpload.IsEnabled() and w.tUploadNote.GetLabel().strip() == "", "no local root path: Upload is enabled without a local directory")
    w.Destroy()
    harness._SetSetting(Settings, "Local Directory Root Path", harness.TMP)
    w=OpenPage("Innuendo")
    w.EndModal=lambda *a, **k: None
    R.Check(not w.bUpload.IsEnabled() and w.tUploadNote.GetLabel().strip() == f"Upload needs a Local Directory -- type the name of this fanzine's folder in {harness.TMP}",
            "with one: Upload waits for it, and says what to type", w.tUploadNote.GetLabel())
    class Key:
        def __init__(self, c): self.c=c
        def GetKeyCode(self): return self.c
        def Skip(self): pass
    w.tLocalDirectory.SetInsertionPointEnd()
    for ch in "INNU":
        w.OnLocalDirectoryChar(Key(ord(ch)))
    R.Check(w.tLocalDirectory.GetValue() == "INNU" and w.bUpload.IsEnabled() and w.tUploadNote.GetLabel().strip() == "", "typing a name enables Upload")
    backups=lambda: [x for x in os.listdir(harness.TMP) if x.startswith("ServerToLocal - ")]
    w.OnClose(None)
    w.Destroy()
    Settings("ServerToLocal").Load(table)
    R.Check(Settings("ServerToLocal").Get("Innuendo") == "INNU" and len(backups()) == 1, "closing saves it (one backup of the table)")
    w=OpenPage("Innuendo")
    w.EndModal=lambda *a, **k: None
    w.OnClose(None)
    w.Destroy()
    R.Check(len(backups()) == 1, "closing again with no change writes nothing (FE-12)")
    harness._SetSetting(Settings, "Local Directory Root Path", "")


def MainWindow() -> None:
    R.Section("The main window's Classic list (FE-5, FE-8)")
    S=FreshServer()
    A=FE.FanzinesEditorWindow(None)
    B=FE.FanzinesEditorWindow(None)
    R.Check(not A.NeedsSaving() and len(A._fanzinesList) == len(FIXTURE_DIRS), "loads the list; nothing to save", str(len(A._fanzinesList)))
    A.tSearch.SetValue("Apollo")
    A.SearchFanzineList()
    R.Check(not A.NeedsSaving() and not A.GetTitle().rstrip().endswith("*"), "a search is not a change (FE-8)")
    A.OnClearSearch(None)

    def Edited(win, d, editors):
        c=[x for x in win._fanzinesList if x.ServerDir == d][0].Deepcopy()
        c.Editors=editors
        c._created=None
        return c
    A.MergeCFLIntoList(Edited(A, "Apollo", "EDITED BY A"))
    B.MergeCFLIntoList(Edited(B, "Innuendo", "EDITED BY B"))
    Dialogs.Clear()
    A.OnUploadPressed(None)
    B.OnUploadPressed(None)
    fresh={c.ServerDir: c for c in FE.GetClassicFanzinesList()}
    R.Check(fresh["Apollo"].Editors == "EDITED BY A" and fresh["Innuendo"].Editors == "EDITED BY B", "two sessions: both changes survive")
    R.Check(str(fresh["Apollo"].Created) == str(ClassicFanzinesDate("March 3, 2020")), "the creation date is kept (FE-1)", str(fresh["Apollo"].Created))
    R.Check(not A.NeedsSaving() and not B.NeedsSaving() and not Dialogs.Messages, "both saved, no messages", str(Dialogs.Messages))
    A._listChanges["australian_sf_news"]=None
    A.OnUploadPressed(None)
    B.MergeCFLIntoList(Edited(B, "Apollo", "EDITED BY B AGAIN"))
    B.OnUploadPressed(None)
    fresh={c.ServerDir: c for c in FE.GetClassicFanzinesList()}
    R.Check("Australian_SF_News" not in fresh and fresh["Apollo"].Editors == "EDITED BY B AGAIN", "a deletion isn't undone by the other session; the later edit wins")
    A.Destroy()
    B.Destroy()


def Safeguards() -> None:
    R.Section("Startup without the list (FE-10)")
    S=FreshServer()
    S.Files.pop("/fanzines/Classic_Fanzines.html")
    m=FE.FanzinesEditorWindow(None)
    R.Check(m.failure and any("could not be downloaded" in x for x in Dialogs.Messages),
            "the window says why and reports failure, so main() closes FE (was: an invisible window holding the lock)")
    m.Destroy()

    R.Section("A list that wasn't read completely (FE-28)")
    S=FreshServer()
    PutClassicList(40)
    m=FE.FanzinesEditorWindow(None)
    c=[x for x in m._fanzinesList if x.ServerDir == "Apollo"][0].Deepcopy()
    c.Editors="SHOULD NOT BE WRITTEN"
    m.MergeCFLIntoList(c)
    PutClassicList(2)       # What a partial read would look like: 5 entries where this session has 43
    before=S.Get("/fanzines/Classic_Fanzines.html")
    Dialogs.Clear()
    m.OnUploadPressed(None)
    R.Check(not S.Exists(f"/{T}/Classic_Fanzines.html") and S.Get("/fanzines/Classic_Fanzines.html") == before and m.NeedsSaving(),
            "nothing written; the change is still pending")
    R.Check(any("probably wasn't read completely" in x for x in Dialogs.Messages), "and the user is told why")
    PutClassicList(36)      # Seven fewer than this session has: other sessions' deletions, which is fine
    Dialogs.Clear()
    m.OnUploadPressed(None)
    back={x.ServerDir: x for x in FE.GetClassicFanzinesList()}
    R.Check(back["Apollo"].Editors == "SHOULD NOT BE WRITTEN" and not m.NeedsSaving() and not Dialogs.Messages,
            "a few fewer (other sessions' deletions) is fine: uploaded")
    m.Destroy()

    R.Section("No PDF library in the exe (FE-27)")
    FreshServer()
    w=OpenPage("Apollo")
    AddRow(w, "t_lib.pdf", Pdf("t_lib.pdf"), "Apollo 91")
    saved=sys.modules.get("fitz")
    sys.modules["fitz"]=None            # What an exe built without PyMuPDF looks like
    try:
        missing=FIP.PdfLibraryMissing()
        Upload(w)
    finally:
        sys.modules["fitz"]=saved
    R.Check(missing and any("missing PyMuPDF" in q for q in Dialogs.Questions), "the upload says the library is missing (was: 'could not be read as a PDF')",
            str(Dialogs.Questions[-1:]))
    R.Check(not FIP.PdfLibraryMissing(), "(and it's found again afterwards)")
    w.Destroy()


def TidyUps() -> None:
    R.Section("Updated only when something changed (FE-13)")
    S=FreshServer()
    w=OpenPage("Apollo")
    Upload(w)
    R.Check(w.CFL is not None and w.CFL._updated is None, "re-uploading a page unchanged leaves its Updated date unset")
    unchanged=w.CFL
    w.Datasource.Rows[0][1]=w.Datasource.Rows[0][1]+" (corrected)"
    Upload(w)
    R.Check(w.CFL._updated is not None and w.CFL.Updated.DaysAgo() == 0, "an upload that changes the page sets it to today")
    changed=w.CFL
    w.Destroy()
    m=FE.FanzinesEditorWindow(None)
    m.MergeCFLIntoList(unchanged)
    m.OnUploadPressed(None)
    entry={c.ServerDir: c for c in FE.GetClassicFanzinesList()}["Apollo"]
    R.Check(str(entry.Updated) == str(ClassicFanzinesDate("March 3, 2020")), "on the Classic list, the unchanged upload keeps the old date (no 'Updated' flag)",
            str(entry.Updated))
    m.MergeCFLIntoList(changed)
    m.OnUploadPressed(None)
    entry={c.ServerDir: c for c in FE.GetClassicFanzinesList()}["Apollo"]
    R.Check(entry.Updated.DaysAgo() == 0, "and the changed one is dated today", str(entry.Updated))
    m.Destroy()

    R.Section("No asserts in normal paths (FE-16)")
    S=FreshServer()
    S.Put("/fanzines/Classic_Fanzines.html", "<html><body>Not a list of fanzines</body></html>")
    try:
        got=FE.GetClassicFanzinesList()
    except Exception as e:
        got=f"raised {type(e).__name__}"
    R.Check(got is None, "a list file with no table in it: reported as unreadable (was: AssertionError)", str(got))
    FreshServer()
    w=OpenPage("Apollo")
    n=w.Datasource.NumRows
    w._dataGrid.clickedRow=1
    w.wxGrid.ClearSelection()
    w.OnPopupDelRow(None)
    R.Check(w.Datasource.NumRows == n-1 and [d.Verb for d in w.deltaTracker.Deltas] == ["delete"], "Delete Row(s) still works")
    w.Destroy()

    R.Section("A new Pages column goes before Notes (FE-19)")
    w=OpenPage("Apollo")
    w.Datasource.DeleteColumn(w.Datasource.ColHeaderIndex("pages"))
    before=[h for h in w.Datasource.ColHeaders]
    w.FillInPagesColumn()
    after=w.Datasource.ColHeaders
    R.Check(after.index("Pages") == after.index("Notes")-1 and [h for h in after if h != "Pages"] == before,
            "inserted just before Notes; the other columns unchanged", str(after))
    w.Destroy()


def TidyUps2() -> None:
    R.Section("Test mode read one way everywhere (FE-20)")
    S=FreshServer()
    S.Put(f"/{T}/Classic_Fanzines.html", S.Get("/fanzines/Classic_Fanzines.html").replace(b"Apollo</STRONG>", b"Apollo TEST ROOT</STRONG>"))
    harness._SetSetting(Settings, "Test mode", "yes")       # IsTrue accepts yes as well as True
    try:
        names=[c.Name.MainName for c in FE.GetClassicFanzinesList()]
    finally:
        harness._SetSetting(Settings, "Test mode", "True")
    R.Check("Apollo TEST ROOT" in names, "'Test mode=yes' reads the test root's list, like the rest of FE (was: the real one)", str(names))

    R.Section("Copying a main-list row (FE-21)")
    row=FE.FanzinesPageRow(["Apollo", "Innuendo"])
    copy=row.Copy()
    copy[0]="Changed"
    R.Check(row[0] == "Apollo", "changing the copy leaves the original alone")

    R.Section("Creating a fanzine in test mode (FE-29)")
    FreshServer()
    w=FIP.FanzineIndexPageWindow(None)
    w.tFanzineName.SetValue("Brand New Zine")
    w.tServerDirectory.ChangeValue("Brand_New_Zine")
    w.tDates.SetValue("1990-1991")
    AddRow(w, "bnz01.pdf", Pdf("bnz01.pdf"), "Brand New Zine 1")
    Upload(w)
    R.Check(not any("Attempt to copy" in x for x in Dialogs.Messages) and "bnz01.pdf" in Page("Brand_New_Zine") and w.CFL is not None,
            "uploaded without the spurious 'Attempt to copy index.html ... failed' message", str(Dialogs.Messages))
    w.Destroy()

    R.Section("An empty local directory stays typeable after an upload (FE-30)")
    harness.RemoveKey(Settings("ServerToLocal").Dict, "Innuendo")
    w=OpenPage("Innuendo")
    w.Datasource.Rows[0][1]+=" (corrected)"
    Upload(w)
    class Key:
        def __init__(self, c): self.c=c
        def GetKeyCode(self): return self.c
        def Skip(self): pass
    w.tLocalDirectory.SetInsertionPointEnd()
    w.OnLocalDirectoryChar(Key(ord("X")))
    R.Check(w.tLocalDirectory.GetValue() == "X", "typing still works (was: the box looked enabled but ignored keys)")
    w.Destroy()

    R.Section("Ticking Complete is a change (FE-32)")
    w=OpenPage("Apollo")
    w.cbComplete.SetValue(not w.cbComplete.GetValue())
    w.OnCheckComplete(None)
    R.Check(w.NeedsSaving() and w.GetTitle().rstrip().endswith("*"), "the page is marked as changed (was: no '*', no warning on closing)")
    Upload(w)
    R.Check(w.CFL is not None and w.CFL._updated is not None, "and its upload counts as a change (FE-13)")
    w.Destroy()


def Collections() -> None:
    R.Section("Collections: the collection's name is never in a PDF")
    cd=ColDefinitionsList([ColDefinition(x) for x in ("Link", "Display Text", "Editor", "Month", "Day", "Year", "Mailing")])
    src=Pdf("acrylic.pdf")

    def Prepare(rowEditor: str, editors: str, fanzineType: str="Collection") -> dict:
        row=FanzineIndexPageTableRow(cd, ["x.pdf", "Acrylic", rowEditor, "May", "", "1983", ""])
        copy, problem=FIP.PrepareIssuePdf(src, row, cd, "1980s_One_Shots", editors=editors, mainName="1980s One Shots", country="UK", fanzineType=fanzineType)
        f=PdfFacts(copy)
        os.remove(copy)
        f["problem"]=problem
        f["eds"]=[s[5] for s in f["spans"] if s[0] == 9]
        return f

    f=Prepare("", "various")
    md=f["metadata"]
    R.Check(md["title"] == "Acrylic", "title: just the fanzine's own name", md["title"])
    R.Check(f["problem"] == "" and f["header"].startswith("Acrylic (May 1983)") and "One Shots" not in f["header"], "header: just the fanzine's own name", f["header"])
    R.Check(f["links"][:1] == ["https://www.fanac.org/fanzines/1980s_One_Shots/"], "which still links to the collection's page (where the PDF is listed)", str(f["links"]))
    R.Check(md["subject"] == "Fanzine; fan history; fanac.org", "subject: neither the collection's name nor 'Collection'", md["subject"])
    R.Check("One Shots" not in md["keywords"] and md["keywords"].startswith("May 1983"), "keywords: no collection name", md["keywords"])
    R.Check(f["eds"] == [] and md["author"] == "", "the collection's editors are 'various' and the row has none: no editor line, no author", f"{f['eds']} {md['author']!r}")
    f=Prepare("Jane Doe", "various")
    R.Check(f["eds"] == ["ed: Jane Doe"] and f["metadata"]["author"] == "Jane Doe", "the row's own editor is used", str(f["eds"]))
    f=Prepare("", "Bruce Gillespie<br>Elaine Cochrane")
    R.Check(f["eds"] == ["ed: Bruce Gillespie, Elaine Cochrane"] and f["metadata"]["author"] == "Bruce Gillespie, Elaine Cochrane",
            "a collection with common editors: they're used", str(f["eds"]))
    f=Prepare("", "Meade Frierson III<br>various", fanzineType="Fanzine")
    R.Check(f["eds"] == [] and f["metadata"]["author"] == "", "'various' among the fanzine's editors (any type): no editor line, no author", str(f["eds"]))
    f=Prepare("", "Various Editors", fanzineType="Fanzine")
    R.Check(f["eds"] == [], "'Various Editors' too", str(f["eds"]))
    for cell, want in (("Avedon Carol / Rob Hansen", "Avedon Carol, Rob Hansen"), ("Alan Dorey  / Joseph Nicholas", "Alan Dorey, Joseph Nicholas"),
                       ("Diane  Goldman / Dana Siegel / David Singer", "Diane Goldman, Dana Siegel, David Singer"),
                       ("Len and June Moffatt", "Len and June Moffatt"), ("John Smith / various", "John Smith")):
        f=Prepare(cell, "Fred Patten", fanzineType="Fanzine")
        R.Check(f["eds"] == [f"ed: {want}"] and f["metadata"]["author"] == want, f"the issue's Editor cell {cell!r} -> {want!r}", f"{f['eds']} {f['metadata']['author']!r}")
    for cell in ("various", "uncredited", "(uncredited)"):
        f=Prepare(cell, "Fred Patten", fanzineType="Fanzine")
        R.Check(f["eds"] == [] and f["metadata"]["author"] == "", f"the issue's Editor cell {cell!r}: no editor, and not the series' editors instead",
                f"{f['eds']} {f['metadata']['author']!r}")
    f=Prepare("", "various", fanzineType="Fanzine")
    R.Check(f["metadata"]["title"] == "1980s One Shots: Acrylic" and f["header"].startswith("1980s One Shots: Acrylic"),
            "not a Collection: the fanzine's name is there as before", f["header"])

    R.Section("Changing a fanzine's type to or from Collection")
    FreshServer()
    w=OpenPage("Apollo")
    oldType=w.Datasource.FanzineType
    onSite=[f for f in (w.RowServerFilename(r) for r in w.Datasource.Rows) if f.lower().endswith(".pdf")]
    AddRow(w, "Apollo99.pdf", Pdf("Apollo99.pdf"), "Acrylic 1")

    def SetType(t: str) -> None:
        w.chFanzineType.SetSelection(w.chFanzineType.Items.index(t))
        w.OnFanzineTypeSelect(None)

    SetType("Collection")
    Upload(w)
    R.Check(len(Dialogs.Messages) == 1 and "changed from" in Dialogs.Messages[0] and f"{len(onSite)} PDFs" in Dialogs.Messages[0]
            and "include the collection's name, 'Apollo'" in Dialogs.Messages[0] and "Regenerate PDF Header" in Dialogs.Messages[0],
            f"{oldType} -> Collection: says the {len(onSite)} PDFs already on the site need regenerating (not the one just uploaded)", str(Dialogs.Messages))
    f=ServerPdf(f"/{T}/Apollo/Apollo99.pdf")
    R.Check(f["header"].startswith("Acrylic 1") and f["metadata"]["title"] == "Acrylic 1", "the one just uploaded is already right", f["header"])
    w.Datasource.Rows[-1][1]="Acrylic 1 (revised)"       # (Some change, so there's something to upload)
    Upload(w)
    R.Check(not any("changed from" in m for m in Dialogs.Messages), "uploading again: no warning", str(Dialogs.Messages))
    SetType(oldType)
    Upload(w)
    R.Check(len(Dialogs.Messages) == 1 and "leave out the fanzine's name, 'Apollo'" in Dialogs.Messages[0] and f"{len(onSite)+1} PDFs" in Dialogs.Messages[0],
            f"and back to {oldType}: says so again, for all {len(onSite)+1}", str(Dialogs.Messages))
    SetType("Genzine" if oldType != "Genzine" else "Fanzine")
    Upload(w)
    R.Check(not any("changed from" in m for m in Dialogs.Messages), "a change between two types that aren't Collection: no warning", str(Dialogs.Messages))
    w.Destroy()


def NewComputer() -> None:
    R.Section("On a new computer: missing local folders and table")
    S=FreshServer()
    table=Settings().Get("Server To Local Table Name")
    saved=open(table, encoding="utf-8").read()
    try:
        for what, content in (("missing", None), ("empty", "# nothing here yet\n")):
            if os.path.exists(table):
                os.remove(table)
            if content is not None:
                open(table, "w", encoding="utf-8").write(content)
            Dialogs.Clear()
            try:
                m=FE.FanzinesEditorWindow(None)
                got=m.failure
                m.Destroy()
            except BaseException as e:      # (SystemExit too: an empty table used to exit quietly)
                got=f"raised {type(e).__name__}"
            R.Check(got is True and len(Dialogs.Messages) == 1 and os.path.abspath(table) in Dialogs.Messages[0] and "copy" in Dialogs.Messages[0],
                    f"the server-to-local table {what}: FE says which file to copy over, and stops cleanly", f"{got} {Dialogs.Messages}")
    finally:
        open(table, "w", encoding="utf-8").write(saved)

    missingRoot=os.path.join(harness.TMP, "No such folder")
    harness._SetSetting(Settings, "Local Directory Root Path", missingRoot)
    try:
        Dialogs.Clear()
        m=FE.FanzinesEditorWindow(None)
        R.Check(not m.failure and len(Dialogs.Messages) == 1 and missingRoot in Dialogs.Messages[0] and "doesn't exist" in Dialogs.Messages[0]
                and "Local Directory Root Path" in Dialogs.Messages[0], "the local root folder missing: FE starts, and says which folder and how to fix it", str(Dialogs.Messages))
        m.Destroy()

        w=OpenPage("Apollo")
        w.tLocalDirectory.ChangeValue("APOLLO")
        AddRow(w, "Apollo98.pdf", Pdf("Apollo98.pdf"), "Apollo 98")
        before=S.Files.copy()
        Upload(w)
        R.Check(S.Files == before and len(Dialogs.Messages) == 1 and missingRoot in Dialogs.Messages[0] and "Nothing has been uploaded" in Dialogs.Messages[0]
                and w.NeedsSaving(), "and Upload stops before changing anything, saying why", str(Dialogs.Messages))
        os.makedirs(missingRoot)
        Upload(w)
        R.Check("Apollo98.pdf" in Files("Apollo") and os.path.exists(os.path.join(missingRoot, "APOLLO", "Apollo98.pdf")),
                "once the folder is created: uploaded, and filed in the fanzine's folder (created)", str(Dialogs.Messages))
        w.Destroy()
    finally:
        harness._SetSetting(Settings, "Local Directory Root Path", "")


def FtpFailures() -> None:
    R.Section("FTP failures can't hide a message box behind FE's windows")
    import ftplib
    import FTP as ftpmodule
    S=FreshServer()
    shown=[]
    stub=wx.MessageBox
    wx.MessageBox=lambda message, caption="", style=0, parent=None, *a, **k: shown.append((message, style, parent))
    realTls=ftplib.FTP_TLS
    def Refused(*a, **k):
        raise OSError("[WinError 10060] the connection attempt failed")
    ftplib.FTP_TLS=Refused
    m=FE.FanzinesEditorWindow(None)
    try:
        ftpmodule.FTP.g_credentials={"ID": "test", "PW": "", "host": "ftp.example.org"}
        ok=ftpmodule.FTP.RealReconnect(ftpmodule.FTP())
        R.Check(not ok and len(shown) == 1 and "Could not connect" in shown[0][0] and shown[0][2] is wx.GetApp().GetTopWindow()
                and shown[0][1] & wx.STAY_ON_TOP, "can't reconnect: the box has FE's window as its parent and stays on top (was: no parent)",
                str([(s[1], s[2]) for s in shown]))
        for kind, err in (("421 too many connections", ftplib.error_temp("421 Too many connections (8) from this IP")),
                          ("530 login refused", ftplib.error_perm("530 Login authentication failed")),
                          ("hangs up during login", EOFError("connection closed by the server"))):
            def Refuse(*a, **k):
                raise err
            ftplib.FTP_TLS=Refuse
            shown.clear()
            try:
                ok=ftpmodule.FTP.RealReconnect(ftpmodule.FTP())
            except Exception as e:
                ok=f"raised {type(e).__name__}"
            R.Check(ok is False and len(shown) == 1 and "Could not connect" in shown[0][0] and str(err) in shown[0][0],
                    f"the server refuses ({kind}): reported clearly, reconnect fails (was: escaped as an internal error)", f"{ok} {[s[0][:60] for s in shown]}")

        calls=[]
        class Old:              # The dead connection being replaced
            def close(self): calls.append("close")
            def quit(self): calls.append("quit")
        class New:              # A working new one
            def __init__(self, *a, **k): calls.append("connect")
            def prot_p(self): pass
            def cwd(self, d): return "250 OK. Current directory is /"
        ftpmodule.FTP.g_ftp=Old()
        ftpmodule.FTP.g_curdirpath="/"
        ftplib.FTP_TLS=New
        shown.clear()
        ok=ftpmodule.FTP.RealReconnect(ftpmodule.FTP())
        R.Check(ok is True and calls == ["close", "connect"] and isinstance(ftpmodule.FTP.g_ftp, New) and not shown,
                "a successful reconnect: the old connection is closed (not quit(), which waits out the timeout on a dead one)", str(calls))
    finally:
        ftplib.FTP_TLS=realTls
        wx.MessageBox=stub
        m.Destroy()

    def Dropped(*a):
        raise EOFError("connection dropped")
    S=FreshServer()
    S.nlst=Dropped
    ftpmodule.FTP.Reconnect=lambda self: False     # (FreshServer puts the fake one back)
    try:
        got=f"answered {ftpmodule.FTP().FileExists(f'/{T}/Apollo/index.html')}"
    except ConnectionError as e:
        got=str(e)
    except Exception as e:
        got=f"{type(e).__name__}: {e}"
    R.Check("Lost the connection" in got, "a check for a file, and the reconnect fails: stops with the error (was: answered 'no, it doesn't exist')", got)

    S=FreshServer()
    S.nlst=Dropped
    try:
        ftpmodule.FTP().FileExists(f"/{T}/Apollo/index.html")
        got="no exception"
    except ConnectionError as e:
        got=str(e)
    R.Check("Lost the connection" in got and len(Dialogs.Messages) == 0,
            "a check for a file fails twice: stops with a clear error, no parentless box (was: 'Exiting program' box, then NotImplementedError)", got)

    # (Nlst first moves into the folder, which lists its parent through FileExists; drop only the listing made in the folder)
    S=FreshServer()
    realNlst=S.nlst
    drops=[1]
    def DropsInApollo(*a):
        if S._cwd == "/fanzines/Apollo" and drops:
            drops.pop()
            raise EOFError("connection dropped")
        return realNlst(*a)
    S.nlst=DropsInApollo
    try:
        got=sorted(ftpmodule.FTP().Nlst("/fanzines/Apollo"))
    except Exception as e:
        got=f"{type(e).__name__}: {e}"
    R.Check(isinstance(got, list) and "index.html" in got and not drops, "a folder listing whose connection drops: retried after reconnecting (was: EOFError)", str(got)[:120])
    drops.extend([1, 1, 1])
    ftpmodule.FTP.Reconnect=lambda self: False     # (FreshServer puts the fake one back)
    try:
        got=f"answered {ftpmodule.FTP().Nlst('/fanzines/Apollo')}"
    except ConnectionError as e:
        got=str(e)
    except Exception as e:
        got=f"{type(e).__name__}: {e}"
    R.Check("Lost the connection" in got and "listing" in got,
            "and if reconnecting fails: stops with a clear error, not an empty list (callers copy or delete what's listed)", got)
    FreshServer()

    R.Section("The previous session's logs are kept")
    d=os.path.join(TMP, "logs")
    os.makedirs(d, exist_ok=True)
    for name in ("Log -- FanzinesEditor.txt", "Log (Errors) -- FanzinesEditor.txt"):
        open(os.path.join(d, name), "w", encoding="utf-8").write("last session "+name)
    FE.KeepPreviousLogs(d)
    kept=[open(os.path.join(d, n.replace(".txt", " (previous).txt")), encoding="utf-8").read() for n in ("Log -- FanzinesEditor.txt", "Log (Errors) -- FanzinesEditor.txt")]
    R.Check(kept == ["last session Log -- FanzinesEditor.txt", "last session Log (Errors) -- FanzinesEditor.txt"]
            and not os.path.exists(os.path.join(d, "Log -- FanzinesEditor.txt")), "both are kept as '(previous)' for the new session to start afresh", str(kept))
    FE.KeepPreviousLogs(d)
    R.Check(os.path.exists(os.path.join(d, "Log -- FanzinesEditor (previous).txt")), "and with no logs to keep, the previous ones are left alone")


def ReplaceURL() -> None:
    R.Section("Replace URL: links to fanac.org are stored relative to the page")
    for url, want in (("https://fanac.org/fanzines/Innuendo/Innuendo01.pdf", "../Innuendo/Innuendo01.pdf"),
                      ("https://www.fanac.org/fanzines/Other/Fanac%20%233.pdf", "../Other/Fanac #3.pdf"),
                      ("http://fanac.org/Fanac_Fan_History/x.html", "../../Fanac_Fan_History/x.html"),
                      ("//fanac.org/fanzines/Other/x.php?id=5", "../Other/x.php?id=5"),
                      ("https://fanac.org/fanzines/Other/", "../Other/"),
                      ("https://fanac.org/fanzines/Apollo/Apollo03.pdf", "Apollo03.pdf"),
                      ("https://example.org/zines/x.pdf", "https://example.org/zines/x.pdf"),
                      ("https://fanac.org.example.com/x.pdf", "https://fanac.org.example.com/x.pdf"),
                      ("../Other/x.pdf", "../Other/x.pdf")):
        got=FIP.RelativeFanacLink(url, "Apollo")
        R.Check(got == want, f"{url!r} -> {want!r}", f"got {got!r}")
    for url, want in (("", "https://fanac.org/fanzines/"), ("https://example.org/x", "https://example.org/x"),
                      ("../Other/Fanac #3.pdf", "https://fanac.org/fanzines/Other/Fanac %233.pdf")):
        got=FIP.BrowseTarget(url, "Apollo")
        R.Check(got == want, f"Browse opens {want!r} for {url!r}", f"got {got!r}")
    R.Check([FIP.IsLocalFilename(x) for x in ("Apollo03.pdf", "Fanac #3.pdf", "../Other/x.pdf", "https://x.org/y.pdf", "")] == [True, True, False, False, False],
            "only a plain filename is one of this fanzine's own files")

    opened=[]
    realOpen=FIP.webbrowser.open
    FIP.webbrowser.open=lambda u, *a, **k: opened.append(u)
    try:
        d=FIP.ReplaceURLDialog(None, "../Innuendo/Innuendo01.pdf", "Apollo")
        d.OnBrowse(None)
        d.Destroy()
    finally:
        FIP.webbrowser.open=realOpen
    R.Check(opened == ["https://fanac.org/fanzines/Innuendo/Innuendo01.pdf"], "the dialog's Browse opens the web browser there", str(opened))

    R.Section("Replace URL on a page")
    S=FreshServer()
    w=OpenPage("Apollo")
    items=[m.GetItemLabelText() for m in w.m_GridPopup.GetMenuItems()]
    R.Check("Replace URL" in items and items.index("Replace URL") == items.index("Replace w/new PDF")+1, "the menu item follows 'Replace w/new PDF'", str(items))

    answer=[]
    realShow, realValue=FIP.ReplaceURLDialog.ShowModal, FIP.ReplaceURLDialog.GetValue
    FIP.ReplaceURLDialog.ShowModal=lambda self: wx.ID_OK if answer else wx.ID_CANCEL
    FIP.ReplaceURLDialog.GetValue=lambda self: answer[0]
    def Replace(row, url: str|None) -> None:
        answer[:]=[url] if url is not None else []
        w._dataGrid.clickedRow=w.Datasource.Rows.index(row)
        Dialogs.Clear()
        w.OnPopupReplaceURL(None)
    try:
        row=[r for r in w.Datasource.Rows if r[0] == "Apollo03.pdf"][0]
        Replace(row, None)
        R.Check(row[0] == "Apollo03.pdf", "Cancel: nothing changes")
        Replace(row, "https://fanac.org/fanzines/Innuendo/Innuendo01.pdf")
        R.Check(row[0] == "../Innuendo/Innuendo01.pdf" and w.deltaTracker.Deltas == [] and w.NeedsSaving(), "OK: the row links there, nothing queued for the server", row[0])
        R.Check(w.RowServerFilename(row) == "" and "../innuendo/innuendo01.pdf" not in w.FilenamesInUse(),
                "and it isn't treated as one of this fanzine's files (no Regenerate PDF Header, Rename PDF or Move of it)")
        Upload(w)
        R.Check('href="../Innuendo/Innuendo01.pdf"' in Page("Apollo") and "Apollo03.pdf" in Files("Apollo", "fanzines") and not Dialogs.Messages,
                "uploaded: the page links there, and Apollo03.pdf is left on the server", str(Dialogs.Messages))

        other=[r for r in w.Datasource.Rows if r[0] == "Apollo04.pdf"][0]
        Replace(other, "https://fanac.org/fanzines/Apollo/Apollo05.pdf")
        R.Check(other[0] == "Apollo04.pdf" and Dialogs.Messages and "already the file of another issue" in Dialogs.Messages[0],
                "a link to a file another row already has: refused", str(Dialogs.Messages))

        new=AddRow(w, "Apollo98.pdf", Pdf("Apollo98.pdf"), "Apollo 98")
        try:
            Dialogs.Answer=wx.ID_NO
            Replace(new, "https://fanac.org/fanzines/Innuendo/Innuendo02.pdf")
            R.Check(len(Dialogs.Questions) == 1 and "'Apollo98.pdf', hasn't been uploaded yet" in Dialogs.Questions[0] and new[0] == "Apollo98.pdf"
                    and any(d.Row is new and d.Verb == "add" for d in w.deltaTracker.Deltas),
                    "a row whose PDF is still to be uploaded: asked first; No leaves it as it was", str(Dialogs.Questions))
            Dialogs.Answer=wx.ID_YES
            Replace(new, "https://fanac.org/fanzines/Innuendo/Innuendo02.pdf")
            R.Check(len(Dialogs.Questions) == 1 and new[0] == "../Innuendo/Innuendo02.pdf" and not any(d.Row is new for d in w.deltaTracker.Deltas)
                    and new.FileSourcePath == "", "Yes: it links there, and its PDF won't be uploaded (it would go to Innuendo's folder)",
                    str([str(d) for d in w.deltaTracker.Deltas]))
            Upload(w)
            R.Check("Apollo98.pdf" not in Files("Apollo") and not any("Innuendo02" in f for f in S.Files if "/Innuendo/" in f and T in f), "nothing uploaded for it")

            typed=AddRow(w, "Apollo97.pdf", Pdf("Apollo97.pdf"), "Apollo 97")
            Dialogs.Clear()
            Dialogs.Answer=wx.ID_NO
            EditFilename(w, typed, "../Innuendo/Innuendo04.pdf")
            R.Check(typed[0] == "Apollo97.pdf", "typing a link over such a row's filename: put back while the user decides", typed[0])
            wx.Yield()
            R.Check(len(Dialogs.Questions) == 1 and typed[0] == "Apollo97.pdf" and any(d.Row is typed and d.Verb == "add" for d in w.deltaTracker.Deltas),
                    "asked; No leaves it as it was", str(Dialogs.Questions))
            Dialogs.Clear()
            Dialogs.Answer=wx.ID_YES
            EditFilename(w, typed, "../Innuendo/Innuendo04.pdf")
            wx.Yield()
            R.Check(len(Dialogs.Questions) == 1 and typed[0] == "../Innuendo/Innuendo04.pdf" and not any(d.Row is typed for d in w.deltaTracker.Deltas),
                    "Yes: it links there, and its PDF won't be uploaded", f"{typed[0]} {[str(d) for d in w.deltaTracker.Deltas]}")
        finally:
            Dialogs.Answer=wx.ID_YES
        Upload(w)

        Dialogs.Clear()
        w._dataGrid.clickedRow=w.Datasource.Rows.index(row)
        w.wxGrid.ClearSelection()
        w.OnPopupDelRow(None)
        R.Check(not any(d.Verb == "delete" for d in w.deltaTracker.Deltas), "deleting a row that links elsewhere queues no server delete (was: of '../Innuendo/...')",
                str([str(d) for d in w.deltaTracker.Deltas]))
        Upload(w)

        five=[r for r in w.Datasource.Rows if r[0] == "Apollo05.pdf"][0]
        EditFilename(w, five, "../Innuendo/Innuendo03.pdf")
        R.Check(not any(d.Verb == "rename" for d in w.deltaTracker.Deltas), "typing a link over a filename queues no server rename (was: moving the file into Innuendo's folder)",
                str([str(d) for d in w.deltaTracker.Deltas]))
    finally:
        FIP.ReplaceURLDialog.ShowModal, FIP.ReplaceURLDialog.GetValue=realShow, realValue
        w.Destroy()


def ListRedrawFailure() -> None:
    R.Section("The list of fanzines survives a failed redraw (Edie, 2026-10-19)")
    FreshServer()
    m=FE.FanzinesEditorWindow(None)
    g=m.wxGrid
    realEndBatch=g.EndBatch
    failures=[1]
    def EndBatch():             # As wx did for Edie: the rebuild's EndBatch raises an assertion
        realEndBatch()
        if failures:
            failures.pop()
            raise wx.wxAssertionError('C++ assertion "idx >= 0 && idx < m_numRows" failed in GetRowPos(): invalid row index')
    g.EndBatch=EndBatch
    logged=[]
    realLogError=FE.LogError
    FE.LogError=lambda s, *a, **k: logged.append(s)
    try:
        try:
            m.tSearch.SetValue("Apol")
            got="no error escaped"
        except Exception as e:
            got=f"{type(e).__name__} escaped"
        R.Check(got == "no error escaped" and not g.IsFrozen() and g.GetBatchCount() == 0, "a keystroke whose redraw fails: no error escapes, and the grid isn't left frozen",
                f"{got} frozen={g.IsFrozen()} batch={g.GetBatchCount()}")
        R.Check(len(m.Datasource.FanzineList) == 1 and g.GetCellValue(0, 0) == "Apollo", "the list is redrawn, filtered", g.GetCellValue(0, 0))
        R.Check(len(logged) == 1 and "search='Apol'" in logged[0] and "grid rows=" in logged[0] and "cursor=" in logged[0],
                "the details needed to find the cause are logged", logged[0][:160] if logged else "")
        m.tSearch.SetValue("")
        m.tSearch.SetValue("Innu")
        R.Check(g.GetCellValue(0, 0) == "Innuendo" and not g.IsFrozen(), "and the next keystrokes work", g.GetCellValue(0, 0))
    finally:
        FE.LogError=realLogError
        m.Destroy()

    R.Section("A failed rebuild never leaves a grid frozen (shared WxDataGrid)")
    m=FE.FanzinesEditorWindow(None)
    g=m.wxGrid
    realEndBatch=g.EndBatch
    def Raise():
        realEndBatch()
        raise wx.wxAssertionError("test")
    g.EndBatch=Raise
    frozenBefore=g.IsFrozen()
    try:
        m._dataGrid.RefreshWxGridFromDatasource()
        got="no error"
    except wx.wxAssertionError:
        got="raised"
    R.Check(got == "raised" and not g.IsFrozen() and g.GetBatchCount() == 0, "the error still reaches the caller, but the grid is thawed (was: frozen for good)",
            f"{got} frozen={g.IsFrozen()} (before: {frozenBefore}) batch={g.GetBatchCount()}")
    m.Destroy()


def SearchAndWatchdog() -> None:
    R.Section("Search box: emptying it shows every fanzine again")
    FreshServer()
    m=FE.FanzinesEditorWindow(None)
    everything=len(m._fanzinesList)
    for text in ("A", "Ap", "A", ""):
        m.tSearch.SetValue(text)
    R.Check(len(m.Datasource.FanzineList) == everything, "backspacing to an empty box: the whole list (was: still the last search's)",
            f"{len(m.Datasource.FanzineList)} of {everything}")
    m.Destroy()

    R.Section("Hang watchdog")
    import threading
    logged=[]
    lock=threading.Lock()
    def Capture(s, *a, **k):
        with lock:
            logged.append(s)
    realLogError=FE.LogError
    FE.LogError=Capture
    m=FE.FanzinesEditorWindow(None)
    w=FE.HangWatchdog(m, limit=0.5, progressLimit=1.5, beat=0.1, poll=0.1, maxDumps=2)
    R.Check(w._timer.IsRunning() and w._timer.GetInterval() == 100, "the heartbeat timer is running", str(w._timer.GetInterval()))
    def Pump(seconds: float) -> None:      # FE responding for a while: as FE's MainLoop delivers the timer's beats (the tests run no MainLoop)
        end=time.monotonic()+seconds
        while time.monotonic() < end:
            w._Beat(None)
            time.sleep(0.05)
    def StuckInHere(seconds: float) -> None:
        time.sleep(seconds)
    try:
        Pump(0.6)
        R.Check(not logged, "responding: nothing logged", str(logged[:1]))
        StuckInHere(1.4)        # The main thread doesn't respond
        Pump(0.6)
        dumps=[s for s in logged if "hasn't responded" in s]
        R.Check(len(dumps) == 2 and "StuckInHere" in dumps[0] and "--- thread MainThread" in dumps[0],
                "not responding: what each thread is doing is logged, the main thread's stack included (at most maxDumps times)",
                f"{len(dumps)} dumps: {dumps[0][:200] if dumps else ''}")
        R.Check(any("responding again" in s for s in logged), "and when it responds again, that's logged too")
        logged.clear()
        FE.ProgressMessage._progressMessageDlg=object()     # A progress message is up: FE is visibly busy
        try:
            StuckInHere(1.0)
            Pump(0.3)
        finally:
            FE.ProgressMessage._progressMessageDlg=None
        R.Check(not any("hasn't responded" in s for s in logged), "busy behind a progress message (e.g. a big upload): nothing logged", str(logged[:1]))
        logged.clear()
        FE.ProgressMessage._progressMessageDlg=object()     # Behind a progress message, but for longer than progressLimit (Edie, 2026-11-13)
        try:
            StuckInHere(2.4)
            Pump(0.3)
        finally:
            FE.ProgressMessage._progressMessageDlg=None
        dumps=[s for s in logged if "hasn't responded" in s]
        R.Check(len(dumps) >= 1 and "StuckInHere" in dumps[0], "stuck behind a progress message past its longer limit: logged after all",
                f"{len(dumps)} dumps: {logged[:1]}")
    finally:
        w.Stop()
        Pump(0.3)
        FE.LogError=realLogError
        m.Destroy()


def HeaderLayout() -> None:
    R.Section("A page's header: editors as a list, empty lines gone, tags (mlo, 2026-11-23)")
    from HelpersPackage import ExtractBetweenHTMLComments
    R.Check(FIP.SplitEditorList("Joe Hensley <br> Lionel Innman") == ["Joe Hensley", "Lionel Innman"], "an older page's editors, one per line, still read")
    R.Check(FIP.SplitEditorList("Harry Warner, Jr, Lee Hoffman, et al, Fred Remus, Jr.") == ["Harry Warner, Jr", "Lee Hoffman, et al", "Fred Remus, Jr."],
            "a comma inside an editor's entry ('Jr', 'et al') isn't a separator", str(FIP.SplitEditorList("Harry Warner, Jr, Lee Hoffman, et al, Fred Remus, Jr.")))

    FreshServer()
    w=OpenPage("Apollo")
    w.tEditors.SetValue("Joe Hensley\nHarry Warner, Jr.\n")
    w.tLocaleText.SetValue("")
    w.Datasource.FanzineType=""
    Upload(w)
    page=Page("Apollo")
    eds=ExtractBetweenHTMLComments(page, "eds")
    R.Check(re.sub(r"<[^>]+>", "", eds) == "Joe Hensley, Harry Warner, Jr." and eds.count("<a href") == 2, "editors written as one comma-separated list (each linked to Fancyclopedia)", eds)
    empty=[x for x in ("type", "loc", "tags") if re.search(f'<span style="display:block[^"]*"><!--{x}--><!--{x}-->', page)]
    R.Check(empty == ["type", "loc", "tags"] and "Tags:" not in page, "no type, location or tags: their lines are empty blocks (no blank lines)", str(empty))
    w.Destroy()

    w=OpenPage("Apollo")
    R.Check(w.Datasource.Editors == "Joe Hensley\nHarry Warner, Jr.", "and read back as the same two editors", repr(w.Datasource.Editors))
    R.Check(w.stTags.GetLabel() == "(none)", "the editing window: no tags shows '(none)'", w.stTags.GetLabel())
    harness.Server.Put(f"/{T}/Apollo/index.html", page.replace("<!--tags--><!--tags-->", "<!--tags-->Tags: Humor, SF<!--tags-->"))
    w.Destroy()
    w=OpenPage("Apollo")
    R.Check(w.Datasource.Tags == "Humor, SF" and w.stTags.GetLabel() == "Humor, SF", "a page's tags are read, and shown", w.stTags.GetLabel())
    Upload(w)
    R.Check("<!--tags-->Tags: Humor, SF<!--tags-->" in Page("Apollo"), "and kept when it's uploaded again")

    w.Datasource.Tags="Humor, Fanhistory"       # (As the Edit Tags dialog's OK does: see Tags())
    w.ShowTags()
    R.Check(w.stTags.GetLabel() == "Humor, Fanhistory" and w.NeedsSaving(), "changed tags: shown, and the page marked as changed", w.stTags.GetLabel())
    Upload(w)
    R.Check("<!--tags-->Tags: Humor, Fanhistory<!--tags-->" in Page("Apollo"), "and uploaded")
    w.Datasource.Tags=""
    w.ShowTags()
    R.Check(w.stTags.GetLabel() == "(none)", "all tags removed: '(none)' again", w.stTags.GetLabel())

    gap='<!--topcommentsgap--><div style="height:0.6em"></div><!--topcommentsgap-->'
    w.Datasource.TopComments=""
    Upload(w)
    R.Check(all(f'<span style="display:block; font-weight:normal; font-size:0.75em"><!--{x}-->' in Page("Apollo") for x in ("loc", "tags")),
            "the location and tags lines: not bold, 75% of the dates' size (mlo, 2026-11-24)")
    R.Check(Page("Apollo").count('<h3 class="sansserif"') == 2, "the header's h3 lines in the title's sans-serif font (mlo, 2026-11-24)")
    R.Check("<!--topcommentsgap--><!--topcommentsgap-->" in Page("Apollo"), "no top comments: nothing between them and the buttons")
    w.Datasource.TopComments="Some comments"
    Upload(w)
    R.Check(gap in Page("Apollo"), "top comments: half a line before the buttons")
    w.Destroy()
    w=OpenPage("Apollo")
    R.Check(w.Datasource.TopComments == "Some comments", "and the comments read back without it", repr(w.Datasource.TopComments))
    w.Destroy()


def Tags() -> None:
    R.Section("Tags: the master list, and choosing a page's tags from it (mlo, 2026-11-24)")
    from MasterTags import MasterTags
    from EditTagsDialog import EditTagsDialog
    tagsFile=f"/{T}/{MasterTags.Filename}"

    S=FreshServer()
    m=FE.FanzinesEditorWindow(None)
    R.Check(S.Exists(tagsFile) and S.Get(tagsFile) == b"" and MasterTags().Tags == [] and not m.NeedsSaving(),
            "no master list on the server: an empty one is created there at startup; nothing to upload", str(MasterTags().Tags))
    m.Destroy()
    S.Put(tagsFile, "Humor, sf ,  , Fanhistory,\nhumor")
    m=FE.FanzinesEditorWindow(None)
    R.Check(MasterTags().Tags == ["Fanhistory", "Humor", "sf"] and not m.NeedsSaving(),
            "read at startup: alphabetical, blanks and spaces ignored, one of each (ignoring case)", str(MasterTags().Tags))
    m.Destroy()
    realLoad=MasterTags.Load
    MasterTags.Load=lambda self, rootDir: False
    Dialogs.Clear()
    try:
        m=FE.FanzinesEditorWindow(None)
    finally:
        MasterTags.Load=realLoad
    R.Check(m.failure and any("master list of tags" in x for x in Dialogs.Messages), "can't be read: FE says why and doesn't start", str(Dialogs.Messages))
    m.Destroy()

    # The dialog itself
    d=EditTagsDialog(None, ["Humor", "Typo", "fanhistory"], MasterTags().Tags)
    boxes=[(cb.GetLabel(), cb.GetValue(), cb.GetFont().GetWeight() == wx.FONTWEIGHT_BOLD) for cb in d._list.GetChildren()]
    R.Check(boxes == [("Typo", False, True), ("Fanhistory", True, False), ("Humor", True, False), ("sf", False, False)],
            "the dialog: a page tag not in the master list on top in bold, unchecked; then the master list, the page's tags checked", str(boxes))
    Dialogs.TextAnswers.append("SF")
    d.bNewTag.Command(wx.CommandEvent(wx.wxEVT_BUTTON, d.bNewTag.GetId()))
    R.Check(d._boxes["sf"].GetValue() and len(d._boxes) == 4 and d.NewMasterTags == [], "New Tag, one that's already there (ignoring case): it's just checked")
    Dialogs.TextAnswers.append(" Clubzine ")
    d.bNewTag.Command(wx.CommandEvent(wx.wxEVT_BUTTON, d.bNewTag.GetId()))
    labels=[cb.GetLabel() for cb in d._list.GetChildren()]
    R.Check(labels == ["Typo", "Clubzine", "Fanhistory", "Humor", "sf"] and d._boxes["clubzine"].GetValue(), "New Tag: added in its place, checked", str(labels))
    Dialogs.Clear()
    Dialogs.TextAnswers.append("Q&A, misc")
    d.bNewTag.Command(wx.CommandEvent(wx.wxEVT_BUTTON, d.bNewTag.GetId()))
    Dialogs.TextAnswers.append(None)
    d.bNewTag.Command(wx.CommandEvent(wx.wxEVT_BUTTON, d.bNewTag.GetId()))
    R.Check(len(d._boxes) == 5 and any("can't contain a comma" in x for x in Dialogs.Messages), "a tag with a comma is refused, saying why; Cancel adds nothing", str(Dialogs.Messages))
    d._boxes["humor"].SetValue(False)
    d._boxes["humor"].ProcessEvent(wx.CommandEvent(wx.wxEVT_CHECKBOX, d._boxes["humor"].GetId()))
    d._boxes["typo"].SetValue(True)
    ev=wx.CommandEvent(wx.wxEVT_CHECKBOX, d._boxes["typo"].GetId())
    ev.SetInt(1)
    d._boxes["typo"].ProcessEvent(ev)
    R.Check(d.CheckedTags == ["Clubzine", "Fanhistory", "sf", "Typo"] and d.NewMasterTags == ["Clubzine", "Typo"],
            "checked and unchecked at will; a checked unlisted tag joins the master list like a new one", f"{d.CheckedTags} {d.NewMasterTags}")
    d._boxes["clubzine"].SetValue(False)
    d._boxes["clubzine"].ProcessEvent(wx.CommandEvent(wx.wxEVT_CHECKBOX, d._boxes["clubzine"].GetId()))
    R.Check(d.CheckedTags == ["Fanhistory", "sf", "Typo"] and d.NewMasterTags == ["Typo"],
            "a new tag, then unchecked: not added to the master list (mlo)", f"{d.CheckedTags} {d.NewMasterTags}")
    d.Destroy()

    # From the page's Edit button
    FreshServer()
    S=harness.Server
    S.Put(tagsFile, "Fanhistory, Humor")
    m=FE.FanzinesEditorWindow(None)
    w=OpenPage("Apollo")
    w.Datasource.Tags="Humor, Typo"
    w.ShowTags()
    Upload(w)
    realShowModal=EditTagsDialog.ShowModal
    seen: list[str]=[]
    def Choose(answer: int, newTag: str, check: list[str]):
        def ShowModal(self):
            seen[:]=[cb.GetLabel() for cb in self._list.GetChildren()]
            self.AddNewTag(newTag)
            for tag in check:
                self._checked.add(tag.casefold())
            return answer
        return ShowModal
    try:
        EditTagsDialog.ShowModal=Choose(wx.ID_CANCEL, "Zines", ["Typo"])
        w.bEditTags.Command(wx.CommandEvent(wx.wxEVT_BUTTON, w.bEditTags.GetId()))
        R.Check(seen == ["Typo", "Fanhistory", "Humor"] and w.Datasource.Tags == "Humor, Typo" and not w.NeedsSaving() and MasterTags().Tags == ["Fanhistory", "Humor"]
                and not MasterTags().Edited, "Edit, then Cancel: neither the page nor the master list changes", f"{seen} {w.Datasource.Tags!r} {MasterTags().Tags}")
        EditTagsDialog.ShowModal=Choose(wx.ID_OK, "Zines", ["Typo"])
        w.bEditTags.Command(wx.CommandEvent(wx.wxEVT_BUTTON, w.bEditTags.GetId()))
    finally:
        EditTagsDialog.ShowModal=realShowModal
    R.Check(w.Datasource.Tags == "Humor, Typo, Zines" and w.stTags.GetLabel() == "Humor, Typo, Zines" and w.NeedsSaving(),
            "Edit, then OK: the page gets the checked tags (shown, the page marked as changed)", w.stTags.GetLabel())
    R.Check(MasterTags().Tags == ["Fanhistory", "Humor", "Typo", "Zines"] and MasterTags().Edited, "and the master list gets the new tags", str(MasterTags().Tags))
    Upload(w)
    R.Check("<!--tags-->Tags: Humor, Typo, Zines<!--tags-->" in Page("Apollo"), "the page's tags are uploaded with the page")
    w.Destroy()

    m.UpdateNeedsSavingFlag()
    R.Check(m.NeedsSaving() and m.GetTitle().rstrip().endswith("*") and S.Get(tagsFile) == b"Fanhistory, Humor",
            "the main window: an edited master list is a change to upload ('*'); not uploaded yet")
    Dialogs.Clear()
    Dialogs.Answer=wx.ID_CANCEL
    m.OnClose(None)
    Dialogs.Answer=wx.ID_YES
    R.Check(any("master list of tags has been changed" in x for x in Dialogs.Questions), "closing asks about it", str(Dialogs.Questions))
    classicBefore=S.Get("/fanzines/Classic_Fanzines.html")
    # Meanwhile another session added "Clubzine", and "Humor" was removed by hand
    S.Put(tagsFile, "Clubzine, Fanhistory")
    m.OnUploadPressed(None)
    R.Check(S.Get(tagsFile) == b"Clubzine, Fanhistory, Typo, Zines" and MasterTags().Tags == ["Clubzine", "Fanhistory", "Typo", "Zines"]
            and not m.NeedsSaving() and not m.GetTitle().rstrip().endswith("*"),
            "Upload: this session's new tags are added to the server's list as it now is (another session's addition kept, "
            "a tag removed by hand not put back), and nothing is left to upload", f"{S.Get(tagsFile)} {MasterTags().Tags}")
    R.Check(not S.Exists(f"/{T}/Classic_Fanzines.html") and S.Get("/fanzines/Classic_Fanzines.html") == classicBefore,
            "and the list of fanzines, unchanged, isn't rewritten")
    m.Destroy()

    R.Section("Two progress messages in a row, owned by the same window (shared WxHelpers; mlo, 2026-11-24)")
    # The tests' progress messages are quiet stand-ins, so this uses real ones -- in a separate process, since the failure
    # was a crash (an access violation) which would take the test run with it
    import subprocess
    script=("import os, sys, time, tempfile, wx\n"
            "app=wx.App()\n"
            "from Log import LogOpen\n"
            "d=tempfile.mkdtemp()\n"
            "LogOpen(os.path.join(d, 'l.txt'), os.path.join(d, 'e.txt'))\n"
            "from WxHelpers import ModalDialogManager, ProgressMessage2\n"
            "f=wx.Frame(None)\n"
            "for msg in ('first', 'second'):\n"
            "    with ModalDialogManager(ProgressMessage2, msg, parent=f):\n"
            "        time.sleep(0.2)\n"
            "f.Show()\n"
            "for _ in range(25):\n"
            "    wx.SafeYield(); time.sleep(0.02)\n"
            "f.Destroy()\n"
            "print('survived')\n")
    p=subprocess.run([sys.executable, "-c", script], cwd=harness.FE_DIR, capture_output=True, text=True, timeout=60)
    R.Check(p.returncode == 0 and "survived" in p.stdout, "both open and close, and the app carries on (was: an access violation)",
            f"exit code {p.returncode}: {p.stderr[-300:]}")


def SelectionKeptOnce() -> None:
    R.Section("A selection is kept once, not doubled with every redraw (Edie, 2026-10-19)")
    import WxDataGrid
    FreshServer()
    m=FE.FanzinesEditorWindow(None)
    g=m.wxGrid
    g.SelectBlock(1, 1, 1, 1)
    start=time.perf_counter()
    for text in ["A", "Ap", "A", "Ap", "A", "Ap", "A", "Ap", "A", "Ap", "A", "Ap", "A", "Ap"]:
        m.tSearch.SetValue(text)
    took=time.perf_counter()-start
    R.Check(len(list(g.GetSelectedBlocks())) == 0 and took < 2, "the main list: a search clears the selection (was: doubled per keystroke -- 4,096 after 12, 9 s each)",
            f"{len(list(g.GetSelectedBlocks()))} blocks, {took:.2f} s")
    m.Destroy()

    w=OpenPage("Apollo")
    g=w.wxGrid
    g.SelectBlock(2, 1, 2, 1)
    for _ in range(14):
        w._dataGrid.RefreshWxGridFromDatasource()
    blocks=[(b.TopRow, b.LeftCol, b.BottomRow, b.RightCol) for b in g.GetSelectedBlocks()]
    R.Check(blocks == [(2, 1, 2, 1)], "a page's grid: one selected cell is still one after 14 redraws (was: 16,384)", str(blocks[:3])+f" ({len(blocks)})")
    g.ClearSelection()
    g.SelectBlock(3, 0, 6, 2)
    g.SelectBlock(3, 0, 6, 2, addToSelected=True)
    sel=WxDataGrid.Selection(g)
    R.Check(sel.selectedBlocks == [(3, 0, 6, 2)], "the same block selected twice is kept once", str(sel.selectedBlocks))

    n=g.GetNumberRows()
    g.ClearSelection()
    g.SelectBlock(n-3, 0, n-1, 1)       # Partly past the end once the grid is shorter
    g.SelectBlock(n-1, 2, n-1, 2, addToSelected=True)     # Wholly past it
    sel=WxDataGrid.Selection(g)
    g.DeleteRows(n-2, 2)
    try:
        sel.Restore(g)
        blocks=[(b.TopRow, b.LeftCol, b.BottomRow, b.RightCol) for b in g.GetSelectedBlocks()]
    except Exception as e:
        blocks=f"{type(e).__name__}: {e}"
    R.Check(blocks == [(n-3, 0, n-3, 1)], "restored onto a shorter grid: cut short, or dropped (was: rows the grid no longer has)", str(blocks))
    w.Destroy()


def ReconnectLostPage() -> None:
    R.Section("A new fanzine whose directory already exists: put an existing page back on the list")
    S=FreshServer()
    apollo=S.Get("/fanzines/Apollo/index.html")
    S.Put("/fanzines/Lost_Zine/index.html", apollo)          # A fanzine's page on the server, but not on the list
    S.Put("/fanzines/Lost_Zine/Apollo03.pdf", b"%PDF-1.4 x")
    S.Put("/fanzines/No_Page/scan.pdf", b"%PDF-1.4 x")         # A directory with no page
    S.Put("/fanzines/Bad_Page/index.html", "<html>garbled")   # One whose page can't be read
    pageBefore=S.Get("/fanzines/Lost_Zine/index.html")

    def NewFanzine(serverDir: str):
        w=FIP.FanzineIndexPageWindow(None, ExistingFanzinesServerDirs=list(FIXTURE_DIRS))
        w.EndModal=lambda *a, **k: None
        w.tFanzineName.SetValue("Lost Zine")
        w.tServerDirectory.ChangeValue(serverDir)
        w.tDates.SetValue("1990-1991")
        AddRow(w, "lz01.pdf", Pdf("lz01.pdf"), "Lost Zine 1")
        return w

    for d, want in (("No_Page", "it has no index page"), ("Bad_Page", "couldn't be read"), ("Apollo", "already on the list")):
        w=NewFanzine(d)
        Upload(w)
        R.Check(len(Dialogs.Messages) == 1 and want in Dialogs.Messages[0] and not Dialogs.Questions and w.CFL is None and not w._reconnected,
                f"'{d}': refused, saying {want!r}, with nothing offered", str(Dialogs.Messages))
        w.Destroy()

    w=NewFanzine("Lost_Zine")
    Dialogs.Answer=wx.ID_NO
    try:
        Upload(w)
    finally:
        Dialogs.Answer=wx.ID_YES
    R.Check(len(Dialogs.Questions) == 1 and "isn't on the list" in Dialogs.Questions[0] and "Apollo" in Dialogs.Questions[0] and "issue" in Dialogs.Questions[0]
            and w.CFL is None and not w._reconnected and S.Get("/fanzines/Lost_Zine/index.html") == pageBefore and not S.Exists(f"/{T}/Lost_Zine/lz01.pdf"),
            "a readable page that isn't on the list: offered (with its name and issues); 'Choose another name' changes nothing", str(Dialogs.Questions)[:200])
    w.Destroy()

    m=FE.FanzinesEditorWindow(None)
    realShowModal=FIP.FanzineIndexPageWindow.ShowModal
    opened=[]
    def FillInAndUpload(self):       # As the user does in the new-fanzine window: fill it in, press Upload
        if not self.CreatingNewFanzineSeries:       # (An existing fanzine's page, opened for editing)
            opened.append((self.ServerDir, self.Datasource.NumRows))
            return wx.ID_OK
        self.EndModal=lambda *a, **k: None
        self.tFanzineName.SetValue("Lost Zine")
        self.tServerDirectory.ChangeValue("Lost_Zine")
        self.tDates.SetValue("1990-1991")
        AddRow(self, "lz01.pdf", Pdf("lz01.pdf"), "Lost Zine 1")
        Dialogs.Clear()
        self.OnUpload(None)
        return wx.ID_OK
    FIP.FanzineIndexPageWindow.ShowModal=FillInAndUpload
    try:
        m.OnAddNewFanzine(None)
    finally:
        FIP.FanzineIndexPageWindow.ShowModal=realShowModal
    entry={c.ServerDir: c for c in m._fanzinesList}.get("Lost_Zine")
    page=FIP.FanzineIndexPage()
    page.GetFanzineIndexPage("Apollo")
    issues=sum(1 for r in page.Rows if r.IsNormalRow and r[0].strip() != "")
    R.Check(entry is not None and entry.Name.MainName == page.Name.MainName and str(entry.Issues) == str(issues) and entry.Dates == page.Dates and m.NeedsSaving(),
            "'Put it on the list': the existing fanzine joins the list, as its page describes it; the list is to be uploaded",
            f"{entry.Name.MainName if entry else None} {entry.Issues if entry else ''} {entry.Dates if entry else ''}")
    R.Check(S.Get("/fanzines/Lost_Zine/index.html") == pageBefore and not S.Exists(f"/{T}/Lost_Zine/index.html") and not S.Exists(f"/{T}/Lost_Zine/lz01.pdf"),
            "and nothing entered in the new-fanzine window was uploaded; the existing page is untouched")
    R.Check(len(opened) == 1 and opened[0][0] == "Lost_Zine" and opened[0][1] == page.NumRows,
            "and then the reconnected fanzine's page is opened for editing", str(opened))
    m.OnUploadPressed(None)
    R.Check("Lost_Zine" in {c.ServerDir for c in FE.GetClassicFanzinesList()}, "uploading the list makes it permanent")
    m.Destroy()


def WindowPlacement() -> None:
    R.Section("Windows open on a connected screen")
    FreshServer()
    areas=[wx.Display(i).GetClientArea() for i in range(wx.Display.GetCount())]
    primary=next(wx.Display(i).GetClientArea() for i in range(wx.Display.GetCount()) if wx.Display(i).IsPrimary())

    def OnScreen(win) -> bool:
        r=win.GetRect()
        bar=wx.Rect(r.x, r.y, r.width, 30)
        return any(bar.Intersects(a) and bar.Intersect(a).width >= min(100, r.width) for a in areas)

    saved=Settings("FanzinesEditor state.json").Dict       # In memory only: this dictionary has no file
    try:
        saved["Index Page Window Position"]=(40000, 40000)        # Where a now-unplugged monitor was
        saved["Index Page Window Size"]=(900, 600)
        w=OpenPage("Apollo")
        R.Check(OnScreen(w) and primary.Contains(w.GetRect().GetTopLeft()), "a fanzine page saved on a missing screen opens on the primary one",
                str(w.GetRect()))
        w.Destroy()
        here=(primary.x+40, primary.y+40)
        saved["Index Page Window Position"]=here
        w=OpenPage("Apollo")
        R.Check(tuple(w.GetPosition()) == here and tuple(w.GetSize()) == (900, 600), "one saved on a connected screen opens exactly where it was",
                f"{tuple(w.GetPosition())} {tuple(w.GetSize())}")
        w.Destroy()
        saved["Top Level Window Position"]=(-40000, 5)
        saved["Top Level Window Size"]=(50000, 50000)              # And far too big
        m=FE.FanzinesEditorWindow(None)
        r=m.GetRect()
        R.Check(OnScreen(m) and r.width <= primary.width and r.height <= primary.height, "the main window too, shrunk to fit", str(r))
        m.Destroy()
    finally:
        for k in ("Index Page Window Position", "Index Page Window Size", "Top Level Window Position", "Top Level Window Size"):
            saved.pop(k, None)


def DisplayPdfAndShowFip() -> None:
    R.Section("Display PDF and Show FIP in Browser")
    S=FreshServer()
    w=OpenPage("Apollo")
    w.PopupMenu=lambda *a, **k: True      # (No real menu)
    items=[("---" if m.IsSeparator() else m.GetItemLabelText()) for m in w.m_GridPopup.GetMenuItems()]
    R.Check(items[-3:] == ["---", "Display PDF", "Show FIP in Browser"], "both items end the popup menu, after a divider", str(items[-4:]))
    R.Check(items == ["Copy", "Paste", "Insert a Text Line", "Insert a Link line", "Insert a Row", "Insert Column to Right", "Insert Column to Left",
                      "Delete Column", "Clear All Links", "Erase Selection", "Delete Row(s)", "Rename Column", "---",
                      "Sort on Selected Column", "Extract Scanner", "Tidy Up Columns", "Extract Editor", "Parse Date into separate columns",
                      "Propagate Editor", "Accept Proposed Mailing Info", "---", "Merge Adjacent Rows", "Replace w/new PDF", "Replace URL", "Rename PDF on Server",
                      "Regenerate PDF Header", "Bring Page Up to Date", "Move to Different Fanzine", "Allow Editing", "---",
                      "Display PDF", "Show FIP in Browser"], "the whole popup menu, in order", str(items))

    # The items once built in code are now in the form: choosing each reaches FE's own handler (not the generated stub)
    import GenGUIClass
    moved=[("m_menuItemPopupReplaceURL", "OnPopupReplaceURL"), ("m_menuItemPopupDisplayPDF", "OnPopupDisplayPDF"),
           ("m_menuItemPopupShowFIP", "OnPopupShowFIPInBrowser")]
    for var, h in moved:
        R.Check(getattr(FIP.FanzineIndexPageWindow, h) is not getattr(GenGUIClass.FanzineIndexPageEditGen, h), f"{h} is FE's own handler")
    real={h: getattr(FIP.FanzineIndexPageWindow, h) for var, h in moved}
    fired=[]
    try:
        for var, h in moved:        # (Recorders in their place: the generated code binds self.<handler> when the window is made)
            setattr(FIP.FanzineIndexPageWindow, h, lambda self, e, h=h: fired.append(h))
        w2=OpenPage("Apollo")
        for var, h in moved:
            w2.ProcessEvent(wx.CommandEvent(wx.wxEVT_MENU, getattr(w2, var).GetId()))
        w2.Destroy()
    finally:
        for h, fn in real.items():
            setattr(FIP.FanzineIndexPageWindow, h, fn)
    R.Check(fired == [h for var, h in moved], "choosing Replace URL, Display PDF and Show FIP reaches their handlers", str(fired))

    def Enabled(irow: int, icol: int, background: bool=False) -> set[str]:
        for mi in w.m_GridPopup.GetMenuItems():
            mi.Enable(True)     # (Whatever the last popup left: every handler must decide afresh)
        w._dataGrid.clickedRow, w._dataGrid.clickedColumn=irow, icol
        if background:
            w.FanzineIndexPageEditGenOnContextMenu(None)
        else:
            for mi in w.m_GridPopup.GetMenuItems():     # (As DefaultPopupEnabler does before RMBHandler)
                mi.Enable(False)
            w.RMBHandler(None, True)
        return {m.GetItemLabelText() for m in w.m_GridPopup.GetMenuItems() if m.IsEnabled() and not m.IsSeparator()}

    pdfRow=[i for i, r in enumerate(w.Datasource.Rows) if r[0] == "Apollo03.pdf"][0]
    nonPdf=[i for i, r in enumerate(w.Datasource.Rows) if not w.RowServerFilename(r).lower().endswith(".pdf")]
    got=Enabled(pdfRow, 3)
    R.Check({"Display PDF", "Show FIP in Browser"} <= got, "a PDF row, clicked in any column: both are offered", str(sorted(got)))
    got=Enabled(pdfRow, -1)
    R.Check(got == {"Display PDF", "Show FIP in Browser"}, "its row number: just those two", str(sorted(got)))
    if nonPdf:
        got=Enabled(nonPdf[0], 1)
        R.Check("Display PDF" not in got and "Show FIP in Browser" in got, "a row without a PDF: no Display PDF", str(sorted(got)))
    w._dataGrid.clipboard=[["x"]]
    got=Enabled(w.Datasource.NumRows+5, 1)
    R.Check(got == {"Show FIP in Browser"}, "below the rows: only Show FIP (not Paste)", str(sorted(got)))
    w._dataGrid.clipboard=None
    got=Enabled(-1, -1, background=True)
    R.Check(got == {"Show FIP in Browser"}, "the dialog's background: only Show FIP", str(sorted(got)))
    w.CreatingNewFanzineSeries=True
    got=Enabled(-1, -1, background=True)
    w.CreatingNewFanzineSeries=False
    R.Check(got == set(), "a new fanzine not yet on the server: no Show FIP", str(sorted(got)))

    # A column-header click has no row (clickedRow == -1): the row-based items must not be judged on the last row
    last=w.Datasource.Rows[-1]
    saved=last[1]
    last[1]=f'<a href="https://example.org/">{saved}</a>'      # (The last row now qualifies for all three)
    R.Check(last.IsNormalRow and w.RowServerFilename(last).lower().endswith(".pdf"), "(setup: the last row is a PDF issue row with a link)")
    got=Enabled(w.Datasource.NumRows-1, 1)
    R.Check({"Replace URL", "Regenerate PDF Header", "Clear All Links"} <= got, "the last row itself offers Replace URL, Regenerate PDF Header, Clear All Links",
            str(sorted(got)))
    for mi in w.m_GridPopup.GetMenuItems():
        mi.Enable(False)
    w._dataGrid.clickedRow, w._dataGrid.clickedColumn=-1, 1
    w.RMBHandler(None, False)       # (As OnGridLabelRightClick calls it)
    got={m.GetItemLabelText() for m in w.m_GridPopup.GetMenuItems() if m.IsEnabled() and not m.IsSeparator()}
    R.Check(not got & {"Replace URL", "Regenerate PDF Header", "Clear All Links"}, "a column header offers none of the row-based items", str(sorted(got)))
    R.Check("Rename Column" in got, "a column header still offers Rename Column", str(sorted(got)))

    # Clear All Links is offered on a row with a link in any cell, and not on one without
    got=Enabled(w.Datasource.NumRows-1, 0)
    R.Check("Clear All Links" in got, "Clear All Links: offered on a row with a link (clicked in another column)", str(sorted(got)))
    last[1]=saved
    plain=[i for i, r in enumerate(w.Datasource.Rows) if all(FIP.FindLinkInString(c)[1] == "" for c in r.Cells)]
    if plain:
        got=Enabled(plain[0], 1)
        R.Check("Clear All Links" not in got, "Clear All Links: not offered on a row without links", str(sorted(got)))
    w._dataGrid.clickedRow, w._dataGrid.clickedColumn=w.Datasource.NumRows-1, 1
    last[1]=f'Issue <a href="https://example.org/a.html">one</a> here'
    w.OnPopupClearAllLinks(None)
    R.Check(last[1] == "Issue one here", "Clear All Links strips the link and keeps its text", last[1])
    last[1]=saved

    opened=[]
    realStart, realOpen=os.startfile, FIP.webbrowser.open
    os.startfile=lambda p, *a, **k: opened.append(p)
    FIP.webbrowser.open=lambda u, *a, **k: opened.append(u)
    try:
        w.OnPopupShowFIPInBrowser(None)
        R.Check(opened == ["https://www.fanac.org/fanzines/Apollo/"], "Show FIP (test mode, page only on the real site): the real page", str(opened))
        S.Put(f"/{T}/Apollo/index.html", "x")
        opened.clear()
        w.OnPopupShowFIPInBrowser(None)
        R.Check(opened == [f"https://www.fanac.org/{T}/Apollo/"], "and the test copy once there is one", str(opened))

        opened.clear()
        w._dataGrid.clickedRow=pdfRow
        w.OnPopupDisplayPDF(None)
        R.Check(len(opened) == 1 and os.path.basename(opened[0]) == "Apollo03.pdf" and open(opened[0], "rb").read() == S.Get("/fanzines/Apollo/Apollo03.pdf"),
                "Display PDF downloads the row's PDF (from the real site in test mode) under its own name and opens it", str(opened))

        opened.clear()
        local=Pdf("Pending.pdf")
        r=AddRow(w, "Pending.pdf", local, "Pending")
        w._dataGrid.clickedRow=w.Datasource.Rows.index(r)
        w.OnPopupDisplayPDF(None)
        R.Check(opened == [local], "a PDF not yet uploaded is opened from where it was added", str(opened))

        opened.clear()
        Dialogs.Clear()
        r[0]="Missing.pdf"
        w.deltaTracker.Deltas.clear()
        w.OnPopupDisplayPDF(None)
        R.Check(opened == [] and any("Could not download" in m for m in Dialogs.Messages), "one not on the server: says so, opens nothing", str(Dialogs.Messages))
    finally:
        os.startfile, FIP.webbrowser.open=realStart, realOpen
    w.Destroy()


# ======================================================================================================================
def MainWindowMenu() -> None:
    R.Section("The main window's right-click menu: Open, Delete Fanzine, Bring Up to Date (mlo, 2026-12-01)")
    import BringUpToDateProgress as BUTDP
    class QuietProgress(BUTDP.BringUpToDateProgress):        # Never shown
        def Show(self, *a, **k): return True
        def LogItem(self, text): pass
    class Click:
        def __init__(self, row: int, col: int): self._row, self._col=row, col
        def GetRow(self): return self._row
        def GetCol(self): return self._col
        def Skip(self): pass
    realProgress=FE.BringUpToDateProgress
    FE.BringUpToDateProgress=QuietProgress
    try:
        S=FreshServer()
        m=FE.FanzinesEditorWindow(None)
        popups=[]
        m.PopupMenu=lambda *a, **k: popups.append(1)       # (No real menu)
        items=[mi.GetItemLabelText() for mi in m.m_FanzinesPopup.GetMenuItems()]
        R.Check(items == ["Open", "Delete Fanzine", "Bring Up to Date"], "the menu: Open, Delete Fanzine, Bring Up to Date", str(items))
        def Enabled() -> list[bool]: return [mi.IsEnabled() for mi in m.m_FanzinesPopup.GetMenuItems()]
        def Where(name: str) -> tuple[int, int]:
            for irow, row in enumerate(m.Datasource.Rows):
                for icol in range(m.Datasource.NumCols):
                    if row[icol] == name:
                        return irow, icol
            return -1, -1

        # Which fanzine: the one clicked on; an empty cell or one outside the list grays the menu out
        target=sorted(FIXTURE_DIRS)[0]
        irow, icol=Where(target)
        m.OnGridCellRightClick(Click(irow, icol))
        R.Check(all(Enabled()) and m._popupFanzine == target and popups == [1], "on a fanzine: all three offered, for that fanzine", f"{m._popupFanzine} {Enabled()}")
        n=len(m.Datasource.FanzineList)
        if n%m.Datasource.NumCols:
            m.OnGridCellRightClick(Click(m.Datasource.NumRows-1, m.Datasource.NumCols-1))
            R.Check(not any(Enabled()), "on an empty cell after the last fanzine: all grayed out", str(Enabled()))
        m.OnGridCellRightClick(Click(m.Datasource.NumRows+3, 0))
        R.Check(not any(Enabled()), "below the list: all grayed out", str(Enabled()))
        m.FanzinesGridGenOnContextMenu(None)
        R.Check(len(popups) == 3, "on the window outside the list: no menu at all", str(len(popups)))

        # Open opens the fanzine clicked on
        opened=[]
        realOpen=m.OpenFanzine
        m.OpenFanzine=lambda sd: opened.append(sd)
        m.OnGridCellRightClick(Click(irow, icol))
        m.OnPopupOpenFanzine(None)
        m.OpenFanzine=realOpen
        R.Check(opened == [target], "Open opens it", str(opened))

        # Bring Up to Date: just that fanzine, after asking
        Dialogs.Clear()
        m.OnGridCellRightClick(Click(irow, icol))
        m.OnPopupBringFanzineUpToDate(None)
        back={c.ServerDir: c for c in FE.GetClassicFanzinesList()}
        others=[d for d in FIXTURE_DIRS if d != target]
        R.Check(Dialogs.Questions and f"Bring '{target}' up to date now?" in Dialogs.Questions[0], "Bring Up to Date asks first, naming it", str(Dialogs.Questions))
        R.Check(back[target].DonePdfVersion == FIP.PDF_HEADER_VERSION and back[target].DoneFipVersion == FIP.FIP_FORMAT_VERSION,
                "it's brought up to date, and the list (uploaded) says so", str((back[target].DonePdfVersion, back[target].DoneFipVersion)))
        R.Check(all(back[d].DonePdfVersion < FIP.PDF_HEADER_VERSION for d in others), "no other fanzine is touched",
                str({d: back[d].DonePdfVersion for d in others}))
        R.Check(Dialogs.Messages and f"'{target}' is now up to date." in Dialogs.Messages[-1], "and says so, by name", str(Dialogs.Messages[-1:]))
        Dialogs.Clear()
        m.OnPopupBringFanzineUpToDate(None)
        R.Check(not Dialogs.Questions and Dialogs.Messages and f"'{target}' is already up to date." in Dialogs.Messages[-1],
                "again: already up to date, nothing asked or done", str(Dialogs.Messages))

        # Delete Fanzine: asks, then takes it off the list; answering No leaves it
        Dialogs.Clear()
        Dialogs.Answer=wx.ID_NO
        m.OnPopupDeleteFanzine(None)
        R.Check(Dialogs.Questions == [f"Really delete {target}?"] and target in [c.ServerDir for c in m._fanzinesList], "Delete asks; No keeps it",
                str(Dialogs.Questions))
        Dialogs.Answer=wx.ID_YES
        m.OnPopupDeleteFanzine(None)
        R.Check(target not in [c.ServerDir for c in m._fanzinesList] and target not in m.Datasource.ServerDirs and m.NeedsSaving(),
                "Yes takes it off the list (to go when the list is uploaded)", str(m.Datasource.ServerDirs))
        m.Destroy()
    finally:
        FE.BringUpToDateProgress=realProgress
        Dialogs.Answer=wx.ID_YES


# ======================================================================================================================
# Filling in a new issue's cells from its filename (FilenameParser; mlo, 2026-12-02). The names table here is made up,
# so the checks don't depend on Fancy 3's real list -- each name is there to exercise one rule.
_testNames=["Quentin Zabriskie", "Quentin R. Zabriskie (Ohio)",     # Middle initials: one person, so "Zabriskie" expands
            "Zelda Fopp",                                           # "Fopp Zelda" reversed because "Zelda Fopp" is in the table
            "Morton Plimsoll",                                      # The only Plimsoll: "Plimsoll" expands
            "Ermintrude Ashby", "Ermintrude Coles",                 # Ermintrude: typically a first name...
            "Ned Quackenbush", "Olive Quackenbush",                 # ...and Quackenbush a last name (two of them: no expansion)
            "Hortense Vole", "Hortense Vole (UK)"]                  # A disambiguated duplicate is the same name

def FilenameDecoding() -> None:
    R.Section("Decoding a filename (FilenameParser)")
    kn=KnownNames(_testNames)
    def Got(pf, *fields) -> tuple:
        return tuple(getattr(pf, f) for f in fields)
    for filename, fields, want, why in (
        ("Gorgonzola Gazette #12 Zabriskie 1971-05 FAPA 135 US.pdf", ("DisplayText", "Series", "Issue", "Whole", "Month", "Year", "Editor", "Mailing", "Country"),
            ("Gorgonzola Gazette 12", "Gorgonzola Gazette", "12", "12", "May", "1971", "Quentin R. Zabriskie", "FAPA 135", "US"),
            "every part; the '#' isn't part of the issue number; a single name with middle initials expands to its fullest form"),
        ("Blotter 3 Plimsoll, Morton & Fopp Zelda 1980-Wi.pdf", ("Editor", "Month", "Year"), ("Morton Plimsoll / Zelda Fopp", "Winter", "1980"),
            "editors joined by ' / '; 'Fopp Zelda' reversed because the reversed name is in the table; a season"),
        ("Blotter 4 Quackenbush Ermintrude 1981.pdf", ("Editor",), ("Ermintrude Quackenbush",),
            "'Quackenbush Ermintrude' reversed: in the table one is a last name, the other a first name"),
        ("Blotter 5 Ned Quackenbush 1981.pdf", ("Editor",), ("Ned Quackenbush",), "a name in normal order is left alone"),
        ("Blotter 6 Quackenbush 1982.pdf", ("Editor",), ("Quackenbush",), "a single name that two people share isn't expanded"),
        ("Blotter 7 Plimsoll 1982.pdf", ("Editor",), ("Morton Plimsoll",), "a single name only one person has is expanded"),
        ("Snark 11-12 Vole, Hortense 1990-03-15 UK.pdf", ("Whole", "Day", "Month", "Editor", "Country"), ("11-12", "15", "March", "Hortense Vole", "UK"),
            "a range is an issue number; Lname, Fname flipped"),
        ("Snark v3n4 Vole, Hortense 1991.pdf", ("Whole", "Vol", "Num"), ("", "3", "4"), "volume and number"),
        ("HOLD Snark 9 Vole, Hortense 1992 - Copy.pdf", ("Series", "Whole", "Year"), ("Snark", "9", "1992"), "queue markers are stripped"),
    ):
        pf=ParseFilename(filename, apas=Settings().Get("apas"), knownNames=kn)
        R.Check(Got(pf, *fields) == want, f"{filename!r}: {why}", f"got {Got(pf, *fields)}")
    pf=ParseFilename("HOLD Snark 9 Vole, Hortense 1992 - Copy.pdf", knownNames=kn)
    R.Check("hold" in pf.Flags and "copy" in pf.Flags, "...and reported as flags", str(pf.Flags))
    pf=ParseFilename("Blotter 7 Plimsoll 1982.pdf")
    R.Check(pf.Editor == "Plimsoll", "without a names table, a single name is left as it is", pf.Editor)
    for season, want in (("Wi", "Winter"), ("wi", "Winter"), ("WI", "Winter"), ("winter", "Winter"), ("SPRING", "Spring"), ("su", "Summer"), ("Autumn", "Fall")):
        pf=ParseFilename(f"Blotter 3 1980-{season}.pdf")
        R.Check((pf.Month, pf.Year) == (want, "1980"), f"a season after the year, in any case: '1980-{season}' -> {want} (mlo, 2026-12-05)", f"got {(pf.Month, pf.Year)}")
    for name, want in (("Future Times v6n7 Anderson, L. J. 2003-Fal ASFS US.pdf", ("Fall", "2003")), ("Letters from Prison 11-14 White 1986-Win.pdf", ("Winter", "1986")),
                       ("Letters from Prison 11-14 White Fal 1986.pdf", ("Fall", "1986")), ("Blotter 3 1980-Spr.pdf", ("Spring", "1980")),
                       ("Blotter 3 1980-sum.pdf", ("Summer", "1980")), ("Blotter 3 Aut 1980.pdf", ("Fall", "1980")), ("Blotter 3 WIN 1980-81.pdf", ("Winter", "1981"))):
        pf=ParseFilename(name)
        R.Check((pf.Month, pf.Year) == want, f"three-letter seasons too: {name!r} -> {want} (mlo, 2026-12-05)", f"got {(pf.Month, pf.Year)}")
    pf=ParseFilename("Letters from Prison 11-14 White Fal 1986.pdf")
    R.Check("Fal" not in pf.Editor and pf.Whole == "11-14", "...and the season isn't left in the editor", f"{pf.Editor!r} {pf.Whole!r}")
    pf=ParseFilename("Blotter 3 1980-Wild.pdf")
    R.Check(pf.Month == "" and pf.Year == "1980", "but not a word that only begins like one ('1980-Wild')", f"got {(pf.Month, pf.Year)}")
    for date, want in (("Winter 1980", "Winter"), ("Wi 1980", "Winter"), ("wi-1980", "Winter"), ("SPRING1980", "Spring"), ("Fall, 1980", "Fall"),
                       ("Su. 1980", "Summer"), ("Autumn 1980", "Fall")):
        pf=ParseFilename(f"Blotter 3 Plimsoll {date}.pdf", knownNames=kn)
        R.Check((pf.Month, pf.Year, pf.Editor, pf.Whole) == (want, "1980", "Morton Plimsoll", "3"),
                f"a season before the year: '{date}' -> {want}, and it isn't taken for part of the editor (mlo, 2026-12-05)", f"got {(pf.Month, pf.Year, pf.Editor, pf.Whole)}")
    for date, want in (("Winter 1980-81", ("Winter", "1981", [])), ("wi 1980-1981", ("Winter", "1981", [])), ("Winter 1999-00", ("Winter", "2000", []))):
        pf=ParseFilename(f"Blotter 3 Plimsoll {date}.pdf", knownNames=kn)
        got=(pf.Month, pf.Year, pf.Notes)
        R.Check(got == want and pf.Editor == "Morton Plimsoll", f"a winter spanning a one-year range: '{date}' -> Winter {want[1]} (mlo, 2026-12-05)",
                f"got {got}, editor {pf.Editor!r}")
    for date in ("Winter 1980-83", "Fall 1980-81"):
        pf=ParseFilename(f"Blotter 3 Plimsoll {date}.pdf", knownNames=kn)
        plain=ParseFilename(f"Blotter 3 Plimsoll {date.split()[1]}.pdf", knownNames=kn)
        got=(pf.Month, pf.Year, pf.Notes)
        R.Check(got == ("", "1980", [date.split()[1]]) and (plain.Month, plain.Year, plain.Notes) == ("", "1980", [date.split()[1]]),
                f"'{date}' is meaningless as a date: the season isn't part of it, just the range (noted, as without the season) (mlo, 2026-12-05)", f"got {got}")
    for name in ("Son of Crudzine 3 Fallert, Louis 1969-07 Apa45 20 US.pdf", "Son of Crudzine 3 Fallert, Louis 1969-07 apa45 20 US.pdf",
                 "Son of Crudzine 3 Fallert, Louis 1969-07 APA45 #20 US.pdf", "Tally-ho 5 Herndon, Larry 1969-07 Apa-45 20 US.pdf",
                 "Tally-ho 5 Herndon, Larry 1969-07 APA-45 #20 US.pdf"):
        pf=ParseFilename(name, apas=Settings().Get("apas"))
        R.Check((pf.Mailing, pf.Year, pf.Month, pf.Country) == ("APA45 20", "1969", "July", "US"), f"APA45 is a known APA, in any case and spelled Apa-45 too: {name!r} (mlo, 2026-12-05)",
                f"got {(pf.Mailing, pf.Year, pf.Month, pf.Country)}")

    R.Section("The settings file's 'apas' list is FE's only list of APAs; '|' adds other spellings (mlo, 2026-12-05)")
    apas=["FAPA", "FWD|FIDO", "Shadow FAPA", "EOD", "Apa...Damned"]
    for name, want in (("Blotter 3 Plimsoll 1980 FIDO 11 US.pdf", "FWD 11"), ("Blotter 3 Plimsoll 1980 fwd 11 US.pdf", "FWD 11"),
                       ("Blotter 3 Plimsoll 1980 Shadow FAPA 12 US.pdf", "Shadow FAPA 12"), ("Blotter 3 Plimsoll 1980 EoD 7 US.pdf", "EOD 7"),
                       ("Blotter 3 Plimsoll 1980 Apa...Damned 3 US.pdf", "Apa...Damned 3"), ("Blotter 3 Plimsoll 1980 ApaXYZDamned 3 US.pdf", "")):
        pf=ParseFilename(name, apas=apas)
        R.Check(pf.Mailing == want, f"{name!r} -> {want!r}", f"got {pf.Mailing!r}")
    R.Check(ParseFilename("Blotter 3 Plimsoll 1980 FAPA 11 US.pdf").Mailing == "", "with no list, no APA is recognized (there's no built-in list)")
    for apa in ("FAPA", "FWD", "APA45", "N'APA", "Minneapa", "EOD", "Shadow FAPA", "Turbo-APA"):
        R.Check(apa in ApaSpellings(Settings().Get("apas")).values(), f"the settings file lists {apa}")

    w=OpenPage("Apollo")
    iNotes=[CanonHeader(h) for h in w.Datasource.ColHeaders].index("Notes")
    rows=[r for r in w.Datasource.Rows if r.IsNormalRow][:2]
    rows[0][iNotes]="for Apa-45 20"
    rows[1][iNotes]="In FIDO 11 and ApaXYZDamned 3"
    w.ExtractApaMailings()
    iMailing=[CanonHeader(h) for h in w.Datasource.ColHeaders].index("Mailing")
    R.Check((rows[0][iMailing], rows[1][iMailing]) == ("APA45 20", "FWD 11"), "Extract mailings from Notes: other spellings are written as the list names the APA",
            str((rows[0][iMailing], rows[1][iMailing])))
    R.Check("ApaXYZDamned 3" in rows[1][iNotes], "...and a name's punctuation isn't a pattern ('Apa...Damned' doesn't match 'ApaXYZDamned')", repr(rows[1][iNotes]))
    w.Destroy()
    pf=ParseFilename("Blotter 3 Wild 1980.pdf")
    R.Check(pf.Month == "" and pf.Year == "1980", "but not a word that only begins like one ('Wild 1980')", f"got {(pf.Month, pf.Year)}")

    R.Section("A new issue's cells are filled in from its filename")
    FreshServer()
    w=OpenPage("Apollo")
    realNames, realRead=FIP._knownFanNames, FIP._knownFanNamesRead
    realSetting=Settings().Get("Fancy 3 names file")
    try:
        FIP._knownFanNames, FIP._knownFanNamesRead=kn, True
        for name in ("Whole", "Volume", "Number", "Month", "Day", "Year", "Editor", "Mailing", "Country"):
            if name not in [CanonHeader(h) for h in w.Datasource.ColHeaders]:
                w.Datasource.InsertColumn2(w.Datasource.NumCols, ColDefinition(name))
        def Cell(row, name: str) -> str:
            return row[[CanonHeader(h) for h in w.Datasource.ColHeaders].index(name)]
        def RowFor(filename: str):
            return next(r for r in w.Datasource.Rows if r[0] == filename)

        name="Gorgonzola Gazette #12 Zabriskie 1971-05 FAPA 135 US.pdf"
        Dialogs.Clear()
        Dialogs.FilePaths.append([Pdf(name)])
        w.OnAddNewIssues(None)
        r=RowFor(name)
        got=tuple(Cell(r, c) for c in ("Display Text", "Whole", "Month", "Year", "Editor", "Mailing", "Country"))
        R.Check(got == ("Gorgonzola Gazette 12", "12", "May", "1971", "Quentin R. Zabriskie", "FAPA 135", "US"), "Add New Issues fills in the new row", str(got))

        name="Blotter 3 Plimsoll, Morton & Fopp Zelda 1980-Wi.pdf"
        w._OnFilesDropped(0, 10**6, [Pdf(name)])
        r=RowFor(name)
        got=(Cell(r, "Display Text"), Cell(r, "Editor"), Cell(r, "Month"))
        R.Check(got == ("Blotter 3", "Morton Plimsoll / Zelda Fopp", "Winter"), "so does dropping a PDF on the grid", str(got))

        name="Blotter 4 Quackenbush Ermintrude 1981.pdf"
        r=AddRow(w, name, Pdf(name), "My own text")
        r[[CanonHeader(h) for h in w.Datasource.ColHeaders].index("Year")]="1999"
        w.FillInFromFilenames([r])
        got=(Cell(r, "Display Text"), Cell(r, "Year"), Cell(r, "Editor"))
        R.Check(got == ("My own text", "1999", "Ermintrude Quackenbush"), "a cell that already holds something is left alone", str(got))

        FIP._knownFanNames, FIP._knownFanNamesRead=None, False
        harness._SetSetting(Settings, "Fancy 3 names file", os.path.join(TMP, "no such names file.txt"))
        Dialogs.Clear()
        R.Check(FIP.KnownFanNames() is None, "a missing names file is logged, not fatal")
        msgs=[m for m in Dialogs.Messages if "list of people's names" in m]
        R.Check(len(msgs) == 1 and "no such names file.txt" in msgs[0] and "Fancy 3 names file=" in msgs[0],
                "...and a warning says which file is missing and how to fix it", repr(Dialogs.Messages))
        FIP.KnownFanNames()
        R.Check(len([m for m in Dialogs.Messages if "list of people's names" in m]) == 1, "...once per session, not on every add")
        name="Blotter 7 Plimsoll 1982.pdf"
        r=AddRow(w, name, Pdf(name), "")
        w.FillInFromFilenames([r])
        got=(Cell(r, "Display Text"), Cell(r, "Editor"), Cell(r, "Year"))
        R.Check(got == ("Blotter 7", "Plimsoll", "1982"), "and filenames are still decoded without it", str(got))
        w.Destroy()
    finally:
        FIP._knownFanNames, FIP._knownFanNamesRead=realNames, realRead
        harness._SetSetting(Settings, "Fancy 3 names file", realSetting)


def AddNewIssuesPaths() -> None:
    R.Section("Add New Issues keeps each file's folder (wx's GetFilenames() gives names only)")
    FreshServer()
    w=OpenPage("Apollo")
    folder=os.path.join(TMP, "picked from here")
    os.makedirs(folder, exist_ok=True)
    path=MakePdf(os.path.join(folder, "Apollo 77.pdf"), "picked", pages=3)
    Dialogs.Clear()
    Dialogs.FilePaths.append([path])
    w.OnAddNewIssues(None)
    r=next((r for r in w.Datasource.Rows if r[0] == "Apollo 77.pdf"), None)
    R.Check(r is not None and r.FileSourcePath == path.replace("\\", "/"), "the new row points at the file where it was picked, not at a bare name",
            r.FileSourcePath if r is not None else "no row added")
    pages=r[[CanonHeader(h) for h in w.Datasource.ColHeaders].index("Pages")] if r is not None else ""
    R.Check(pages == "3", "so its pages are counted", f"Pages={pages!r}")
    w.Destroy()


def FilenamePageHints() -> None:
    R.Section("Filling in from a filename takes hints from the page")
    kn=KnownNames(_testNames)
    pf=ParseFilename("Blotter 6 Quackenbush 1982.pdf", knownNames=kn, pageEditors=["Olive Quackenbush"])
    R.Check(pf.Editor == "Olive Quackenbush", "a single name shared in the names table, but only one page editor's: the page editor", pf.Editor)
    pf=ParseFilename("Blotter 8 Innman Lionel 1944.pdf", pageEditors=["Lionel Innman"])
    R.Check(pf.Editor == "Lionel Innman", "a page editor's name written backwards is reversed, even without a names table", pf.Editor)
    pf=ParseFilename("Fan Letter Hensley 1944.pdf", pageEditors=["Joe Hensley", "Lionel Innman"])
    R.Check((pf.DisplayText, pf.Editor) == ("Fan Letter", "Joe Hensley"), "a page editor's name with no issue number before it isn't left in the Display Text",
            str((pf.DisplayText, pf.Editor)))
    pf=ParseFilename("Fan Letter Hensley 1944.pdf")
    R.Check(pf.DisplayText == "Fan Letter Hensley", "(without the page's editors, it would be)", pf.DisplayText)

    FreshServer()
    realNames, realRead=FIP._knownFanNames, FIP._knownFanNamesRead
    try:
        FIP._knownFanNames, FIP._knownFanNamesRead=kn, True
        def Headers(w) -> list[str]:
            return [CanonHeader(h) for h in w.Datasource.ColHeaders]
        def Cell(w, row, name: str) -> str:
            return row[Headers(w).index(name)]
        def Add(w, name: str):
            Dialogs.Clear()
            Dialogs.FilePaths.append([Pdf(name)])
            w.OnAddNewIssues(None)
            return next(r for r in w.Datasource.Rows if r[0] == name)
        def Drop(w, *names: str) -> None:
            for name in names:
                w.Datasource.DeleteColumn(Headers(w).index(name))

        w=OpenPage("Apollo")
        R.Check("Hensley" in w.Datasource.Editors, "(Apollo's page editors include Joe Hensley)", repr(w.Datasource.Editors))
        Drop(w, "Editor")
        r=Add(w, "Apollo 13 Hensley 1945-02.pdf")
        got=(Cell(w, r, "Display Text"), Cell(w, r, "Month"), Cell(w, r, "Year"), Cell(w, r, "Notes"))
        R.Check(got == ("Apollo 13", "February", "1945", ""), "no Editor column: the editor goes nowhere", str(got))
        w.Destroy()

        w=OpenPage("Apollo")
        Drop(w, "Whole", "Volume", "Number")
        r=Add(w, "Apollo #16 Hensley 1946.pdf")
        R.Check(Cell(w, r, "Display Text") == "Apollo 16", "no issue-number columns: the number is in the Display Text only, without its '#'", Cell(w, r, "Display Text"))
        w.Destroy()

        w=OpenPage("Apollo")
        iDisplay=Headers(w).index("Display Text")
        for row in w.Datasource.Rows:
            if row[iDisplay].strip() != "":
                row[iDisplay]=f"{row[iDisplay]} {Cell(w, row, 'Month')} {Cell(w, row, 'Year')}".replace("  ", " ")
        r=Add(w, "Apollo 14 Hensley 1946-03.pdf")
        got=(Cell(w, r, "Display Text"), Cell(w, r, "Month"), Cell(w, r, "Year"))
        R.Check(got == ("Apollo 14 March 1946", "March", "1946"), "the page's issues have 'Month Year' in their Display Text: so does the new one, and the date columns are filled too",
                str(got))
        for row in w.Datasource.Rows:
            if row is not r and row[iDisplay].strip() != "":
                row[iDisplay]=re.sub(r"[A-Z][a-z]+ (?=\d{4})", "", row[iDisplay])
        R.Check(w._DateInDisplayTextStyle(iDisplay, set()) == "Y", "...or just a year, if that's how they do it")
        for row in w.Datasource.Rows:
            row[iDisplay]=re.sub(r" \d{4}$", "", row[iDisplay])
        R.Check(w._DateInDisplayTextStyle(iDisplay, set()) == "", "...and no date if they don't")
        w.Destroy()

        w=OpenPage("Apollo")
        R.Check("Mailing" not in Headers(w), "(Apollo has no Mailing column)")
        Add(w, "Apollo 17 Hensley 1946.pdf")
        R.Check("Mailing" not in Headers(w), "a filename with no APA mailing doesn't add a Mailing column")
        r=Add(w, "Apollo 15 Hensley 1946 FAPA 35.pdf")
        h=Headers(w)
        R.Check("Mailing" in h and h.index("Mailing") == h.index("Notes")-1 and Cell(w, r, "Mailing") == "FAPA 35" and Cell(w, r, "Notes") == "",
                "no Mailing column: one is added just left of Notes, and the APA mailing goes into it (mlo, 2026-12-04)", f"{h} {r.Cells}")
        R.Check(all(len(row.Cells) == len(h) for row in w.Datasource.Rows) and all(Cell(w, row, "Mailing") == "" for row in w.Datasource.Rows if row is not r)
                and w.wxGrid.GetNumberCols() == len(h) and w.wxGrid.GetColLabelValue(h.index("Mailing")) == "Mailing",
                "every other row gets an empty Mailing cell, and the grid shows the new column", str(w.wxGrid.GetNumberCols()))
        r2=Add(w, "Apollo 16 Hensley 1946 FAPA 36.pdf")
        R.Check(Headers(w).count("Mailing") == 1 and Cell(w, r2, "Mailing") == "FAPA 36", "the next one uses that column")
        w.Destroy()
    finally:
        FIP._knownFanNames, FIP._knownFanNamesRead=realNames, realRead


def NewRowHighlight() -> None:
    R.Section("New rows' row numbers are tinted until the page is uploaded (mlo, 2026-12-03)")
    S=FreshServer()
    w=OpenPage("Apollo")

    # The colour wx actually paints in a row-number cell (drawn into a bitmap, through the grid's own label drawing)
    def LabelColour(irow: int) -> tuple:
        w._dataGrid.RefreshWxGridFromDatasource()
        rect=w.wxGrid.CellToRect(irow, 0)
        bmp=wx.Bitmap(w.wxGrid.GetRowLabelSize(), rect.GetBottom()+5)
        dc=wx.MemoryDC(bmp)
        dc.SetBackground(wx.WHITE_BRUSH)
        dc.Clear()
        w.wxGrid.DrawRowLabel(dc, irow)
        colour=dc.GetPixel(4, rect.y+rect.height//2)
        dc.SelectObject(wx.NullBitmap)
        return (colour.Red(), colour.Green(), colour.Blue())
    green=(FIP._NEW_ROW_LABEL_COLOUR.Red(), FIP._NEW_ROW_LABEL_COLOUR.Green(), FIP._NEW_ROW_LABEL_COLOUR.Blue())

    R.Check(not any(r.IsNew for r in w.Datasource.Rows) and LabelColour(1) != green, "a page as loaded: no row is tinted", str(LabelColour(1)))
    old=w.Datasource.Rows[1]
    w._dataGrid.clickedRow=1
    w.OnPopupInsertRow(None)
    blank=w.Datasource.Rows[1]
    R.Check(blank.IsNew and not old.IsNew and LabelColour(1) == green and LabelColour(2) != green, "Insert a Row: the blank row's number is tinted, the row it pushed down isn't",
            f"{LabelColour(1)} {LabelColour(2)}")
    a=AddRow(w, "t_new1.pdf", Pdf("t_new1.pdf"), "Apollo 91")
    w._dataGrid.MoveRows(w.Datasource.Rows.index(a), 1, 0)
    R.Check(a.IsNew and LabelColour(0) == green, "an added issue is tinted, and the tint goes with it when it's moved", str(LabelColour(0)))

    S.Fail("stor", lambda p: p.endswith("/t_new1.pdf"))
    Upload(w)
    S.ClearFailures()
    R.Check(a.IsNew and blank.IsNew, "a failed upload leaves the tints")
    w.Datasource.Rows.remove(blank)     # (An empty row isn't published anyway)
    Upload(w)
    R.Check("t_new1.pdf" in Files("Apollo") and not any(r.IsNew for r in w.Datasource.Rows) and LabelColour(0) != green, "a successful upload clears them",
            str(Dialogs.Messages))
    b=AddRow(w, "t_new2.pdf", Pdf("t_new2.pdf"), "Apollo 92")
    R.Check([r for r in w.Datasource.Rows if r.IsNew] == [b], "a row added after that is the only one tinted")
    w.Destroy()


def EmptyMailingColumn() -> None:
    R.Section("An empty Mailing column is deleted when the page is uploaded (mlo, 2026-12-04)")
    FreshServer()
    def Headers(w) -> list[str]:
        return [CanonHeader(h) for h in w.Datasource.ColHeaders]
    w=OpenPage("Apollo")
    w.Datasource.InsertColumn2(Headers(w).index("Notes"), FIP.gStdColHeaders["Mailing"])
    Upload(w)
    R.Check("Mailing" not in Headers(w) and w.wxGrid.GetNumberCols() == len(Headers(w)) and all(len(r.Cells) == len(Headers(w)) for r in w.Datasource.Rows),
            "uploaded with an empty Mailing column: the column is gone, from the page and the grid", str(Headers(w)))
    w.Destroy()
    w=OpenPage("Apollo")
    R.Check("Mailing" not in Headers(w), "and from the page as published")
    w.Datasource.InsertColumn2(Headers(w).index("Notes"), FIP.gStdColHeaders["Mailing"])
    r=AddRow(w, "t_m.pdf", Pdf("t_m.pdf"), "Apollo 95")
    r[Headers(w).index("Mailing")]="FAPA 35"
    Upload(w)
    R.Check("Mailing" in Headers(w) and r[Headers(w).index("Mailing")] == "FAPA 35", "a Mailing column with something in it is kept", str(Headers(w)))
    w.Destroy()


def RedundantPdfColumn() -> None:
    R.Section("A PDF column is deleted on upload when every issue row is marked PDF (mlo, 2026-12-15)")
    FreshServer()
    w=OpenPage("Apollo")
    iPdf=w.Datasource.ColHeaderIndex("pdf")
    R.Check(iPdf != -1 and all(r[iPdf].strip() == "PDF" for r in w.Datasource.Rows if r.IsNormalRow),
            "Apollo's page has a PDF column with every issue row marked PDF", str(w.Datasource.ColHeaders))

    # A text row and a link row, neither marked PDF: neither is an issue, so neither keeps the redundant column.
    extra=w.Datasource.AppendEmptyRows(2)
    extra[0].IsTextRow=True
    extra[0][0]="Some notes about these issues"
    extra[1].IsLinkRow=True
    extra[1][0]="https://example.org/elsewhere.html"
    Upload(w)
    R.Check(w.Datasource.ColHeaderIndex("pdf") == -1 and w.wxGrid.GetNumberCols() == w.Datasource.NumCols
            and all(len(r.Cells) == w.Datasource.NumCols for r in w.Datasource.Rows),
            "every issue row marked PDF (the text and link rows aside): the column is gone, from the datasource and the grid", str(w.Datasource.ColHeaders))
    R.Check(any(r.IsTextRow for r in w.Datasource.Rows) and any(r.IsLinkRow for r in w.Datasource.Rows), "the text and link rows are still there")
    w.Destroy()
    w=OpenPage("Apollo")
    R.Check(w.Datasource.ColHeaderIndex("pdf") == -1, "and from the page as published")
    w.Destroy()

    # One issue row left unmarked: the column still tells the reader something, so it's kept.
    FreshServer()
    w=OpenPage("Apollo")
    iPdf=w.Datasource.ColHeaderIndex("pdf")
    [r for r in w.Datasource.Rows if r.IsNormalRow][0][iPdf]=""
    Upload(w)
    R.Check(w.Datasource.ColHeaderIndex("pdf") != -1, "one issue row not marked PDF: the column is kept", str(w.Datasource.ColHeaders))
    w.Destroy()


# Write an APA listing CSV as the real ones are, and return its path. Each row is (title, 1st editor, apa, mailing, date).
def ApaCsv(name: str, rows: list[tuple]) -> str:
    path=os.path.join(TMP, name)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        out=csv.writer(f)
        out.writerow(["Source Row", "title", "1st Editor", "Editor 2", "apa", "mailing", "Mailing date", "pages", "comment"])
        for i, (title, editor, apa, mailing, date) in enumerate(rows):
            out.writerow([i+1, title, editor, "", apa, mailing, date, "4", ""])
    return path


def MatchingApaListings() -> None:
    R.Section("Finding an issue in the APA listings (Edie, 2026-12-29)")
    for title, want in (("BONZER 1", ("bonzer", "", "1")), ("Blob #1", ("blob", "", "1")), ("Spartacus no 53", ("spartacus", "", "53")),
                        ("BEAGLE'S WORLD REVISITED No 24", ("beagles world revisited", "", "24")), ("DOXA V4 No 1", ("doxa", "4", "1")),
                        ("The Sphere, vol. 1 #1", ("sphere", "1", "1")), ("SOCIETY OF EDITORS NEWSLETTER V8 n7", ("society of editors newsletter", "8", "7")),
                        ("Panic V2n2", ("panic", "2", "2")), ("Moon 7", ("moon", "", "7")),
                        ("Loquamur", ("loquamur", "", "")), ("New Millennial Harbinger, The", ("new millennial harbinger", "", "")), ("1984", ("1984", "", ""))):
        R.Check(SplitTitle(title) == want, f"{title!r} -> {want}", str(SplitTitle(title)))
    R.Check(LastNames("Nicki Lynch / Guy H. Lillian III") == {"lynch", "lillian"} and LastNames("Joe Celko*") == {"celko"}
            and LastNames("Harry Warner, Jr.") == {"warner"} and LastNames("Various Editors\nuncredited") == set(), "editors' last names")

    path=ApaCsv("match.csv", [("Blob #1", "Ken Gentry", "sfpa", "1", "Sep-61"), ("Blob #2", "Ken Gentry", "SFPA", "2", "Dec-61"), ("Blob #2", "Ken Gentry", "SFPA", "3", "Mar-62"),
                              ("Loquamur", "Dave Hulan", "SFPA", "1", "Sep-61"), ("Early Bird #1", "Ken Gentry", "SFPA", "0", ""),
                              ("Between 7", "Ken Gentry", "SFPA", "5", ""), ("Stray 1", "Ken Gentry", "SFPA", "5", ""), ("Stray 2", "Ken Gentry", "SFPA", "5", "Sep-92"),
                              ("Later 1", "Ken Gentry", "SFPA", "9", "Sep-63"), ("Blob 1", "Ken Gentry", "FAPA", "97", "11/15/61")])
    listings=ApaListings([path], ["FAPA", "SFPA"])
    def Find(text, names=("Blob",), whole="", editors="Ken Gentry", month="", year=""):
        return listings.FindMailings(text, list(names), whole, "", "", editors, month, year)[0]
    R.Check(Find("Blob 1", month="August", year="1961") == "SFPA 1 & FAPA 97", "title, number, editor and date agree: found, in both the APAs it was in, named as the settings do",
            Find("Blob 1", month="August", year="1961"))
    R.Check(Find("Blob 1 August 1961", month="August", year="1961") == "SFPA 1 & FAPA 97", "...with the date in the Display Text too")
    R.Check(Find("Blob", whole="1", year="1961") == "SFPA 1 & FAPA 97", "...or the number only in its own column")
    R.Check(Find("Blobbo 1", names=("Blob", "Blobbo"), year="1961") == "SFPA 1 & FAPA 97", "...or under another of the series' names")
    R.Check(Find("Annual Supplement", whole="1", year="1961") == "", "but an issue with a title of its own isn't taken for the series' issue of that number")
    R.Check(Find("Blob 1", editors="Somebody Else", year="1961") == "", "another editor: no")
    R.Check(Find("Blob 1", month="May", year="1975") == "", "a date years away: no")
    R.Check(Find("Blob 2", year="1961") == "", "two mailings of the same APA fit: no telling which, so neither")
    R.Check(Find("Loquamur", editors="Dave Hulan", month="September", year="1961") == "SFPA 1" and Find("Loquamur", editors="Dave Hulan") == "", "with no number, the date is needed")
    R.Check(Find("Early Bird 1") == "", "mailing 0 isn't a mailing")
    R.Check(Find("Loquamur", editors="Dave Hulan", month="December", year="1960") == "", "...and it must be nearer than for a numbered issue, as next year's would fit as well")

    # The layout of the list of FAPA made from Robert Lichtman's
    fapa=os.path.join(TMP, "lichtman.csv")
    with open(fapa, "w", encoding="utf-8-sig", newline="") as f:
        out=csv.writer(f)
        out.writerow(["Lichtman row", "apa", "Mailing", "Mailing date", "title", "Vol", "No", "Issue #", "1st Editor", "Editor 2"])
        out.writerows([[1, "FAPA", "1", "Fall (August) 1937", "Bulletin", "I", "4", "", "Warner, Harry, Jr.", ""],
                       [2, "FAPA", "103", "23132", "Horizons", "XXIV", "3", "94", "Warner, Harry, Jr.", ""],
                       [3, "FAPA", "104", "19572", "Lark", "", "", "FAPA 60", "Danner, William M. (Bill)", ""],
                       [4, "FAPA", "105", "23316", "Commentator", "", "", "47/48", "Searles, A. Langley", "de Camp, L. Sprague"],
                       [5, "FAPA", "46306", "14671", "Spoiled", "", "", "1", "Danner, William M. (Bill)", ""],
                       [6, "FAPA", "105", "23316", "Whimsy", "Oy", "Umpteen", "", "Danner, William M. (Bill)", ""]])
    fapaListings=ApaListings([fapa], ["FAPA"])
    def FindF(text, whole, vol, num, editors, month, year):
        return fapaListings.FindMailings(text, [], whole, vol, num, editors, month, year)[0]
    R.Check(fapaListings.Problems == [], "columns are found whatever their capitals", str(fapaListings.Problems))
    R.Check(FindF("Bulletin", "", "1", "4", "Harry Warner, Jr.", "September", "1937") == "FAPA 1", "Vol and No in columns of their own, in Roman numerals; 'Fall (August) 1937'; last name first")
    R.Check(FindF("Bulletin", "", "2", "4", "Harry Warner, Jr.", "September", "1937") == "", "...another volume: no")
    R.Check(FindF("Bulletin", "", "1", "4", "Harry Warner, Jr.", "September", "1957") == "", "...another date: no")
    R.Check(FindF("Horizons", "94", "", "", "Harry Warner, Jr.", "May", "1963") == "FAPA 103" and FindF("Horizons", "", "24", "3", "Harry Warner, Jr.", "May", "1963") == "FAPA 103",
            "listed with both a whole number and a volume and number: found by either; date as Excel's number")
    R.Check(FindF("Lark", "60", "", "", "Bill Danner", "August", "1963") == "FAPA 104", "'FAPA 60' is number 60; a mailing dated out of order goes by its neighbours' dates")
    R.Check(FindF("Commentator", "47-48", "", "", "L. Sprague de Camp", "November", "1963") == "FAPA 105", "a double issue, however it's written")
    R.Check(FindF("Spoiled", "1", "", "", "Bill Danner", "", "") == "", "a mailing number which Excel made a date is ignored")
    R.Check(FindF("Whimsy", "", "", "", "Bill Danner", "November", "1963") == "FAPA 105", "a whimsical number counts as none")
    R.Check(Find("Between 7", year="1962") == "SFPA 5" and Find("Between 7", year="1992") == "", "an undated mailing's date is estimated from its neighbours', and one stray row doesn't mislead it")

    bad=ApaCsv("bad.csv", [])
    open(bad, "w").write("title,apa\nBlob 1,SFPA\n")
    listings=ApaListings(["no such file.csv", bad, path], ["SFPA"])
    R.Check(len(listings.Problems) == 2 and "no such file.csv" in listings.Problems[0] and "Can't find the file." in listings.Problems[0] and listings.FindMailings("Blob 1", [], "", "", "", "Ken Gentry", "", "1961")[0] != "",
            "a missing or unsuitable file is reported, and the others still used", str(listings.Problems))
    R.Check(listings.Problems[1].splitlines() == ["File: bad.csv", f"Location: {os.path.abspath(TMP)}", 'Can\'t find a column named "1st Editor".',
                                                  'Can\'t find a column named "mailing".', 'Can\'t find a column named "Mailing date".',
                                                  'Columns needed: "title", "1st Editor", "apa", "mailing", "Mailing date"', 'Columns in the file\'s first line: "title", "apa"'],
            "for missing columns: the file, where it is, which weren't found, which are needed, and which it has (mlo, 2026-12-29)", listings.Problems[1])
    open(bad, "wb").write("title,1st Editor,apa,mailing,Mailing date\nCaf\u00e9 1,X,SFPA,1,Sep-61\n".encode("cp1252"))
    R.Check("UTF-8" in ApaListings([bad], ["SFPA"]).Problems[0], "a file which isn't UTF-8 is reported, saying how to save it")
    open(bad, "w").close()
    R.Check([p.splitlines()[-1] for p in ApaListings([bad, "no such folder/x.csv", TMP], ["SFPA"]).Problems]
            == ["The file is empty.", "Can't find the folder.", "Can't open the file: Windows won't allow it. (Is it open in Excel?)"],
            "an empty file, a missing folder and a file that can't be opened are each reported as that")


def ProposedMailings() -> None:
    R.Section("Proposed mailings: shown in orange, and part of the page only once accepted (Edie, 2026-12-29)")
    def Headers(w) -> list[str]:
        return [CanonHeader(h) for h in w.Datasource.ColHeaders]
    def Row(w, text: str):
        return next(r for r in w.Datasource.Rows if r[1] == text)
    def Shown(w, row) -> tuple[str, bool]:        # What the grid shows in the row's Mailing cell, and whether it's orange
        irow, icol=w.Datasource.Rows.index(row), w.Datasource.ColHeaderIndex("mailing")
        return w.wxGrid.GetCellValue(irow, icol), w.wxGrid.GetCellTextColour(irow, icol) == FIP.gColorProposed
    def InCell(w, row) -> str:
        return row[w.Datasource.ColHeaderIndex("mailing")]
    def Edit(w, row, icol: int, val: str) -> None:
        irow=w.Datasource.Rows.index(row)
        w.wxGrid.SetCellValue(irow, icol, val)
        w.OnGridCellChanged(wx.grid.GridEvent(w.wxGrid.GetId(), wx.grid.wxEVT_GRID_CELL_CHANGED, w.wxGrid, irow, icol))
    def RightClick(w, irow: int, icol: int) -> bool:      # Is Accept offered?
        w._dataGrid.clickedRow, w._dataGrid.clickedColumn=irow, icol
        for mi in w.m_GridPopup.GetMenuItems():
            mi.Enable(False)
        w.RMBHandler(None, icol >= 0)
        return w.m_menuItemPopupAcceptMailings.IsEnabled()
    def Page() -> str:
        return S.Get(f"/{T}/Apollo/index.html").decode("utf-8")
    def UseListings(paths: list[str]) -> None:
        FIP._apaListings, FIP._apaListingsRead=None, False
        harness.RemoveKey(Settings().Dict, "APA listings")
        Settings().Dict["APA listings"]=paths

    try:
        S=FreshServer()
        UseListings([ApaCsv("apollo.csv", [("APOLLO 2", "Joe Hensley", "FAPA", "26", "Dec-43"), ("APOLLO 3", "Joe Hensley", "FAPA", "27", "Mar-44"),
                                           ("APOLLO 4", "Joe Hensley", "FAPA", "28", ""), ("APOLLO 40", "Joe Hensley", "FAPA", "36", "Sep-46")])])
        w=OpenPage("Apollo")
        w.PopupMenu=lambda *a, **k: True      # (No real menu)
        h=Headers(w)
        two, three, four, five=(Row(w, f"Apollo {i}") for i in (2, 3, 4, 5))
        R.Check("Mailing" in h and h.index("Mailing") == h.index("Notes")-1, "opening a page adds a Mailing column just left of Notes", str(h))
        R.Check([Shown(w, r) for r in (two, three, four, five)] == [("FAPA 26", True), ("FAPA 27", True), ("FAPA 28", True), ("", False)], "what's found is shown in orange",
                str([Shown(w, r) for r in (two, three, four, five)]))
        R.Check(all(InCell(w, r) == "" for r in w.Datasource.Rows) and not w.NeedsSaving(), "but isn't in the page's data, and the page isn't changed")
        irow, icol=w.Datasource.Rows.index(two), w.Datasource.ColHeaderIndex("mailing")
        R.Check("'APOLLO 2' in FAPA 26" in w.WhyIsCellColored(irow, icol), "the tooltip says where it came from", w.WhyIsCellColored(irow, icol))

        two.MisorderedReason="Out of order"
        R.Check("'APOLLO 2' in FAPA 26" in w.WhyIsCellColored(irow, icol) and "Out of order" in w.WhyIsCellColored(irow, icol), "...and if the row's out of order, that too")
        two.MisorderedReason=""

        w._dataGrid.MoveRows(irow, 1, irow+1)
        w._dataGrid.RefreshWxGridFromDatasource(StartRow=irow, EndRow=irow+1)
        R.Check(Shown(w, two) == ("FAPA 26", True) and Shown(w, three) == ("FAPA 27", True), "it goes with its row when that's moved")
        w._dataGrid.MoveRows(irow+1, 1, irow)
        w._dataGrid.clickedColumn=icol
        w.OnPopupSortOnSelectedColumn(None)
        R.Check([r[1] for r in w.Datasource.Rows][-3:] == ["Apollo 2", "Apollo 3", "Apollo 4"], "sorting on the column counts the proposals", str([r[1] for r in w.Datasource.Rows]))
        w.OnPopupTidyUpColumns(None)
        R.Check(Shown(w, two) == ("FAPA 26", True), "Tidy Up Columns keeps the column")

        Upload(w)
        R.Check("Mailing" not in Page() and "FAPA" not in Page() and "Apollo 2" in Page(), "uploaded with nothing accepted: no proposal, and no Mailing column, is published")
        R.Check(Shown(w, two) == ("FAPA 26", True) and not w.NeedsSaving() and all(len(r.Cells) == len(Headers(w)) for r in w.Datasource.Rows), "and they're still shown in FE")

        icol=w.Datasource.ColHeaderIndex("mailing")     # (Tidy Up Columns removed some others)
        w.wxGrid.ClearSelection()
        R.Check(RightClick(w, w.Datasource.Rows.index(two), icol) and not RightClick(w, w.Datasource.Rows.index(five), icol) and not RightClick(w, w.Datasource.Rows.index(two), 1),
                "Accept Proposed Mailing Info is offered on an orange cell only")
        w.wxGrid.SelectBlock(w.Datasource.Rows.index(two), icol, w.Datasource.Rows.index(three), icol)
        R.Check(RightClick(w, w.Datasource.Rows.index(two), icol), "...or on a selection with orange cells in it")
        w.OnPopupAcceptMailings(None)
        R.Check((InCell(w, two), InCell(w, three), InCell(w, four)) == ("FAPA 26", "FAPA 27", "") and Shown(w, two) == ("FAPA 26", False) and Shown(w, four) == ("FAPA 28", True) and w.NeedsSaving(),
                "accepting puts the selected ones, and only those, into the page")
        w.wxGrid.ClearSelection()
        w.wxGrid.SelectRow(w.Datasource.Rows.index(four))
        R.Check(RightClick(w, w.Datasource.Rows.index(four), -1), "it's offered for whole rows, right-clicked on the row number")
        Upload(w)
        R.Check(">FAPA 26</a>" in Page() and ">FAPA 27</a>" in Page() and "FAPA 28" not in Page(), "uploaded: the accepted ones are published, and the other isn't")
        w.Destroy()

        w=OpenPage("Apollo")
        two, three, four=(Row(w, f"Apollo {i}") for i in (2, 3, 4))
        icol=w.Datasource.ColHeaderIndex("mailing")
        R.Check(Shown(w, two) == ("FAPA 26", False) and Shown(w, four) == ("FAPA 28", True), "opened again: only the empty cell has a proposal")
        Edit(w, two, icol, "OMPA 99")
        w.ProposeMailings()
        R.Check(InCell(w, two) == "OMPA 99" and two.ProposedMailing == "", "a cell with something in it is never touched")
        Edit(w, four, icol, "FAPA 28A")
        R.Check(InCell(w, four) == "FAPA 28A" and Shown(w, four) == ("FAPA 28A", False), "typing over a proposal replaces it")
        w.Destroy()

        w=OpenPage("Apollo")
        four=Row(w, "Apollo 4")
        icol=w.Datasource.ColHeaderIndex("mailing")
        w.wxGrid.ClearSelection()
        w.wxGrid.SelectBlock(w.Datasource.Rows.index(four), icol, w.Datasource.Rows.index(four), icol)
        w.OnPopupEraseSelection(None)
        w.ProposeMailings()
        R.Check(Shown(w, four) == ("", False) and not w.NeedsSaving(), "erasing a proposal rejects it, for as long as the page is open")
        irow, icol=w.Datasource.NumRows-1, w.Datasource.NumCols-1
        w.Datasource.Rows[irow][icol]="Something"
        w._dataGrid.RefreshWxGridFromDatasource()
        w.wxGrid.ClearSelection()
        w.wxGrid.SelectBlock(irow, icol, irow, icol)
        w.OnPopupEraseSelection(None)
        R.Check(w.Datasource.Rows[irow][icol] == "" and w.wxGrid.GetCellValue(irow, icol) == "", "Erase Selection works in the page's last row and column (shared WxDataGrid)")

        # A new issue, by drag-and-drop and by Add New Issues
        pdf=Pdf("Apollo 40 Hensley 1946-06.pdf")
        w._OnFilesDropped(0, 100000, [pdf])
        new=w.Datasource.Rows[-1]
        R.Check(new[0] == "Apollo 40 Hensley 1946-06.pdf" and Shown(w, new) == ("FAPA 36", True), "a new issue gets a proposal", f"{new.Cells} {Shown(w, new)}")
        Edit(w, new, w.Datasource.ColHeaderIndex("whole"), "41")
        R.Check(Shown(w, new) == ("", False), "which goes away if its number is changed to one that isn't listed", str(Shown(w, new)))
        w.Destroy()

        UseListings(["no such file.csv"])
        Dialogs.Clear()
        Dialogs.Answer=wx.ID_NO         # Continue without
        w=OpenPage("Apollo")
        w.Destroy()
        w=OpenPage("Apollo")
        R.Check(len(Dialogs.Questions) == 1 and "no such file.csv" in Dialogs.Questions[0], "a missing list is reported, once, if the user continues without it", str(Dialogs.Questions))
        w.Destroy()

        # Retry: first with nothing corrected, then with the settings file corrected but not the file it names, then with that too
        settingsFile=os.path.join(TMP, "retry settings.txt")
        late=os.path.join(TMP, "late.csv")
        def Correct(path: str) -> None:
            open(settingsFile, "w").write('ID=other\n{"APA listings": ["'+path.replace("\\", "/")+'"]}\n')
        Correct("no such file.csv")
        steps=[lambda: None, lambda: Correct(late), lambda: ApaCsv("late.csv", [("APOLLO 5", "Joe Hensley", "FAPA", "29", "")])]
        def Retry(self) -> int:
            if not steps:
                return wx.ID_NO
            steps.pop(0)()
            return wx.ID_YES
        realShowModal, realPath, realID=wx.MessageDialog.ShowModal, Settings().Dictpath, Settings().Get("ID")
        try:
            wx.MessageDialog.ShowModal=Retry
            Settings().Dictpath=settingsFile
            UseListings(["no such file.csv"])
            Dialogs.Clear()
            w=OpenPage("Apollo")
        finally:
            wx.MessageDialog.ShowModal=realShowModal
            Settings().Dictpath=realPath
        R.Check(len(Dialogs.Questions) == 3 and "late.csv" in Dialogs.Questions[2] and Shown(w, Row(w, "Apollo 5")) == ("FAPA 29", True),
                "Retry reads the settings file's list and the files again, until they're right", str(Dialogs.Questions))
        R.Check(Settings().Get("ID") == realID, "...and leaves the other settings alone")
        w.Destroy()
        FIP._apaListings, FIP._apaListingsRead=None, False
        harness.RemoveKey(Settings().Dict, "APA listings")
        Dialogs.Clear()
        w=OpenPage("Innuendo")
        R.Check(Dialogs.Messages == [] and Dialogs.Questions == [] and FIP._apaListings is None, "with no lists in the settings file nothing happens")
        w.Destroy()
    finally:
        Dialogs.Answer=wx.ID_YES
        FIP._apaListings, FIP._apaListingsRead=None, False
        harness.RemoveKey(Settings().Dict, "APA listings")


def CanonHeader(h: str) -> str:
    from HelpersPackage import CanonicizeColumnHeaders
    return CanonicizeColumnHeaders(h)


for group in (PureFunctions, PdfWork, Deltas, Uploads, NamelessFiles, Regenerate, HeaderVersions, BringEverythingUpToDate, Moves, PageWindow, MainWindow, Safeguards, TidyUps, TidyUps2, Collections, NewComputer, FtpFailures, ReplaceURL, ListRedrawFailure, SearchAndWatchdog, HeaderLayout, Tags, SelectionKeptOnce, ReconnectLostPage, WindowPlacement, DisplayPdfAndShowFip, MainWindowMenu, FilenameDecoding, AddNewIssuesPaths, FilenamePageHints, NewRowHighlight, EmptyMailingColumn, RedundantPdfColumn, MatchingApaListings, ProposedMailings):
    try:
        group()
    except Exception:
        R.Error(group.__name__)
sys.exit(R.Finish())
