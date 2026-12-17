PLATE_FORMATS = {
    "6": {"rows": 2, "columns": 3},
    "12": {"rows": 3, "columns": 4},
    "24": {"rows": 4, "columns": 6},
    "48": {"rows": 6, "columns": 8},
    "96": {"rows": 8, "columns": 12},
    "384": {"rows": 16, "columns": 24},
}


def build_manual_plate_layouts(plates):
    if not isinstance(plates, list) or len(plates) > 50:
        raise ValueError("A layout must contain a list of at most 50 plates.")
    layouts = []
    for index, plate in enumerate(plates, 1):
        if not isinstance(plate, dict):
            raise ValueError(f"Plate {index}: invalid plate data.")
        plate_format = plate.get("format")
        if not isinstance(plate_format, str) or plate_format not in PLATE_FORMATS:
            raise ValueError(f"Plate {index}: select a supported plate format.")
        wells = plate.get("wells")
        if not isinstance(wells, dict):
            raise ValueError(f"Plate {index}: invalid well assignments.")
        dimensions = PLATE_FORMATS[plate_format]
        positions = {
            f"{chr(65 + row)}{column + 1}"
            for row in range(dimensions["rows"])
            for column in range(dimensions["columns"])
        }
        for position, assignment in wells.items():
            if position not in positions or not isinstance(assignment, dict):
                raise ValueError(f"Plate {index}: invalid well assignment at {position}.")
            for key in ("cell", "treatment"):
                value = assignment.get(key)
                if not isinstance(value, str) or (value and not value.strip()):
                    raise ValueError(
                        f"Plate {index}, well {position}: invalid {key} value."
                    )
            if not assignment["cell"] and not assignment["treatment"]:
                raise ValueError(f"Plate {index}, well {position}: remove the empty assignment.")
        rows = []
        for row in range(dimensions["rows"]):
            row_wells = []
            for column in range(dimensions["columns"]):
                position = f"{chr(65 + row)}{column + 1}"
                assignment = wells.get(position)
                row_wells.append({
                    "position": position,
                    "strain": (assignment["cell"] or None) if assignment else None,
                    "treatment": (assignment["treatment"] or None) if assignment else None,
                })
            rows.append(row_wells)
        layouts.append({
            "label": f"Plate {index} ({plate_format}-well)",
            "rows": rows,
            "row_count": dimensions["rows"],
            "column_count": dimensions["columns"],
        })
    return layouts
