"""Nucleic acid dilution calculations using c1v1=c2v2 formula."""

import math


class DilutionCalculationError(Exception):
    """Exception for dilution calculation errors."""
    pass


class DilutionCalculations:
    """Calculate dilution requirements for nucleic acids using c1v1=c2v2."""

    def __init__(self, samples: list[dict]):
        """
        Initialize dilution calculations.
        
        Args:
            samples: List of dicts with keys:
                - name: Sample name/identifier
                - c1: Current concentration (ng/µL, µM, etc.)
                - v2: Desired final volume (µL)
                - c2: Desired final concentration (ng/µL, µM, etc.)
                - unit: Concentration unit for both c1 and c2 (optional)
        """
        if not samples:
            raise DilutionCalculationError("At least one sample is required")
        
        self.samples = []
        for sample in samples:
            self._validate_sample(sample)
            self.samples.append(sample)

    @staticmethod
    def _validate_sample(sample: dict, volume_key: str = "v2") -> None:
        """Validate sample parameters."""
        required_keys = ["name", "c1", volume_key, "c2"]
        for key in required_keys:
            if key not in sample:
                raise DilutionCalculationError(f"Sample missing required key: {key}")
        
        try:
            c1 = float(sample["c1"])
            volume = float(sample[volume_key])
            c2 = float(sample["c2"])
        except (ValueError, TypeError):
            raise DilutionCalculationError("Concentrations and volumes must be numeric")

        if not all(math.isfinite(value) for value in (c1, c2, volume)):
            raise DilutionCalculationError("Concentrations and volumes must be finite")
        if sample.get("unit", "ng/µL") not in ("ng/µL", "µM"):
            raise DilutionCalculationError("Invalid concentration unit")

        if c1 <= 0:
            raise DilutionCalculationError(f"Initial concentration must be positive: {c1}")
        if volume <= 0:
            label = "Initial" if volume_key == "v1" else "Final"
            raise DilutionCalculationError(f"{label} volume must be positive: {volume}")
        if c2 <= 0:
            raise DilutionCalculationError(f"Final concentration must be positive: {c2}")
        if c2 > c1:
            raise DilutionCalculationError(
                f"Final concentration ({c2}) cannot be greater than "
                f"initial concentration ({c1})"
            )

    @staticmethod
    def calculate_water_to_add(sample: dict) -> dict:
        """Calculate water to add to the entire existing sample, in µL."""
        DilutionCalculations._validate_sample(sample, volume_key="v1")
        c1 = float(sample["c1"])
        c2 = float(sample["c2"])
        v1 = float(sample["v1"])
        water = v1 * ((c1 - c2) / c2)
        final_volume = v1 + water
        if not math.isfinite(water) or not math.isfinite(final_volume):
            raise DilutionCalculationError("Calculated volume is too large")
        return {
            "water": format(water, ".6g"),
            "final_volume": format(final_volume, ".6g"),
            "c2": sample["c2"],
            "unit": sample.get("unit", "ng/µL"),
        }

    def calculate_dilution(self, sample: dict) -> dict:
        """
        Calculate dilution volumes using c1v1=c2v2.
        
        Formula: c1 * v1 = c2 * v2
        Solving for v1: v1 = (c2 * v2) / c1
        DDW volume: v2 - v1
        
        Args:
            sample: Sample dict with c1, v2, c2
        
        Returns:
            Dict with:
            - v1_stock: Volume of stock solution needed (µL)
            - v_ddw: Volume of DDW needed (µL)
            - total_volume: Final total volume (µL)
            - dilution_ratio: Ratio expressed as c1:c2
            - dilution_ratio_text: Stock-to-water ratio
        """
        c1 = float(sample["c1"])
        v2 = float(sample["v2"])
        c2 = float(sample["c2"])
        
        # Calculate volume of stock solution needed
        v1_stock = (c2 * v2) / c1
        
        # Calculate volume of DDW needed
        v_ddw = v2 - v1_stock
        
        # Round to 2 decimal places for practical use
        v1_stock = round(v1_stock, 2)
        v_ddw = round(v_ddw, 2)
        
        # Calculate dilution ratio
        dilution_ratio = round(c1 / c2, 2) if c2 > 0 else 0
        
        return {
            "v1_stock": v1_stock,
            "v_ddw": v_ddw,
            "total_volume": v2,
            "dilution_ratio": dilution_ratio,
            "dilution_ratio_text": f"1:{(c1 - c2) / c2:.6g}"
        }

    def calculate_all_dilutions(self) -> list[dict]:
        """
        Calculate dilution for all samples.
        
        Returns:
            List of dicts with sample name and dilution calculations
        """
        results = []
        for sample in self.samples:
            calc = self.calculate_dilution(sample)
            results.append({
                "name": sample["name"],
                "c1": float(sample["c1"]),
                "c2": float(sample["c2"]),
                "v2": float(sample["v2"]),
                "unit": sample.get("unit", "ng/µL"),
                **calc
            })
        return results

    def get_instructions(self) -> str:
        """
        Generate step-by-step dilution instructions.
        
        Returns:
            Formatted instruction text
        """
        results = self.calculate_all_dilutions()
        
        instructions = "NUCLEIC ACID DILUTION PROTOCOL\n"
        instructions += "=" * 50 + "\n"
        instructions += "Formula: c1×v1 = c2×v2 (where DDW volume = v2 - v1)\n"
        instructions += "=" * 50 + "\n\n"
        
        for i, result in enumerate(results, 1):
            instructions += f"SAMPLE {i}: {result['name']}\n"
            instructions += "-" * 50 + "\n"
            instructions += f"Initial concentration (c1):  {result['c1']} {result['unit']}\n"
            instructions += f"Desired concentration (c2):  {result['c2']} {result['unit']}\n"
            instructions += f"Desired final volume (v2):   {result['v2']} µL\n"
            instructions += f"Dilution ratio:              {result['dilution_ratio_text']}\n"
            instructions += f"\nINSTRUCTIONS:\n"
            instructions += f"1. Add {result['v1_stock']} µL of stock solution to a tube\n"
            instructions += f"2. Add {result['v_ddw']} µL of DDW (distilled water)\n"
            instructions += f"3. Mix gently by vortexing or pipetting up and down\n"
            instructions += f"4. Final volume: {result['total_volume']} µL\n"
            instructions += f"5. Final concentration: {result['c2']} {result['unit']}\n\n"
        
        return instructions

    def summarize(self) -> dict:
        """
        Return summary of all dilutions.
        
        Returns:
            Dict with samples and their dilution parameters
        """
        return {
            "num_samples": len(self.samples),
            "dilutions": self.calculate_all_dilutions()
        }
