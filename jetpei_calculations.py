import math

from jetprime_calculations import calculate_group_master_mix


def calculate_jetpei_master_mix(
    nucleic_acids, number_of_wells, excess_percent, format_settings,
    diluent_per_tube_ul, target_total_acid_ng=None, empty_vector_concentration=None
):
    """Calculate separate nucleic-acid and PEI tubes for one treatment."""
    try:
        diluent = float(diluent_per_tube_ul)
    except (TypeError, ValueError):
        raise ValueError("Enter the confirmed diluent volume per tube.")
    if not math.isfinite(diluent) or diluent <= 0:
        raise ValueError("Diluent volume per tube must be finite and greater than zero.")

    mix = calculate_group_master_mix(
        nucleic_acids=nucleic_acids, number_of_wells=number_of_wells,
        jetprime_ratio=2, excess_percent=excess_percent,
        buffer_per_reaction_ul=2 * diluent,
        target_total_acid_ng=target_total_acid_ng,
        empty_vector_concentration=empty_vector_concentration
    )
    if mix["total_nucleic_acid_ng_per_well"] <= 0:
        raise ValueError("Enter a positive nucleic-acid amount for each treatment.")
    if (target_total_acid_ng is not None
            and mix["total_nucleic_acid_ng_per_well"] > target_total_acid_ng):
        raise ValueError("Nucleic-acid amount exceeds the target per vessel.")

    reagent_per_well = format_settings["pei_per_vessel_ul"]
    if reagent_per_well is None:
        reagent_per_well = mix["total_nucleic_acid_ng_per_well"] / 1000 * 2
    elif not math.isfinite(reagent_per_well) or reagent_per_well <= 0:
        raise ValueError("The PEI volume in the format settings must be positive and finite.")
    preparation_wells = mix["preparation_wells"]
    mixture_per_well = (
        2 * diluent + reagent_per_well
        + sum(acid["volume_per_well_ul"] for acid in mix["nucleic_acids"])
    )
    mix.update({
        "diluent_per_tube_ul": diluent,
        "diluent_per_tube_total_ul": diluent * preparation_wells,
        "reagent_volume_per_well_ul": reagent_per_well,
        "reagent_volume_ul": reagent_per_well * preparation_wells,
        "transfection_mixture_volume_per_reaction_ul": mixture_per_well,
        "total_mixture_volume_ul": mixture_per_well * preparation_wells
    })
    for key in ("jetprime_volume_per_well_ul", "jetprime_volume_ul",
                "lipofectamine_volume_per_well_ul", "lipofectamine_volume_ul"):
        del mix[key]
    return mix
