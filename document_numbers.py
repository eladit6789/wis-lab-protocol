"""Formatting for calculated values in Word protocols."""


ROUNDING_NOTE = (
    "Numeric values are rounded independently to two decimal places, so totals may differ "
    "from displayed components. Nonzero values with magnitude below 0.01 are shown as "
    "<0.01 or >-0.01; verify exact values before use."
)


def format_document_number(value):
    if value == 0:
        return "0"
    if 0 < value < 0.01:
        return "<0.01"
    if -0.01 < value < 0:
        return ">-0.01"
    return f"{value:.2f}".rstrip("0").rstrip(".")
