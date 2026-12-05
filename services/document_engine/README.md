# document_engine

Builds draft document packages from a project's structured data and renders them (blueprint
Part F, ADR 0009). Pure Python: no FastAPI or SQLAlchemy.

- `model.py`: `Document` = title block + sections (paragraphs, notices, tables).
- `package.py`: `PackageInput` (the stored snapshot) → package index, equipment / string /
  cable schedules and one calculation report per stored run. Notices list every gap.
- `render.py`: PDF (ReportLab, reproducible bytes) and CSV.

Rules: never computes engineering values (it shows stored results), never fills in an
engineer's name, seal or signature, marks every page as a draft, and never labels PDF or DXF
output as DWG.
