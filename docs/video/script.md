# Video walkthrough: narration script

Length 2:58, about 138 words a minute. Voice: Microsoft Edge neural TTS (en-US-AndrewNeural, rate -6%). Captions are burned in and timed to the voice word by word.

| Time | Visual | Narration (captions) |
|---|---|---|
| 0:00 | slide1 | Two test holdings. Both display as 1.00%. Under PS2's below-1% rule, one extra share fails the check. |
| 0:10 | slide1 | This is IC Copilot, my idea for Problem Statement 2. |
| 0:15 | scope | Today, AU's DCM team builds each IPO working and committee note by hand. |
| 0:21 | scope | The proof of concept reads Tonbo's 6-page public advertisement and drafts the IPO Working, IC note, exception report and audit trail. |
| 0:32 | terminal | One command extracts 54 fields, each cited to its page. 7 required inputs, including anchor allocations, are flagged and left blank. |
| 0:44 | calc | Then the engine re-derives what the document prints. ₹700 at the cap ÷ diluted EPS of ₹8.88 = 78.83×, exactly as printed. |
| 0:57 | calc | 12 of the 14 figures checked match at printed precision. The 2 offer-for-sale amounts depend on the employee reservation, so they become exceptions. |
| 1:07 | swap | Now a planted error: FY2024 basic EPS, 62.61, lands in the diluted field. |
| 1:16 | swap | It's caught twice. The value sits outside its column, and the weighted average recomputes to 19.11 against a printed 10.95. |
| 1:27 | review | Both exceptions go to the reviewer. The automated compliance conclusion stays blocked. |
| 1:33 | audit | The reviewer enters 13.63 and a reason. The value matches the diluted cell on page 5. Version 2 is saved, version 1 is kept, and the change goes into the hash-chained log. |
| 1:47 | policy | Back to the two holdings. 572,820 shares is just below 1%, and passes. One more share is exactly 1%, and fails. |
| 1:59 | policy | Where the brief gives no operator, a result is conditional. Missing inputs go to manual review. |
| 2:07 | excel | In the IPO Working, every calculation is a live Excel formula, and Excel itself recalculates all 26 of them to the engine's values. |
| 2:17 | note | The committee note cites each fact, says 'not available' instead of guessing, and leaves the recommendation blank for the reviewer. |
| 2:26 | tests | 40 tests pass on Windows and Ubuntu, on every push. The extraction and calculation tests use an answer key typed by hand. |
| 2:35 | roadmap | Next: OCR for the scanned pages in English and Hindi, the full prospectus, where a model proposes and code accepts only cited spans, and AU's own templates and policy. |
| 2:48 | close | The ask: a shadow pilot on three completed DCM cases. The machine does the grind. The human makes every decision. |
