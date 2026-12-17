from copy import deepcopy

from docx import Document
from docx.shared import Inches

from protocol_document import add_plate_layout, create_protocol_document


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
            document.add_paragraph(
                "This layout is independent of transfection calculations. "
                "Check that the assigned wells and calculated quantities agree."
            )
            available_width = (
                section.page_width - section.left_margin - section.right_margin
            )
            add_plate_layout(document, context, available_width)
        else:
            document.add_heading(f'{index}. Cell transfection', level=1)
            protocol_document = create_protocol_document(context)
            for element in protocol_document.element.body:
                if element.tag.endswith("}sectPr"):
                    continue
                document.element.body.insert_element_before(deepcopy(element), "w:sectPr")
    return document
