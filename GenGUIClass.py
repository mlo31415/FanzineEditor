# -*- coding: utf-8 -*-

###########################################################################
## Python code generated with wxFormBuilder (version 4.2.1-0-g80c4cb6)
## http://www.wxformbuilder.org/
##
## PLEASE DO *NOT* EDIT THIS FILE!
###########################################################################

import wx
import wx.xrc
import wx.grid

###########################################################################
## Class FanzineIndexPageEditGen
###########################################################################

class FanzineIndexPageEditGen ( wx.Dialog ):

	def __init__( self, parent ):
		wx.Dialog.__init__ ( self, parent, id = wx.ID_ANY, title = wx.EmptyString, pos = wx.DefaultPosition, size = wx.Size( 1126,3509 ), style = wx.DEFAULT_DIALOG_STYLE|wx.RESIZE_BORDER )

		self.SetSizeHints( wx.DefaultSize, wx.DefaultSize )

		bSizer5 = wx.BoxSizer( wx.VERTICAL )

		self.m_toolBarTop = wx.ToolBar( self, wx.ID_ANY, wx.DefaultPosition, wx.DefaultSize, wx.TB_HORIZONTAL )
		self.bAddNewIssues = wx.Button( self.m_toolBarTop, wx.ID_ANY, u"Add New Issue(s)", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_toolBarTop.AddControl( self.bAddNewIssues )
		self.m_EditFanzineName = wx.Button( self.m_toolBarTop, wx.ID_ANY, u"Edit Fanzine Name", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_toolBarTop.AddControl( self.m_EditFanzineName )
		self.m_staticText14 = wx.StaticText( self.m_toolBarTop, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_staticText14.Wrap( -1 )

		self.m_toolBarTop.AddControl( self.m_staticText14 )
		self.bUpload = wx.Button( self.m_toolBarTop, wx.ID_ANY, u"Upload", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_toolBarTop.AddControl( self.bUpload )
		self.bClose = wx.Button( self.m_toolBarTop, wx.ID_ANY, u"Close", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_toolBarTop.AddControl( self.bClose )
		self.m_staticText22Spacer = wx.StaticText( self.m_toolBarTop, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_staticText22Spacer.Wrap( -1 )

		self.m_toolBarTop.AddControl( self.m_staticText22Spacer )
		self.m_TestMode = wx.StaticText( self.m_toolBarTop, wx.ID_ANY, u"      Test Mode: ", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_TestMode.Wrap( -1 )

		self.m_TestMode.SetFont( wx.Font( 12, wx.FONTFAMILY_ROMAN, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_BOLD, False, "Arial" ) )

		self.m_toolBarTop.AddControl( self.m_TestMode )
		self.m_toolBarTop.Realize()

		bSizer5.Add( self.m_toolBarTop, 0, wx.EXPAND, 5 )

		bSizerMain = wx.BoxSizer( wx.VERTICAL )

		bSizer7 = wx.BoxSizer( wx.VERTICAL )

		fgSizer4 = wx.FlexGridSizer( 2, 3, 0, 0 )
		fgSizer4.SetFlexibleDirection( wx.BOTH )
		fgSizer4.SetNonFlexibleGrowMode( wx.FLEX_GROWMODE_SPECIFIED )

		fgSizer11 = wx.FlexGridSizer( 2, 2, 0, 0 )
		fgSizer11.SetFlexibleDirection( wx.BOTH )
		fgSizer11.SetNonFlexibleGrowMode( wx.FLEX_GROWMODE_SPECIFIED )

		self.m_staticTextFanzineName = wx.StaticText( self, wx.ID_ANY, u"   Fanzine Name: ", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_staticTextFanzineName.Wrap( -1 )

		self.m_staticTextFanzineName.SetMinSize( wx.Size( 200,-1 ) )
		self.m_staticTextFanzineName.SetMaxSize( wx.Size( -1,50 ) )

		fgSizer11.Add( self.m_staticTextFanzineName, 0, wx.ALIGN_CENTER_VERTICAL|wx.ALIGN_RIGHT|wx.ALL|wx.FIXED_MINSIZE, 5 )

		self.tFanzineName = wx.TextCtrl( self, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, wx.Size( 400,-1 ), 0 )
		self.tFanzineName.SetToolTip( u"The name of the fanzine serires." )
		self.tFanzineName.SetMinSize( wx.Size( 300,-1 ) )

		fgSizer11.Add( self.tFanzineName, 0, wx.ALIGN_CENTER_VERTICAL|wx.ALL|wx.FIXED_MINSIZE, 0 )

		self.m_staticTextOtherNames = wx.StaticText( self, wx.ID_ANY, u"Other Names:\n(one per line)", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_staticTextOtherNames.Wrap( -1 )

		self.m_staticTextOtherNames.SetMinSize( wx.Size( 200,-1 ) )
		self.m_staticTextOtherNames.SetMaxSize( wx.Size( -1,50 ) )

		fgSizer11.Add( self.m_staticTextOtherNames, 0, wx.ALIGN_RIGHT|wx.ALL|wx.FIXED_MINSIZE, 5 )

		self.tOthernames = wx.TextCtrl( self, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, wx.Size( 400,-1 ), wx.TE_MULTILINE )
		self.tOthernames.SetToolTip( u"Other, secondary names of the fanzine" )
		self.tOthernames.SetMinSize( wx.Size( 400,60 ) )

		fgSizer11.Add( self.tOthernames, 0, wx.ALL, 5 )


		fgSizer4.Add( fgSizer11, 1, wx.EXPAND, 5 )

		fgSizer9 = wx.FlexGridSizer( 2, 2, 0, 0 )
		fgSizer9.SetFlexibleDirection( wx.BOTH )
		fgSizer9.SetNonFlexibleGrowMode( wx.FLEX_GROWMODE_SPECIFIED )

		self.m_staticTextEditors = wx.StaticText( self, wx.ID_ANY, u"          Editor(s): \n   (one per line) ", wx.Point( -1,-1 ), wx.DefaultSize, 0 )
		self.m_staticTextEditors.Wrap( -1 )

		self.m_staticTextEditors.SetMaxSize( wx.Size( -1,50 ) )

		fgSizer9.Add( self.m_staticTextEditors, 0, wx.ALIGN_RIGHT|wx.ALIGN_TOP|wx.FIXED_MINSIZE, 5 )

		self.tEditors = wx.TextCtrl( self, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, wx.DefaultSize, wx.TE_MULTILINE )
		self.tEditors.SetToolTip( u"A list of editors, one per line" )
		self.tEditors.SetMinSize( wx.Size( 200,90 ) )

		fgSizer9.Add( self.tEditors, 0, wx.ALIGN_TOP|wx.EXPAND, 5 )


		fgSizer4.Add( fgSizer9, 0, wx.EXPAND, 5 )

		bSizer6 = wx.BoxSizer( wx.VERTICAL )

		fgSizer10 = wx.FlexGridSizer( 0, 2, 0, 0 )
		fgSizer10.SetFlexibleDirection( wx.BOTH )
		fgSizer10.SetNonFlexibleGrowMode( wx.FLEX_GROWMODE_SPECIFIED )

		self.m_staticText13 = wx.StaticText( self, wx.ID_ANY, u"Fanzine Type:   ", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_staticText13.Wrap( -1 )

		fgSizer10.Add( self.m_staticText13, 0, wx.ALIGN_LEFT|wx.ALL, 5 )

		chFanzineTypeChoices = [ u"Fanzine", u"Genzine", u"Apazine", u"Perzine", u"Newszine", u"Collection", u"Related", u"Clubzine", u"Adzine", u"Reference", u"Misc." ]
		self.chFanzineType = wx.Choice( self, wx.ID_ANY, wx.DefaultPosition, wx.DefaultSize, chFanzineTypeChoices, 0 )
		self.chFanzineType.SetSelection( 0 )
		fgSizer10.Add( self.chFanzineType, 0, wx.ALIGN_CENTER_VERTICAL|wx.ALIGN_LEFT|wx.ALL, 0 )


		bSizer6.Add( fgSizer10, 1, wx.ALIGN_RIGHT, 5 )

		fgSizer16 = wx.FlexGridSizer( 0, 2, 0, 0 )
		fgSizer16.SetFlexibleDirection( wx.BOTH )
		fgSizer16.SetNonFlexibleGrowMode( wx.FLEX_GROWMODE_SPECIFIED )

		self.m_staticText1Clubname = wx.StaticText( self, wx.ID_ANY, u"Clubname:", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_staticText1Clubname.Wrap( -1 )

		fgSizer16.Add( self.m_staticText1Clubname, 0, wx.ALL, 5 )

		self.tClubname = wx.TextCtrl( self, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, wx.DefaultSize, 0 )
		self.tClubname.SetMinSize( wx.Size( 200,-1 ) )

		fgSizer16.Add( self.tClubname, 0, wx.ALIGN_CENTER_VERTICAL|wx.ALL|wx.ALIGN_RIGHT, 5 )


		bSizer6.Add( fgSizer16, 1, wx.ALIGN_RIGHT, 5 )

		fgSizer17 = wx.FlexGridSizer( 0, 2, 0, 0 )
		fgSizer17.SetFlexibleDirection( wx.BOTH )
		fgSizer17.SetNonFlexibleGrowMode( wx.FLEX_GROWMODE_SPECIFIED )

		self.m_staticText6 = wx.StaticText( self, wx.ID_ANY, u"Dates:", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_staticText6.Wrap( -1 )

		self.m_staticText6.SetMinSize( wx.Size( 200,-1 ) )
		self.m_staticText6.SetMaxSize( wx.Size( -1,50 ) )

		fgSizer17.Add( self.m_staticText6, 0, wx.ALIGN_CENTER_VERTICAL|wx.ALIGN_RIGHT|wx.ALL|wx.FIXED_MINSIZE, 5 )

		self.tDates = wx.TextCtrl( self, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, wx.DefaultSize, 0 )
		self.tDates.SetToolTip( u"The date range for this fanzine, years only. E.g., 1965-1974" )
		self.tDates.SetMinSize( wx.Size( 150,-1 ) )

		fgSizer17.Add( self.tDates, 0, wx.ALIGN_CENTER_VERTICAL|wx.ALIGN_RIGHT, 0 )


		bSizer6.Add( fgSizer17, 1, wx.ALIGN_RIGHT, 5 )


		fgSizer4.Add( bSizer6, 1, 0, 5 )


		bSizer7.Add( fgSizer4, 0, wx.EXPAND, 5 )

		fgSizer6 = wx.FlexGridSizer( 1, 9, 0, 0 )
		fgSizer6.SetFlexibleDirection( wx.BOTH )
		fgSizer6.SetNonFlexibleGrowMode( wx.FLEX_GROWMODE_SPECIFIED )

		self.m_staticText38 = wx.StaticText( self, wx.ID_ANY, u"Server Directory:", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_staticText38.Wrap( -1 )

		fgSizer6.Add( self.m_staticText38, 0, wx.ALIGN_RIGHT|wx.ALL|wx.ALIGN_CENTER_VERTICAL, 5 )

		self.tServerDirectory = wx.TextCtrl( self, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, wx.DefaultSize, 0 )
		self.tServerDirectory.SetMinSize( wx.Size( 300,-1 ) )

		fgSizer6.Add( self.tServerDirectory, 0, wx.ALL|wx.ALIGN_CENTER_VERTICAL, 5 )

		self.m_bpButton1 = wx.BitmapButton( self, wx.ID_ANY, wx.NullBitmap, wx.DefaultPosition, wx.Size( 25,25 ), wx.BU_AUTODRAW|0 )
		self.m_bpButton1.SetForegroundColour( wx.SystemSettings.GetColour( wx.SYS_COLOUR_ACTIVECAPTION ) )
		self.m_bpButton1.SetBackgroundColour( wx.SystemSettings.GetColour( wx.SYS_COLOUR_ACTIVECAPTION ) )
		self.m_bpButton1.SetToolTip( u"Copy the server directory to the clipboard." )

		fgSizer6.Add( self.m_bpButton1, 0, wx.ALIGN_CENTER|wx.ALL|wx.ALIGN_CENTER_VERTICAL, 5 )


		fgSizer6.Add( ( 20, 0), 1, wx.EXPAND, 5 )

		self.m_staticText39 = wx.StaticText( self, wx.ID_ANY, u"Local Directory:", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_staticText39.Wrap( -1 )

		fgSizer6.Add( self.m_staticText39, 0, wx.ALIGN_RIGHT|wx.ALL|wx.ALIGN_CENTER_VERTICAL, 5 )

		self.tLocalDirectory = wx.TextCtrl( self, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, wx.DefaultSize, 0 )
		self.tLocalDirectory.SetMinSize( wx.Size( 300,-1 ) )

		fgSizer6.Add( self.tLocalDirectory, 0, wx.ALIGN_CENTER_VERTICAL|wx.ALIGN_LEFT, 5 )

		rbOrderingChoices = [ u"Normal", u"Collection", u"Other" ]
		self.rbOrdering = wx.RadioBox( self, wx.ID_ANY, u"Ordering", wx.DefaultPosition, wx.DefaultSize, rbOrderingChoices, 1, wx.RA_SPECIFY_ROWS )
		self.rbOrdering.SetSelection( 0 )
		fgSizer6.Add( self.rbOrdering, 0, wx.ALL|wx.ALIGN_CENTER_VERTICAL, 5 )

		bSizer71 = wx.BoxSizer( wx.HORIZONTAL )


		bSizer71.Add( ( 30, 0), 0, 0, 5 )

		self.m_staticText15 = wx.StaticText( self, wx.ID_ANY, u"Fanzine Significance:", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_staticText15.Wrap( -1 )

		bSizer71.Add( self.m_staticText15, 0, wx.ALL|wx.ALIGN_CENTER_VERTICAL, 5 )

		chSignificanceChoices = [ u"Focal Point", u"Important", u"Unclassified", u"Minor", u"Crudzine" ]
		self.chSignificance = wx.Choice( self, wx.ID_ANY, wx.DefaultPosition, wx.DefaultSize, chSignificanceChoices, 0 )
		self.chSignificance.SetSelection( 2 )
		bSizer71.Add( self.chSignificance, 0, wx.ALL, 5 )


		fgSizer6.Add( bSizer71, 0, 0, 5 )


		bSizer7.Add( fgSizer6, 0, 0, 5 )

		fgSizer15 = wx.FlexGridSizer( 0, 3, 0, 0 )
		fgSizer15.SetFlexibleDirection( wx.BOTH )
		fgSizer15.SetNonFlexibleGrowMode( wx.FLEX_GROWMODE_SPECIFIED )

		self.cbComplete = wx.CheckBox( self, wx.ID_ANY, u"Complete", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.cbComplete.SetToolTip( u"Do we want to treat the issues in this page as independent fanzines rather than issues of this page?" )

		fgSizer15.Add( self.cbComplete, 0, wx.ALL, 5 )


		bSizer7.Add( fgSizer15, 1, wx.EXPAND, 5 )


		bSizerMain.Add( bSizer7, 0, wx.EXPAND, 5 )

		fgSizerComments = wx.FlexGridSizer( 4, 2, 0, 0 )
		fgSizerComments.AddGrowableCol( 1 )
		fgSizerComments.AddGrowableRow( 1 )
		fgSizerComments.SetFlexibleDirection( wx.BOTH )
		fgSizerComments.SetNonFlexibleGrowMode( wx.FLEX_GROWMODE_SPECIFIED )

		self.m_staticText2 = wx.StaticText( self, wx.ID_ANY, u"Top Comments: ", wx.Point( -1,-1 ), wx.DefaultSize, 0 )
		self.m_staticText2.Wrap( -1 )

		fgSizerComments.Add( self.m_staticText2, 1, wx.ALIGN_RIGHT|wx.ALL, 5 )

		self.tTopComments = wx.TextCtrl( self, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, wx.DefaultSize, wx.TE_MULTILINE )
		self.tTopComments.SetToolTip( u"Other top blather for the fanzine series page." )
		self.tTopComments.SetMinSize( wx.Size( -1,66 ) )

		fgSizerComments.Add( self.tTopComments, 1, wx.ALL|wx.EXPAND, 5 )

		self.m_staticText21 = wx.StaticText( self, wx.ID_ANY, u"Locale Info:", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_staticText21.Wrap( -1 )

		fgSizerComments.Add( self.m_staticText21, 0, wx.ALIGN_RIGHT|wx.ALL, 5 )

		self.tLocaleText = wx.TextCtrl( self, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, wx.DefaultSize, wx.TE_MULTILINE )
		self.tLocaleText.SetToolTip( u"The location for this fanzine: Country, Country: City, State: City" )
		self.tLocaleText.SetMinSize( wx.Size( -1,30 ) )
		self.tLocaleText.SetMaxSize( wx.Size( -1,30 ) )

		fgSizerComments.Add( self.tLocaleText, 0, wx.ALL|wx.EXPAND, 5 )

		self.m_staticTextTags = wx.StaticText( self, wx.ID_ANY, u"Tags:", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_staticTextTags.Wrap( -1 )

		fgSizerComments.Add( self.m_staticTextTags, 0, wx.ALIGN_RIGHT|wx.ALL, 5 )

		bSizerTags = wx.BoxSizer( wx.HORIZONTAL )

		self.stTags = wx.StaticText( self, wx.ID_ANY, u"(none)", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.stTags.Wrap( -1 )

		self.stTags.SetToolTip( u"This page's tags, as a comma-separated list" )

		bSizerTags.Add( self.stTags, 0, wx.ALIGN_CENTER_VERTICAL|wx.ALL, 5 )

		self.bEditTags = wx.Button( self, wx.ID_ANY, u"Edit", wx.DefaultPosition, wx.DefaultSize, 0 )
		bSizerTags.Add( self.bEditTags, 0, wx.ALL, 5 )


		fgSizerComments.Add( bSizerTags, 0, wx.EXPAND, 5 )

		self.m_staticText9 = wx.StaticText( self, wx.ID_ANY, u"Credits: ", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_staticText9.Wrap( -1 )

		fgSizerComments.Add( self.m_staticText9, 0, wx.ALIGN_RIGHT|wx.ALL, 5 )

		self.tCredits = wx.TextCtrl( self, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, wx.DefaultSize, wx.TE_MULTILINE )
		self.tCredits.SetToolTip( u"A free-form list of people who have contributed scans to this fanzine series." )
		self.tCredits.SetMinSize( wx.Size( -1,30 ) )
		self.tCredits.SetMaxSize( wx.Size( -1,30 ) )

		fgSizerComments.Add( self.tCredits, 0, wx.ALL|wx.EXPAND, 5 )


		bSizerMain.Add( fgSizerComments, 0, wx.ALL|wx.EXPAND, 5 )

		theIssueGrid = wx.BoxSizer( wx.VERTICAL )

		self.wxGrid = wx.grid.Grid( self, wx.ID_ANY, wx.DefaultPosition, wx.DefaultSize, 0 )

		# Grid
		self.wxGrid.CreateGrid( 150, 15 )
		self.wxGrid.EnableEditing( True )
		self.wxGrid.EnableGridLines( True )
		self.wxGrid.EnableDragGridSize( False )
		self.wxGrid.SetMargins( 0, 0 )

		# Columns
		self.wxGrid.AutoSizeColumns()
		self.wxGrid.EnableDragColMove( True )
		self.wxGrid.EnableDragColSize( False )
		self.wxGrid.SetColLabelSize( 30 )
		self.wxGrid.SetColLabelAlignment( wx.ALIGN_CENTER, wx.ALIGN_CENTER )

		# Rows
		self.wxGrid.AutoSizeRows()
		self.wxGrid.EnableDragRowSize( True )
		self.wxGrid.SetRowLabelSize( 80 )
		self.wxGrid.SetRowLabelAlignment( wx.ALIGN_CENTER, wx.ALIGN_CENTER )

		# Label Appearance

		# Cell Defaults
		self.wxGrid.SetDefaultCellAlignment( wx.ALIGN_LEFT, wx.ALIGN_TOP )
		theIssueGrid.Add( self.wxGrid, 1, wx.ALL|wx.EXPAND, 5 )


		bSizerMain.Add( theIssueGrid, 1, wx.EXPAND, 5 )


		bSizer5.Add( bSizerMain, 0, wx.EXPAND, 5 )


		self.SetSizer( bSizer5 )
		self.Layout()
		self.m_GridPopup = wx.Menu()
		self.m_menuItemPopupCopy = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Copy", wx.EmptyString, wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupCopy )

		self.m_menuItemPopupPaste = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Paste", wx.EmptyString, wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupPaste )

		self.m_menuItemPopupInsertText = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Insert a Text Line", u"Insert a new text line at the selected location.", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupInsertText )

		self.m_menuItemInsertLinkLine = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Insert a Link line", u"Insert a link at the selected row.", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemInsertLinkLine )

		self.m_menuItemPopupInsertRow = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Insert a Row", wx.EmptyString, wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupInsertRow )

		self.m_menuItemPopupInsertColRight = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Insert Column to Right", wx.EmptyString, wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupInsertColRight )

		self.m_menuItemPopupInsertColLeft = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Insert Column to Left", wx.EmptyString, wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupInsertColLeft )

		self.m_menuItemPopupDelCol = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Delete Column", wx.EmptyString, wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupDelCol )

		self.m_menuItemClearAllLinks = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Clear All Links", u"Remove hyperlinks from selected row.", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemClearAllLinks )

		self.m_menuItemPopupEraseSelection = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Erase Selection", u"Erase (but do not delete) the selected cells.", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupEraseSelection )

		self.m_menuItemPopupDelRow = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Delete Row(s)", wx.EmptyString, wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupDelRow )

		self.m_menuItemPopupRenameCol = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Rename Column", wx.EmptyString, wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupRenameCol )

		self.m_GridPopup.AppendSeparator()

		self.m_menuItemPopupSortOnCol = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Sort on Selected Column", wx.EmptyString, wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupSortOnCol )

		self.m_menuItemPopupExtractScanner = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Extract Scanner", u"If ther Notes column contains information on who did the scanning, extract that information and add it to a Scanned By column, creating it if needed.", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupExtractScanner )

		self.m_menuItemPopupTidyUpColumns = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Tidy Up Columns", u"Standardize columns:\n* Extract APA mailing info and add to a Milaings column\n* If there is a PDF column, fill it in with \"PDF\" as appropriate\n* Fill in the Pages column as apporpriate\n* Standardize column names", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupTidyUpColumns )

		self.m_menuItemPopupExtractEditor = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Extract Editor", u"If ther Notes column contains information on the issue's editor, extract that information and add it to an Editors column, creating it if needed.", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupExtractEditor )

		self.m_menuItemPopupParseDate = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Parse Date into separate columns", u"Parse dates like 3/22/59 into Month+Day+Year columns, adding the columns if necessary", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupParseDate )

		self.m_menuItemPopupPropagateEditor = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Propagate Editor", u"If there is an editors column and if editors have been specific for the whole run, replace all blank cells in the editors column with the series editors.", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupPropagateEditor )

		self.m_menuItemPopupAcceptMailings = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Accept Proposed Mailing Info", u"Make the selected proposed mailings (shown in yellow) part of the page.", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupAcceptMailings )

		self.m_GridPopup.AppendSeparator()

		self.m_menuItemPopupMergeRows = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Merge Adjacent Rows", wx.EmptyString, wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupMergeRows )

		self.m_menuItemPopupReplace = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Replace w/new PDF", wx.EmptyString, wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupReplace )

		self.m_menuItemPopupReplaceURL = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Replace URL", u"Link this row to a page or file somewhere else, instead of to a PDF of its own.", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupReplaceURL )

		self.m_menuItemPopupRenamePDF = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Rename PDF on Server", wx.EmptyString, wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupRenamePDF )

		self.m_menuItemPopupRegenPDFHeader = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Regenerate PDF Header", u"Re-do the metadata and page header of the selected PDF(s) on the server, from the page as it is now.", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupRegenPDFHeader )

		self.m_menuItemPopupBringPageUpToDate = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Bring Page Up to Date", u"Re-do the metadata and page header of every PDF on this page which isn't at the current header version.", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupBringPageUpToDate )

		self.m_menuItemPopupMoveToFanzine = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Move to Different Fanzine", u"Move the selected row(s), including their files, to another fanzine's index page.", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupMoveToFanzine )

		self.m_menuItemAllowEditing = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Allow Editing", wx.EmptyString, wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemAllowEditing )

		self.m_GridPopup.AppendSeparator()

		self.m_menuItemPopupDisplayPDF = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Display PDF", u"Open this row's PDF in the default PDF viewer, downloading it from the server if needed.", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupDisplayPDF )

		self.m_menuItemPopupShowFIP = wx.MenuItem( self.m_GridPopup, wx.ID_ANY, u"Show FIP in Browser", u"Open this fanzine's index page on fanac.org in the web browser.", wx.ITEM_NORMAL )
		self.m_GridPopup.Append( self.m_menuItemPopupShowFIP )

		self.Bind( wx.EVT_RIGHT_DOWN, self.FanzineIndexPageEditGenOnContextMenu )


		self.Centre( wx.BOTH )

		# Connect Events
		self.Bind( wx.EVT_CLOSE, self.OnClose )
		self.bAddNewIssues.Bind( wx.EVT_BUTTON, self.OnAddNewIssues )
		self.m_EditFanzineName.Bind( wx.EVT_BUTTON, self.OnEditFanzineNameClicked )
		self.bUpload.Bind( wx.EVT_BUTTON, self.OnUpload )
		self.bClose.Bind( wx.EVT_BUTTON, self.OnClose )
		self.tFanzineName.Bind( wx.EVT_CHAR, self.OnFanzineNameChar )
		self.tFanzineName.Bind( wx.EVT_TEXT, self.OnFanzineNameText )
		self.tOthernames.Bind( wx.EVT_TEXT, self.OnOthernamesText )
		self.tEditors.Bind( wx.EVT_TEXT, self.OnEditorsText )
		self.chFanzineType.Bind( wx.EVT_CHOICE, self.OnFanzineTypeSelect )
		self.tClubname.Bind( wx.EVT_TEXT, self.OnClubname )
		self.tDates.Bind( wx.EVT_TEXT, self.OnDatesText )
		self.tServerDirectory.Bind( wx.EVT_CHAR, self.OnServerDirectoryChar )
		self.tServerDirectory.Bind( wx.EVT_TEXT, self.OnServerDirectoryText )
		self.m_bpButton1.Bind( wx.EVT_BUTTON, self.OnButtonClickCopyServerDir )
		self.tLocalDirectory.Bind( wx.EVT_CHAR, self.OnLocalDirectoryChar )
		self.tLocalDirectory.Bind( wx.EVT_TEXT, self.OnLocalDirectoryText )
		self.rbOrdering.Bind( wx.EVT_RADIOBOX, self.OnOrdering )
		self.chSignificance.Bind( wx.EVT_CHOICE, self.OnSignificanceSelect )
		self.cbComplete.Bind( wx.EVT_CHECKBOX, self.OnCheckComplete )
		self.tTopComments.Bind( wx.EVT_TEXT, self.OnTopCommentsText )
		self.tLocaleText.Bind( wx.EVT_TEXT, self.OnLocaleText )
		self.bEditTags.Bind( wx.EVT_BUTTON, self.OnEditTags )
		self.tCredits.Bind( wx.EVT_TEXT, self.OnCreditsText )
		self.wxGrid.Bind( wx.grid.EVT_GRID_CELL_CHANGED, self.OnGridCellChanged )
		self.wxGrid.Bind( wx.grid.EVT_GRID_CELL_LEFT_CLICK, self.OnGridCellLeftClick )
		self.wxGrid.Bind( wx.grid.EVT_GRID_CELL_LEFT_DCLICK, self.OnGridCellDoubleClick )
		self.wxGrid.Bind( wx.grid.EVT_GRID_CELL_RIGHT_CLICK, self.OnGridCellRightClick )
		self.wxGrid.Bind( wx.grid.EVT_GRID_EDITOR_SHOWN, self.OnGridEditorShown )
		self.wxGrid.Bind( wx.grid.EVT_GRID_LABEL_LEFT_CLICK, self.OnGridLabelLeftClick )
		self.wxGrid.Bind( wx.grid.EVT_GRID_LABEL_RIGHT_CLICK, self.OnGridLabelRightClick )
		self.wxGrid.Bind( wx.EVT_KEY_DOWN, self.OnKeyDown )
		self.wxGrid.Bind( wx.EVT_KEY_UP, self.OnKeyUp )
		self.wxGrid.Bind( wx.EVT_LEFT_DOWN, self.OnGridCellLeftDown )
		self.Bind( wx.EVT_MENU, self.OnPopupCopy, id = self.m_menuItemPopupCopy.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupPaste, id = self.m_menuItemPopupPaste.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupInsertText, id = self.m_menuItemPopupInsertText.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupInsertLinkLine, id = self.m_menuItemInsertLinkLine.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupInsertRow, id = self.m_menuItemPopupInsertRow.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupInsertColRight, id = self.m_menuItemPopupInsertColRight.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupInsertColLeft, id = self.m_menuItemPopupInsertColLeft.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupDelCol, id = self.m_menuItemPopupDelCol.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupClearAllLinks, id = self.m_menuItemClearAllLinks.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupEraseSelection, id = self.m_menuItemPopupEraseSelection.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupDelRow, id = self.m_menuItemPopupDelRow.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupRenameCol, id = self.m_menuItemPopupRenameCol.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupSortOnSelectedColumn, id = self.m_menuItemPopupSortOnCol.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupExtractScanner, id = self.m_menuItemPopupExtractScanner.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupTidyUpColumns, id = self.m_menuItemPopupTidyUpColumns.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupExtractEditor, id = self.m_menuItemPopupExtractEditor.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupParseDates, id = self.m_menuItemPopupParseDate.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupPropagateEditor, id = self.m_menuItemPopupPropagateEditor.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupAcceptMailings, id = self.m_menuItemPopupAcceptMailings.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupMergeRows, id = self.m_menuItemPopupMergeRows.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupReplace, id = self.m_menuItemPopupReplace.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupReplaceURL, id = self.m_menuItemPopupReplaceURL.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupRenamePDF, id = self.m_menuItemPopupRenamePDF.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupRegeneratePDFHeader, id = self.m_menuItemPopupRegenPDFHeader.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupBringPageUpToDate, id = self.m_menuItemPopupBringPageUpToDate.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupMoveToFanzine, id = self.m_menuItemPopupMoveToFanzine.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupAllowEditing, id = self.m_menuItemAllowEditing.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupDisplayPDF, id = self.m_menuItemPopupDisplayPDF.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupShowFIPInBrowser, id = self.m_menuItemPopupShowFIP.GetId() )

	def __del__( self ):
		pass


	# Virtual event handlers, override them in your derived class
	def OnClose( self, event ):
		event.Skip()

	def OnAddNewIssues( self, event ):
		event.Skip()

	def OnEditFanzineNameClicked( self, event ):
		event.Skip()

	def OnUpload( self, event ):
		event.Skip()


	def OnFanzineNameChar( self, event ):
		event.Skip()

	def OnFanzineNameText( self, event ):
		event.Skip()

	def OnOthernamesText( self, event ):
		event.Skip()

	def OnEditorsText( self, event ):
		event.Skip()

	def OnFanzineTypeSelect( self, event ):
		event.Skip()

	def OnClubname( self, event ):
		event.Skip()

	def OnDatesText( self, event ):
		event.Skip()

	def OnServerDirectoryChar( self, event ):
		event.Skip()

	def OnServerDirectoryText( self, event ):
		event.Skip()

	def OnButtonClickCopyServerDir( self, event ):
		event.Skip()

	def OnLocalDirectoryChar( self, event ):
		event.Skip()

	def OnLocalDirectoryText( self, event ):
		event.Skip()

	def OnOrdering( self, event ):
		event.Skip()

	def OnSignificanceSelect( self, event ):
		event.Skip()

	def OnCheckComplete( self, event ):
		event.Skip()

	def OnTopCommentsText( self, event ):
		event.Skip()

	def OnLocaleText( self, event ):
		event.Skip()

	def OnEditTags( self, event ):
		event.Skip()

	def OnCreditsText( self, event ):
		event.Skip()

	def OnGridCellChanged( self, event ):
		event.Skip()

	def OnGridCellLeftClick( self, event ):
		event.Skip()

	def OnGridCellDoubleClick( self, event ):
		event.Skip()

	def OnGridCellRightClick( self, event ):
		event.Skip()

	def OnGridEditorShown( self, event ):
		event.Skip()

	def OnGridLabelLeftClick( self, event ):
		event.Skip()

	def OnGridLabelRightClick( self, event ):
		event.Skip()

	def OnKeyDown( self, event ):
		event.Skip()

	def OnKeyUp( self, event ):
		event.Skip()

	def OnGridCellLeftDown( self, event ):
		event.Skip()

	def OnPopupCopy( self, event ):
		event.Skip()

	def OnPopupPaste( self, event ):
		event.Skip()

	def OnPopupInsertText( self, event ):
		event.Skip()

	def OnPopupInsertLinkLine( self, event ):
		event.Skip()

	def OnPopupInsertRow( self, event ):
		event.Skip()

	def OnPopupInsertColRight( self, event ):
		event.Skip()

	def OnPopupInsertColLeft( self, event ):
		event.Skip()

	def OnPopupDelCol( self, event ):
		event.Skip()

	def OnPopupClearAllLinks( self, event ):
		event.Skip()

	def OnPopupEraseSelection( self, event ):
		event.Skip()

	def OnPopupDelRow( self, event ):
		event.Skip()

	def OnPopupRenameCol( self, event ):
		event.Skip()

	def OnPopupSortOnSelectedColumn( self, event ):
		event.Skip()

	def OnPopupExtractScanner( self, event ):
		event.Skip()

	def OnPopupTidyUpColumns( self, event ):
		event.Skip()

	def OnPopupExtractEditor( self, event ):
		event.Skip()

	def OnPopupParseDates( self, event ):
		event.Skip()

	def OnPopupPropagateEditor( self, event ):
		event.Skip()

	def OnPopupAcceptMailings( self, event ):
		event.Skip()

	def OnPopupMergeRows( self, event ):
		event.Skip()

	def OnPopupReplace( self, event ):
		event.Skip()

	def OnPopupReplaceURL( self, event ):
		event.Skip()

	def OnPopupRenamePDF( self, event ):
		event.Skip()

	def OnPopupRegeneratePDFHeader( self, event ):
		event.Skip()

	def OnPopupBringPageUpToDate( self, event ):
		event.Skip()

	def OnPopupMoveToFanzine( self, event ):
		event.Skip()

	def OnPopupAllowEditing( self, event ):
		event.Skip()

	def OnPopupDisplayPDF( self, event ):
		event.Skip()

	def OnPopupShowFIPInBrowser( self, event ):
		event.Skip()

	def FanzineIndexPageEditGenOnContextMenu( self, event ):
		self.PopupMenu( self.m_GridPopup, event.GetPosition() )


###########################################################################
## Class FanzinesGridGen
###########################################################################

class FanzinesGridGen ( wx.Frame ):

	def __init__( self, parent ):
		wx.Frame.__init__ ( self, parent, id = wx.ID_ANY, title = u"Fanzines Editor", pos = wx.DefaultPosition, size = wx.Size( 1037,502 ), style = wx.DEFAULT_FRAME_STYLE|wx.RESIZE_BORDER|wx.TAB_TRAVERSAL )

		self.SetSizeHints( wx.DefaultSize, wx.DefaultSize )

		bSizer3 = wx.BoxSizer( wx.VERTICAL )

		fgSizer7 = wx.FlexGridSizer( 6, 1, 0, 0 )
		fgSizer7.SetFlexibleDirection( wx.BOTH )
		fgSizer7.SetNonFlexibleGrowMode( wx.FLEX_GROWMODE_SPECIFIED )


		fgSizer7.Add( ( 0, 12), 1, wx.EXPAND, 5 )

		fgSizer71 = wx.FlexGridSizer( 0, 5, 0, 0 )
		fgSizer71.SetFlexibleDirection( wx.BOTH )
		fgSizer71.SetNonFlexibleGrowMode( wx.FLEX_GROWMODE_SPECIFIED )

		self.m_staticText12 = wx.StaticText( self, wx.ID_ANY, u"    Search: ", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_staticText12.Wrap( -1 )

		self.m_staticText12.SetFont( wx.Font( 14, wx.FONTFAMILY_SWISS, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_BOLD, False, "Arial" ) )

		fgSizer71.Add( self.m_staticText12, 0, wx.ALIGN_CENTER_VERTICAL|wx.ALL, 5 )

		self.tSearch = wx.TextCtrl( self, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, wx.DefaultSize, 0 )
		self.tSearch.SetFont( wx.Font( 14, wx.FONTFAMILY_DEFAULT, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_BOLD, False, wx.EmptyString ) )
		self.tSearch.SetMinSize( wx.Size( 170,30 ) )

		fgSizer71.Add( self.tSearch, 0, wx.ALIGN_CENTER_VERTICAL|wx.ALL, 5 )

		self.bClearSearch = wx.Button( self, wx.ID_ANY, u"X", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.bClearSearch.SetFont( wx.Font( wx.NORMAL_FONT.GetPointSize(), wx.FONTFAMILY_DEFAULT, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_BOLD, False, wx.EmptyString ) )
		self.bClearSearch.SetBackgroundColour( wx.SystemSettings.GetColour( wx.SYS_COLOUR_WINDOW ) )
		self.bClearSearch.SetMaxSize( wx.Size( 20,20 ) )

		fgSizer71.Add( self.bClearSearch, 0, wx.ALIGN_CENTER_VERTICAL|wx.ALL, 5 )

		self.m_TestMode = wx.StaticText( self, wx.ID_ANY, u"Test Mode: ", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.m_TestMode.Wrap( -1 )

		self.m_TestMode.SetFont( wx.Font( 12, wx.FONTFAMILY_DEFAULT, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_BOLD, False, "Arial" ) )

		fgSizer71.Add( self.m_TestMode, 0, wx.ALIGN_CENTER_VERTICAL|wx.ALL, 5 )


		fgSizer7.Add( fgSizer71, 0, wx.EXPAND, 5 )


		fgSizer7.Add( ( 0, 12), 1, wx.EXPAND, 5 )

		fgSizer8 = wx.FlexGridSizer( 0, 5, 0, 0 )
		fgSizer8.SetFlexibleDirection( wx.BOTH )
		fgSizer8.SetNonFlexibleGrowMode( wx.FLEX_GROWMODE_SPECIFIED )

		self.bExit = wx.Button( self, wx.ID_ANY, u"Exit", wx.DefaultPosition, wx.DefaultSize, 0 )
		fgSizer8.Add( self.bExit, 0, wx.ALL, 5 )

		self.bUpload = wx.Button( self, wx.ID_ANY, u"Upload", wx.DefaultPosition, wx.DefaultSize, 0 )
		fgSizer8.Add( self.bUpload, 0, wx.ALL, 5 )

		self.bAddNewFanzine = wx.Button( self, wx.ID_ANY, u"Add New Fanzine", wx.DefaultPosition, wx.DefaultSize, 0 )
		fgSizer8.Add( self.bAddNewFanzine, 0, wx.ALL, 5 )

		self.bDeleteFanzine = wx.Button( self, wx.ID_ANY, u"Delete Fanzine", wx.DefaultPosition, wx.DefaultSize, 0 )
		fgSizer8.Add( self.bDeleteFanzine, 0, wx.ALL, 5 )

		self.bBringUpToDate = wx.Button( self, wx.ID_ANY, u"Bring Up to Date", wx.DefaultPosition, wx.DefaultSize, 0 )
		self.bBringUpToDate.SetToolTip( u"Bring every fanzine's page and PDFs up to date with the current page format and PDF header. Asks first; can be paused or stopped." )

		fgSizer8.Add( self.bBringUpToDate, 0, wx.ALL, 5 )


		fgSizer7.Add( fgSizer8, 1, wx.EXPAND, 5 )

		sbSizer5 = wx.StaticBoxSizer( wx.StaticBox( self, wx.ID_ANY, u"Classic Fanzines line information:" ), wx.VERTICAL )

		self.CFLText = wx.StaticText( sbSizer5.GetStaticBox(), wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, wx.DefaultSize, 0 )
		self.CFLText.Wrap( -1 )

		self.CFLText.SetBackgroundColour( wx.Colour( 255, 255, 255 ) )
		self.CFLText.SetMinSize( wx.Size( 900,60 ) )

		sbSizer5.Add( self.CFLText, 0, wx.ALL, 5 )


		fgSizer7.Add( sbSizer5, 1, wx.EXPAND, 5 )


		bSizer3.Add( fgSizer7, 0, wx.EXPAND, 5 )

		self.wxGrid = wx.grid.Grid( self, wx.ID_ANY, wx.DefaultPosition, wx.DefaultSize, 0 )

		# Grid
		self.wxGrid.CreateGrid( 10, 5 )
		self.wxGrid.EnableEditing( False )
		self.wxGrid.EnableGridLines( True )
		self.wxGrid.EnableDragGridSize( False )
		self.wxGrid.SetMargins( 0, 0 )

		# Columns
		self.wxGrid.EnableDragColMove( False )
		self.wxGrid.EnableDragColSize( True )
		self.wxGrid.SetColLabelAlignment( wx.ALIGN_CENTER, wx.ALIGN_CENTER )

		# Rows
		self.wxGrid.EnableDragRowSize( True )
		self.wxGrid.SetRowLabelAlignment( wx.ALIGN_CENTER, wx.ALIGN_CENTER )

		# Label Appearance

		# Cell Defaults
		self.wxGrid.SetDefaultCellAlignment( wx.ALIGN_LEFT, wx.ALIGN_TOP )
		bSizer3.Add( self.wxGrid, 0, wx.ALL, 5 )


		self.SetSizer( bSizer3 )
		self.Layout()
		self.m_FanzinesPopup = wx.Menu()
		self.m_menuItemFanzineOpen = wx.MenuItem( self.m_FanzinesPopup, wx.ID_ANY, u"Open", u"Open this fanzine's index page for editing.", wx.ITEM_NORMAL )
		self.m_FanzinesPopup.Append( self.m_menuItemFanzineOpen )

		self.m_menuItemFanzineDelete = wx.MenuItem( self.m_FanzinesPopup, wx.ID_ANY, u"Delete Fanzine", u"Take this fanzine off the list of fanzines.", wx.ITEM_NORMAL )
		self.m_FanzinesPopup.Append( self.m_menuItemFanzineDelete )

		self.m_menuItemFanzineBringUpToDate = wx.MenuItem( self.m_FanzinesPopup, wx.ID_ANY, u"Bring Up to Date", u"Bring this fanzine's PDFs and index page up to date.", wx.ITEM_NORMAL )
		self.m_FanzinesPopup.Append( self.m_menuItemFanzineBringUpToDate )

		self.Bind( wx.EVT_RIGHT_DOWN, self.FanzinesGridGenOnContextMenu )


		self.Centre( wx.BOTH )

		# Connect Events
		self.Bind( wx.EVT_CLOSE, self.OnClosePressed )
		self.tSearch.Bind( wx.EVT_CHAR, self.OnSearchTextChar )
		self.tSearch.Bind( wx.EVT_TEXT, self.OnSearchText )
		self.bClearSearch.Bind( wx.EVT_BUTTON, self.OnClearSearch )
		self.bExit.Bind( wx.EVT_BUTTON, self.OnExitPressed )
		self.bUpload.Bind( wx.EVT_BUTTON, self.OnUploadPressed )
		self.bAddNewFanzine.Bind( wx.EVT_BUTTON, self.OnAddNewFanzine )
		self.bDeleteFanzine.Bind( wx.EVT_BUTTON, self.OnDeleteFanzineClicked )
		self.bBringUpToDate.Bind( wx.EVT_BUTTON, self.OnBringUpToDateClicked )
		self.wxGrid.Bind( wx.grid.EVT_GRID_CELL_LEFT_CLICK, self.OnGridCellLeftClick )
		self.wxGrid.Bind( wx.grid.EVT_GRID_CELL_LEFT_DCLICK, self.OnGridCellDoubleClick )
		self.wxGrid.Bind( wx.grid.EVT_GRID_CELL_RIGHT_CLICK, self.OnGridCellRightClick )
		self.Bind( wx.EVT_MENU, self.OnPopupOpenFanzine, id = self.m_menuItemFanzineOpen.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupDeleteFanzine, id = self.m_menuItemFanzineDelete.GetId() )
		self.Bind( wx.EVT_MENU, self.OnPopupBringFanzineUpToDate, id = self.m_menuItemFanzineBringUpToDate.GetId() )

	def __del__( self ):
		pass


	# Virtual event handlers, override them in your derived class
	def OnClosePressed( self, event ):
		event.Skip()

	def OnSearchTextChar( self, event ):
		event.Skip()

	def OnSearchText( self, event ):
		event.Skip()

	def OnClearSearch( self, event ):
		event.Skip()

	def OnExitPressed( self, event ):
		event.Skip()

	def OnUploadPressed( self, event ):
		event.Skip()

	def OnAddNewFanzine( self, event ):
		event.Skip()

	def OnDeleteFanzineClicked( self, event ):
		event.Skip()

	def OnBringUpToDateClicked( self, event ):
		event.Skip()

	def OnGridCellLeftClick( self, event ):
		event.Skip()

	def OnGridCellDoubleClick( self, event ):
		event.Skip()

	def OnGridCellRightClick( self, event ):
		event.Skip()

	def OnPopupOpenFanzine( self, event ):
		event.Skip()

	def OnPopupDeleteFanzine( self, event ):
		event.Skip()

	def OnPopupBringFanzineUpToDate( self, event ):
		event.Skip()

	def FanzinesGridGenOnContextMenu( self, event ):
		self.PopupMenu( self.m_FanzinesPopup, event.GetPosition() )


