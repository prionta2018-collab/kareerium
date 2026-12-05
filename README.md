# Kareerium

A free career decision guide for Bangladesh and abroad: it checks which careers you are eligible for, ranks them by your own priorities and shows the road to each one.

## Features

- Five steps in order: Education → Destination → Sectors → Priorities → Results, plus Compare and Data
- Eligibility checked first: eligible now, on completing your current degree, after your planned degree, or needs more qualifications (eligible means meeting the usual minimum qualification and age limit, not that a vacancy is open)
- Transparent weighted scoring across 10 factors, from job security and pay to AI resilience
- Choose whether to stay in your own field or move into a general career (BCS general cadres, banks, administration); each career is labelled "Your field", "General: any subject" or "Another specialised field", and a slider sets how strongly the choice counts
- 44 careers from HSC level to PhD: BCS cadres, judiciary, armed forces, banks, private sector, teaching and academia, medicine, law, remote work, and engineering, academic and funded-study routes abroad
- Side-by-side comparison of up to four careers, with a radar chart and separate gross pay, take-home pay, living costs and savings in taka
- What-if simulator, a personal roadmap for each career and five example people to try
- National Pay Scale 2026, the separate 2026 pay orders, and a verification log with official sources, dates and reliability labels
- Career search from the home page (press `/` on any page)
- Dark mode and adjustable text size
- Answers saved in your browser, with a "continue where you left off" link

## Technologies

- HTML5
- CSS3
- JavaScript

## Website

Visit: https://kareerium.web.app

Also on GitHub Pages: https://prionta2018-collab.github.io/kareerium/

To publish an update to Firebase, run `firebase deploy --only hosting` in this folder.

## Data and accuracy

Pay-scale figures, eligibility rules, scholarship and stipend rates and official overseas wage data were checked on 3 December 2026 (see the verification log on the Data page). Salaries marked "estimate" are rough market ranges, and the 1–5 ratings are editorial judgements. Rules and pay change often: always confirm with the linked official source before making a decision.

## Update bot

A bot in this repository runs every Monday on GitHub Actions (`.github/workflows/update-data.yml`, script in `tools/update_data.py`). You can also start it at any time: open the **Actions** tab, choose **Update data**, then **Run workflow**.

Each run it:

- refreshes the exchange rates used for taka conversions, and refuses any rate that jumped more than 15% (those are reported instead);
- checks every external link and reports links that fail two weeks in a row;
- compares official source pages (BPSC, Ministry of Finance, Bangladesh Bank, Blue Card, Erasmus Mundus, UKRI, BLS, Job Bank, Jobs and Skills Australia) with last week and shows what changed;
- opens a GitHub issue when something needs a person, so the repository owner gets an email.

It never changes salaries, pay scales, age limits or eligibility rules by itself: those need someone to read the circular or gazette and update `index.html`.

**Publishing:** the bot publishes its updates to GitHub Pages. To let it publish to kareerium.web.app as well, connect Firebase once: in the folder with `firebase.json`, run `firebase init hosting:github`, enter `prionta2018-collab/kareerium` as the repository, answer **No** to the build script and to the pull-request preview, and **Yes** to deploying when a pull request is merged, with branch `main`. This stores a key called `FIREBASE_SERVICE_ACCOUNT_KAREERIUM` in the repository's secrets. After that every change to `main` is published to Firebase automatically.

## Credits

- Developed by Prionta (2506066)
- Idea by Shukhon (2506106)

## License

Currently, no open-source licence has been specified.
