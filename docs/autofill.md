# Profile, resume score and auto fill

## Profile

The Profile tab holds what application forms ask for, on four pages: Profile, Personal info, Job preferences and Autofill.
It is saved in `profile.json` in the data folder, readable only by you, and your files are copied into `documents/` beside it.
Profile strength counts what forms usually need, and never counts demographics.

## Resume score

Each opening in Discover scores every resume you added out of 100: keywords 60, formatting 25 and writing 15.
The highest one is shown in full, and auto fill sends it.
A tie goes to your default resume, which is also used when a job has no description.
You can turn this off under Profile, Autofill.
The file name is sent to the employer with the file.
It is an estimate made on this Mac by fixed rules, not the employer's score.
Keywords come from a list of known skills, so an unusual skill can be missed.
Skills that the posting asks for and your resume or experience shows are added to your profile.
Others are added only when you say you have them.

Openings from the Simplify list arrive without a description, so Internly reads it from the posting's own page.
Many sites publish it and some do not, in which case you can paste it.
What you paste is saved with the opening, and you can edit or remove it under Resume score.
A site that asks for a person, such as IBM's careers site, is left for you to read and paste.
Nothing tries to get past a bot check.
Paycor asks automated tools to stay away, so its page is read only when you press Read description.

## Auto fill

The Auto fill button shows for Greenhouse, Lever and Ashby postings, and for JazzHR, Jobvite, Paycor, Eightfold and Workable postings.
It opens Google Chrome, which must be installed, attaches the best scoring resume and fills what it can.
By default it then stops, and you check the form and press Submit.

It answers from your profile first, then from answers you saved, and otherwise leaves the question to you.
Work authorization and demographics are only answered from what you set.
Export control countries, US government work and being considered for other jobs are also answered only from what you set.
When a form offers more than one "Yes" to work authorization, your US work status picks between them.
A box for your legal name gets your middle name too, and a plain full name box gets first and last.
A GPA or graduation date offered as ranges or terms gets the one that holds yours.
"Previously worked there" set to No also answers whether you work there now as a contractor.
Apart from being considered for other jobs, consent, certification and signature boxes are never ticked, and nothing is typed into a signature block.
Accommodation questions, "If yes" follow ups and questions about a reference's or emergency contact's details are left to you.
Passwords, social security numbers, dates of birth and security answers are never saved from a form.
Hidden bot traps are left empty.
It creates no accounts and does not solve CAPTCHAs.

Salary comes from the posting's range when it has one, and is never below your lowest rate.
The middle of that range is used unless you choose the low or high end.
Where the form offers ranges, the one holding that amount is picked.
Hispanic or Latino, commuting distance and working in the office are answered only from your settings.
The last two answers are the same for every office and schedule, so leave them blank if yours differ.

When a site emails you a code to show you are a person, you get a notification and the tab stays open.
Read the email and enter the code yourself.

### Sites filled for your review only

JazzHR, Jobvite, Paycor, Eightfold and Workable are never submitted for you, whatever your settings.
Press Submit yourself, then press Mark applied.
Internly only reports a submission by itself on Eightfold, which has a confirmation address it knows.
The tab is never closed because you took long.

- Jobvite, Paycor and Workable upload the resume as soon as it is attached, before you press Submit.
  Workable sends it to its file storage, and clears the form if that fails.
  A dry run therefore attaches nothing on Workable.
- A file that did not arrive is listed as required and left for you.
- If you close the tab before pressing Mark applied, the run waits for your word.
- Jobvite asks more questions on a second page, which you answer yourself.
- Paycor postings that ask screening questions first are not filled.
- Some Eightfold employers, such as Qualcomm, want an account before showing the form.
  Sign in yourself, then press Fill this page.
  Internly types nothing in the sign in box.
- Some Eightfold employers show a privacy notice when a resume is attached.
  Read it in Chrome and press I Agree yourself, or the resume is not sent.
  The site may then rewrite fields from your resume, so check them.
- A welcome or cookie notice is left open for you.
- ClearCompany is not supported, because its forms start a candidate account or show one page at a time.

### Sites you sign in to

Workday is on.
SuccessFactors, ADP, Avature, Oracle and the others are not, because nobody has seen their forms.

On Workday, the date boxes and the search boxes, such as Field of Study and Skills, are left to you.
The Work Experience blocks are not filled from your history.
The Self Identify page was not seen, so it is left to you.

On a platform that is on, Auto fill opens the posting and types nothing.
You sign in, open the application form and press Fill this page on each step.
You press every Next and Submit yourself, then press Mark applied.

- Only empty fields are filled, and a file that is already there is not attached again.
- Nothing is typed on a sign in or registration page, on a page Internly does not know, or outside the employer's application site.
- Popups and new tabs opened from the application follow the same rules.
- What you type is never saved as an answer, and nothing is reported as submitted.
- The tab is never closed because you took long, and Cancel asks before closing it.
- Your details and files for the run are kept in memory until it ends, so restarting the app ends the run.
- Starting another run does not clear the cookies while such a tab is open, even with that setting off.
- A dry run blocks the sign in too.

### Turning a platform on

Each further platform is one small change, made after its blank form has been seen.

1. Open the blank application form, and before typing anything save each step with Chrome's File, Save Page As, "Webpage, Complete".
   Note the address of each step and of the posting.
2. Keep the saved pages outside this repository.
   Later steps can hold personal data.
3. Write a sanitized fixture by hand in `services/apply/tests/fixtures/` with only the form's structure, and a failing test beside the ones in `tests/test_signin.py`.
4. Add the site to `SIGN_IN` in `services/apply/src/apply/sites.py`:

   ```python
   EXAMPLE = Site(
       "example",
       "",  # nothing is ever submitted
       None,
       auto=False,
       hosts=r"...",  # full match on the host of a posting
       form_hosts=r"...",  # only if a form lives on another host
       steps=(Step(r"...", "[data-step=info]", has_file="[data-attached]"),),
   )
   SIGN_IN = (WORKDAY, EXAMPLE)
   ```

   This is a shape to copy, and `WORKDAY` there is a real one.
   A form's host must be the posting's own or match `form_hosts`, so name exact hosts and never match other employers' tenants.
   Where many employers share a host, the path or the marker must name the employer, or another employer's form would pass.
   The path is a full match without its outer slashes.
   The marker is plain CSS for the one visible element that holds that step's questions and is on no other page.
   Each step needs its own entry, and steps may share a path.
   `has_file` shows that a resume is already attached, also one from an earlier application.
   A sign in page told apart only by its query string is not recognized by its address, so check that the marker is not on it.
   Add a name to `TITLES` if it is more than the capitalized word.
5. Add the same `hosts` pattern to `AutofillSupport.signInHosts` in `Sources/Internly/Apply.swift`.
6. Update the two tests that list what is on: `test_only_workday_is_a_real_sign_in_site` and the sign in checks in `Tests/InternlyTests/ApplyChecks.swift`.
   `test_a_review_only_site_is_never_submitted_for_you` lists the review only sites.
7. Check on the fixture what would be filled.
   Controls drawn as buttons are not seen, and frames are not filled.
   Inside work experience blocks "Location" is left alone, but check how dates there are answered.
   Where a block repeats, every "Company" or "School" gets your first entry again, so keep such blocks out of the marker or check them.

### Automatic submission

This is off until you turn it on under Profile, Autofill.
A site stays locked until you have submitted one auto filled application there yourself and its confirmation page appeared.
Even then it submits only when every required field is filled, no CAPTCHA is showing, the score is high enough, the daily limit is not reached and, unless you change it, no salary or free text answer was used.
There is a countdown that you can stop.
A required consent box always means you review it, and many forms have one.

### Trying it without sending anything

Start the app with `INTERNLY_APPLY_DRY_RUN=1` and nothing can be sent once a form has loaded.

## What leaves this Mac

Scoring happens on this Mac.
Reading a missing description requests the posting's page.
Auto fill gives your details and files to the employer's form, and some sites upload a resume as soon as it is attached, before you submit.
