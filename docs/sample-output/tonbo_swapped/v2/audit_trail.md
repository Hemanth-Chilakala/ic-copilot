# Audit trail: Tonbo Imaging India Limited (case uses TEST DATA)

Chain check: intact (7 events, chain intact, head matches case state).

| Seq | Time | Actor | Action | Version | Detail |
|---|---|---|---|---|---|
| 1 | 2026-12-06T10:00:00+05:30 | system | ingest | 1 | doc_id=D2; file=Tonbo_PriceBand_Advertisement.pdf; sha256=947211830c22f409884f24df2a43d88bb504f5d64861b4ae96fc3111a3a7ac7a; confidentiality=Public |
| 2 | 2026-12-06T10:00:00+05:30 | system | extract | 1 | detail=54 fields extracted, 7 missing, 0 not located |
| 3 | 2026-12-06T10:00:00+05:30 | system | apply test scenario | 1 | detail=swapped_eps |
| 4 | 2026-12-06T10:00:00+05:30 | system | generate outputs | 1 | content_sha256=941a8929b142802e7623d27ab34dfee626cbb0f4f5cead06c6335b842969409d; test_data=True; detail=22 exceptions; Automated conclusion blocked: 0 fail, 4 conditional, 6 manual review; policy version is representative, not AU's. The reviewer decides. |
| 5 | 2026-12-06T10:00:00+05:30 | system | publish outputs | 1 | files={'IPO_Working.xlsx': '2103db5c73c5367fac2ef4b8f7119c2d4a9f33ecf10aed397de804505793cc35', 'IC_Note_draft.docx': '8021e9315b8ea0b220a5a2f6a065fc26e9d19cdade166aa81851ce35e147307f', 'exception_report.md': '3da1194cf28ca2f3e9a58d55cc7d199231ba4f5609dedf9b2a20a05aa74578da', 'audit_trail.md': '24584ed251e95df53546a367c9c5480a8792d9d531a9cdeb13a8af352dc1a1be', 'exceptions.json': 'b8cda3acacded73fa6e4726d662629d84b4f37e2127f402a90d4c7ae136c3728', 'review.html': '70a300a0c69c956d86485c09480b2a36a447556c8092b2bb5bf73decce74874c'} |
| 6 | 2026-12-06T10:05:00+05:30 | DCM reviewer (demo) | correct value | 2 | field=eps_diluted_fy2024; before=62.61; before_status=extracted; before_test_data=True; after=13.63; status=corrected; after_test_data=False; reason=62.61 sits in the Basic EPS column; source_doc=D2; source_page=5; original_source=D2 p. 5, Basis for Offer Price: EPS > March 31, 2024 > Diluted EPS |
| 7 | 2026-12-06T10:05:00+05:30 | system | generate outputs | 2 | content_sha256=7d737d620420cb65e516a6b970fc0c48d257275955bed54960e86fa5353b11bd; test_data=True; detail=18 exceptions; Automated conclusion blocked: 0 fail, 4 conditional, 6 manual review; policy version is representative, not AU's. The reviewer decides.; any prior approval reset |
