# Audit trail: Tonbo Imaging India Limited (case uses TEST DATA)

Chain check: intact (7 events, chain intact, head matches case state).

| Seq | Time | Actor | Action | Version | Detail |
|---|---|---|---|---|---|
| 1 | 2026-12-06T10:00:00+05:30 | system | ingest | 1 | doc_id=D2; file=Tonbo_PriceBand_Advertisement.pdf; sha256=947211830c22f409884f24df2a43d88bb504f5d64861b4ae96fc3111a3a7ac7a; confidentiality=Public |
| 2 | 2026-12-06T10:00:00+05:30 | system | extract | 1 | detail=54 fields extracted, 7 missing, 0 not located |
| 3 | 2026-12-06T10:00:00+05:30 | system | apply test scenario | 1 | detail=swapped_eps |
| 4 | 2026-12-06T10:00:00+05:30 | system | generate outputs | 1 | content_sha256=3a13b67ce17c2bbaa673e35f9ce4bf690a0e6551fbd966578b6f90c3e6718372; detail=22 exceptions; Automated conclusion blocked: 0 fail, 4 conditional, 6 manual review; policy version is representative, not AU's. The reviewer decides. |
| 5 | 2026-12-06T10:05:00+05:30 | DCM reviewer (demo) | correct value | 2 | field=eps_diluted_fy2024; before=62.61; after=13.63; reason=62.61 sits in the Basic EPS column; status=corrected; source_doc=D2; source_page=5; original_source=D2 p. 5, Basis for Offer Price: EPS > March 31, 2024 > Diluted EPS |
| 6 | 2026-12-06T10:05:00+05:30 | system | generate outputs | 2 | content_sha256=fed484578d5cc54c1ec35cd3eb6f3a1856d0ba657667ccac875a2c5c70e118c1; detail=18 exceptions; Automated conclusion blocked: 0 fail, 4 conditional, 6 manual review; policy version is representative, not AU's. The reviewer decides.; any prior approval reset |
| 7 | 2026-12-06T10:07:00+05:30 | DCM reviewer (demo) | approve draft | 2 | content_sha256=fed484578d5cc54c1ec35cd3eb6f3a1856d0ba657667ccac875a2c5c70e118c1; detail=Draft outputs approved for the Investment Committee. No investment decision is recorded. |
