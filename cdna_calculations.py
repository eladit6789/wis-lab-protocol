"""cDNA synthesis calculations based on ABI commercial protocol."""

import math


class CdnaCalculationError(Exception):
    """Raised when cDNA calculations fail validation."""
    pass


class CdnaCalculations:
    """Calculate reagent volumes for cDNA synthesis reactions."""

    # Per-reaction component volumes (in µL)
    PER_REACTION = {
        "buffer": 2,
        "dntp": 0.8,
        "random_primers": 2,
        "poly_dt_primers": 2,  # Same volume as random primers
        "enzyme": 0.7,
        "rnase_inhibitor": 0.5,
        "rna_volume": 14,
    }

    # Total reaction volume
    TOTAL_REACTION_VOLUME = 20  # µL (after adding RNA sample)

    def __init__(self, num_samples, rna_total_volume=14, primer_type="random", excess_percent=10,
                 rna_samples=None, rna_amount_ng=500):
        """
        Initialize cDNA calculations.

        Args:
            num_samples: Number of samples to process
            rna_total_volume: Total RNA and DDW volume per sample (must be 14 µL)
            primer_type: Type of primer - "random" or "poly_dt"
            excess_percent: Percentage excess for master mix preparation (default 10%)
            rna_samples: Sample names and concentrations in ng/µL
            rna_amount_ng: Desired RNA amount per reaction in ng

        Raises:
            CdnaCalculationError: If parameters are invalid
        """
        if not isinstance(num_samples, int) or num_samples < 1:
            raise CdnaCalculationError("Number of samples must be a positive integer")
        if rna_total_volume != 14:
            raise CdnaCalculationError("RNA preparation must have a total volume of 14 µL")
        if primer_type not in ("random", "poly_dt"):
            raise CdnaCalculationError("Primer type must be 'random' or 'poly_dt'")
        if not isinstance(excess_percent, (int, float)) or not math.isfinite(excess_percent) or excess_percent < 0:
            raise CdnaCalculationError("Excess percent must be a non-negative finite number")
        if not isinstance(rna_amount_ng, (int, float)) or not math.isfinite(rna_amount_ng) or rna_amount_ng <= 0:
            raise CdnaCalculationError("RNA amount must be a positive finite number")

        self.num_samples = num_samples
        self.rna_total_volume = rna_total_volume
        self.primer_type = primer_type
        self.excess_percent = excess_percent
        self.rna_amount_ng = rna_amount_ng
        self.rna_samples = []
        if rna_samples is not None:
            if len(rna_samples) != num_samples:
                raise CdnaCalculationError("The number of RNA samples does not match the sample count")
            for sample in rna_samples:
                name = sample["name"]
                concentration = sample["concentration"]
                if not isinstance(concentration, (int, float)) or not math.isfinite(concentration) or concentration <= 0:
                    raise CdnaCalculationError(f"Concentration for '{name}' must be a positive finite number")
                rna_volume = rna_amount_ng / concentration
                if rna_volume > rna_total_volume:
                    raise CdnaCalculationError(
                        f"Sample '{name}' needs {rna_volume:.2f} µL RNA, exceeding the 14 µL preparation volume"
                    )
                self.rna_samples.append({
                    "name": name,
                    "concentration": concentration,
                    "rna_volume": rna_volume,
                    "water_volume": rna_total_volume - rna_volume,
                })
        
        # Calculate mix buffer: num_samples + extra reactions (10% excess or minimum 2)
        extra_reactions = max(2, math.ceil(num_samples * excess_percent / 100))
        self.mix_buffer = num_samples + extra_reactions

    def calculate_mix_volumes(self):
        """
        Calculate master mix volumes for all reactions.

        Returns:
            dict: Volumes in µL for buffer, dNTPs, primers, enzyme, and RNase inhibitor
        """
        primer_key = "poly_dt_primers" if self.primer_type == "poly_dt" else "random_primers"
        
        return {
            "buffer": self.PER_REACTION["buffer"] * self.mix_buffer,
            "dntp": self.PER_REACTION["dntp"] * self.mix_buffer,
            "primers": self.PER_REACTION[primer_key] * self.mix_buffer,
            "enzyme": self.PER_REACTION["enzyme"] * self.mix_buffer,
            "rnase_inhibitor": self.PER_REACTION["rnase_inhibitor"] * self.mix_buffer,
        }

    def calculate_per_sample_mix_volume(self):
        """
        Calculate total master mix volume per sample.

        Returns:
            float: Total mix volume in µL (before RNA addition)
        """
        total = sum([
            self.PER_REACTION["buffer"],
            self.PER_REACTION["dntp"],
            self.PER_REACTION["random_primers"],  # Both primer types have same volume
            self.PER_REACTION["enzyme"],
            self.PER_REACTION["rnase_inhibitor"],
        ])
        return total

    def get_thermal_cycler_program(self):
        """
        Return the thermal cycler program steps.

        Returns:
            list: List of dicts with temperature, duration, and description
        """
        return [
            {"temperature": 25, "duration": 10, "unit": "minutes", "description": "Priming"},
            {"temperature": 37, "duration": 120, "unit": "minutes", "description": "Reverse transcription"},
            {"temperature": 85, "duration": 5, "unit": "minutes", "description": "Enzyme inactivation"},
            {"temperature": 4, "duration": "∞", "unit": "hold", "description": "Hold"},
        ]

    def get_storage_instructions(self):
        """Return storage instructions for cDNA."""
        return {
            "short_term": "2°C to 6°C",
            "long_term": "-25°C to -15°C",
            "use": "Use cDNA directly for qPCR or endpoint PCR",
        }

    def summarize(self):
        """
        Return a summary of the cDNA preparation.

        Returns:
            dict: Summary including sample count, volumes, and program
        """
        mix_vols = self.calculate_mix_volumes()
        per_sample_mix = self.calculate_per_sample_mix_volume()
        primer_name = "Poly-dT" if self.primer_type == "poly_dt" else "Random Hexamer"

        return {
            "num_samples": self.num_samples,
            "rna_total_volume": self.rna_total_volume,
            "rna_amount_ng": self.rna_amount_ng,
            "rna_samples": self.rna_samples,
            "primer_type": self.primer_type,
            "primer_name": primer_name,
            "excess_percent": self.excess_percent,
            "mix_buffer_reactions": self.mix_buffer,
            "per_sample_mix_volume": per_sample_mix,
            "per_reaction": self.PER_REACTION.copy(),
            "master_mix_volumes": mix_vols,
            "total_reaction_volume": self.TOTAL_REACTION_VOLUME,
            "thermal_cycler_program": self.get_thermal_cycler_program(),
            "storage_instructions": self.get_storage_instructions(),
        }

