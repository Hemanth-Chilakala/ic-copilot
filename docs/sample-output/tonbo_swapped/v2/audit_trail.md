# Audit trail: Tonbo Imaging India Limited (case uses TEST DATA)

Chain check: intact (7 events, chain intact, head matches case state).

| Seq | Time | Actor | Action | Version | Detail |
|---|---|---|---|---|---|
| 1 | 2026-12-06T10:00:00+05:30 | system | ingest | 1 | doc_id=D2; file=Tonbo_PriceBand_Advertisement.pdf; sha256=947211830c22f409884f24df2a43d88bb504f5d64861b4ae96fc3111a3a7ac7a; confidentiality=Public |
| 2 | 2026-12-06T10:00:00+05:30 | system | extract | 1 | detail=54 fields extracted, 7 missing, 0 not located |
| 3 | 2026-12-06T10:00:00+05:30 | system | apply test scenario | 1 | detail=swapped_eps |
| 4 | 2026-12-06T10:00:00+05:30 | system | generate outputs | 1 | content_sha256=941a8929b142802e7623d27ab34dfee626cbb0f4f5cead06c6335b842969409d; test_data=True; detail=22 exceptions; Automated conclusion blocked: 0 fail, 4 conditional, 6 manual review; policy version is representative, not AU's. The reviewer decides. |
| 5 | 2026-12-06T10:05:00+05:30 | DCM reviewer (demo) | correct value | 2 | field=eps_diluted_fy2024; before=62.61; after=13.63; reason=62.61 sits in the Basic EPS column; status=corrected; source_doc=D2; source_page=5; original_source=D2 p. 5, Basis for Offer Price: EPS > March 31, 2024 > Diluted EPS |
| 6 | 2026-12-06T10:05:00+05:30 | system | generate outputs | 2 | content_sha256=7d737d620420cb65e516a6b970fc0c48d257275955bed54960e86fa5353b11bd; test_data=True; detail=18 exceptions; Automated conclusion blocked: 0 fail, 4 conditional, 6 manual review; policy version is representative, not AU's. The reviewer decides.; any prior approval reset |
| 7 | 2026-12-06T10:07:00+05:30 | DCM reviewer (demo) | approve draft | 2 | content_sha256=7d737d620420cb65e516a6b970fc0c48d257275955bed54960e86fa5353b11bd; reviewed_files={'IPO_Working.xlsx': '00b72dd7ef5f46e0078e2991c261de4635441e350d2a4a16c02fdce087649da6', 'IC_Note_draft.docx': '9543442656eee24f2b92bd0823de75c380d0972d576faac48cdb303231b0ee57', 'exception_report.md': 'ad014a22ce029770d713f5f28b013db6e6da14b44ba86644083ef1510ff7c7a4', 'audit_trail.md': '05aa209b3478f3bb39ed14d414e5b4c5a312004d06465d8093148002f836aadc', 'exceptions.json': '09f4ec9bfd644937c0ad22ae597f7c772dd386e0b07ad9141d3e2ff86b9fd07b', 'review.html': '5b9936ed83b022ccc0ed1eb945ef2696ffcb2e24255d0ab31247493e9e54723c'}; detail=Draft outputs approved for the Investment Committee. No investment decision is recorded. |
