# document_engine

Builds draft document packages from a project's structured data and renders them (blueprint
Part F, ADR 0009). Pure Python: no FastAPI or SQLAlchemy.

- `model.py`: `Document` = title block + sections (paragraphs, notices, tables).
- `package.py`: `PackageInput` (the stored snapshot) → package index, equipment / string /
  cable schedules and one calculation report per stored run. Notices list every gap.
- `render.py`: PDF (ReportLab, reproducible bytes) and CSV.
- `sld.py`: `SldDrawing` (boxes and wires) built from strings, inverters and cable runs, plus
  SVG output. One geometry feeds the SVG preview, the PDF sheet and the DXF (ADR 0010).
- `dxf.py`: DXF R2013 in millimetres with named layers (ezdxf), reproducible bytes.
- `package.py` also builds the unpriced bill of quantities from structured quantities.

Rules: never computes engineering values (it shows stored results), never fills in an
engineer's name, seal or signature, marks every page as a draft, and never labels PDF or DXF
output as DWG.
