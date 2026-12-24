from copy import deepcopy

from docx import Document
from docx.shared import Inches

from protocol_document import add_plate_layout, create_protocol_document
from direct_zol import create_direct_zol_document


def _add_linked_well_table(document, context, sample_label):
    table = document.add_table(rows=1, cols=4)
    table.style = "Light Grid Accent 1"
    labels = [sample_label, "Source well", "Cell type", "Treatment"]
    for cell, label in zip(table.rows[0].cells, labels):
        cell.text = label
    for number, sample in enumerate(context["samples"], 1):
        cells = table.add_row().cells
        cells[0].text = f"{sample_label} {number}"
        cells[1].text = f"Plate {sample['plate']}, {sample['well']}"
        cells[2].text = sample["cell"] or "Not assigned"
        cells[3].text = sample["treatment"] or "Not assigned"


def create_experiment_document(experiment, contexts):
    document = Document()
    section = document.sections[0]
    section.top_margin = section.bottom_margin = Inches(0.5)
    section.left_margin = section.right_margin = Inches(0.6)
    document.add_heading(experiment["name"], 0)
    background_and_aim = "\n\n".join(
        experiment[field] for field in ("background", "aim")
        if experiment[field].strip()
    )
    for label, value in (("Background and Aim", background_and_aim),
                         ("Overall method", experiment["method"])):
        if value.strip():
            document.add_heading(label, level=1)
            document.add_paragraph(value)

    document.add_heading("Experiment steps", level=1)
    document.add_paragraph(
        "Review each protocol and confirm compatibility between steps before use. "
        "Custom steps are user-entered and have not been verified by the app."
    )
    for index, (step, context) in enumerate(zip(experiment["steps"], contexts), 1):
        if step["type"] == "custom":
            document.add_heading(f'{index}. {step["name"]}', level=1)
            document.add_paragraph("Custom step - user-entered; confirm before use.")
            document.add_paragraph(step["instructions"])
        elif step["type"] == "plate_layout":
            document.add_heading(f"{index}. Plate layout", level=1)
            has_link = any(
                item.get("type") == "transfection" and
                isinstance(item.get("link"), dict) and
                item["link"].get("source_layout_id") == step["id"]
                for item in experiment["steps"]
            )
            document.add_paragraph(
                "Only explicitly selected wells are linked to transfection steps; "
                "the layout may show additional wells. Review the selection in the "
                "experiment builder before use."
                if has_link else
                "This layout is independent of transfection calculations. "
                "Check that the assigned wells and calculated quantities agree."
            )
            available_width = (
                section.page_width - section.left_margin - section.right_margin
            )
            add_plate_layout(document, context, available_width)
        elif step["type"] == "rna_isolation":
            document.add_heading(f"{index}. RNA isolation - Direct-zol", level=1)
            document.add_paragraph(
                f"Selected wells from plate layout step {context['source_step']}; "
                "one separate sample per well. Confirm sample identity and compatibility. "
                "Samples must already be lysed; lysis is not performed by this step."
            )
            _add_linked_well_table(document, context, "Sample")
            protocol_document = create_direct_zol_document(context["protocol"])
            for element in protocol_document.element.body:
                if not element.tag.endswith("}sectPr"):
                    document.element.body.insert_element_before(deepcopy(element), "w:sectPr")
        else:
            document.add_heading(f'{index}. Cell transfection', level=1)
            protocol_document = create_protocol_document(context)
            for element in protocol_document.element.body:
                if element.tag.endswith("}sectPr"):
                    continue
                document.element.body.insert_element_before(deepcopy(element), "w:sectPr")
    return document
