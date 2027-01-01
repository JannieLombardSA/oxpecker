# Changelog

All notable changes to Copris are recorded in this file. The app was called Oxpecker up to version 1.7.0. Versions are available for Linux and Windows from 1.3.0 onwards. The installer for Windows can follow later than the package for Linux.

## 1.19.0

### In short

- The app says what is sent, and to whom, at the place where it happens and before it happens. *Settings*, *Privacy* has the whole list in plain words.
- Copris only looks for new versions if you agree to it. It asks this once, on the first page.
- A small menu beside the paper shows which language model is used, and lets you choose another one on your computer.
- The app shows whether the language model runs on the graphics card, and says so if the computer must be restarted after an update of its driver.
- The columns in *My data* have clear headings and borders.

### Added

- The page *Privacy*: what the app keeps on this computer and why, everything that can leave it, the record of the use of AI, whether AI is trained with your work, and what deleting means. It is also in the menu *Help* and in the help of every page.
- *What exactly is sent?* at searching, checking a paper, fetching the language model and looking for updates.
- A menu with the language models on this computer, with a few words about each. Only the model that is used is loaded; the one before it makes room, and the memory is freed when the app closes.
- *Explain this* asks which model to use if there are more. This can be turned off.
- *Delete the record…* for the record of the use of AI. The record can be deleted but not changed, and one line says on what day it was deleted.
- *Clear cookies* for the websites that were opened inside the app.
- A question whether an old icon of Oxpecker on the desktop may be replaced.
- A note at checks that were made before version 1.18.0, because these do not show what was asked and answered.

### Changed

- The daily look for new versions is off until you agree. An earlier *no* still counts.
- An AI assistant that is connected to the app can't answer these questions for you.
- Models in Ollama that run on the computers of somebody else are not used, because the text of a paper would leave this computer.
- *Check my answer* asks once more about a point that could not be judged.
- The offer of a quicker model beside a paper is one short card. It opens in a window that explains it first.

### Fixed

- *Check my answer* said that an answer had all it needs, although one of the points had not been judged.
- The text about privacy did not name every service that receives an email address.

### For developers

- Fifteen more files have type hints, so 28 are checked for every version.

## 1.18.1

### In short

- The language model also starts on computers with a small graphics card.

### Fixed

- On Linux, the new language model did not start if it could not be placed on the graphics card as a whole. The engine of Ubuntu 26.04 stops if this model is divided between the card and the processor. Now the largest table of the model stays in the ordinary memory, so that it needs less than half of the room on the card. If the card still cannot be used, the processor takes over.
- If the graphics card gives up while an answer is being written, the question is asked once more without it.
- In *Easy reading*, the text could jump back once if someone scrolled at the moment that it got a new width.
- An explanation could show the signs of a formula, such as `$0.05$`.

## 1.18.0

### In short

- A PDF is recognised by all its DOIs and its title together. If it is not certain which paper it is, the app asks.
- Every check of a paper can be opened. It shows what was asked, where, when and what the answer was.
- Explanations and feedback appear while they are being written. A new small language model answers in seconds on most computers.
- The toolbar and the menus are only there when a document or a paper is open. Every other page has one Back button.
- A document that is missing can be taken off the list, or found again.

### Added

- Checks that open with a click. Each one lists the service that was asked, the address of the question, the time and the answer. All notices about a paper are listed in order of date, with links. The checks that found nothing stand together under *Every other check*.
- A question if a PDF could be one of several papers, with the possible papers to choose from.
- A check whether the published version of a preprint was retracted.
- *Take off list* and *Find the file…* for a document that is no longer where it was.
- A card that offers a quicker language model if there is none, or if the one in Ollama always thinks for a long time first. It is in the reader and under the exercises of the Academy.
- *Stop* while an answer is being checked.

### Changed

- The language model of the app is now Gemma 4 E2B (Apache 2.0 licence, 3.1 GB). A model that an earlier version downloaded stays in use.
- The language model no longer thinks at length before short tasks, and is placed on the graphics card as a whole if it fits. An explanation or an answer goes before a summary that is still running.
- Feedback in the Academy must quote the words of the student. Praise for words that are not in the answer does not count. An explanation leaves out sentences with numbers that are not in the text.
- The path, the menus and the toolbar were taken away from pages without an open document or paper. A click on the page that is already open in the menu at the left goes to its start.
- Your own opinion of a paper, and what you type in *Settings*, is saved while you write.
- *My data* opens faster in a large library.

### Fixed

- A PDF could be checked under the name of another article. This happened if the first DOI in it was not its own, for example if the end of another article stood on the first page.
- A retraction without a date could be cancelled by a reinstatement without a date. Now only a reinstatement with a later date does so. In doubt the app shows both, and the paper stays marked as retracted.
- Different papers with the same title, such as *Editorial*, were taken for one paper in a search and in a review.
- The app could hang when it was closed while the language model was busy.
- If several background tasks failed, only the last problem was shown.
- The self-test and the installation of the engine had no time limit.
- On Windows, the folder with the library kept its old name after an update from Oxpecker.
- On Windows, the text in *Easy reading* could jump back once if someone scrolled at the moment that it got a new width. For Linux this is repaired in 1.18.1.

### For developers

- The largest file of the program logic was divided into parts that each have one task, and thirteen files now have type hints that are checked for every version.

## 1.17.0

### In short

- The same menu and toolbar on every page, with Back, Forward, Save, Undo, Print and Delete always in the same place.
- The dark look is lighter, and scroll bars are wide and easy to see.
- An update shows its size and how far it is, and says at which step something went wrong.
- Only one copy of Copris runs at a time.

### Added

- A menu bar with *File*, *Edit*, *View*, *Go*, *Tools* and *Help*. Every command of the toolbar is also in a menu, with its key.
- One toolbar for all pages. A command that cannot be used on a page turns grey and keeps its place. In a narrow window the toolbar shows icons only.
- The path under the toolbar shows where you are, for example *Academy, The scoping review, Lesson 3*. Each part of it can be clicked.
- *Forward*, next to *Back*. Both also remember what was open in a page, such as a project, a step of a review or a document.
- *Save* works on every page, and the line under the toolbar says whether everything is saved.
- *Undo* and *Redo* for text fields, documents, papers that were taken out of the library and choices in a guided review.
- *Help* (F1) explains the page that is open and lists the keys.
- The search box *Find in the text* on the Write page.
- The size of an update, a bar that shows the progress of the download and of the installation, and *Show all changes*.

### Changed

- The dark look is much less dark. Texts in both looks have a contrast of at least 4.5 to 1, and scroll bars of at least 3 to 1.
- Release notes start with a short summary and are shown as formatted text.
- The border of a side panel follows the mouse at once. The panel and the paper beside it get their new size when the mouse is let go, so that a long paper no longer holds the border back.
- The separate *Back*, *Close* and *Save* buttons on the pages were removed, because the toolbar has them.
- What is typed in *Settings*, and your own opinion of a paper, is saved when you leave the page.

### Fixed

- Copris could be started more than once, so that two copies used the same library. A second start now shows the window that is already open. After a crash, Copris starts normally.
- On a very busy computer, letters typed in the last moment before a document was closed could be missed.
- An update that failed did not say whether the download, the password or the installation was the cause.
- Release notes were shown with the signs of their markup.

## 1.16.0

### Added

- *My data*, a page that shows everything the app keeps. *Files* shows every folder and file, what each file is and where it is on the computer. *Used by nothing* finds files that no paper or document uses, such as the PDF of a paper that was taken out of the library.
- *Database* on the same page shows every table. Rows can be searched, saved as a table, and changed within limits. A backup is made before the first change, each change can be undone, and values that the app depends on or that are a record are locked. A change in a guided review is written in its record and mentioned in its report.
- Backups of the library can be made and put back, and the database can be checked for damage.
- Documents, papers, projects and reviews can be deleted. A window first shows what will be lost and names every file. Files go to the wastebasket of the computer.

### Changed

- Documents have a fixed place too: `05_Writing`, with one folder for each document and a date and version in its name. PDFs, finished copies and earlier versions are in the same folder. Backups are in `06_Backups`.
- *Put my files in order* also moves documents of older versions, with their copies and earlier versions. It shows the new places first, and can be undone.
- Every document in the folder of the app is on the list on the Write page. *Take off list* is only offered for documents from other folders, and says that the file is kept.
- Search strings, requirements and the record of the use of AI are saved with a date and version, in `04_Exports`.

### Fixed

- Documents were saved in a separate folder *Writing*, outside the fixed folders, and their earlier versions in a folder that was not shown.
- *Take off this list* did not say that the document, its copies and its earlier versions stayed on the computer.
- Long names of files were stretched over the width of the window.

## 1.15.1

### Added

- *Open in Word or LibreOffice* offers a finished copy, in which everything can be changed. The citations and the reference list are ordinary text there. In the document itself LibreOffice does not allow changes to citations, because they are linked to their sources. *Save a copy for LibreOffice* now also makes a finished copy.

### Changed

- The cursor on the Write page is thicker and has a colour. It stays in sight while the panel at the right is used, so it is clear where a citation will come.
- A document opens with the cursor where the text begins, and not in front of the title. A citation can't be put in the title by accident.

### Fixed

- A long citation ran off the page instead of going on at the next line. The document itself was not damaged.
- When the last citation was deleted, its source stayed in the reference list.
- In the dark look the cursor on the Write page was almost white on white paper.
- *Similar text* joined passages from different places of one source, and showed the words of the first place for both. It now also waits until the latest changes are saved.

## 1.15.0

### Added

- *Similar text* on the Write page. It compares a document with the full text of every paper in the library and with what the AI in the app wrote, also if one or two words were changed. Each passage is shown with its source, and with what is missing: quotation marks, the source, or both.
- *Look online too* looks up phrases from the document in open papers through OpenAlex. It asks first, because phrases are then sent over the internet. In a trial with 38 sentences from open papers it found 30.
- The result is an indication and not proof. The app says what it cannot search.

## 1.14.0

### Added

- A record of the use of AI. The app records when its language model writes a summary, answers a question or explains words, for which paper and what was asked, and when its text is copied, put in a project or put in the notes on a paper.
- The report of a review has a part *Use of artificial intelligence* with this record, also as a table (`use-of-ai.csv`). It says so if no AI was used.
- If an assistant from outside the app, such as Claude or ChatGPT, changes a review, this is recorded and written in the report.
- The record can be saved as a table in Settings, AI assistant, for work that has no review.

### Changed

- The panel beside a paper says that the use of AI is recorded, and so does the message after a copy.

## 1.13.0

### Added

- More names for insects, sea life, plants and vegetation, so that a search for "savanna" also finds "savannah", and one for "climate change" also finds "global warming". The names are shown with the search and can be changed.
- "South Africa", "climate change", "marine protected area" and other fixed terms count as one term in a search.
- The table of the papers in a review holds the authors, the year, and the reason for every answer about the strength of a paper.
- The report of a review names the papers that could not be obtained.

### Changed

- A paper in a structured review is only finished when all seven questions about its strength have an answer. "Can't tell" is an answer too. Papers of an earlier review with open questions have to be completed.
- A search that is tested with fewer than five known papers no longer counts as well tested, and the app says so.
- *Use this search* can only be pressed while the search words are the ones that were searched for.
- In the list of papers that may be meant, it is clear which line keeps the typed words without a DOI.

### Fixed

- A search left out papers that name everything that was asked for, if the words did not stand close together. This now only happens if the words are one term, such as "plant number scale".
- Boxes for longer texts showed a scroll bar while there was room.
- Long texts beside a button were squeezed into a narrow column.
- An assistant that is allowed to use the app could not press the keys of a page, and could type in a place that is no field.

## 1.12.0

### Added

- A record of faults. If something goes wrong in the app, it stays open, says so, and writes down where it happened (Settings, About). The record holds nothing about papers and is never sent.
- Keyboard shortcuts for every page, for going back and for closing the app. They are listed in Settings, General.
- An explanation on every button of which the words do not say everything, and a name on every field for screen readers.

### Changed

- Settings are divided into five parts: General, Files, Searching, AI assistant and About.
- Every page starts at the same place at the left. Buttons, fields and lists have one height, and stand on one line.
- Menus follow the light or dark look. In dialogs the main button is always the last one.
- Projects and documents have headings, and forms are grouped in cards.
- While papers are sorted in a review, the three buttons stand above the summary, so they stay in one place.
- The choice of reference style on the Write page stands above the sources.
- In a list of papers only what can be read or downloaded has a green button.
- Headings in easy reading are smaller, and the number of places is shown when words are searched for.

### Fixed

- In a guided review, the button *Use this search* was gone after the app was closed. The search is now kept until it is used.
- The advice about known papers that a search did not find now tells apart papers on the subject and papers about something else.
- Common words such as "especially" from the question are no longer used as search words.
- *Undo* did not work after the first decision in a review.
- After a download, the checks are done again with the full text, and opened checks stay open.
- An empty reader page was drawn with large gaps.
- Species names between stars in an answer are shown in italics.
- Volume and issue numbers no longer start with a zero in the reference list.
- With full control, the permissions of an assistant are shown as ticked.

## 1.11.2

### Fixed

- Updating did not seem to work for people who had installed the app from the zip file. That installer made a second copy, and the menu kept opening it while the update went to the other one. The update now takes the place of the second copy, *Start again* opens the new version, and the installer in the zip file installs the normal package.

## 1.11.1

### Added

- Settings: a card that names whose work is in the app, and under which licence.

### Fixed

- The names and licences of all programs and letter types inside the text editor now come with the app. In 1.10.0 and 1.11.0 part of them was missing, and it was not stated that Folio had been changed.

## 1.11.0

### Added

- Write: a Requirements tab with what a journal or university asks, and how the document stands: words, abstract, title, keywords, sources, headings, spacing, letters, margins and line numbers. Every set names its source and the day on which it was read. Free writing, without requirements, stays the normal way.
- The first sets: African Journal of Range & Forage Science, African Journal of Wildlife Research (SAWMA), Koedoe, Taylor & Francis in general, University of the Free State, University of Venda (research proposal) and University of the Witwatersrand (Science).
- Requirements of your own, for example those of a supervisor. They can be saved to a file and shared.
- Set this layout: gives the document the spacing, letters, margins, line numbers and reference style that are asked.
- Species names in italics by themselves, if you switch it on. Names that the app does not know are shown to you to decide.
- A light editor for computers with little memory free. The app looks at the free memory, says why the light editor opens, and lets you choose. Tables, pictures, comments and other parts that it can't show stay in the document exactly as they are.

### Known limits

- The light editor has no pages, and needs LibreOffice to make a PDF.
- Requirements change. The page of the journal, department or supervisor always comes first.

## 1.10.0

### Added

- A new page, Write, for articles, chapters and reports. The page shows the real pages of the document, with headings, tables, pictures, footnotes, comments and tracked changes. Documents are ordinary Word files (.docx).
- Cite from the library while writing: one source or several together, with a page number, and as (Smit, 2014) or Smit (2014). The reference list follows the citations by itself, in more than 2,000 styles that can be changed at any time.
- Notes of a project can be put in the text together with their citation, and a paper can be read beside the text.
- New documents can start with the headings of a research article, a thesis chapter, a research proposal or a report.
- A table of contents can be added and updated.
- Documents are saved while you write. Earlier versions are kept, and a change made by another program is never overwritten.
- Save as PDF, exactly as the pages are on the screen. With LibreOffice installed, a copy can be saved as .odt, .doc or .rtf.
- With a second screen, the document can be shown there. The app remembers this for each screen.

### Known limits

- The page count can differ a little from that of Word and LibreOffice. It is advisable to check a document once in one of them before it is submitted; the app says so too.
- There is no spelling check yet.
- Citation styles with raised numbers use the raised signs of the letter type.

## 1.9.0

### Added

- Reading: a References button shows the sources that the paper refers to, read from the list in the PDF. This works without internet.
- References can be looked up in Crossref and OpenAlex. The app asks first, once for each paper; Settings has a tick box to do it without asking.
- Every match is marked as found, to be checked, or not found, and the printed text always stands with it. Retracted papers are marked.
- A paper from the list can be read, downloaded, saved in the library, put in a project or added to a literature review. In the report of the review it counts as found in a reference list.

### Changed

- Reading: "Hide summary" is now "Hide the panel", because the panel also holds the questions and the references.

## 1.8.1

### Fixed

- Settings: looking for updates failed with "error 403" on connections that share an internet address with other people, such as mobile networks. The app no longer uses the service of GitHub that has this limit.
- Settings: when looking for updates does not work, the page says so instead of "Looking…".
- The bar at the top and the record show the name Claude or ChatGPT instead of a technical name.

## 1.8.0

### Added

- Settings: Claude and ChatGPT can be connected to the app with one button. The connection is off until it is switched on, stays on the same computer, and can be stopped at any time from a bar at the top of the window.
- Settings: separate permissions for seeing the app, reading the library, adding notes, clicking and typing, and removing things, or full control. Without full control, the reader is asked before anything is removed. An assistant cannot change its own permissions.
- Settings: a record of everything an assistant did.
- Test library: a copy of the library in which anything can be tried. The library itself and its PDFs are not changed.
- Projects: notes that an assistant adds are marked as written by a language model.

### Changed

- The app has a new name, Copris, and a new logo.
- The folders of the app have the new name. The library, projects, settings, reading positions and PDFs are brought along at the first start. Nothing is copied or removed.
- The package for Linux is called `copris` and replaces `oxpecker`.

## 1.7.0

### Added

- Projects: a project can be divided into sections. Notes, papers and statements can be placed in a section and moved between sections, individually or, for notes, several at once. Sections are optional. When a quotation, summary or paper is saved to a project, a section can be chosen.
- Projects: every note about a paper shows its citation and full reference in the selected style, and can be copied with its citation. This also applies to existing notes.
- Projects: notes can be saved as a Word (.docx) or LibreOffice (.odt) document, for the whole project or for one section, with a list of the works cited.
- Academy: every lesson ends with a score and advice, and every course shows which lessons to look at again.
- Academy: every lesson has an exercise. Written answers are assessed point by point, with an overall result, and can be improved and checked again. A language model on the computer does this if one is installed; otherwise readers compare their answer with the points themselves.
- Academy: the questions about the reader's own study say exactly what to write, with an example.
- Files: all files are kept in a fixed folder structure (literature by type of document, projects, reviews and exports) with consistent names, dates and version numbers. A README in the folder explains the structure.
- Settings: existing files can be moved into this structure. The changes are shown first and can be undone. No files are deleted.
- Projects: notes that report the findings of another study name that study, so that the original source can be cited.

### Changed

- Projects: the outline can be saved as a Word document, and follows the sections.
- Files: a PDF that is added from another folder is copied into the structure. The original file stays where it is.
- Projects: the source of a note is kept when the paper is removed from the project.
- Academy: lessons use the full width of the window, with the text and the exercises side by side. Courses, lessons and terms are shown in columns.
- Academy: a wrong answer is shown in red and the correct answer in green.
- Academy: every course shows whether it is not started, in progress or finished, with the overall progress above the list. A finished course is confirmed on its own page.
- Running text is justified in the application, in easy reading and in saved documents. Reference lists have a hanging indent, and scientific names and journal titles are in italics.

### Fixed

- Academy: long answers were cut off.
- Projects: citations gave the position of a page in the PDF file instead of the printed page number. The printed number is now used. If it cannot be determined, the citation has no page number and the note says so; the number can be entered by hand.

## 1.6.0

### Added

- Guided review: a second kind of review, the scoping review. It has a question in three parts (population, concept, context), fields that are fixed in the plan and filled in for every paper, tables with the number of papers for each answer, and a section on knowledge gaps. The report includes the PRISMA-ScR checklist and states that one person did the review.
- Guided review: reports, guidelines, books and theses that are in no database can be added by hand or from a file. The place, date and method of each search outside the databases are recorded.
- Guided review: the flow diagram, tables and report show records from databases and from other places separately.
- Guided review: the type of each document is shown in the report and the tables.
- Academy: six courses with 31 lessons on literature reviews, research questions, searching, selecting papers, scoping reviews and research proposals. Lessons contain a worked example, an exercise, a section for the reader's own project and questions that return after a day, a week and a month. All sources are peer-reviewed papers or published books.
- Academy: a list of all explained terms, an overview of the reader's own answers, and a form to assess a draft with adjustable criteria and weights.
- Explanations: technical terms carry a question mark that opens an explanation with an example.

### Changed

- The page *Learn* is now called *Academy*. Progress in the earlier course is kept.
- Each step of the guided review links to the lesson about that step.
- Links in texts use the colours of the selected appearance.

### Fixed

- Guided review: after a second search was used, the flow diagram counted the papers of the last search only, which could result in a negative number of duplicates.
- Guided review: duplicates within one imported file were not recognised when only one of the two records had a DOI.
- Guided review: documents with the same title from different years, such as annual reports, were treated as duplicates.
- References: theses, reports and books were exported to RIS as a general document type.

## 1.5.2

### Changed

- The application opens with its window maximised.
- Reader: the paper gets the larger part of the window when the summary panel is opened.

### Fixed

- Reader: enlarged pages now adapt to the available width when the summary panel is opened or the window becomes narrower. Previously the text continued behind the panel.
- Reader: pages that are enlarged beyond the width of the view are centred on the text.
- Reader: the scroll bars beside and below the printed pages are visible in the dark appearance.

## 1.5.1

### Changed

- The reading position is saved during reading, not only when the paper or the application is closed.
- The reading position is exact: the place on the page is kept, not only the page number.

### Fixed

- Reader: *Read* and the link to the last paper on the home page opened a paper at the beginning instead of at the last reading position. This applied in particular to easy reading.
- Reader: the reading position was lost when the window or the summary panel changed size.
- Reader: a position in easy reading was overwritten when a paper was closed before the text had loaded.

## 1.5.0

### Added

- Guided review: a synthesis step, *Bring it together*, with all results side by side, grouped by direction and strength, and separate sections for agreement, differences, limits and the answer. These are included in the report.
- Guided review: the plan records the databases to be searched and the method of synthesis. The data form includes treatment or comparison, outcome and direction of the result.
- Guided review: *Save and continue later*, a link on the home page to the review in progress, and partial saving of the appraisal form.
- Import of reference lists (RIS, BibTeX, CSV) into the library, including linked PDFs from Zotero.
- Search strings from Scopus, Web of Science and PubMed can be pasted or opened from a file, saved, and copied in the format of another database. Elements that cannot be applied are reported.
- *Where your files are* in *Settings*, with the location of PDFs, library, settings and language model. PDFs can be shown in their folder from the library.

### Fixed

- Guided review: the page jumped and papers changed order after each decision. Papers now keep their place, and the next paper appears directly below.
- Guided review: the *Home* button was highlighted briefly after each decision.
- Coloured table cells were difficult to read in the dark theme.

## 1.4.3

### Added

- *Summarise again*, for a new summary with different wording. The existing summary is retained until the new one is complete.

### Changed

- Summaries are stored with the paper and displayed immediately when it is reopened, also after the application was closed. An interrupted summary resumes with the parts that are still missing.
- The language model and the date are stated below each summary.

## 1.4.2

### Changed

- The application follows the Model-View-ViewModel structure throughout. Every page has its own view-model, and the separation is verified automatically with each build.
- Questions about a paper are answered without waiting for the summary to be generated first.
- Release notes are formatted in *Settings*.

### Fixed

- Page numbers and running titles were highlighted in selections that span pages. They are now excluded from both the highlight and the copied text, including page numbers placed higher on the page, as is common in theses.
- The scroll bar of the reader had a light background in the dark theme.

## 1.4.1

### Added

- Text selection across multiple pages in the *As printed* view, with automatic scrolling at the edge of the window.
- Double-click to select a word, and Ctrl+C to copy the selection.
- Verification that figures in an answer are attributed to the correct side of a comparison (presence or absence of a factor).

### Changed

- Pages are rendered in the background, which keeps the reader responsive with scanned documents.
- Quotations that span pages omit running titles and page numbers.

### Fixed

- Text selection was slow to appear, and did not appear at all when the pointer was between letters or in the margin.

## 1.4.0

### Added

- Library grouping by subject, author, year, journal, project or PDF availability, with collapsible groups.
- User-defined categories, which take precedence over the subjects assigned by the application.

### Changed

- Summaries and answers are generated as continuous prose, after a reasoning step by the language model. Quality is considerably higher; processing time per answer has increased.
- The abstract is always included in the text supplied to the language model, together with a larger share of long papers.
- Answers state explicitly when a paper does not settle the question.
- Library entries are displayed as full-width rows.
- Reduced graphics memory requirement, suitable for cards with 4 GB.

### Fixed

- Conclusions added by the language model without support in the paper are removed. Sentences that cannot be located in the paper are shown without a page reference.

## 1.3.0

### Added

- Windows 10 and 11 support, with a self-contained installer.
- Conversation view for questions about a paper, with follow-up questions, progress indication and history per paper.
- Options to copy an answer or add it to a project.

### Changed

- Summaries and answers are set in paragraphs at standard text size.
- Explanations of selected text form part of the conversation.

### Fixed

- Equivalent notations of a number (such as 0,1 and 0.1, or 1 350 and 1350) are recognised as equal during verification.

## 1.2.3

### Changed

- Author searches identify the person first and then retrieve the complete list of publications, most recent first.
- The identified author and affiliation are displayed with the results.

### Fixed

- Author searches were limited to the first 100 publications under a surname.

## 1.2.2

### Added

- Author search, on its own or combined with a topic, and a *Written by* field in the search options.

### Changed

- Papers in which the search terms are unrelated to each other are excluded, and the number excluded is displayed.
- Papers with the exact search term in the title receive a match score of at least 95%.

## 1.2.1

### Added

- The closest passages are displayed when no clear answer is available.
- The language model used is identified with each answer.

### Changed

- Questions are answered from the full paper, or from the most relevant sections of a long paper.
- Improved summaries of short papers without section headings.

### Fixed

- Abbreviations of three letters or fewer were ignored in questions.
- Correct answers phrased differently from the paper were discarded.

## 1.2.0

### Added

- *As printed* view, showing the original page layout.
- Projects for papers, notes, quotations and summaries.
- Statements with supporting and contradicting evidence, and warnings for weak support.
- References in more than 2,000 citation styles, and export of an outline for Word or LibreOffice.
- Support for language models already installed in Ollama.
- In-application updates.

### Changed

- *Easy reading* preserves headings, emphasis, lists, figures and tables.

## 1.1.0

### Added

- Built-in browser for papers that cannot be downloaded automatically.
- Removal of multiple papers from the library in one step, with undo.
- Plain-language summaries and explanations, with one-step installation.

### Changed

- Search results are limited to journal articles, conference papers and theses.
- Access is restricted to a list of recognised scientific websites.

## 1.0.0

- Initial version with a redesigned interface, an introductory course and a guided review in nine steps.
