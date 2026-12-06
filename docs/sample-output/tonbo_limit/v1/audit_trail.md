# Audit trail: Tonbo Imaging India Limited (case uses TEST DATA)

Chain check: intact (4 events, chain intact, head matches case state).

| Seq | Time | Actor | Action | Version | Detail |
|---|---|---|---|---|---|
| 1 | 2026-12-06T10:00:00+05:30 | system | ingest | 1 | doc_id=D2; file=Tonbo_PriceBand_Advertisement.pdf; sha256=947211830c22f409884f24df2a43d88bb504f5d64861b4ae96fc3111a3a7ac7a; confidentiality=Public |
| 2 | 2026-12-06T10:00:00+05:30 | system | extract | 1 | detail=54 fields extracted, 7 missing, 0 not located |
| 3 | 2026-12-06T10:00:00+05:30 | system | apply test scenario | 1 | detail=holding_at_limit |
| 4 | 2026-12-06T10:00:00+05:30 | system | generate outputs | 1 | content_sha256=52f3ad9c979f0cc997a78cf33a6bd75e6c72631fdec66fbe5265dd9bff42dc8e; detail=19 exceptions; Automated conclusion blocked: 1 fail, 4 conditional, 6 manual review; policy version is representative, not AU's. The reviewer decides. |
