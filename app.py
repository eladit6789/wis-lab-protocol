import io
import json
import math
import os
from datetime import datetime, timedelta
from pathlib import Path

from flask import Flask, render_template, request, send_file
from werkzeug.datastructures import MultiDict
from werkzeug.utils import secure_filename

from hbs_calculations import calculate_hbs_master_mix
from hbs_procedure import build_hbs_procedure
from jetpei_calculations import calculate_jetpei_master_mix
from jetpei_procedure import build_jetpei_procedure
from jetprime_procedure import build_jetprime_procedure
from protocol_document import create_protocol_document
from experiment_document import create_experiment_document
from jetprime_calculations import (
    calculate_group_master_mix,
    calculate_number_of_plates
)
from plate_layout import PLATE_FORMATS, build_manual_plate_layouts
from cdna_calculations import CdnaCalculations, CdnaCalculationError
from cdna_document import generate_cdna_protocol
from dilution_calculations import DilutionCalculations, DilutionCalculationError
from direct_zol import build_direct_zol_protocol, create_direct_zol_document
from feedback import feedback

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("FEEDBACK_SESSION_SECRET"),
    FEEDBACK_DATABASE_URL=os.environ.get("FEEDBACK_DATABASE_URL"),
    FEEDBACK_RESEND_API_KEY=os.environ.get("FEEDBACK_RESEND_API_KEY"),
    FEEDBACK_FROM_EMAIL=os.environ.get("FEEDBACK_FROM_EMAIL"),
    FEEDBACK_TO_EMAIL=os.environ.get("FEEDBACK_TO_EMAIL"),
    FEEDBACK_ADMIN_PASSWORD_HASH=os.environ.get("FEEDBACK_ADMIN_PASSWORD_HASH"),
    FEEDBACK_ALLOW_LOCAL_SQLITE=os.environ.get("FEEDBACK_ALLOW_LOCAL_SQLITE") == "1",
    FEEDBACK_TRUST_ONE_PROXY=os.environ.get("FEEDBACK_TRUST_ONE_PROXY") == "1",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("FEEDBACK_INSECURE_LOCAL") != "1",
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
)
app.register_blueprint(feedback)

METHOD_TEMPLATE_FILES = {
    "jetprime": "jetprime_template.json",
    "lipofectamine": "lipofectamine_template.json",
    "hbs": "hbs_template.json",
    "jetpei": "jetpei_template.json"
}


def _load_method_template(method_id):
    template_name = METHOD_TEMPLATE_FILES.get(method_id)
    if template_name is None:
        raise ValueError("Unknown transfection method.")
    with Path(__file__).with_name(template_name).open(
        encoding="utf-8"
    ) as template_file:
        return json.load(template_file)


def _template_float(value, fallback, label):
    if value is None:
        value = fallback
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} in the method template must be a number.")
    if not math.isfinite(number):
        raise ValueError(f"{label} in the method template must be finite.")
    return number


def _read_experiment_settings(form, defaults):
    strains = [value.strip() for value in form.getlist("strains")]
    treatments = [
        value.strip() for value in form.getlist("treatments")
    ]

    if not strains or any(not strain for strain in strains):
        raise ValueError("Enter at least one cell strain; do not leave a strain blank.")
    if not treatments or any(not treatment for treatment in treatments):
        raise ValueError(
            "Enter at least one treatment; do not leave a treatment blank."
        )

    replicate_value = form.get(
        "technical_replicates",
        str(defaults["technical_replicates"])
    ).strip()
    try:
        technical_replicates = int(replicate_value)
    except ValueError:
        raise ValueError("Technical replicates must be a whole number of at least 1.")
    if technical_replicates < 1:
        raise ValueError("Technical replicates must be a whole number of at least 1.")

    return strains, treatments, technical_replicates


def _read_calculation_setting(form, name, label, default, allow_zero):
    value = form.get(name, str(default)).strip()
    try:
        number = float(value)
    except ValueError:
        raise ValueError(f"{label} must be a number.")

    if not math.isfinite(number):
        raise ValueError(f"{label} must be a finite number.")
    is_invalid = number < 0 if allow_zero else number <= 0
    if is_invalid:
        if allow_zero:
            raise ValueError(f"{label} cannot be negative.")
        raise ValueError(f"{label} must be greater than zero.")

    return number


def _read_optional_positive_number(form, name, label):
    value = form.get(name, "").strip()
    if not value:
        return None

    try:
        number = float(value)
    except ValueError:
        raise ValueError(f"{label} must be a number.")
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"{label} must be a finite number greater than zero.")
    return number


def _read_optional_nonnegative_number(form, name, label):
    value = form.get(name, "").strip()
    if not value:
        return None

    try:
        number = float(value)
    except ValueError:
        raise ValueError(f"{label} must be a number.")
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{label} cannot be negative.")
    return number


def _read_incubation_settings(form, defaults):
    incubation_time_hours = _read_optional_positive_number(
        form, "incubation_time_hours", "Incubation time"
    )
    temperature_celsius = _read_calculation_setting(
        form, "temperature_celsius",
        "Temperature",
        defaults["temperature_celsius"],
        False
    )
    co2_percent = _read_calculation_setting(
        form, "co2_percent",
        "CO2 concentration",
        defaults["co2_percent"],
        True
    )
    if co2_percent > 100:
        raise ValueError("CO2 concentration must be between 0 and 100%.")
    return incubation_time_hours, temperature_celsius, co2_percent


def _read_protocol_metadata(form, default_protocol_name):
    protocol_name = form.get(
        "protocol_name", default_protocol_name
    ).strip()
    if not protocol_name:
        raise ValueError("Protocol name cannot be blank.")

    experimental_date = form.get("experimental_date", "").strip()
    if experimental_date:
        try:
            datetime.strptime(experimental_date, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Enter the experimental date using the date picker.")

    return protocol_name, experimental_date


def _read_treatment_nucleic_acids(form, treatment_index, treatment):
    names = form.getlist(f"acid_name_{treatment_index}")
    amounts = form.getlist(f"acid_amount_{treatment_index}")
    concentrations = form.getlist(
        f"acid_concentration_{treatment_index}"
    )
    row_count = max(len(names), len(amounts), len(concentrations))

    nucleic_acids = []
    for row_index in range(row_count):
        name = names[row_index].strip() if row_index < len(names) else ""
        amount = amounts[row_index].strip() if row_index < len(amounts) else ""
        concentration = (
            concentrations[row_index].strip()
            if row_index < len(concentrations)
            else ""
        )
        if not name and not amount and not concentration:
            continue
        if name and amount and not concentration:
            raise ValueError(
                f"Treatment '{treatment}': enter the original stock "
                f"concentration for {name} in ng/µL before generating "
                "the protocol."
            )
        if not name or not amount or not concentration:
            raise ValueError(
                f"Treatment '{treatment}': complete every nucleic-acid row "
                "or remove the empty row."
            )

        try:
            amount_value = float(amount)
            concentration_value = float(concentration)
        except ValueError:
            raise ValueError(
                f"Treatment '{treatment}': nucleic-acid amount and stock "
                "concentration must be numbers."
            )

        if not math.isfinite(amount_value) or amount_value < 0:
            raise ValueError(
                f"Treatment '{treatment}': nucleic-acid amount cannot be negative."
            )
        if not math.isfinite(concentration_value) or concentration_value <= 0:
            raise ValueError(
                f"Treatment '{treatment}': stock concentration must be "
                "greater than zero."
            )

        nucleic_acids.append({
            "name": name,
            "amount_per_well_ng": amount_value,
            "stock_concentration_ng_per_ul": concentration_value
        })

    return nucleic_acids


def _read_group_replicates(form, group_count, default_replicates):
    group_replicates = []
    for group_index in range(group_count):
        value = form.get(
            f"group_replicates_{group_index}", str(default_replicates)
        ).strip()
        try:
            replicates = int(value)
        except ValueError:
            raise ValueError(
                f"Group {group_index + 1}: number of wells must be a whole "
                "number of at least 1."
            )
        if replicates < 1:
            raise ValueError(
                f"Group {group_index + 1}: number of wells must be a whole "
                "number of at least 1."
            )
        group_replicates.append(replicates)
    return group_replicates


def _build_experimental_groups(strains, treatments, group_replicates=None):
    group_replicates = group_replicates or []
    return [
        {
            "strain": strain,
            "treatment": treatment,
            "technical_replicates": (
                group_replicates[group_index]
                if group_index < len(group_replicates)
                else None
            )
        }
        for group_index, (strain, treatment) in enumerate(
            (strain, treatment)
            for strain in strains
            for treatment in treatments
        )
    ]


def _empty_nucleic_acid_row():
    return {
        "name": "",
        "amount_per_well_ng": "",
        "stock_concentration_ng_per_ul": ""
    }


def _initial_nucleic_acid_rows(method_id, treatment):
    if method_id != "hbs":
        return [_empty_nucleic_acid_row()]
    return [
        {"name": "Firefly (control)", "amount_per_well_ng": 50,
         "stock_concentration_ng_per_ul": 50},
        {"name": f"Renilla ({treatment})", "amount_per_well_ng": 30,
         "stock_concentration_ng_per_ul": ""},
        {"name": "GFP", "amount_per_well_ng": 10,
         "stock_concentration_ng_per_ul": 25}
    ]


def _culture_unit_count_label(count, culture_format_settings):
    unit = culture_format_settings["count_unit"]
    if count == 1:
        unit = {"plates": "plate", "dishes": "dish"}.get(
            unit, unit.rstrip("s")
        )
    return f"{count} {unit}"


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/new-protocol")
def new_protocol():
    return render_template("new_protocol.html")


@app.route("/experiment")
def experiment_builder():
    transfection_formats = {
        method: list(_load_method_template(method)["manufacturer_settings"]["culture_formats"])
        for method in METHOD_TEMPLATE_FILES
    }
    return render_template(
        "experiment_builder.html", plate_formats=PLATE_FORMATS,
        transfection_formats=transfection_formats
    )


def _direct_zol_from_values(values, num_samples):
    try:
        lysate_volume = float(values["lysate_volume"])
        elution_volume = float(values["elution_volume"])
    except (ValueError, TypeError):
        raise ValueError("Enter numeric lysate and elution volumes.")
    if values["dnase"] not in ("yes", "no"):
        raise ValueError("Select whether to include DNase treatment.")
    return build_direct_zol_protocol(
        num_samples, lysate_volume, elution_volume, values["dnase"] == "yes"
    )


def _linked_wells(link, steps, index, require_complete):
    if (not isinstance(link, dict) or not isinstance(link.get("source_layout_id"), str)
            or not isinstance(link.get("samples"), list) or len(link["samples"]) > 19200):
        raise ValueError(f"Step {index}: invalid linked well selection.")
    samples = link["samples"]
    if any(not isinstance(sample, dict) or
           any(not isinstance(sample.get(key), str) for key in
               ("plate_id", "plate_format", "well", "cell", "treatment")) or
           not sample["plate_id"] or not sample["well"] for sample in samples):
        raise ValueError(f"Step {index}: invalid sample selection.")
    keys = [(sample["plate_id"], sample["well"]) for sample in samples]
    if len(keys) != len(set(keys)):
        raise ValueError(f"Step {index}: a well cannot be selected more than once.")
    if not require_complete:
        return None
    source_index = next((i for i, candidate in enumerate(steps[:index - 1])
                         if candidate["id"] == link["source_layout_id"]
                         and candidate["type"] == "plate_layout"), None)
    if source_index is None:
        raise ValueError(f"Step {index}: select a plate layout earlier in the experiment.")
    if not samples:
        raise ValueError(f"Step {index}: select at least one assigned well.")
    plates = steps[source_index]["plates"]
    plates_by_id = {plate.get("id"): (i, plate) for i, plate in enumerate(plates, 1)
                    if plate.get("id")}
    linked_samples = []
    for sample in samples:
        source = plates_by_id.get(sample["plate_id"])
        assignment = source[1]["wells"].get(sample["well"]) if source else None
        if (not assignment or source[1]["format"] != sample["plate_format"] or
                assignment["cell"] != sample["cell"] or
                assignment["treatment"] != sample["treatment"]):
            raise ValueError(
                f"Step {index}: a selected well has changed or was removed; "
                "review and reselect it before export."
            )
        linked_samples.append({
            "plate": source[0], "plate_format": sample["plate_format"],
            "well": sample["well"], "cell": sample["cell"],
            "treatment": sample["treatment"],
        })
    return {"source_step": source_index + 1, "samples": linked_samples}


def _link_transfection_to_wells(protocol, link, index):
    samples = link["samples"]
    if any(not sample["cell"] or not sample["treatment"] for sample in samples):
        raise ValueError(f"Step {index}: assign both a cell type and treatment to every selected well.")
    if any(protocol["culture_format"] != f'{sample["plate_format"]}_well_plate'
           for sample in samples):
        raise ValueError(f"Step {index}: selected plate formats must match the transfection culture format.")
    strains = protocol["submitted_strains"]
    treatments = protocol["submitted_treatments"]
    if len(strains) != len(set(strains)) or len(treatments) != len(set(treatments)):
        raise ValueError(f"Step {index}: transfection cell types and treatments must be unique.")
    if any(sample["cell"] not in strains or sample["treatment"] not in treatments
           for sample in samples):
        raise ValueError(
            f"Step {index}: every selected cell type and treatment must match the configured transfection."
        )
    group_counts = {}
    for sample in samples:
        key = (sample["cell"], sample["treatment"])
        group_counts[key] = group_counts.get(key, 0) + 1
    protocol["experimental_groups"] = [
        {"strain": strain, "treatment": treatment, "technical_replicates": count}
        for (strain, treatment), count in group_counts.items()
    ]
    protocol["submitted_strains"] = list(dict.fromkeys(sample["cell"] for sample in samples))
    protocol["submitted_treatments"] = list(dict.fromkeys(sample["treatment"] for sample in samples))
    protocol["total_wells"] = len(samples)
    protocol["culture_unit_count"] = len({sample["plate"] for sample in samples})
    protocol["culture_unit_count_label"] = _culture_unit_count_label(
        protocol["culture_unit_count"], protocol["culture_format_settings"]
    )
    protocol["representative_mixes"] = True
    configs = []
    for config in protocol["treatment_configs"]:
        cell_types = list(dict.fromkeys(
            sample["cell"] for sample in samples
            if sample["treatment"] == config["treatment"]
        ))
        if not cell_types:
            continue
        well_count = len(cell_types)
        acids = config["nucleic_acids"]
        excess = protocol["preparation_excess_percent"]
        target = protocol["target_total_acid_ng"]
        empty_vector = protocol["empty_vector_concentration"]
        if protocol["method_id"] == "hbs":
            mix = calculate_hbs_master_mix(acids, well_count, excess, target, empty_vector)
        elif protocol["method_id"] == "jetpei":
            mix = calculate_jetpei_master_mix(
                acids, well_count, excess, protocol["culture_format_settings"],
                protocol["jetpei_diluent_per_tube_ul"], target, empty_vector
            )
        else:
            mix = calculate_group_master_mix(
                acids, well_count, protocol["reagent_ratio"], excess,
                protocol["culture_format_settings"]["buffer_volume_per_reaction_ul"],
                target, empty_vector
            )
        configs.append({
            **config, "number_of_wells": well_count, "mix_cell_types": cell_types,
            "master_mix": mix
        })
    protocol["treatment_configs"] = configs
    protocol["procedure_steps"] = (
        build_hbs_procedure(protocol) if protocol["method_id"] == "hbs"
        else build_jetpei_procedure(protocol) if protocol["method_id"] == "jetpei"
        else build_jetprime_procedure(protocol, protocol["manufacturer_settings"])
    )
    protocol["linked_wells"] = link


def _validate_experiment(data, require_complete=False):
    if not isinstance(data, dict) or data.get("format") != "labprotocol-experiment" or data.get("version") != 1:
        raise ValueError("This is not a supported LabProtocol experiment file.")
    for field in ("name", "background", "aim", "method"):
        if not isinstance(data.get(field), str):
            raise ValueError(f"Experiment {field} must be text.")
    if require_complete and not data["name"].strip():
        raise ValueError("Enter an experiment name.")
    steps = data.get("steps")
    if not isinstance(steps, list) or len(steps) > 50:
        raise ValueError("An experiment must contain a list of at most 50 steps.")
    if require_complete and not steps:
        raise ValueError("Add at least one experiment step.")
    ids = set()
    contexts = []
    for index, step in enumerate(steps, 1):
        if not isinstance(step, dict) or not isinstance(step.get("id"), str) or not step["id"] or step["id"] in ids:
            raise ValueError(f"Step {index} has an invalid or duplicate ID.")
        ids.add(step["id"])
        if step.get("type") == "custom":
            if not isinstance(step.get("name"), str) or not isinstance(step.get("instructions"), str):
                raise ValueError(f"Step {index}: custom step fields must be text.")
            if require_complete and (not step["name"].strip() or not step["instructions"].strip()):
                raise ValueError(f"Step {index}: enter a name and instructions.")
            contexts.append(None)
        elif step.get("type") == "transfection":
            method_id = step.get("method")
            fields = step.get("fields")
            if not isinstance(method_id, str) or method_id not in METHOD_TEMPLATE_FILES or not isinstance(fields, list) or len(fields) > 5000:
                raise ValueError(f"Step {index}: invalid transfection method or fields.")
            if any(not isinstance(pair, list) or len(pair) != 2 or
                   any(not isinstance(value, str) for value in pair)
                   for pair in fields):
                raise ValueError(f"Step {index}: invalid transfection fields.")
            form = MultiDict((key, value) for key, value in fields
                             if key not in ("stage", "action"))
            form["stage"] = "generate_protocol"
            try:
                context = _transfection_response(method_id, form, "POST", True)
            except ValueError as exc:
                raise ValueError(f"Step {index}: {exc}") from exc
            if "link" in step:
                linked = _linked_wells(step["link"], steps, index, require_complete)
                if linked is not None:
                    _link_transfection_to_wells(context, linked, index)
            contexts.append(context)
        elif step.get("type") == "plate_layout":
            try:
                layouts = build_manual_plate_layouts(step.get("plates"))
            except ValueError as exc:
                raise ValueError(f"Step {index}: {exc}") from exc
            for key, assignment_key in (("cell_types", "cell"), ("treatments", "treatment")):
                if key not in step:
                    continue
                values = step[key]
                if (not isinstance(values, list) or
                        any(not isinstance(value, str) or not value.strip() for value in values) or
                        len(values) != len(set(values))):
                    raise ValueError(f"Step {index}: invalid {key.replace('_', ' ')} list.")
                for plate in step["plates"]:
                    if any(assignment[assignment_key] and assignment[assignment_key] not in values
                           for assignment in plate["wells"].values()):
                        raise ValueError(
                            f"Step {index}: every assigned {assignment_key} must be in its list."
                        )
            if require_complete and not layouts:
                raise ValueError(f"Step {index}: add at least one plate.")
            plate_ids = [plate["id"] for plate in step["plates"] if "id" in plate]
            if (any(not isinstance(plate_id, str) or not plate_id for plate_id in plate_ids)
                    or len(plate_ids) != len(set(plate_ids))):
                raise ValueError(f"Step {index}: invalid or duplicate plate ID.")
            contexts.append(layouts)
        elif step.get("type") == "rna_isolation":
            if any(not isinstance(step.get(key), str) for key in
                   ("lysate_volume", "elution_volume", "dnase")):
                raise ValueError(f"Step {index}: invalid RNA isolation data.")
            linked = _linked_wells(step, steps, index, require_complete)
            if linked is None:
                contexts.append(None)
                continue
            try:
                protocol = _direct_zol_from_values(step, len(linked["samples"]))
            except ValueError as exc:
                raise ValueError(f"Step {index}: {exc}") from exc
            contexts.append({**linked, "protocol": protocol})
        else:
            raise ValueError(f"Step {index}: unknown step type.")
    return contexts


@app.route("/experiment/validate", methods=["POST"])
def validate_experiment():
    try:
        _validate_experiment(request.get_json(silent=True))
    except ValueError as exc:
        return {"error": str(exc)}, 400
    return {"ok": True}


@app.route("/experiment/download", methods=["POST"])
def download_experiment():
    data = request.get_json(silent=True)
    try:
        contexts = _validate_experiment(data, require_complete=True)
    except ValueError as exc:
        return {"error": str(exc)}, 400
    document = create_experiment_document(data, contexts)
    output = io.BytesIO()
    document.save(output)
    output.seek(0)
    filename = secure_filename(data["name"]) or "experiment"
    return send_file(
        output, as_attachment=True, download_name=f"{filename}.docx",
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )


@app.route("/jetprime", methods=["GET", "POST"])
def jetprime():
    return transfection("jetprime")


@app.route("/lipofectamine", methods=["GET", "POST"])
def lipofectamine():
    return transfection("lipofectamine")


@app.route("/transfection/<method_id>", methods=["GET", "POST"])
def transfection(method_id):
    return _transfection_response(method_id, request.form, request.method)


def _transfection_response(method_id, form, request_method, return_context=False):
    try:
        PROTOCOL_TEMPLATE = _load_method_template(method_id)
    except ValueError as exc:
        return str(exc), 404

    CULTURE_FORMATS = (
        PROTOCOL_TEMPLATE["manufacturer_settings"]["culture_formats"]
    )
    manufacturer_settings = PROTOCOL_TEMPLATE["manufacturer_settings"]
    manufacturer_protocol = manufacturer_settings["manufacturer_protocol"]
    dna_transfection_settings = manufacturer_protocol["dna_transfection"]
    DEFAULTS = dict(PROTOCOL_TEMPLATE["defaults"])
    reagent_name = (
        manufacturer_settings.get("reagent_name")
        or ("JetPRIME" if method_id == "jetprime" else "Transfection reagent")
    )
    ratio_name = "reagent_ratio" if method_id != "jetprime" else "jetprime_ratio"
    default_ratio_value = DEFAULTS.get(ratio_name)
    if default_ratio_value is None:
        default_ratio_value = DEFAULTS.get("lipofectamine_ratio")
    if default_ratio_value is None:
        default_ratio_value = DEFAULTS.get("jetprime_ratio")
    default_ratio = _template_float(
        default_ratio_value, 2, f"{reagent_name} ratio"
    )
    DEFAULTS["preparation_excess_percent"] = _template_float(
        DEFAULTS.get("preparation_excess_percent"),
        10,
        "Preparation excess"
    )
    DEFAULTS["temperature_celsius"] = _template_float(
        DEFAULTS.get("temperature_celsius"), 37, "Temperature"
    )
    DEFAULTS["co2_percent"] = _template_float(
        DEFAULTS.get("co2_percent"), 5, "CO2 concentration"
    )
    incubation_default = DEFAULTS.get("incubation_time_hours")
    DEFAULTS["incubation_time_hours"] = (
        None
        if incubation_default is None
        else _template_float(incubation_default, None, "Incubation time")
    )

    submitted_strains = []
    submitted_treatments = []
    experimental_groups = []
    treatment_configs = []
    technical_replicates = DEFAULTS["technical_replicates"]
    group_replicate_values = []
    total_wells = 0
    setup_complete = False
    calculations_complete = False
    jetprime_ratio = default_ratio
    preparation_excess_percent = DEFAULTS["preparation_excess_percent"]
    target_total_acid_ng = 1000 if method_id == "hbs" else None
    empty_vector_concentration = 500 if method_id == "hbs" else None
    incubation_time_hours = DEFAULTS["incubation_time_hours"]
    jetpei_diluent_per_tube_ul = None
    temperature_celsius = DEFAULTS["temperature_celsius"]
    co2_percent = DEFAULTS["co2_percent"]
    protocol_name = PROTOCOL_TEMPLATE["protocol_name"]
    experimental_date = ""
    culture_format = ""
    culture_format_settings = None
    culture_unit_count = 0
    protocol_generated = False
    error_message = None

    if request_method == "POST":
        stage = form.get("action") or form.get("stage", "setup")
        try:
            (
                submitted_strains,
                submitted_treatments,
                technical_replicates
            ) = _read_experiment_settings(form, DEFAULTS)
            culture_format = form.get("culture_format", "").strip()
            if culture_format not in CULTURE_FORMATS:
                raise ValueError("Select a valid culture format.")
            culture_format_settings = CULTURE_FORMATS[culture_format]
            if method_id == "jetpei" and culture_format == "100_mm_dish":
                jetpei_diluent_per_tube_ul = 250
                if stage == "setup":
                    incubation_time_hours = 8
            setup_complete = True
        except ValueError as exc:
            error_message = str(exc)
            submitted_strains = [
                value.strip() for value in form.getlist("strains")
            ]
            submitted_treatments = [
                value.strip() for value in form.getlist("treatments")
            ]
            technical_replicates = form.get(
                "technical_replicates", 1
            )
            culture_format = form.get("culture_format", "").strip()

        if setup_complete and stage == "edit_setup":
            setup_complete = False
        elif setup_complete:
            group_count = len(submitted_strains) * len(submitted_treatments)
            if stage == "setup":
                group_replicates = [technical_replicates] * group_count
                group_replicate_values = [
                    str(technical_replicates)
                ] * group_count
            else:
                group_replicate_values = [
                    form.get(
                        f"group_replicates_{group_index}",
                        str(technical_replicates)
                    )
                    for group_index in range(group_count)
                ]
                try:
                    group_replicates = _read_group_replicates(
                        form, group_count, technical_replicates
                    )
                    group_replicate_values = [
                        str(value) for value in group_replicates
                    ]
                except ValueError as exc:
                    error_message = str(exc)
                    group_replicates = [technical_replicates] * group_count

            experimental_groups = _build_experimental_groups(
                submitted_strains, submitted_treatments, group_replicates
            )
            total_wells = sum(group_replicates)
            culture_unit_count = calculate_number_of_plates(
                total_wells,
                culture_format_settings["vessels_per_unit"]
            )

            if error_message:
                treatment_configs = [
                    {
                        "treatment": treatment,
                        "number_of_wells": sum(
                            group["technical_replicates"]
                            for group in experimental_groups
                            if group["treatment"] == treatment
                        ),
                        "nucleic_acids": [_empty_nucleic_acid_row()]
                    }
                    for treatment in submitted_treatments
                ]
            elif stage == "setup":
                treatment_configs = [
                    {
                        "treatment": treatment,
                        "number_of_wells": sum(
                            group["technical_replicates"]
                            for group in experimental_groups
                            if group["treatment"] == treatment
                        ),
                        "nucleic_acids": _initial_nucleic_acid_rows(
                            method_id, treatment
                        )
                    }
                    for treatment in submitted_treatments
                ]
            elif stage in (
                "save_nucleic_acids",
                "generate_protocol",
                "download_docx",
                "edit_details"
            ):
                ratio_value = form.get(
                    ratio_name,
                    form.get("jetprime_ratio", str(default_ratio))
                )
                excess_value = form.get(
                    "preparation_excess_percent",
                    str(DEFAULTS["preparation_excess_percent"])
                )
                target_total_acid_value = form.get(
                    "target_total_acid_ng", ""
                )
                empty_vector_concentration_value = form.get(
                    "empty_vector_concentration", ""
                )
                incubation_time_value = form.get(
                    "incubation_time_hours", ""
                )
                temperature_value = form.get(
                    "temperature_celsius",
                    str(DEFAULTS["temperature_celsius"])
                )
                co2_value = form.get(
                    "co2_percent", str(DEFAULTS["co2_percent"])
                )
                protocol_name_value = form.get(
                    "protocol_name", PROTOCOL_TEMPLATE["protocol_name"]
                )
                experimental_date_value = form.get(
                    "experimental_date", ""
                )
                diluent_value = form.get(
                    f"jetpei_diluent_per_tube_{culture_format}", ""
                )
                try:
                    (
                        incubation_time_hours,
                        temperature_celsius,
                        co2_percent
                    ) = _read_incubation_settings(form, DEFAULTS)
                    (
                        protocol_name,
                        experimental_date
                    ) = _read_protocol_metadata(
                        form, PROTOCOL_TEMPLATE["protocol_name"]
                    )
                    if method_id not in ("hbs", "jetpei"):
                        jetprime_ratio = _read_calculation_setting(
                            form, ratio_name,
                            f"{reagent_name} ratio",
                            default_ratio,
                            False
                        )
                    preparation_excess_percent = _read_calculation_setting(
                        form, "preparation_excess_percent",
                        "Preparation excess",
                        DEFAULTS["preparation_excess_percent"],
                        True
                    )
                    target_total_acid_ng = _read_optional_nonnegative_number(
                        form, "target_total_acid_ng",
                        "Target total nucleic acid"
                    )
                    empty_vector_concentration = (
                        _read_optional_positive_number(
                            form, "empty_vector_concentration",
                            "Empty-vector stock concentration"
                        )
                        if form.get(
                            "empty_vector_concentration", ""
                        ).strip()
                        else None
                    )
                    if method_id == "jetpei" and culture_format != "100_mm_dish":
                        jetpei_diluent_per_tube_ul = _read_optional_positive_number(
                            form, f"jetpei_diluent_per_tube_{culture_format}",
                            "Diluent volume per tube"
                        )
                        if jetpei_diluent_per_tube_ul is None:
                            raise ValueError(
                                "Enter the confirmed diluent volume per tube "
                                "for the selected culture format."
                            )
                    treatment_configs = []
                    for treatment_index, treatment in enumerate(
                        submitted_treatments
                    ):
                        treatment_wells = sum(
                            group["technical_replicates"]
                            for group in experimental_groups
                            if group["treatment"] == treatment
                        )
                        nucleic_acids = _read_treatment_nucleic_acids(
                            form, treatment_index, treatment
                        )
                        if method_id == "hbs":
                            master_mix = calculate_hbs_master_mix(
                                nucleic_acids, treatment_wells,
                                preparation_excess_percent, target_total_acid_ng,
                                empty_vector_concentration
                            )
                        elif method_id == "jetpei":
                            master_mix = calculate_jetpei_master_mix(
                                nucleic_acids, treatment_wells,
                                preparation_excess_percent, culture_format_settings,
                                jetpei_diluent_per_tube_ul, target_total_acid_ng,
                                empty_vector_concentration
                            )
                        else:
                            master_mix = calculate_group_master_mix(
                                nucleic_acids=nucleic_acids,
                                number_of_wells=treatment_wells,
                                jetprime_ratio=jetprime_ratio,
                                excess_percent=preparation_excess_percent,
                                buffer_per_reaction_ul=(
                                    culture_format_settings[
                                        "buffer_volume_per_reaction_ul"
                                    ]
                                ),
                                target_total_acid_ng=target_total_acid_ng,
                                empty_vector_concentration=(
                                    empty_vector_concentration
                                )
                            )
                        treatment_configs.append({
                            "treatment": treatment,
                            "nucleic_acids": nucleic_acids,
                            "number_of_wells": treatment_wells,
                            "master_mix": master_mix
                        })
                    calculations_complete = stage != "edit_details"
                    protocol_generated = stage in (
                        "generate_protocol",
                        "download_docx"
                    )
                except ValueError as exc:
                    error_message = str(exc)
                    jetprime_ratio = ratio_value
                    preparation_excess_percent = excess_value
                    target_total_acid_ng = (
                        target_total_acid_value.strip()
                        or None
                    )
                    empty_vector_concentration = (
                        empty_vector_concentration_value.strip()
                        or None
                    )
                    incubation_time_hours = incubation_time_value
                    temperature_celsius = temperature_value
                    co2_percent = co2_value
                    protocol_name = protocol_name_value
                    experimental_date = experimental_date_value
                    if method_id == "jetpei" and culture_format != "100_mm_dish":
                        jetpei_diluent_per_tube_ul = diluent_value
                    treatment_configs = []
                    for treatment_index, treatment in enumerate(
                        submitted_treatments
                    ):
                        row_names = form.getlist(
                            f"acid_name_{treatment_index}"
                        )
                        row_amounts = form.getlist(
                            f"acid_amount_{treatment_index}"
                        )
                        row_concentrations = form.getlist(
                            f"acid_concentration_{treatment_index}"
                        )
                        rows = []
                        for row_index in range(max(
                            len(row_names),
                            len(row_amounts),
                            len(row_concentrations)
                        )):
                            rows.append({
                                "name": (
                                    row_names[row_index]
                                    if row_index < len(row_names)
                                    else ""
                                ),
                                "amount_per_well_ng": (
                                    row_amounts[row_index]
                                    if row_index < len(row_amounts)
                                    else ""
                                ),
                                "stock_concentration_ng_per_ul": (
                                    row_concentrations[row_index]
                                    if row_index < len(row_concentrations)
                                    else ""
                                )
                            })
                        treatment_configs.append({
                            "treatment": treatment,
                            "nucleic_acids": rows or [_empty_nucleic_acid_row()]
                        })
            else:
                error_message = "Unrecognized experiment setup step."
                setup_complete = False
                experimental_groups = []
                treatment_configs = []

    if protocol_generated and calculations_complete:
        protocol_context = {
            "protocol_name": protocol_name,
            "experimental_date": experimental_date,
            "submitted_strains": submitted_strains,
            "submitted_treatments": submitted_treatments,
            "experimental_groups": experimental_groups,
            "group_replicate_values": group_replicate_values,
            "treatment_configs": treatment_configs,
            "technical_replicates": technical_replicates,
            "total_wells": total_wells,
            "culture_format": culture_format,
            "culture_format_settings": culture_format_settings,
            "culture_unit_count": culture_unit_count,
            "culture_unit_count_label": _culture_unit_count_label(
                culture_unit_count, culture_format_settings
            ),
            "jetprime_ratio": jetprime_ratio,
            "reagent_ratio": jetprime_ratio,
            "ratio_name": ratio_name,
            "reagent_name": reagent_name,
            "method_id": method_id,
            "method_name": (
                PROTOCOL_TEMPLATE["protocol_name"]
            ),
            "preparation_excess_percent": preparation_excess_percent,
            "target_total_acid_ng": target_total_acid_ng,
            "empty_vector_concentration": empty_vector_concentration,
            "jetpei_diluent_per_tube_ul": jetpei_diluent_per_tube_ul,
            "incubation_time_hours": incubation_time_hours,
            "temperature_celsius": temperature_celsius,
            "co2_percent": co2_percent,
            "manufacturer_settings": manufacturer_settings,
            "manufacturer_protocol_source_label": manufacturer_protocol[
                "source_label"
            ],
            "manufacturer_incubation_minimum_hours": (
                dna_transfection_settings["cell_incubation_minimum_hours"]
            ),
            "manufacturer_incubation_maximum_hours": (
                dna_transfection_settings["cell_incubation_maximum_hours"]
            ),
            "verified_procedure": PROTOCOL_TEMPLATE[
                "manufacturer_verified_procedure"
            ],
            "procedure_confirmations": PROTOCOL_TEMPLATE[
                "manufacturer_procedure_confirmations"
            ]
        }
        protocol_context["procedure_steps"] = (
            build_hbs_procedure(protocol_context)
            if method_id == "hbs"
            else build_jetpei_procedure(protocol_context)
            if method_id == "jetpei"
            else build_jetprime_procedure(protocol_context, manufacturer_settings)
        )
        protocol_context["procedure_source"] = {
            "label": manufacturer_protocol["source_label"],
            "status": manufacturer_protocol["source_status"]
        }
        if return_context:
            return protocol_context
        if stage == "download_docx":
            document = create_protocol_document(protocol_context)
            output = io.BytesIO()
            document.save(output)
            output.seek(0)
            filename = secure_filename(protocol_name) or "jetprime_protocol"
            return send_file(
                output,
                as_attachment=True,
                download_name=f"{filename}.docx",
                mimetype=(
                    "application/vnd.openxmlformats-officedocument."
                    "wordprocessingml.document"
                )
            )
        return render_template("protocol.html", **protocol_context)

    if return_context:
        raise ValueError(error_message or "Generate the transfection protocol before adding it.")

    return render_template(
        "experiment_setup.html",
        submitted_strains=submitted_strains,
        submitted_treatments=submitted_treatments,
        experimental_groups=experimental_groups,
        group_replicate_values=group_replicate_values,
        treatment_configs=treatment_configs,
        technical_replicates=technical_replicates,
        total_wells=total_wells,
        setup_complete=setup_complete,
        calculations_complete=calculations_complete,
        jetprime_ratio=jetprime_ratio,
        reagent_ratio=jetprime_ratio,
        reagent_name=reagent_name,
        method_id=method_id,
        method_name=PROTOCOL_TEMPLATE["protocol_name"],
        ratio_name=ratio_name,
        preparation_excess_percent=preparation_excess_percent,
        target_total_acid_ng=target_total_acid_ng,
        empty_vector_concentration=empty_vector_concentration,
        jetpei_diluent_per_tube_ul=jetpei_diluent_per_tube_ul,
        incubation_time_hours=incubation_time_hours,
        temperature_celsius=temperature_celsius,
        co2_percent=co2_percent,
        protocol_name=protocol_name,
        experimental_date=experimental_date,
        culture_formats=CULTURE_FORMATS,
        manufacturer_settings=manufacturer_settings,
        manufacturer_protocol_source_label=manufacturer_protocol["source_label"],
        manufacturer_incubation_minimum_hours=(
            dna_transfection_settings["cell_incubation_minimum_hours"]
        ),
        manufacturer_incubation_maximum_hours=(
            dna_transfection_settings["cell_incubation_maximum_hours"]
        ),
        culture_format=culture_format,
        culture_format_settings=culture_format_settings,
        culture_unit_count=culture_unit_count,
        error_message=error_message
    )


@app.route("/cdna", methods=["GET", "POST"])
def cdna_synthesis():
    """Handle cDNA synthesis protocol generation."""
    error_message = ""
    rna_samples = []
    rna_total_volume = "14"
    rna_amount_ng = "500"
    primer_type = "random"
    excess_percent = "10"
    summary = None
    calculations_complete = False

    if request.method == "POST":
        try:
            # Get form data
            rna_total_volume = request.form.get("rna_total_volume", "14").strip()
            rna_amount_ng = request.form.get("rna_amount_ng", "500").strip()
            primer_type = request.form.get("primer_type", "random").strip()
            excess_percent = request.form.get("excess_percent", "10").strip()

            # Parse RNA samples
            sample_names = request.form.getlist("sample_names[]")
            sample_concentrations = request.form.getlist("sample_concentrations[]")

            # Clean up and validate samples
            if len(sample_names) != len(sample_concentrations):
                raise ValueError("Each RNA sample needs a name and concentration.")
            for name, conc in zip(sample_names, sample_concentrations):
                name = name.strip()
                conc = conc.strip()
                rna_samples.append({"name": name, "concentration": conc})

            for sample in rna_samples:
                if not sample["name"] or not sample["concentration"]:
                    raise ValueError("Each RNA sample needs a name and concentration.")
                try:
                    sample["concentration"] = float(sample["concentration"])
                except ValueError:
                    raise ValueError(f"Invalid concentration for '{sample['name']}'.")

            if not rna_samples:
                raise ValueError("Enter at least one RNA sample with name and concentration.")

            # Validate other inputs
            if not rna_total_volume:
                raise ValueError("Enter the RNA total volume in DDW.")

            try:
                rna_volume_float = float(rna_total_volume)
            except ValueError:
                raise ValueError("RNA volume must be a number.")

            if primer_type not in ("random", "poly_dt"):
                raise ValueError("Select a valid primer type.")

            try:
                excess_float = float(excess_percent)
            except ValueError:
                raise ValueError("Excess percent must be a number.")

            if excess_float < 0:
                raise ValueError("Excess percent cannot be negative.")
            try:
                rna_amount_float = float(rna_amount_ng)
            except ValueError:
                raise ValueError("RNA amount must be a number.")

            # Calculate
            calc = CdnaCalculations(
                num_samples=len(rna_samples),
                rna_total_volume=rna_volume_float,
                primer_type=primer_type,
                excess_percent=excess_float,
                rna_samples=rna_samples,
                rna_amount_ng=rna_amount_float,
            )
            summary = calc.summarize()
            calculations_complete = True

        except (CdnaCalculationError, ValueError) as exc:
            error_message = str(exc)

        # Handle Word document export
        if request.form.get("action") == "download_docx" and summary:
            doc = generate_cdna_protocol(len(rna_samples), float(rna_total_volume), calc)
            bytes_io = io.BytesIO()
            doc.save(bytes_io)
            bytes_io.seek(0)
            return send_file(
                bytes_io,
                mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                as_attachment=True,
                download_name=f"cDNA_synthesis_{len(rna_samples)}_samples.docx"
            )

    return render_template(
        "cdna_template.html",
        rna_samples=rna_samples,
        rna_total_volume=rna_total_volume,
        rna_amount_ng=rna_amount_ng,
        primer_type=primer_type,
        excess_percent=excess_percent,
        summary=summary,
        calculations_complete=calculations_complete,
        error_message=error_message
    )


@app.route("/rna-isolation/direct-zol", methods=["GET", "POST"])
def direct_zol():
    """Generate an RNA isolation protocol for samples already lysed in TRIzol."""
    values = {"num_samples": "1", "lysate_volume": "400", "elution_volume": "50", "dnase": "yes"}
    protocol = None
    error_message = ""
    if request.method == "POST":
        values = {key: request.form.get(key, "").strip() for key in values}
        try:
            try:
                num_samples = int(values["num_samples"])
            except ValueError:
                raise ValueError("Enter a whole sample count and numeric volumes.")
            protocol = _direct_zol_from_values(values, num_samples)
            if request.form.get("action") == "download_docx":
                output = io.BytesIO()
                create_direct_zol_document(protocol).save(output)
                output.seek(0)
                return send_file(
                    output,
                    mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    as_attachment=True,
                    download_name="direct_zol_rna_isolation.docx",
                )
        except ValueError as exc:
            error_message = str(exc)
    return render_template(
        "direct_zol.html", values=values, protocol=protocol, error_message=error_message
    )


@app.route("/dilution/water", methods=["POST"])
def dilution_water_to_add():
    """Calculate how much water to add to an existing sample."""
    water_sample = {
        "name": "Existing sample",
        "c1": request.form.get("c1", "").strip(),
        "c2": request.form.get("c2", "").strip(),
        "v1": request.form.get("v1", "").strip(),
        "unit": request.form.get("unit", "ng/µL").strip(),
    }
    water_result = None
    water_error = ""
    try:
        water_result = DilutionCalculations.calculate_water_to_add(water_sample)
    except DilutionCalculationError as exc:
        water_error = str(exc)
    return render_template(
        "dilution_template.html",
        num_samples=1,
        samples=[],
        water_sample=water_sample,
        water_result=water_result,
        water_error=water_error,
    )


@app.route("/dilution", methods=["GET", "POST"])
def nucleic_acid_dilution():
    """Handle nucleic acid dilution calculations."""
    error_message = ""
    calculations_complete = False
    results = []
    num_samples = 1
    samples = []

    if request.method == "POST":
        action = request.form.get("action", "").strip()
        
        try:
            num_samples = int(request.form.get("num_samples", "1"))
            if num_samples < 1 or num_samples > 20:
                raise ValueError("Number of samples must be between 1 and 20")
        except ValueError as e:
            error_message = f"Invalid number of samples: {str(e)}"
            num_samples = 1

        samples = []
        for i in range(num_samples):
            samples.append({
                "name": request.form.get(f"sample_{i}_name", "").strip(),
                "c1": request.form.get(f"sample_{i}_c1", "").strip(),
                "c2": request.form.get(f"sample_{i}_c2", "").strip(),
                "v2": request.form.get(f"sample_{i}_v2", "").strip(),
                "unit": request.form.get(f"sample_{i}_unit", "ng/µL").strip(),
            })

        if action in ("calculate", "download") and not error_message:
            try:
                calc_samples = []
                for i, sample in enumerate(samples, 1):
                    fields = [sample[key] for key in ("name", "c1", "c2", "v2")]
                    if any(fields):
                        if not all(fields):
                            raise DilutionCalculationError(
                                f"Please fill in all fields for sample {i}"
                            )
                        calc_samples.append(sample)
                if not calc_samples:
                    raise DilutionCalculationError(
                        "Please fill in all fields for at least one sample"
                    )

                calc = DilutionCalculations(calc_samples)
                if action == "download":
                    return send_file(
                        io.BytesIO(calc.get_instructions().encode("utf-8")),
                        mimetype="text/plain",
                        as_attachment=True,
                        download_name="dilution_instructions.txt",
                    )
                else:
                    results = calc.calculate_all_dilutions()
                    calculations_complete = True
            except DilutionCalculationError as e:
                error_message = f"Calculation error: {str(e)}"

    return render_template(
        "dilution_template.html",
        num_samples=num_samples,
        samples=samples,
        results=results,
        calculations_complete=calculations_complete,
        error_message=error_message
    )


if __name__ == "__main__":
    import os
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)), debug=False)
