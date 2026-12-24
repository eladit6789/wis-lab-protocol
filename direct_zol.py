"""Direct-zol Miniprep calculations and protocol for pre-lysed samples."""

import math

from docx import Document

from document_numbers import ROUNDING_NOTE, format_document_number


SOURCE = "Zymo Research Direct-zol RNA Miniprep manual, R2050–R2053, pp. 1, 5 and 7."


def build_direct_zol_protocol(num_samples, lysate_volume, elution_volume, dnase,
                              number_formatter=None):
    """Build a protocol for equal volumes of TRIzol-lysed samples."""
    number = number_formatter or (lambda value: f"{value:g}")
    if isinstance(num_samples, bool) or not isinstance(num_samples, int) or num_samples < 1:
        raise ValueError("Number of samples must be a positive whole number.")
    if not math.isfinite(lysate_volume) or lysate_volume <= 0:
        raise ValueError("Lysate volume must be a positive finite number.")
    if not math.isfinite(elution_volume) or elution_volume < 25:
        raise ValueError("Elution volume must be at least 25 µL.")
    if not isinstance(dnase, bool):
        raise ValueError("Select whether to include DNase treatment.")

    mixture_volume = lysate_volume * 2
    amounts = [
        ("Ethanol (95–100%)", lysate_volume),
        ("Direct-zol RNA PreWash, prepared", 800),
        ("RNA Wash Buffer, prepared", 1100 if dnase else 700),
        ("DNase/RNase-free water for elution", elution_volume),
    ]
    if dnase:
        amounts.extend([
            ("Reconstituted DNase I (6 U/µL)", 5),
            ("DNA Digestion Buffer", 75),
        ])
    try:
        totals_are_finite = all(math.isfinite(volume * num_samples) for _, volume in amounts)
    except OverflowError:
        totals_are_finite = False
    if not math.isfinite(mixture_volume) or not totals_are_finite:
        raise ValueError("The entered quantities are too large to calculate.")

    reagents = [
        {"name": name, "per_sample": volume, "total": volume * num_samples}
        for name, volume in amounts
    ]
    preparation = [
        "Use samples already lysed in TRIzol or a compatible reagent. "
        "The entered volume is the entire lysate mixture per sample, not just added TRIzol.",
        "Each column has a 50 µg total RNA binding capacity. Check the expected yield "
        "against the kit manual before processing.",
        "Use RNase-free tubes and consumables. Handle phenol-containing lysate and waste "
        "according to institutional safety procedures and the reagent safety data sheet.",
        "Before use, prepare the PreWash and RNA Wash Buffer concentrates with ethanol "
        "according to the kit bottle or manual (page 5).",
    ]
    if dnase:
        preparation.append(
            "Reconstitute the supplied DNase I as directed in the kit manual before use."
        )
    else:
        preparation.append(
            "On-column DNase treatment is omitted; residual DNA may remain. "
            "The manufacturer recommends DNase treatment."
        )

    steps = [
        f"For each sample, mix {number(lysate_volume)} µL lysate thoroughly with "
        f"{number(lysate_volume)} µL 95–100% ethanol.",
        f"Load the {number(mixture_volume)} µL mixture onto one spin column in a collection tube. "
        f"Load no more than 700 µL at a time; centrifuge and reload as needed "
        f"({math.ceil(mixture_volume / 700)} load(s) per sample). "
        "Discard flow-through and place the column in a new collection tube after loading.",
    ]
    if dnase:
        steps.extend([
            "Add 400 µL prepared RNA Wash Buffer to the column and centrifuge.",
            "For each sample, gently mix 5 µL reconstituted DNase I (6 U/µL) "
            "with 75 µL DNA Digestion Buffer in an RNase-free tube. "
            "Apply the 80 µL mixture directly to the column matrix.",
            "Incubate the column at room temperature (20–30°C) for 15 minutes.",
        ])
    steps.extend([
        "Add 400 µL prepared Direct-zol RNA PreWash and centrifuge; discard the "
        "flow-through. Repeat this wash once more.",
        "Add 700 µL prepared RNA Wash Buffer and centrifuge for 1 minute. "
        "Transfer the column carefully to an RNase-free tube, avoiding wash-buffer carryover.",
        f"Apply {number(elution_volume)} µL DNase/RNase-free water directly to the column "
        "matrix and centrifuge to elute the RNA. Use immediately or store frozen.",
    ])
    return {
        "num_samples": num_samples,
        "lysate_volume": lysate_volume,
        "elution_volume": elution_volume,
        "dnase": dnase,
        "reagents": reagents,
        "preparation": preparation,
        "steps": steps,
        "source": SOURCE,
    }


def create_direct_zol_document(protocol):
    """Create a Word document from the same protocol shown in the browser."""
    doc = Document()
    doc.add_heading("RNA Isolation: Direct-zol Miniprep", 0)
    doc.add_paragraph(f"Samples: {protocol['num_samples']}")
    doc.add_paragraph(f"TRIzol lysate per sample: {format_document_number(protocol['lysate_volume'])} µL")
    doc.add_paragraph(f"DNase treatment: {'Included' if protocol['dnase'] else 'Omitted'}")
    doc.add_paragraph(ROUNDING_NOTE)
    doc.add_heading("Before starting", level=1)
    for note in protocol["preparation"]:
        doc.add_paragraph(note, style="List Bullet")
    doc.add_heading("Reagent quantities", level=1)
    doc.add_paragraph("Totals are for the selected number of samples, without excess.")
    table = doc.add_table(rows=1, cols=3)
    table.style = "Light Grid Accent 1"
    for cell, label in zip(table.rows[0].cells, ("Reagent", "Per sample (µL)", "Total (µL)")):
        cell.text = label
    for reagent in protocol["reagents"]:
        cells = table.add_row().cells
        cells[0].text = reagent["name"]
        cells[1].text = format_document_number(reagent["per_sample"])
        cells[2].text = format_document_number(reagent["total"])
    doc.add_heading("Procedure", level=1)
    doc.add_paragraph(
        "Work at room temperature. Centrifuge at 10,000–16,000 × g for 30 seconds "
        "unless a different time is specified."
    )
    word_steps = build_direct_zol_protocol(
        protocol["num_samples"], protocol["lysate_volume"], protocol["elution_volume"],
        protocol["dnase"], format_document_number
    )["steps"]
    for step in word_steps:
        doc.add_paragraph(step, style="List Number")
    doc.add_paragraph(f"Source: {protocol['source']}")
    return doc
