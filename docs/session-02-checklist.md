# Session 2: check the rules by hand

Open each document, find the paragraph, and tick the box if our wording is fair. The name in
brackets, such as `nbfc-credit`, is the document's entry in `facts/documents.yaml`, which has the
address. Search the page for the words after “from”. There are no links to the RBI's pages, for the
reason in [this decision](decisions/07-no-rbi-links.md). `goldloan check-sources` has confirmed
that every quote is in its paragraph, except in PDFs and pages it lists as not checked. What
needs a person is whether our plain-English version means the same thing.

**Review of 23 December 2026.** The user supplied a review of all 40 items against the sources.
It found 33 fair (1 to 8, 10 to 19, 21 to 29, 31, 33 to 37). It asked for new wording in 9, 20,
30 and 32, which is now in place. It could not confirm 38, or open either Annex II PDF. It ran
into RBI's block on automated readers, so the boxes stay unticked until a person has read them.

## The first 20 rules

**changed** means the wording is different from the version reviewed on 23 December 2026
(commit `b106fba`).

- [ ] **1. `gold-valuation-method`** · RBI Non-Banking Financial Companies Credit Facilities Directions 2025, paragraph 40 (`nbfc-credit`), from “shall be valued based on the reference price corresponding to”
      Gold or silver is valued at the reference price for its actual purity: the lower of the average closing price over the preceding 30 days and the closing price on the preceding day. The price must be published by IBJA or by a commodity exchange regulated by SEBI.
- [ ] **2. `gold-purity-adjustment`** · RBI Commercial Banks Credit Facilities Directions 2025, paragraph 42 (`cb-credit`), from “the lender shall use the published price available for the”
      If no price is published for the exact purity, the lender uses the price for the nearest available purity and adjusts the weight in proportion.
- [ ] **3. `ltv-limits`** · RBI Non-Banking Financial Companies Credit Facilities Directions 2025, paragraph 43 (`nbfc-credit`), from “The maximum LTV ratio in respect of consumption loans against”
      The maximum LTV for a consumption loan depends on the total consumption loans of the borrower: 85 per cent up to ₹2.5 lakh, 80 per cent above ₹2.5 lakh and up to ₹5 lakh, and 75 per cent above ₹5 lakh. For a bullet repayment loan, the amount that sets the limit is the total repayable at maturity.
- [ ] **4. `ltv-limits`** · **changed** · RBI Rural Co-operative Banks Credit Facilities Directions as of 28 November 2025, paragraph 43 (`rcb-credit-2025-11`), from “The maximum LTV ratio in respect of consumption loans against”
      The maximum LTV for a consumption loan depends on the total consumption loans of the borrower: 85 per cent up to ₹2.5 lakh, 80 per cent above ₹2.5 lakh and up to ₹5 lakh, and 75 per cent above ₹5 lakh. For a bullet repayment loan, the amount that sets the limit is the total repayable at maturity. This comes from the RBI's November 2025 text for rural co-operative banks, because its current page has a blank where 75 should be.
- [ ] **5. `bullet-loan-ltv-basis`** · RBI Non-Banking Financial Companies Credit Facilities Directions 2025, paragraph 43 (`nbfc-credit`), from “In case of bullet repayment loans, however, the LTV calculation,”
      LTV is the outstanding loan divided by the value of the pledged gold on that day. For a bullet repayment loan, where principal and interest are both due at the end, it uses the total repayable at maturity instead of the amount outstanding.
- [ ] **6. `ltv-maintained-through-tenor`** · **changed** · RBI Commercial Banks Credit Facilities Directions 2025, paragraph 45 (`cb-credit`), from “The prescribed LTV ratio shall be maintained on an ongoing”
      For consumption loans, the LTV limit applies throughout the loan, not only on the day it is sanctioned.
- [ ] **7. `ltv-breach-action-is-lender-policy`** · RBI Non-Banking Financial Companies Credit Facilities Directions 2025, paragraph 32 (`nbfc-credit`), from “action to be taken in cases of breach of LTV”
      The lender's own credit policy must say what it does when the LTV limit is breached. The RBI sets no fixed steps or number of days here.
- [ ] **8. `renewal-and-top-up-conditions`** · RBI Commercial Banks Credit Facilities Directions 2025, paragraph 35 (`cb-credit`), from “Such renewal or top-up shall be permitted only within the”
      A loan may be renewed or topped up only at the formal request of the borrower, after a credit assessment, within the LTV limit, and while the loan is classified as standard. A bullet repayment loan may be renewed only after the accrued interest is paid.
- [ ] **9. `bullet-loan-tenor`** · RBI Non-Banking Financial Companies Credit Facilities Directions 2025, paragraph 38 (`nbfc-credit`), from “Tenor of consumption loans in the nature of bullet repayment”
      A consumption loan with bullet repayment may run for at most 12 months. It may be renewed subject to the applicable renewal conditions, including payment of accrued interest.
- [ ] **10. `collateral-release-time`** · RBI Commercial Banks Responsible Business Conduct Directions 2025, paragraph 377 (`cb-conduct`), from “on the same day but in any case, not exceeding”
      After full repayment or settlement, the gold must be returned the same day, and in any case within seven working days.
- [ ] **11. `late-release-compensation`** · RBI Non-Banking Financial Companies Responsible Business Conduct Directions 2025, paragraph 69 (`nbfc-conduct`), from “at the rate of ₹5,000 for each day of delay”
      If the lender is at fault for returning the gold late, it must compensate the borrower ₹5,000 for each day of delay beyond the time allowed for returning it. That time is the same day, and at most seven working days, after full repayment.
- [ ] **12. `auction-notice`** · **changed** · RBI Non-Banking Financial Companies Responsible Business Conduct Directions 2025, paragraph 60 (`nbfc-conduct`), from “shall give adequate notice to the borrower(s) / legal heir(s)”
      The lender must give the borrower, or the legal heirs, adequate notice to repay before starting an auction. The RBI sets no number of days. If the lender cannot find them despite its best efforts, the auction may go ahead only one month after a public notice.
- [ ] **13. `auction-reserve-price`** · **changed** · RBI Commercial Banks Responsible Business Conduct Directions 2025, paragraph 382 (`cb-conduct`), from “which shall not be less than 90 per cent of”
      The reserve price must be at least 90 per cent of the current value of the gold, or at least 85 per cent once auctions have failed twice. The current directions do not define "current value".
- [ ] **14. `auction-location`** · RBI Non-Banking Financial Companies Responsible Business Conduct Directions 2025, paragraph 64 (`nbfc-conduct`), from “The first auction shall be conducted physically in the same”
      The first auction must be held in person in the district of the lending branch. If it fails, the next may be in an adjoining district or online.
- [ ] **15. `auction-surplus-refund`** · RBI Commercial Banks Responsible Business Conduct Directions 2025, paragraph 385 (`cb-conduct`), from “within a maximum period of seven working days from the”
      After the auction the lender must give the borrower full details, and refund any surplus within seven working days of receiving the full proceeds.
- [ ] **16. `auction-shortfall`** · RBI Non-Banking Financial Companies Responsible Business Conduct Directions 2025, paragraph 66 (`nbfc-conduct`), from “may recover shortfall, if any, as per terms of the”
      If the auction does not cover the dues, the lender may recover the shortfall from the borrower under the terms of the loan agreement.
- [ ] **17. `older-ltv-limit`** · **changed** · RBI/2013-14/453 of 20 January 2014, paragraph 2 (`cb-2014-01`), from “75 per cent of the value of gold ornaments and”
      Under the older rules, a bank could lend at most 75 per cent of the value of gold jewellery, whatever the loan size. The circular does not mention farm loans, and banks reportedly lent above 75 per cent on those (see older-bank-farm-loans).
- [ ] **18. `older-gold-valuation-method`** · RBI/2013-14/453 of 20 January 2014, paragraph 3 (`cb-2014-01`), from “valued at the average of the closing price of 22”
      Under the older rules, gold jewellery was valued at the average closing price of 22 carat gold over the preceding 30 days, with lower purity valued in proportion. The previous close was not used.
- [ ] **19. `older-ltv-maintained`** · RBI/2014-15/142 of 22 July 2014, paragraph 3 (`cb-2014-07`), from “LTV of 75 per cent shall be maintained throughout the”
      Under the older rules for non-agricultural loans, banks had to keep LTV at 75 per cent throughout the loan, measured on the total outstanding including accrued interest.
- [ ] **20. `older-loans-transition`** · **changed** · RBI Non-Banking Financial Companies Credit Facilities Directions as of 28 November 2025, paragraph 31 (`nbfc-credit-2025-11`), from “shall be complied with as expeditiously as possible but no”
      From 28 November 2025 to 31 March 2026, the directions said that loans sanctioned before a lender adopted the new rules stayed under the older ones. The RBI deleted this paragraph with effect from 1 April 2026. The current directions no longer expressly explain the treatment of those earlier loans, although the RBI's separate withdrawal notification preserves actions taken or initiated under repealed circulars.

## New rules

- [ ] **21. `bullet-loan-tier-basis`** · RBI Non-Banking Financial Companies Credit Facilities Directions 2025, paragraph 43 (`nbfc-credit`), from “In case of bullet repayment loans, however, the LTV calculation,”
      For a bullet repayment loan, the loan amount that decides which LTV limit applies is the total repayable at maturity, not the amount outstanding.
- [ ] **22. `bullet-loan-definition`** · RBI Non-Banking Financial Companies Credit Facilities Directions 2025, paragraph 4(1)(iv) (`nbfc-credit`), from “means loans where both principal and interest are due for”
      A bullet repayment loan is one where both principal and interest are due when the loan matures.
- [ ] **23. `consumption-loan-definition`** · RBI Non-Banking Financial Companies Credit Facilities Directions 2025, paragraph 4(1)(vi) (`nbfc-credit`), from “means any permissible loan that does not fit the definition”
      A consumption loan is any permitted loan that is not an income-generating loan.
- [ ] **24. `income-generating-loan-definition`** · RBI Non-Banking Financial Companies Credit Facilities Directions 2025, paragraph 4(1)(xv) (`nbfc-credit`), from “means loans extended for the purpose of productive economic activities,”
      An income-generating loan is one for productive economic activity, such as farm credit, business loans, or loans to create or buy productive assets.
- [ ] **25. `no-ltv-limit-for-income-generating`** · RBI Non-Banking Financial Companies Credit Facilities Directions 2025, paragraphs 32 and 43 (`nbfc-credit`), from “maximum LTV ratio permissible for such loans”
      The limits of 85, 80 and 75 per cent cover only consumption loans. These directions set no LTV limit for income-generating loans, such as farm credit. The lender's own policy must set one.
- [ ] **26. `loss-reported-to-borrower`** · RBI Non-Banking Financial Companies Responsible Business Conduct Directions 2025, paragraph 47 (`nbfc-conduct`), from “cases involving loss of gold or silver collateral and any”
      If pledged gold is lost, or found damaged or short in quantity or purity, the lender must record it, and promptly tell the borrower or legal heirs. It must also tell them how they will be compensated.
- [ ] **27. `witness-for-illiterate-borrower`** · RBI Commercial Banks Responsible Business Conduct Directions 2025, paragraph 371 (`cb-conduct`), from “For an illiterate borrower, important terms and conditions shall be”
      If the borrower cannot read, the important terms must be explained in front of a witness who does not work for the lender.
- [ ] **28. `late-release-reasons`** · RBI Non-Banking Financial Companies Responsible Business Conduct Directions 2025, paragraph 69 (`nbfc-conduct`), from “it shall communicate reasons for such delay to the borrower(s)”
      If the gold is returned late and the lender is not at fault, the lender must tell the borrower or legal heirs why.
- [ ] **29. `other-compensation-still-available`** · RBI Commercial Banks Responsible Business Conduct Directions 2025, paragraph 389 (`cb-conduct`), from “shall be without prejudice to the rights of a borrower”
      Compensation under these directions does not stop a borrower or legal heir from claiming any other compensation the law allows.
- [ ] **30. `ombudsman-complaint`** · RBI FAQ on the Integrated Ombudsman Scheme 2026, paragraphs 13, 16, 17 and 21 (`ombudsman-faq`), from “Banks: all Commercial Banks, Regional Rural Banks, State Co-operative Banks,”
      A borrower can complain to the RBI Ombudsman free of charge, after first complaining to the lender. They can go once the lender has not replied for 30 days, or sooner if they are unhappy with its reply. They must do so within 90 days of the end of that wait or of the lender's last message, whichever is later. Applicable RBI, NPCI or Card Network guidelines may set a longer wait. The Ombudsman does not take complaints about a lender's commercial judgment, which a lender may argue covers an auction or a margin call. The FAQ covers commercial, regional rural, state co-operative and central co-operative banks, urban co-operative banks that are scheduled or have deposits of ₹50 crore or more, and NBFCs that take deposits, or that deal with customers and have assets of ₹100 crore or more. Small finance banks and local area banks should not be assumed excluded merely because they are not separately named in the FAQ. Housing finance companies are not covered. Check on the RBI's complaint site: [address in `facts/rbi-current.yaml`].
- [ ] **31. `auction-current-value`** · RBI/2025-26/47, Lending Against Gold and Silver Collateral, of 6 June 2025, footnote 8 to paragraph 40 (`circular-2025-06`), from “shall not be less than 90 per cent of its”
      From 6 June to 27 November 2025, the RBI defined the "current value" behind an auction reserve price as the value under its gold valuation rules. This is not today's rule: the current directions use the term without defining it.
- [ ] **32. `june-2025-circular-repealed`** · RBI/2025-26/100, Withdrawal of circulars, of 28 November 2025, paragraphs 3 and 4 (`withdrawal-2025-11`), from “are withdrawn by the Reserve Bank with immediate effect and”
      On 28 November 2025, the RBI withdrew the circulars replaced by its new directions, with immediate effect. Its list of withdrawn circulars includes the June 2025 gold loan circular. The withdrawal notification preserves actions taken or initiated under those circulars, but does not expressly clarify how that saving provision applies to the continuing obligations of loans already sanctioned.
- [ ] **33. `older-bank-farm-loans`** · **reported, not a rule** · [ICRA on the RBI's draft gold loan directions, April 2025 (about banks), PDF page 2](https://www.icra.in/Rating/DownloadResearchSpecialCommentReport?id=6284) (`icra-banks`)
      ICRA reported in April 2025 that banks could lend above the usual 75 per cent on farm loans against gold, at a level set by their own policy. This is how ICRA described practice under the older rules, not an RBI rule.
- [ ] **34. `older-nbfc-ltv-practice`** · **reported, not a rule** · [ICRA on the RBI's draft gold loan directions, April 2025 (about NBFCs), PDF page 7](https://www.icra.in/Rating/DownloadResearchSpecialCommentReport?id=6284) (`icra-nbfcs`)
      ICRA reported in April 2025 that NBFCs read the older 75 per cent limit in different ways, and that some worked out LTV only when the loan was given. This is reported practice, not an RBI rule.
- [ ] **35. `older-loans-lender-view`** · **reported, not a rule** · [L&T Finance on the 2026 gold loan rules, updated 23 October 2026, FAQ on when the rules take effect](https://www.ltfinance.com/blog/gold-loan/rbi-gold-loan-rules-2026#:~:text=Loans%20sanctioned%20before%20a%20lender%20adopted%20the%20new%20directions%20continue) (`lt-finance-2026-10`)
      L&T Finance, an NBFC, says that loans sanctioned before a lender adopted the new rules stay under the older ones. This is the view of one lender, not the RBI.

## Loans sanctioned before a lender adopted the new rules

Rule 20 covers five lender types from 28 November 2025. These cover the rest.

- [ ] **36. `older-loans-transition`** · RBI/2025-26/47, Lending Against Gold and Silver Collateral, of 6 June 2025, paragraph 4 (`circular-2025-06`), from “Loans sanctioned prior to the date of adoption of the”
      From 6 June to 27 November 2025, the RBI's circular for all lenders said that loans sanctioned before a lender adopted the new rules stayed under the older ones. Separate directions for each type of lender replaced it on 28 November 2025.
- [ ] **37. `older-loans-transition`** · RBI Local Area Banks Credit Facilities Directions as of 28 November 2025, paragraph 31 (`lab-credit-2025-11`), from “Instructions contained in this Chapter shall be complied with as”
      From 28 November 2025, the directions for local area banks left out the sentence that kept earlier loans under the older rules. They gave only the deadline of 1 April 2026. The RBI's text for these banks has been silent on earlier loans since then.
- [ ] **38. `older-loans-transition`** · **unconfirmed** · RBI Commercial Banks Credit Facilities Directions as of 28 November 2025, paragraph 32 (`cb-credit-2025-11`)
      What the November 2025 directions for commercial banks said about loans sanctioned earlier is not confirmed on the RBI's site. The RBI deleted the paragraph with effect from 1 April 2026, and the current text does not say how those loans are now treated.

## Also worth opening

RBI's document server blocks automated readers, so a person has to open these:

- [x] NBFC Annex II, not listed in `facts/documents.yaml`: file `347MDM30012026_AN2.pdf` in `rdocs/content/pdfs/` on the RBI's PDF server.
      75% LTV on the 30-day average? Yes, both match. Read by hand on 2026-12-23.
- [ ] Commercial bank Annex II, not listed in `facts/documents.yaml`: file `154MD28112025_AN2.pdf` in `rdocs/content/pdfs/` on the RBI's PDF server.
      the same? Not confirmed: it had nothing usable when opened by hand. No fact cites it.

## Added in session 4

- [ ] **41. `older-ltv-limit`**, 6 August 2020 to 31 March 2021 · RBI/2020-21/19 of 6 August 2020, paragraph 2 (`cb-2020-08`), from “This enhanced LTV ratio will be applicable up to”
      From 6 August 2020 to 31 March 2021, banks could lend up to 90 per cent of the value of gold jewellery on non-farm loans, to ease the effect of the pandemic. The circular does not say what happens to those loans after March 2021.
- [ ] **42. `older-ltv-limit`**, from 1 April 2021 · RBI/2020-21/19 of 6 August 2020, paragraph 2 (`cb-2020-08`), from “fresh gold loans sanctioned on and after April 1, 2021”
      For loans sanctioned from 1 April 2021, a bank could again lend at most 75 per cent of the value of gold jewellery on non-farm loans, whatever the loan size. Banks reportedly lent above 75 per cent on farm loans (see older-bank-farm-loans).
