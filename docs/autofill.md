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

## Auto fill

The Auto fill button shows for Greenhouse, Lever and Ashby postings.
It opens Google Chrome, which must be installed, attaches the best scoring resume and fills what it can.
By default it then stops, and you check the form and press Submit.

It answers from your profile first, then from answers you saved, and otherwise leaves the question to you.
Work authorization and demographics are only answered from what you set.
Consent, certification and signature boxes are never ticked.
It creates no accounts and does not solve CAPTCHAs.

Salary comes from the posting's range when it has one, and is never below your lowest rate.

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
