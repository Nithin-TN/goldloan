# No links to the RBI's pages

**Choice.** Nothing we publish links to the RBI's website. A rule shows its document title, paragraph and
exact words. Decided after session 8.

**Why.** The terms on the RBI's website, read on 24 December 2026, treat two things differently:

- Its text may be reproduced exactly, if the RBI is named as the source. We do that.
- A link to an inner page needs the RBI's permission first. A link to its home page needs a written notice.

**Rejected**

- Keeping the links and asking for permission: an answer may never come.
- Going private: nobody could check the record. See [going open source](06-open-source.md).

**What stays, and why**

- Plain addresses in `facts/`. The weekly source check needs them, and so does anyone checking a rule by hand.
- The output of `goldloan search`. It prints the address on the user's own screen, which we do not publish.
  Some terminals make it clickable.
- Old commits. Changing history would break the commits that prove the backtest's rule came first.

One fact names the RBI's complaint site in its text. The website must show it as plain text, not a link.

**The cost.** A reader has to look the document up by its title. A person ticking the checklist finds the
address in `facts/documents.yaml`.

**What would change it.** Written permission from the RBI. We are not lawyers, and this follows only what the
terms say.
