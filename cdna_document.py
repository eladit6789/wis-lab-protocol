"""Generate cDNA synthesis protocol Word documents."""
from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH

from document_numbers import ROUNDING_NOTE, format_document_number


def add_heading(doc, text, level=1):
    """Add a heading to the document."""
    heading = doc.add_heading(text, level=level)
    return heading


def add_paragraph(doc, text, bold=False, italic=False):
    """Add a paragraph with optional formatting."""
    p = doc.add_paragraph(text)
    if bold or italic:
        for run in p.runs:
            if bold:
                run.bold = True
            if italic:
                run.italic = True
    return p


def add_table(doc, rows, cols, data=None):
    """Add a table to the document."""
    table = doc.add_table(rows=rows, cols=cols)
    table.style = 'Light Grid Accent 1'
    if data:
        for i, row_data in enumerate(data):
            for j, cell_data in enumerate(row_data):
                table.rows[i].cells[j].text = str(cell_data)
    return table


def generate_cdna_protocol(num_samples, rna_total_volume, calculations):
    """
    Generate a cDNA synthesis protocol Word document.

    Args:
        num_samples: Number of samples
        rna_total_volume: Total RNA volume per sample
        calculations: CdnaCalculations object with protocol details

    Returns:
        Document: Word document object
    """
    doc = Document()

    # Title
    title = doc.add_heading("cDNA Synthesis Protocol", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # Experiment overview
    add_heading(doc, "Experiment Overview", level=1)
    summary = calculations.summarize()
    number = format_document_number
    add_paragraph(doc, f"Number of samples: {summary['num_samples']}")
    add_paragraph(doc, f"RNA per sample: {number(summary['rna_amount_ng'])} ng, "
                       f"brought to {summary['rna_total_volume']} µL with DDW")
    add_paragraph(doc, "Using ABI commercial protocol for reverse transcription")
    add_paragraph(doc, ROUNDING_NOTE)

    add_heading(doc, "Step 1: Prepare RNA Samples", level=1)
    add_heading(doc, "Materials", level=2)
    add_paragraph(doc, f"• Total RNA ({number(summary['rna_amount_ng'])} ng per sample; typically 200–500 ng)")
    add_paragraph(doc, "• Nuclease-free water (DDW)")

    add_heading(doc, "Protocol", level=2)
    add_paragraph(doc, f"1. For each sample, combine the RNA and DDW volumes below to a total of {summary['rna_total_volume']} µL.")
    if summary["rna_samples"]:
        sample_data = [["Sample", "RNA concentration (ng/µL)", "RNA (µL)", "DDW (µL)"]]
        for sample in summary["rna_samples"]:
            sample_data.append([
                sample["name"], number(sample["concentration"]),
                number(sample["rna_volume"]), number(sample["water_volume"]),
            ])
        add_table(doc, len(sample_data), 4, sample_data)
    add_paragraph(doc, "2. Prepare samples in PCR tubes or a PCR plate.")

    add_heading(doc, "Step 2: Prepare cDNA Mix", level=1)
    add_heading(doc, "Master Mix Preparation", level=2)

    mix_vols = summary["master_mix_volumes"]
    add_paragraph(doc, f"Prepare master mix for {summary['mix_buffer_reactions']} reactions (accommodating {num_samples} samples + buffer):")
    add_paragraph(doc, "")

    # Master mix table
    mix_table_data = [
        ["Reagent", "Per Reaction (µL)", f"For {summary['mix_buffer_reactions']} reactions (µL)"],
        ["RT Buffer (10X)", number(summary["per_reaction"]["buffer"]), number(mix_vols["buffer"])],
        ["dNTPs (100 mM)", number(summary["per_reaction"]["dntp"]), number(mix_vols["dntp"])],
        [f"{summary['primer_name']} Primers (10 µM)", number(summary["per_reaction"]["random_primers"]), number(mix_vols["primers"])],
        ["Reverse Transcriptase Enzyme", number(summary["per_reaction"]["enzyme"]), number(mix_vols["enzyme"])],
        ["RNase Inhibitor", number(summary["per_reaction"]["rnase_inhibitor"]), number(mix_vols["rnase_inhibitor"])],
        ["Total mix per sample (before RNA)", number(summary["per_sample_mix_volume"]), ""],
    ]
    add_table(doc, len(mix_table_data), 3, mix_table_data)

    add_paragraph(doc, "")
    add_paragraph(doc, "Instructions:", bold=True)
    add_paragraph(doc, "1. Prepare the mix on ice in the listed order, adding RNase inhibitor after the enzyme.")
    add_paragraph(doc, f"2. Add {number(summary['per_sample_mix_volume'])} µL mix "
                       f"to each {summary['rna_total_volume']} µL prepared RNA sample.")

    # Add RNA and thermal cycling
    add_heading(doc, "cDNA Synthesis Reaction", level=2)
    add_paragraph(doc, f"1. Total reaction volume: {summary['total_reaction_volume']} µL.")
    add_paragraph(doc, "2. Mix gently by pipetting, then place samples in the thermal cycler.")

    # Thermal cycler program
    add_heading(doc, "Thermal Cycler Program", level=2)
    program = summary["thermal_cycler_program"]
    program_data = [["Step", "Temperature", "Duration", "Description"]]
    for i, step in enumerate(program, 1):
        program_data.append([
            str(i),
            f"{step['temperature']}°C",
            f"{step['duration']} {step['unit']}",
            step['description']
        ])
    add_table(doc, len(program_data), 4, program_data)
    add_paragraph(doc, "")
    add_paragraph(doc, "Transfer samples to thermal cycler and run the program above.")

    # Storage
    add_heading(doc, "Storage and Use", level=1)
    storage = summary["storage_instructions"]
    add_paragraph(doc, storage["use"])
    add_paragraph(doc, f"Short-term storage: {storage['short_term']}")
    add_paragraph(doc, f"Long-term storage: {storage['long_term']}")

    # Notes
    add_heading(doc, "Notes", level=1)
    add_paragraph(doc, "• All reagents must be kept on ice during preparation")
    add_paragraph(doc, "• Use nuclease-free tips and tubes to prevent RNA degradation")
    add_paragraph(doc, "• cDNA can be used immediately for qPCR or endpoint PCR")
    add_paragraph(doc, "• For best results, perform qPCR within 7 days or store at -15 to -25°C")

    return doc
