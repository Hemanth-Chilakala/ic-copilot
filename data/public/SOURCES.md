# Public source documents

| Doc ID | File | What it is | Publisher copy | SHA-256 |
|---|---|---|---|---|
| D2 | `Tonbo_PriceBand_Advertisement.pdf` | Price-band advertisement for the Tonbo Imaging India Limited IPO, dated 12 October 2026, 6 pages (digital copy) | [JM Financial](https://live.jmfl.com/od/UploadedFiles/1ACACE31-A0DB-415D-B763-B1A5992D36D6.pdf) | `947211830c22f409884f24df2a43d88bb504f5d64861b4ae96fc3111a3a7ac7a` |

The PDF is **not stored in this repository**. Page 1 marks it "not for release, publication or
distribution directly or indirectly outside India", so `python scripts/fetch_sources.py` downloads the
publisher's copy into this folder and refuses it unless the SHA-256 matches. The case manifest pins the
same checksum, and ingestion fails if the file changes.

The sample outputs in `docs/sample-output/` and the idea deck include short excerpts of the
advertisement as citation evidence.

Page numbers in this repository refer to this 6-page copy. AU's data package contains the scanned
newspaper editions (Financial Express and Jansatta), which are paginated differently.

Not used: the 554-page red herring prospectus, the anchor intimation letter, the rating rationale,
AU's redacted Investment Policy extract, the capital-market exposure summary and AU's sample
outputs. Internal files must never be committed; `.gitignore` blocks `data/private/` and
`data/internal/`.
