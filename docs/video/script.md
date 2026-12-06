# Video walkthrough: narration script

Length 3:05. Voice: Microsoft Edge neural TTS (en-US-AndrewNeural, rate -6%). Captions are burned in.

| Time | Visual | Narration |
|---|---|---|
| 0:00 | slide1 | Two bank holdings. Both display as 1.00%. |
| 0:05 | slide1 | AU's policy: the bank's holding must stay below 1%. Only one of them passes. |
| 0:11 | slide1 | This is IC Copilot, my idea for Problem Statement 2. |
| 0:16 | slide2 | Today, AU's Debt Capital Markets team appraises each IPO by hand. |
| 0:21 | slide2 | For Tonbo Imaging: a 554-page prospectus, anchor data, the Investment Policy, an Excel working and a committee note. |
| 0:31 | slide2 | IC Copilot drafts all four outputs and labels every entry: an extracted fact with its page, a system calculation, or narrative written only from verified records. |
| 0:43 | terminal | And it already runs. On Tonbo's public price-band advertisement, one command extracts 54 fields, each cited to its page. |
| 0:53 | terminal | 7 mandatory fields the document doesn't contain, such as the anchor book, are flagged and left blank. Nothing is guessed. |
| 1:01 | calc | Then the engine re-derives what the document prints. ₹700 ÷ diluted EPS of ₹8.88 = 78.83×, exactly as printed. |
| 1:13 | calc | 12 of 14 printed figures reproduce. The two offer-for-sale amounts carry an employee-discount footnote, so they become exceptions, not accepted numbers. |
| 1:23 | swap | Now a planted error: FY2024 basic EPS, 62.61, lands in the diluted field. |
| 1:31 | swap | It's caught twice. The value sits outside its column, and the weighted average recomputes to 19.11 against a printed 10.95. |
| 1:42 | audit | The reviewer corrects it with a reason, accepted only because the value is found in its own cell. Version 2 is generated, version 1 is kept, and every step goes into a hash-chained audit log. |
| 1:55 | policy | Back to the two holdings. 572,820 shares is just below 1%, and passes. One more share equals the limit, and fails. |
| 2:07 | policy | Where AU's brief gives no operator, the result is conditional, and the automated conclusion stays blocked. The reviewer decides. |
| 2:16 | excel | The IPO Working uses live Excel formulas, and Excel itself recalculates all 26 of them to the engine's values. |
| 2:25 | note | The committee note labels every paragraph, says 'not available' instead of guessing, and leaves the recommendation blank. |
| 2:32 | tests | 28 tests pass on Windows and Ubuntu, on every push, against an answer key typed by hand from the advertisement. |
| 2:40 | slide8 | Prototype phase: OCR for scanned pages in English and Hindi, the full prospectus with a local model whose fields need a cited span, and AU's own templates and policy. |
| 2:53 | slide8 | The ask: a shadow pilot on three completed DCM cases. |
| 2:58 | close | IC Copilot. The machine does the grind. The human makes every decision. |
