def _step(action, text, substeps=None):
    return {
        "action": action,
        "details": [{"text": text, "bold": False}],
        "substeps": [[{"text": item, "bold": False}] for item in (substeps or [])],
    }


def _volume(value):
    return f"{value:.10g}"


def build_jetpei_procedure(protocol, number_formatter=None):
    volume = number_formatter or _volume
    number = number_formatter or (lambda value: f"{value:g}")
    is_10cm = protocol["culture_format"] == "100_mm_dish"
    diluent = protocol["culture_format_settings"]["buffer_name"]
    steps = [
        _step(
            "Seed cells",
            "Split cells one day before transfection; the older laboratory "
            "protocol specifies 60–80% confluency on the day of transfection."
        )
    ]
    if is_10cm:
        steps.append(_step(
            "Prepare HMW Poly(I:C), if used",
            "The 10 cm example specifies heating HMW Poly(I:C) at 65 °C for "
            "5 minutes and cooling on ice before adding it to the nucleic-acid tube."
        ))
    for config in protocol["treatment_configs"]:
        mix = config["master_mix"]
        additions = [
            f'1. Tube 1: add {volume(mix["diluent_per_tube_total_ul"])} µL '
            f'{diluent} ({volume(mix["diluent_per_tube_ul"])} µL per vessel).'
        ]
        for index, acid in enumerate(mix["nucleic_acids"], 2):
            additions.append(
                f'{index}. Tube 1: add {acid["name"]}: '
                f'{volume(acid["total_volume_ul"])} µL total '
                f'({volume(acid["volume_per_well_ul"])} µL and '
                f'{volume(acid["amount_per_well_ng"])} ng per vessel).'
            )
        additions.append(
            f'Tube 2: add {volume(mix["diluent_per_tube_total_ul"])} µL '
            f'{diluent}, then {volume(mix["reagent_volume_ul"])} µL '
            f'{"jetPEI" if is_10cm else "PEI (1 mg/mL stock)"} '
            f'({volume(mix["reagent_volume_per_well_ul"])} µL per vessel).'
        )
        if is_10cm:
            additions.extend([
                "Vortex each tube gently for 5 seconds and spin down briefly.",
                "Add the entire reagent tube to the nucleic-acid tube all at once, "
                "not the reverse. Immediately vortex for 10 seconds and spin down briefly.",
                "Incubate at room temperature for 15–20 minutes using a timer."
            ])
        else:
            additions.extend([
                "Vortex each tube. Add the reagent tube to the nucleic-acid tube, "
                "not the reverse; vortex the combined mixture for 15 seconds.",
                "Incubate the combined mixture for 15–30 minutes."
            ])
        additions.append(
            f'Add {volume(mix["transfection_mixture_volume_per_reaction_ul"])} µL '
            "of the combined mixture per assigned vessel, dropwise, onto cells "
            "in standard medium. "
            + ("Gently rock each dish in a figure-8 pattern. " if is_10cm else
               "Mix gently. ")
            + "The calculated volume includes all components; preparation excess remains in "
            + ("each separate mix." if protocol.get("representative_mixes") else "the master mix.")
        )
        steps.append(_step(
            f'Prepare {config["treatment"]}',
            (f'For one representative mix covering {config["number_of_wells"]} '
             f'{"vessel" if config["number_of_wells"] == 1 else "vessels"}, '
             f'prepare {number(mix["preparation_wells"])} reaction-equivalents, including excess. '
             "Decide how many separate mixes are needed; adjust for incomplete sets."
             if protocol.get("representative_mixes") else
             f'Prepare {number(mix["preparation_wells"])} reaction-equivalents for '
             f'{config["number_of_wells"]} vessels, including the selected excess.'),
            additions
        ))
    if is_10cm:
        hours = protocol["incubation_time_hours"]
        steps.append(_step(
            "Incubate and harvest",
            (f'Incubate for {volume(hours)} hours at '
             f'{number(protocol["temperature_celsius"])} °C, '
             f'{number(protocol["co2_percent"])}% CO₂. '
             if hours is not None else
             "Confirm the post-transfection incubation duration before harvest. ")
            + "The example uses 8 hours at 37 °C. For its RNA isolation workflow, "
            "wash each dish twice with 4 mL 1x PBS, add 1,750 µL TRIzol, "
            "shake for 5 minutes on ice, then isolate RNA or store at -20 °C/-80 °C."
        ))
    else:
        steps.append(_step(
            "Post-transfection incubation",
            "The older separate-tube protocol does not specify a harvest time. "
            + (f'The selected duration is {volume(protocol["incubation_time_hours"])} hours.'
               if protocol["incubation_time_hours"] is not None
               else "Confirm the duration before harvesting.")
        ))
    return steps
