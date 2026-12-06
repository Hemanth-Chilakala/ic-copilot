# Audit trail: Tonbo Imaging India Limited (case uses TEST DATA)

Chain check: intact (4 events, chain intact, head matches case state).

| Seq | Time | Actor | Action | Version | Detail |
|---|---|---|---|---|---|
| 1 | 2026-12-06T10:00:00+05:30 | system | ingest | 1 | doc_id=D2; file=Tonbo_PriceBand_Advertisement.pdf; sha256=947211830c22f409884f24df2a43d88bb504f5d64861b4ae96fc3111a3a7ac7a; confidentiality=Public |
| 2 | 2026-12-06T10:00:00+05:30 | system | extract | 1 | detail=54 fields extracted, 7 missing, 0 not located |
| 3 | 2026-12-06T10:00:00+05:30 | system | apply test scenario | 1 | detail=swapped_eps |
| 4 | 2026-12-06T10:00:00+05:30 | system | generate outputs | 1 | content_sha256=941a8929b142802e7623d27ab34dfee626cbb0f4f5cead06c6335b842969409d; test_data=True; detail=22 exceptions; Automated conclusion blocked: 0 fail, 4 conditional, 6 manual review; policy version is representative, not AU's. The reviewer decides. |
