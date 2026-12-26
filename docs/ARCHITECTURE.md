# How the records fit together

This page focuses on the complaint/case/source relationships and the data-flow decisions below. For current run and install commands, see `README.md`.

    public page ─┐
    Excel / CSV ─┼─> COMPLAINT ──> CASE ──> websites, captures, notices
    typed in    ─┘   one number,    files of the case,
                     one record     evidence, runs

| Record | What it is | Where it is worked on |
|---|---|---|
| Complaint | What a person reported. It has one number, and that number exists once in the whole app. | Complaints |
| Case | The folder of an investigation: its complaints, websites, captures and files. | Cases |
| File | The untouched original behind a case: hashed and sealed evidence. Not a thing of its own. | Tab "Files" of its case |
| Run | The work of the machine on a case. | Automate |

## Decisions

1. **One number, one complaint.** `complaints.refkey` holds the number without spaces, signs and capitals, with a unique index in the
   database, so no way of import can get around it. A row whose number is known is left out and reported, never overwritten.
   A row without a number gets an automatic one, and is left out if the same text with the same date exists.
2. **One door for work.** Automate is the only page that starts anything: a file, one complaint, one website (changed later on 24.12.2026; the Import button on Complaints and the separate Website runner page are gone). It takes a file or a typed complaint. The file is read first
   and shown as new / already there / same number with another text. Nothing is stored before the officer agrees.
3. **The table is its own format.** The columns on the page (Number, Date, Category, What was reported) are the columns of the
   template, of the backup and of the import. A backup can be read back. NCRP files keep working.
4. **No separate Files page.** It mixed evidence with the import of complaints. Evidence belongs to a case and is shown there.
5. **Automate asks one thing:** a name for the case, optional. Left empty, the app makes one.
6. **A row opens in the middle of the screen,** with X at the top right, the same everywhere.
7. **Dark mode** is a switch in the top bar, kept per browser. The sign-in page, screenshots and saved websites are not recoloured.
8. **Home** shows what was found (pictures of the latest websites with their risk) in place of a list of chores.

Design rules checked against github.com/nextlevelbuilder/ui-ux-pro-max-skill (MIT): text contrast 4.5:1 in both modes, visible focus,
a visible way out of every window, visible labels, errors near the field, an answer to every press, nothing told by colour alone.
