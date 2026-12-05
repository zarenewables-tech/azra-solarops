# ADR 0010: Template single-line diagram, bill of quantities and DXF export

- Status: accepted
- Date: 2026-12-05
- Sprint: 7 (part 2)
- Blueprint: Part F (drawings and documents), section 32 item 8

## Context

Sprint 7 needs a single-line diagram (SLD) that stays consistent with the structured equipment,
string and cable data, a bill of quantities (BOQ), and a CAD export proof of concept. The product
must not invent protection devices, ratings or quantities, and must never call its output DWG.

## Decision

- One geometry model (`Box`, `Wire`, `SldDrawing` in `services/document_engine/model.py`) is
  built by `sld.build_sld` from the package snapshot and rendered three ways: SVG (screen
  preview), a vector PDF sheet (ReportLab) and DXF (ezdxf, R2013, millimetres, named layers).
  The three outputs can't drift apart because they share the geometry.
- Layout is deterministic: PV array boxes per inverter input (column 0), inverters (column 1),
  then AC nodes placed by how many cable hops they are from an inverter tag, taken from the
  non-DC cable runs' from/to labels. Wires carry the cable run's label.
- The SLD is a **template**: protection, isolators, earthing, metering and ratings are not
  drawn, and the sheet says so. Missing inverters, strings or AC runs produce visible notes,
  never placeholder equipment.
- The BOQ lists only structured quantities (equipment quantities, modules from the string
  layout, string count, summed cable route lengths). It is unpriced. Mismatches and missing
  lengths produce notices.
- DXF output is reproducible: ezdxf's fixed-metadata option is set during write and the
  write-time stamp is stripped, so the same snapshot gives the same bytes. The title text says
  "DXF export. This is not a DWG file." Checked-by and approved-by stay blank.
- Generated SLD documents store the PDF plus `dxf_file_id` and `svg_file_id` (migration 0009).

## Consequences

- Engineers get a consistent draft diagram and quantities to start from, not an issuable
  drawing. Azra's title-block and template preferences (blueprint 32 item 8) are still needed.
- Native DWG is out of scope; CAD users open the DXF.
- Adding protection devices to the SLD later needs structured protection data first (a future
  sprint), not inference.
