# Copris

<img src="copris/resources/copris.svg" width="96" alt="A horned dung beetle in its burrow with a ball of written pages">

Find research papers, see whether they can be trusted, read them, and do a proper literature review. For ecology and animal science, on Linux and Windows. Free and open source.

The app is named after *Copris*, a genus of dung beetles that dig tunnels and look after what they bring home. It was called Oxpecker up to version 1.7.0. An update brings the library, projects, settings and PDFs along.

## Install

**Kubuntu and Ubuntu 26.04 or newer:** download the `.deb` file from the [newest release](https://github.com/JannieLombardSA/oxpecker/releases/latest), double-click it and choose Install. After that, *Settings* has a button that updates the app.

**Windows 10 and 11 (64-bit):** download the `Windows-Setup.exe` file from the newest [release](https://github.com/JannieLombardSA/oxpecker/releases) that has one, and open it. The version for Windows can follow a little later than the one for Linux. Windows may say that it does not know the publisher, because the app is not signed. Choose *More info* and *Run anyway*. No administrator password is needed.

**Other Linux:** install PyQt6 (with its PDF module) and poppler with your package manager, unzip the source, and run `sh install.sh`.

## What it does

- **Find papers.** Type a topic, such as *black rhino diet*. You get journal articles and theses, and nothing else: no preprints, reports or web pages. The best matches come first, with their authors, journal and a match percentage. Nothing is saved or downloaded until you ask.
- **Check a paper.** See whether it was retracted, corrected or has a warning, with the source and a link.
- **An orderly library.** Papers stand in groups by subject, author, year, journal, project or PDF, and you can make your own categories. Tick papers to move or take out many at once. Undo puts them back.
- **Read.** *As printed* shows the pages as the journal made them. *Easy reading* shows the same paper as one column with larger text, with its headings, figures and tables.
- **Summarise.** What it is about, what they did, what they found and what they say it means, with page numbers.
- **Explain.** Highlight something you don't understand, right-click it and choose *Explain this*.
- **Projects.** Keep the papers, notes, quotes and summaries for one piece of work together, and divide them into sections if you like. Every note shows who wrote it (you, the paper, or the model) and has its citation. Save the notes of a project or section for Word or LibreOffice.
- **Statements.** Write down what you want to say, and hang the sentences that support or contradict it under it, with page numbers. The app warns you when a statement rests on one paper, when papers contradict it, or when a paper behind it was retracted. It never says that a statement is true.
- **References.** Choose a style, such as Harvard, APA, Vancouver, Chicago or that of a South African university or journal. There are more than 2,000. Copy one reference, the citation for in the text, or the whole list, or save an outline of your chapter for Word or LibreOffice.
- **Write.** Write articles, chapters and reports in real pages, and cite from your library while you write. The reference list follows by itself, in the style you choose. Documents are ordinary Word files, so they also open in Word and LibreOffice. You can save them as PDF, keep earlier versions, and show the document on a second screen. If you like, the app compares the document with what a journal or university asks, and writes species names in italics. It is advisable to check a document once in Word or LibreOffice before you submit it.
- **Guided review.** Ten steps from question to report, with a written record of every decision. Stop at any point and continue later. There are two kinds:
  - a *structured review* takes one narrow question, judges how strong each paper is, and gives an answer;
  - a *scoping review* takes a broad question, notes the same fields for every paper, and shows what has been studied and where the gaps are. It does not say what works.
- **Reports and guidelines.** In a guided review, add what is in no database by hand or from a file, together with where, when and how you found it. The flow diagram keeps these apart from the papers that came from databases.
- **Work with other databases.** Import reference lists (RIS, BibTeX, CSV) from Zotero, Scopus, Web of Science and others, and use or copy search strings for Scopus and Web of Science.
- **Academy.** Six courses with 31 lessons: what a review is, asking a question, searching, choosing papers fairly, the scoping review, and the research proposal. Every lesson has an example, something to try, a part for your own project, and questions that come back later. The sources are peer-reviewed papers and published books.
- **Feedback.** Every lesson ends with a score and advice. Written answers are compared with the points that a good answer has. A model on your own computer does this if there is one, and otherwise you do it yourself.
- **Files in order.** Papers, projects, reviews and exports each have a fixed folder and a clear name with the author and year, or the date and version. *Settings* can put older files in order, and undo it.
- **Difficult words.** A term with a question mark is explained where it stands, with one click.

## Summaries in plain words (optional)

*Key sentences* always works. It copies the most telling sentences word for word.

*In plain words* needs a language model that runs on your own computer. If you have [Ollama](https://ollama.com) with a fitting model, such as `gemma4:e2b`, the app uses that and there is nothing to set up. Otherwise press **Get it** in the reader: the app installs a small engine (llama.cpp, from Ubuntu 26.04's own packages) and downloads the model once (Gemma 4 E2B, 3.1 GB, Apache 2.0 licence). The paper does not leave your computer.

A language model can be wrong, so the app checks it. It looks up each sentence in the paper and shows the page. A sentence is left out if it has a number that is not in the paper, if it is about something else, or if it says the opposite. Where no page is shown, the app could not find the sentence in the paper. This catches invented facts, but not every wrong turn of phrase. Compare with the page before you quote.

Explanations come from the app's own glossary first. Anything the model adds is marked as general knowledge that was not checked.

## Work with Claude or ChatGPT (optional)

The desktop apps of Claude and ChatGPT can work in Copris, for example to look something up in your library or to test the app. It is off until you switch it on:

1. Open *Settings*, go to *Connect an AI assistant*, and tick *Let an assistant connect to Copris*.
2. Press *Connect Claude* or *Connect ChatGPT*. Then close that app completely and open it again.
3. Tick what the assistant may do: see the app, read the library, add notes, click and type, remove things, or full control.

A bar at the top shows that an assistant can connect, with a button to stop it. Everything it does is recorded. It can never change its own permissions. In the *test library*, a copy of your library, it can try anything.

What an assistant reads is sent to its maker (Anthropic or OpenAI). Do not let it read work that must stay confidential. The connection itself stays on your computer: other computers cannot reach it.

## The rules it follows

1. The verdict on a paper only repeats what a named source has on record, with a link.
2. Remarks about the text quote the paper, name the published basis, and give the innocent explanation. They never change the verdict.
3. Your own opinion is kept apart and never enters the evidence report.
4. A check that failed is shown as failed, never as clean.
5. The app never leaves a paper out of a review by itself.

## What it can't do

- It can't say whether research is good. "Nothing on record against it" is not a stamp of approval.
- The match percentage shows how well a paper fits your words, not how good it is.
- It searches OpenAlex and Zenodo only, for journal articles and theses. Reports and guidelines have to be added by hand or from a file. For a thesis, also search a database such as Scopus and bring the results in at step 4.
- It only downloads free, legal copies. If a website lets only people download, the paper opens in the built-in browser. The PDF you click there goes straight to your library.
- It only opens science websites that it knows (`copris/data/websites.json`), and blocks all others. Some small journals are not on the list yet. You can add one in Settings.
- A guided review by one person is not a full systematic review, and not a systematic map as the Collaboration for Environmental Evidence describes it. The report says so.

## Where the data comes from

[Crossref](https://www.crossref.org) with the Retraction Watch database, [OpenAlex](https://openalex.org), [Unpaywall](https://unpaywall.org) and [Zenodo](https://zenodo.org), the open library run by CERN. Search words and DOIs are sent to them, and your email address if you fill it in. Papers, notes and decisions stay on your computer, in `~/.local/share/copris` on Linux and `%LOCALAPPDATA%\copris\library` on Windows.

The guided review follows the [CEE Guidelines](https://environmentalevidence.org/information-for-authors/) for environmental evidence. A scoping review follows the JBI guidance ([Peters et al. 2020](https://doi.org/10.11124/JBIES-20-00167), [Pollock et al. 2023](https://doi.org/10.11124/JBIES-22-00123)), and its report has the [PRISMA-ScR](https://doi.org/10.7326/M18-0850) checklist. The flow diagram is adapted from [PRISMA 2020](https://www.prisma-statement.org).

References are written by [citeproc-js](https://github.com/Juris-M/citeproc-js) by Frank Bennett, with the styles of the [Citation Style Language](https://citationstyles.org) project. The text editor is [Folio](https://github.com/stella/folio) by the makers of stella (Apache 2.0), changed for Copris; it began as docx-editor by Eigenpal. The names and licences of everything in it are in `copris/resources/editor`, and how it was changed is in the folder `editor`.

The look follows the guidelines of CERN for a good user interface. Requirements of journals and universities come from their own pages, which are named with the date; they have not approved or checked this app. Searching, checking papers and managing references were done by other programs before this one, and Copris does not claim to have invented them.

## Privacy

- Nobody collects anything through Copris. There is no account, no advertising, and nothing that counts how the app is used.
- Everything that the app keeps is on your computer, and the page *My data* shows all of it.
- Something only leaves your computer if you do a step that needs the internet, such as a search. The app says at that place what is sent, and to whom. *Settings*, *Privacy* has the whole list.
- The app only looks for new versions if you agreed to it.

## Licence

[GNU AGPL 3](LICENSE). You may use, change and share it, as long as your version stays open too. `copris/data/citeproc` and `copris/resources/editor` have their own licence files. The Windows installer also holds [poppler](https://poppler.freedesktop.org) (GPL), [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT) and the CSL styles (CC BY-SA 3.0).

## For programmers

| Folder | What is in it |
|---|---|
| `copris/model` | Data, checks and rules. No windows. |
| `copris/viewmodel` | What the pages can do |
| `copris/view` | The windows |
| `copris/lang` | Every word the person sees, the courses and the glossaries |
| `copris/resources` | Colours, sizes and style |

- Run without installing: `python3 -m copris`
- Tests: `python3 -m unittest`
- Coding standard: `python3 tools/check_standard.py`
- Build the package: `sh tools/build_deb.sh`, and for Windows `tools/windows/build.ps1`

To publish a new version, change `__version__` in `copris/__init__.py`, describe it in `CHANGELOG.md`, and push to `main`. GitHub then runs the tests, builds the package for Linux and publishes it. Installed copies offer it as an update. To add the installer for Windows, run the *Release* workflow by hand.
