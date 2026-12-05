"""Drawing and document generation from structured design data (blueprint Part F).

- ``model``: the document model (title block, sections, tables).
- ``package``: builds a draft package (index, schedules, calculation reports) from a snapshot.
- ``render``: lays a document out as PDF or CSV.

Pure Python: no FastAPI or SQLAlchemy. Never computes engineering values, never fills in an
engineer's name, seal or signature, and never labels PDF or DXF output as DWG.
"""

DOCUMENT_ENGINE_VERSION = "1.1.0"
