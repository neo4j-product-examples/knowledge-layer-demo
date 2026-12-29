"""Generate the fictional Nordtrell Shipbuilding PDFs used by the demo.

Run from the repo root:
    uv run --with reportlab python setup/generate_documents.py

Output:
    data/documents/*.pdf          -> ingested into the Aura documents graph via Document Intelligence
    data/documents/upload/*.pdf   -> the ECP-2291 PDF uploaded live during the demo

All companies, people, part numbers, lots and alerts are fictional. Identifiers
(part numbers, heat lots, supplier names, alert id) must match
setup/load_databricks.sql exactly -- that is what lets the document graph link
to the Databricks virtual graph.
"""
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "documents"
UPLOAD = OUT / "upload"
OUT.mkdir(parents=True, exist_ok=True)
UPLOAD.mkdir(parents=True, exist_ok=True)

ss = getSampleStyleSheet()
BODY = ParagraphStyle("body", parent=ss["BodyText"], fontName="Helvetica", fontSize=9.5, leading=13.5, spaceAfter=6)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8, leading=10.5, textColor=colors.HexColor("#444444"))
H1 = ParagraphStyle("h1", parent=ss["Heading1"], fontName="Helvetica-Bold", fontSize=16, leading=20, spaceAfter=8)
H2 = ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=11.5, leading=15, spaceBefore=10, spaceAfter=5)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=8.8, leading=11.5, spaceAfter=0)
CELLB = ParagraphStyle("cellb", parent=CELL, fontName="Helvetica-Bold")


def P(text, style=BODY):
    return Paragraph(text, style)


def table(rows, widths, header=True):
    data = []
    for i, r in enumerate(rows):
        style = CELLB if (header and i == 0) else CELL
        data.append([Paragraph(str(c), style) for c in r])
    t = Table(data, colWidths=[w * inch for w in widths], repeatRows=1 if header else 0)
    st = [
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        st.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E6EBF0")))
    t.setStyle(TableStyle(st))
    return t


def kv(rows, widths=(1.9, 4.6)):
    data = [[Paragraph(f"<b>{k}</b>", CELL), Paragraph(str(v), CELL)] for k, v in rows]
    t = Table(data, colWidths=[w * inch for w in widths])
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F4F7")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def build(path, org, doc_no, title, story, rev="A"):
    def deco(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(0.75 * inch, 10.55 * inch, org)
        canvas.setFont("Helvetica", 8.5)
        canvas.drawRightString(7.75 * inch, 10.55 * inch, f"{doc_no}  Rev {rev}")
        canvas.setStrokeColor(colors.HexColor("#888888"))
        canvas.line(0.75 * inch, 10.45 * inch, 7.75 * inch, 10.45 * inch)
        canvas.setFont("Helvetica", 7.5)
        canvas.drawString(0.75 * inch, 0.5 * inch, f"{title}  |  Fictional document for demonstration purposes")
        canvas.drawRightString(7.75 * inch, 0.5 * inch, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(path), pagesize=letter, leftMargin=0.75 * inch, rightMargin=0.75 * inch,
                            topMargin=0.85 * inch, bottomMargin=0.8 * inch, title=title, author=org)
    doc.build(story, onFirstPage=deco, onLaterPages=deco)
    print("wrote", path.relative_to(ROOT))


NSB = "Nordtrell Shipbuilding"

# ---------------------------------------------------------------------------
# 1. Quality Assurance Provisions (the "light blue" requirements, by rule ID)
# ---------------------------------------------------------------------------
def quality_provisions():
    s = [
        P("Hull 14 Quality Assurance Provisions", H1),
        kv([
            ("Document", "NSB-QAP-14-001, Revision C"),
            ("Program", "Harlan-class Guided-Missile Destroyer, Hull 14"),
            ("Contract", "NSB-14-0114"),
            ("Effective date", "2026-01-15"),
            ("Owner", "Nordtrell Shipbuilding Quality Assurance"),
        ]),
        P("1. Purpose and scope", H2),
        P("This document sets the quality requirements that every Engineering Change Proposal (ECP), purchase, and "
          "material substitution on Hull 14 must satisfy. Each requirement has a rule identifier (QA-01 through QA-04). "
          "Reviewers and engineering approvers cite requirements by rule identifier."),
        P("2. Definitions", H2),
        P("<b>Pressure-boundary part:</b> any valve, fitting, pump casing, or piping component that contains seawater, "
          "fuel oil, or other fluid under pressure."),
        P("<b>Sub-tier supplier:</b> a supplier that sells material or components to one of Nordtrell's tier-1 suppliers, "
          "including foundries that supply castings."),
        P("<b>Heat lot:</b> the identified batch of molten metal from which a casting was poured."),
        P("<b>Material Alert:</b> a notice issued by Fleet Quality Assurance that names a supplier or foundry for "
          "nonconforming or suspected counterfeit material. An alert is <i>open</i> until Fleet Quality Assurance closes it."),
        P("<b>Independent material verification:</b> chemical analysis and positive material identification of a "
          "specific heat lot by an accredited laboratory that is independent of the supplier, performed under procedure "
          "NQP-IMV-01."),
        P("3. Requirements", H2),
        table([
            ["Rule", "Title", "Requirement"],
            ["QA-01", "Form, fit and function equivalence",
             "A substitute part shall be documented as equivalent in form, fit and function to the part it replaces, "
             "including interfaces, envelope, pressure rating and materials."],
            ["QA-02", "Cost and approval authority",
             "The cost impact of a change shall be within the authority of the approving role. Authority limits: "
             "Engineering Manager $15,000; Chief Engineer $50,000; Program Director $250,000 per change."],
            ["QA-03", "Schedule impact",
             "A change shall not cause a module integration milestone to be missed. Schedule impact is the supplier "
             "delivery time plus the duration of any verification activity the change requires."],
            ["QA-04", "Foundry named in an open Material Alert",
             "For every pressure-boundary casting the supplier shall identify the foundry and heat lot. A casting "
             "shall not be accepted for installation from a foundry named in an open Material Alert unless "
             "independent material verification under NQP-IMV-01 passes for that specific heat lot. A certificate issued "
             "solely by the foundry does not satisfy this requirement for such a casting."],
        ], [0.55, 1.5, 4.95]),
        P("4. Disposition of changes", H2),
        P("An ECP is dispositioned as one of: approve, approve conditionally, or reject. A change that fails a "
          "requirement shall not be approved as filed. A change may be <b>approved conditionally</b> when the "
          "deficiency can be cured by a verification activity defined in a Nordtrell procedure, and the cured "
          "schedule still meets QA-03. The conditions shall be recorded with the approval."),
        P("5. Related documents", H2),
        P("NQP-IMV-01 Independent Material Verification Procedure. Approved Supplier List extract ASL-2026-12. "
          "Material Alert 2026-0417."),
    ]
    build(OUT / "NSB-QAP-14-001_Hull14_Quality_Assurance_Provisions.pdf", NSB, "NSB-QAP-14-001",
          "Hull 14 Quality Assurance Provisions", s, rev="C")


# ---------------------------------------------------------------------------
# 2-3. Valve datasheets
# ---------------------------------------------------------------------------
def datasheet_a():
    s = [
        P("HV-4410-A Seawater Isolation Valve", H1),
        P("Halvorsen Valve Works, Erie, PA. Product datasheet DS-HV-4410-A, issued 2026-02-10."),
        kv([
            ("Nordtrell part number", "4410-A"),
            ("Manufacturer model", "HV-4410-A"),
            ("Description", "Seawater cooling isolation valve, 6 in. (DN150) flanged gate valve"),
            ("Body material", "ASTM B62 cast bronze (UNS C83600)"),
            ("Pressure class", "Class 150; maximum working pressure 225 psig"),
            ("Shell test pressure", "338 psig (1.5 x working pressure)"),
            ("Operating temperature", "-20 F to 200 F"),
            ("End connections", "Flanged, ASME B16.24 Class 150, 8 bolt holes"),
            ("Face-to-face length", "12.0 in."),
            ("Actuator interface", "ISO 5211 F10 mounting pad"),
            ("Weight", "118 lb"),
            ("Service", "Seawater cooling, naval shipboard"),
            ("Pressure-boundary part", "Yes (body is a pressure-boundary casting)"),
        ]),
        P("Casting source", H2),
        P("Body castings are poured by Calder Bronze &amp; Alloy, Pittsburgh, PA. For the Nordtrell Hull 14 order "
          "the body casting is from heat lot HL-CB-7781. The material test certificate for this heat lot is supplied "
          "with the valve."),
        P("Quality", H2),
        P("Halvorsen Valve Works operates under a quality system audited by Nordtrell Shipbuilding. "
          "Each valve is shell tested and seat tested before shipment."),
    ]
    build(OUT / "HV-4410-A_Datasheet_Halvorsen.pdf", "Halvorsen Valve Works", "DS-HV-4410-A",
          "HV-4410-A Seawater Isolation Valve datasheet", s)


def datasheet_b():
    s = [
        P("RV-4410-B Seawater Isolation Valve", H1),
        P("Ridgeway Flow Controls, Akron, OH. Product datasheet DS-RV-4410-B, issued 2026-03-02."),
        kv([
            ("Nordtrell part number", "4410-B"),
            ("Manufacturer model", "RV-4410-B"),
            ("Description", "Seawater cooling isolation valve, 6 in. (DN150) flanged gate valve"),
            ("Body material", "ASTM B62 cast bronze (UNS C83600)"),
            ("Pressure class", "Class 150; maximum working pressure 225 psig"),
            ("Shell test pressure", "338 psig (1.5 x working pressure)"),
            ("Operating temperature", "-20 F to 200 F"),
            ("End connections", "Flanged, ASME B16.24 Class 150, 8 bolt holes"),
            ("Face-to-face length", "12.0 in."),
            ("Actuator interface", "ISO 5211 F10 mounting pad"),
            ("Weight", "121 lb"),
            ("Service", "Seawater cooling, naval shipboard"),
            ("Pressure-boundary part", "Yes (body is a pressure-boundary casting)"),
            ("Standard lead time", "9 days from order for stocked bodies"),
        ]),
        P("Equivalence note", H2),
        P("RV-4410-B has the same envelope, flange pattern, actuator interface, pressure rating and body "
          "specification as Halvorsen model HV-4410-A. The weight differs by 3 lb. Ridgeway lists RV-4410-B as a "
          "form, fit and function alternate for HV-4410-A."),
        P("Casting source", H2),
        P("Body castings are purchased from an approved foundry. The heat lot and the foundry's material test "
          "certificate are supplied with each shipment."),
        P("Quality", H2),
        P("Each valve is shell tested and seat tested before shipment. Ridgeway Flow Controls is listed on the "
          "Nordtrell Approved Supplier List for valves."),
    ]
    build(OUT / "RV-4410-B_Datasheet_Ridgeway.pdf", "Ridgeway Flow Controls", "DS-RV-4410-B",
          "RV-4410-B Seawater Isolation Valve datasheet", s)


# ---------------------------------------------------------------------------
# 4-5. Material test certificates
# ---------------------------------------------------------------------------
def mtr_calder():
    s = [
        P("Material Test Certificate", H1),
        kv([
            ("Certificate number", "MTR-CB-7781-01"),
            ("Foundry", "Calder Bronze &amp; Alloy, Pittsburgh, PA"),
            ("Heat lot", "HL-CB-7781"),
            ("Pour date", "2026-05-14"),
            ("Material specification", "ASTM B62 (UNS C83600), cast bronze"),
            ("Product", "Valve body castings for model HV-4410-A (Nordtrell part 4410-A)"),
            ("Quantity", "6 castings"),
            ("Customer", "Halvorsen Valve Works"),
        ]),
        P("Chemical analysis (weight percent)", H2),
        table([
            ["Element", "Requirement", "Result"],
            ["Copper (Cu)", "84.0 - 86.0", "85.3"],
            ["Tin (Sn)", "4.0 - 6.0", "5.1"],
            ["Lead (Pb)", "4.0 - 6.0", "4.8"],
            ["Zinc (Zn)", "4.0 - 6.0", "4.6"],
            ["Nickel (Ni)", "1.0 max", "0.4"],
            ["Iron (Fe)", "0.30 max", "0.12"],
            ["Antimony (Sb)", "0.25 max", "0.04"],
        ], [2.0, 2.2, 2.0]),
        P("Mechanical properties", H2),
        P("Tensile strength 38 ksi (minimum 30 ksi). Yield strength 19 ksi (minimum 14 ksi). Elongation 26 percent "
          "(minimum 20 percent)."),
        P("Testing laboratory", H2),
        P("Analysis performed by Great Lakes Materials Testing Laboratory, an accredited laboratory independent of "
          "the foundry. Laboratory report GL-2026-05-3318, dated 2026-05-19."),
        P("Certification", H2),
        P("We certify that the material described above conforms to the stated specification. Certified by "
          "T. Whitcombe, Quality Manager, Calder Bronze &amp; Alloy. Date 2026-05-21."),
    ]
    build(OUT / "MTR_HL-CB-7781_Calder.pdf", "Calder Bronze & Alloy", "MTR-CB-7781-01",
          "Material Test Certificate HL-CB-7781", s)


def mtr_tidewater():
    s = [
        P("Material Test Certificate", H1),
        kv([
            ("Certificate number", "MTR-TW-0412-01"),
            ("Foundry", "Tidewater Foundry, Chesapeake, VA"),
            ("Heat lot", "HL-TW-0412"),
            ("Pour date", "2026-09-22"),
            ("Material specification", "ASTM B62 (UNS C83600), cast bronze"),
            ("Product", "Valve body castings for model RV-4410-B (Nordtrell part 4410-B)"),
            ("Quantity", "12 castings"),
            ("Customer", "Ridgeway Flow Controls"),
        ]),
        P("Chemical analysis (weight percent)", H2),
        table([
            ["Element", "Requirement", "Result"],
            ["Copper (Cu)", "84.0 - 86.0", "85.1"],
            ["Tin (Sn)", "4.0 - 6.0", "5.0"],
            ["Lead (Pb)", "4.0 - 6.0", "4.9"],
            ["Zinc (Zn)", "4.0 - 6.0", "4.7"],
            ["Nickel (Ni)", "1.0 max", "0.5"],
            ["Iron (Fe)", "0.30 max", "0.14"],
            ["Antimony (Sb)", "0.25 max", "0.05"],
        ], [2.0, 2.2, 2.0]),
        P("Mechanical properties", H2),
        P("Tensile strength 36 ksi (minimum 30 ksi). Yield strength 18 ksi (minimum 14 ksi). Elongation 24 percent "
          "(minimum 20 percent)."),
        P("Testing laboratory", H2),
        P("Analysis performed in the Tidewater Foundry in-house laboratory. No independent laboratory report is "
          "attached."),
        P("Certification", H2),
        P("We certify that the material described above conforms to the stated specification. Certified by "
          "R. Lindqvist, Quality Manager, Tidewater Foundry. Date 2026-09-29."),
    ]
    build(OUT / "MTR_HL-TW-0412_Tidewater.pdf", "Tidewater Foundry", "MTR-TW-0412-01",
          "Material Test Certificate HL-TW-0412", s)


# ---------------------------------------------------------------------------
# 6. Receiving inspection record (the three other Tidewater parts on Hull 14)
# ---------------------------------------------------------------------------
def receiving_record():
    s = [
        P("Receiving Inspection Record", H1),
        kv([
            ("Record number", "RIR-2026-1125"),
            ("Supplier", "Corvane Marine Fittings, Norfolk, VA"),
            ("Receiving location", "Nordtrell Shipbuilding Stores"),
            ("Hull", "Hull 14"),
            ("Prepared by", "Receiving Inspection, Nordtrell Quality Assurance"),
        ]),
        P("Parts received", H2),
        table([
            ["Nordtrell part", "Description", "Purchase order", "Received", "Foundry", "Heat lot", "Destination"],
            ["3320-A", "Bronze gate valve, seawater", "PO-9002", "2026-11-25", "Tidewater Foundry", "HL-TW-0409",
             "Module 4, Seawater Cooling"],
            ["3325-A", "Bronze check valve, seawater", "PO-9003", "2026-11-27", "Tidewater Foundry", "HL-TW-0411",
             "Module 4, Seawater Cooling"],
            ["5107-C", "Bronze pipe fitting, seawater (6 units)", "PO-9005", "2026-10-08", "Tidewater Foundry",
             "HL-TW-0398", "Module 6, Auxiliary Machinery"],
        ], [0.7, 1.35, 0.75, 0.8, 1.05, 0.9, 1.45]),
        P("Inspection results", H2),
        P("Visual and dimensional inspection of all three parts: accepted. Supplier material test certificates were "
          "present and reviewed for completeness. No independent material verification was performed on receipt. "
          "Parts 3320-A and 3325-A were placed in stores. Part 5107-C was released to Module 6 and installed."),
        P("Notes", H2),
        P("Foundry and heat lot were recorded from the supplier's certificate. The certificates were issued by the "
          "foundry."),
    ]
    build(OUT / "RIR-2026-1125_Corvane_Receiving_Inspection.pdf", NSB, "RIR-2026-1125",
          "Receiving Inspection Record RIR-2026-1125", s)


# ---------------------------------------------------------------------------
# 7. Material Alert
# ---------------------------------------------------------------------------
def alert_bulletin():
    s = [
        P("Material Alert 2026-0417", H1),
        kv([
            ("Alert number", "2026-0417"),
            ("Issued by", "Fleet Quality Assurance"),
            ("Issue date", "2026-11-11"),
            ("Status", "Open"),
            ("Type", "Counterfeit / nonconforming material"),
            ("Subject", "Nonconforming bronze heat lots, Tidewater Foundry, Chesapeake, VA"),
        ]),
        P("Summary", H2),
        P("Metallurgical testing found copper-alloy heat lots from Tidewater Foundry that do not meet ASTM B62 "
          "chemistry. Counterfeit or substituted material is suspected. The foundry's own certificates for the "
          "affected lots stated conforming results."),
        P("Affected heat lots", H2),
        table([
            ["Heat lot", "Foundry"],
            ["HL-TW-0398", "Tidewater Foundry"],
            ["HL-TW-0409", "Tidewater Foundry"],
            ["HL-TW-0411", "Tidewater Foundry"],
            ["HL-TW-0412", "Tidewater Foundry"],
        ], [2.0, 3.0]),
        P("Required actions", H2),
        P("1. Do not use pressure-boundary parts cast from the affected heat lots until independent material "
          "verification confirms the material conforms."),
        P("2. Identify every part on every hull cast from the affected heat lots and from Tidewater Foundry, "
          "including parts already installed, and report them to Quality Assurance."),
        P("3. Certificates issued by the foundry shall not be accepted as evidence of conformance for the affected "
          "lots."),
        P("4. This alert remains open until Fleet Quality Assurance issues a closure notice."),
    ]
    build(OUT / "Alert_2026-0417_Tidewater_Foundry.pdf", "Fleet Quality Assurance", "ALERT-2026-0417",
          "Material Alert 2026-0417", s)


# ---------------------------------------------------------------------------
# 8. Approved Supplier List extract
# ---------------------------------------------------------------------------
def supplier_list():
    s = [
        P("Approved Supplier List Extract", H1),
        P("Extract ASL-2026-12, issued 2026-12-01, for commodities used in the Seawater Cooling and "
          "Auxiliary Machinery modules."),
        table([
            ["Supplier", "Tier", "Commodity", "Qualification", "Last audit", "Approved sub-tier suppliers"],
            ["Halvorsen Valve Works, Erie, PA", "1", "Valves", "Approved", "2026-02-24",
             "Calder Bronze &amp; Alloy (bronze castings)"],
            ["Ridgeway Flow Controls, Akron, OH", "1", "Valves", "Approved", "2026-03-18",
             "Tidewater Foundry (bronze castings)"],
            ["Corvane Marine Fittings, Norfolk, VA", "1", "Fittings and valves", "Approved", "2026-04-09",
             "Tidewater Foundry (bronze castings)"],
            ["Brightwater Pump Co, Milwaukee, WI", "1", "Pumps and gearing", "Approved", "2026-01-28",
             "Calder Bronze &amp; Alloy (pump casings)"],
            ["Tidewater Foundry, Chesapeake, VA", "2", "Bronze castings", "Approved; under Material Alert 2026-0417",
             "2025-10-14", "None"],
            ["Calder Bronze &amp; Alloy, Pittsburgh, PA", "2", "Bronze castings", "Approved", "2026-03-03", "None"],
        ], [1.5, 0.4, 0.9, 1.35, 0.75, 2.1]),
        P("Notes", H2),
        P("Approval means the supplier meets the qualification requirements for the listed commodity. It does not "
          "replace the part-level requirements in NSB-QAP-14-001. A supplier shown as under a Material Alert remains "
          "listed until Fleet Quality Assurance and Nordtrell Quality Assurance decide otherwise."),
    ]
    build(OUT / "ASL-2026-12_Approved_Supplier_List_Extract.pdf", NSB, "ASL-2026-12",
          "Approved Supplier List extract", s)


# ---------------------------------------------------------------------------
# 9. Independent material verification procedure
# ---------------------------------------------------------------------------
def imv_procedure():
    s = [
        P("Independent Material Verification Procedure", H1),
        kv([
            ("Document", "NQP-IMV-01, Revision B"),
            ("Effective date", "2026-02-01"),
            ("Owner", "Nordtrell Shipbuilding Quality Assurance"),
            ("Applies to", "Bronze pressure-boundary castings"),
        ]),
        P("1. Purpose", H2),
        P("This procedure defines independent material verification, which confirms the chemistry of a specific "
          "heat lot without relying on the supplier's own certificate. It is the verification activity referred to "
          "in requirement QA-04 of NSB-QAP-14-001."),
        P("2. When it is required", H2),
        P("Independent material verification is required before acceptance of a pressure-boundary casting when the "
          "foundry is named in an open Material Alert."),
        P("3. Method", H2),
        P("A sample from the specific heat lot is sent to an accredited laboratory independent of the supplier. The "
          "laboratory performs positive material identification (X-ray fluorescence) and chemical analysis (optical "
          "emission spectrometry) against ASTM B62 (UNS C83600) limits."),
        P("4. Duration and cost", H2),
        P("Typical duration is 5 days, from sample shipment to the laboratory report. Typical cost is $4,200 per "
          "heat lot."),
        P("5. Acceptance", H2),
        P("The heat lot passes when every element is within ASTM B62 limits. The part is released only after a "
          "passing report is filed. A failing result requires rejection of the heat lot and notification of Quality Assurance."),
        P("6. Records", H2),
        P("The laboratory report and release decision are retained for the life of the hull."),
    ]
    build(OUT / "NQP-IMV-01_Independent_Material_Verification.pdf", NSB, "NQP-IMV-01",
          "Independent Material Verification Procedure", s, rev="B")


# ---------------------------------------------------------------------------
# ECP-2291 (the live upload; "orange")
# ---------------------------------------------------------------------------
def ecp():
    s = [
        P("Engineering Change Proposal ECP-2291", H1),
        kv([
            ("ECP number", "ECP-2291"),
            ("Title", "Valve substitution, seawater cooling isolation valve"),
            ("Hull / module", "Hull 14, Module 4 (Seawater Cooling)"),
            ("Originator", "Purchasing, Nordtrell Shipbuilding"),
            ("Date submitted", "2026-12-07"),
            ("Priority", "Urgent, schedule driven"),
        ]),
        P("1. Reason for change", H2),
        P("The seawater cooling isolation valve for Module 4 (part 4410-A, supplier Halvorsen Valve Works, purchase "
          "order PO-9001) is delayed. Current delivery is 41 days away. The Module 4 integration milestone is 19 "
          "days away. Purchasing has identified a substitute valve available in 9 days."),
        P("2. Proposed change", H2),
        table([
            ["", "Current", "Proposed"],
            ["Part number", "4410-A (model HV-4410-A)", "4410-B (model RV-4410-B)"],
            ["Supplier", "Halvorsen Valve Works, Erie, PA", "Ridgeway Flow Controls, Akron, OH"],
            ["Unit price", "$36,100", "$38,400"],
            ["Delivery", "41 days", "9 days"],
            ["Affected assembly", "Module 4, Seawater Cooling", "Module 4, Seawater Cooling"],
        ], [1.6, 2.7, 2.7]),
        P("Cost impact: +$2,300 per valve (1 valve required). Schedule impact: delivery 32 days earlier than the "
          "current purchase order."),
        P("3. Equivalence statement", H2),
        P("Purchasing and Engineering have compared the Ridgeway datasheet DS-RV-4410-B with the Halvorsen "
          "datasheet DS-HV-4410-A. The substitute is equivalent in form, fit and function: same body specification "
          "(ASTM B62), 6 in. Class 150 flanged connection, 225 psig working pressure, and ISO 5211 F10 actuator "
          "interface."),
        P("4. Documentation", H2),
        P("Supplier quote, datasheet DS-RV-4410-B, and Ridgeway Flow Controls' listing on the Approved Supplier "
          "List are attached. Paperwork is complete."),
        P("5. Signatures", H2),
        table([
            ["Role", "Name", "Date"],
            ["Originator (Purchasing)", "D. Okafor", "2026-12-07"],
            ["Engineering review", "M. Tran", "2026-12-07"],
            ["Chief Engineer (approval)", "Pending", ""],
        ], [2.6, 2.6, 1.8]),
    ]
    build(UPLOAD / "ECP-2291_Valve_Substitution.pdf", NSB, "ECP-2291",
          "Engineering Change Proposal ECP-2291", s)


if __name__ == "__main__":
    quality_provisions()
    datasheet_a()
    datasheet_b()
    mtr_calder()
    mtr_tidewater()
    receiving_record()
    alert_bulletin()
    supplier_list()
    imv_procedure()
    ecp()
