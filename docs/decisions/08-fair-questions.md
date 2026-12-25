# Keeping the questions fair

**Choice.** Search is scored on about 200 borrower questions in two halves. The tuning half is in
`evaluation/`, and anyone may improve the search with it. The locked half is written elsewhere, by the user
and with real people, and stays out of this repository until session 10 has scored it once. Decided in
session 9A.

**Why.** A search tuned on a question will do well on that question. Only questions nobody tuned on show
whether it works. The repository is public and coding sessions read it, so a locked file in it would not be
locked.

**How a label stays honest**

- Each part of a question lists facts where any one is a right answer. It says `now` or `at-loan`, and only
  rules in force on that date, for that lender and country, are accepted.
- The questions avoid the wording of our rules. Sharing key words would flatter a word search.
- Questions we cannot answer stay in, as gaps. They are counted apart, and so are questions for the calculator,
  ones too unclear to answer before a short question back, and ones we refuse. None of them is a failure of the search.
- `origin: real` is only for a question from a person. `label_checked` is `yes` only after the user checks it.
- CI checks every label, so a renamed or ended fact cannot leave a dead one behind.
- Nothing in a question may identify a person.

**Rejected**

- One set for both tuning and scoring: the score would mean little.
- A locked file in the repository, encrypted or by promise: a session could still be given it by mistake.
- Letting an old rule count if it held on either date: an ended limit would pass as today's answer.

**The cost.** The locked half can be used once. After that it is known, and a new claim needs new questions. The
104 drafted questions have one author, so they sound more alike than real ones.

**What would change it.** Nothing before session 10. Real questions that differ a lot from the drafted ones would
mean writing the drafted ones again.
