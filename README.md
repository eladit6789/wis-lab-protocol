# LabProtocol

**A modular web platform for planning wet-lab experiments, automating reagent math, and generating ready-to-print laboratory protocols.**

LabProtocol is the foundation of a larger, modular project designed to connect different experimental stages into one continuous workflow—so a multi-stage experiment can link together all the methods you need without having to re-enter sample details or calculate reagent volumes by hand at every step.

---

## Where the Idea Came From

Before every experiment, I would sit down and write an organized protocol detailing every stage I planned to perform. In reality, wet-lab experiments are rarely just one isolated step—**for example**, a single experiment might start with cell culture, move into **transfection using different methods (such as JetPRIME, Lipofectamine 2000, HBS / CaCl₂, or jetPEI / PEI)**, continue to cell lysis and RNA extraction, and finish with downstream applications like cDNA synthesis, qPCR, polysome profiling, or Ribo-seq library preparation.

Because these setups depend on cell strains, well formats, treatments, plasmid compositions, and stock concentrations, preparing them meant doing repetitive math by hand and stitching together separate protocols. LabProtocol grew from the need to bring all of those pieces together into one unified, consistent, minimalist, black-and-white document ready to print and follow at the bench. While it began as a Python course project at the Weizmann Institute to support my own lab work, others have started using it too.

---

## Current Features

### Experiment Builder
* Combine an experiment's **name, background/aims, overall method, plate layout, transfection protocols, and custom steps** into a single workflow. Use custom steps to describe additional procedures from existing protocols in the order you need.
* Add a **Direct-zol RNA isolation** step linked to selected assigned wells in an earlier plate layout. Each selected well represents a separate sample; the combined document includes a sample-to-well table and calculated reagent totals. Samples must already be lysed, and the same user-entered lysate volume applies to every sample.
* Link a configured transfection step to selected wells in an earlier plate layout. The combined Word document shows a representative recipe for each treatment, sized for one well per selected cell type; decide how many separate mixes to prepare for the replicates. Review the selected wells in the builder: the document's plate layout may show additional wells. The standalone preview still uses pooled mixes.
* Save an **editable experiment file** to resume or share your draft later (working drafts otherwise stay in the current browser tab).
* Export a **combined, editable Word document (`.docx`)** formatted in high-contrast black and white for easy printing.

### Transfection Protocols
* **Multiple methods supported:** JetPRIME, Lipofectamine 2000, HBS / CaCl₂, and jetPEI / PEI.
* **Dynamic reagent math:** Automatically calculates DNA volumes from your stock concentrations, transfection reagent ratios, buffer volumes, and per-treatment master mixes with customizable preparation excess.
* **Empty-vector fill:** Top up treatments to a uniform final nucleic acid amount using an empty vector (e.g., pGEM) when needed.
* **Dynamic plate layouts:** Generates row-major well maps for plates and dishes (6-, 12-, 24-, and 96-well formats, plus multiple plates) so sample positions are clear before you pick up a pipette.
* **Actionable bench instructions:** Embeds exact calculated volumes directly into the chronological procedure steps rather than making you cross-reference a table.

### Additional Lab Protocols & Standalone Tools
* **RNA & Molecular Biology:** Generate protocols for **cDNA synthesis** and **Direct-zol RNA isolation**.
* **Nucleic Acid Dilution Calculator:** Prepare a chosen final volume using a calculated amount of stock solution and water (supports multiple samples and `.txt` export), or calculate how much water to add to an entire existing sample. Choose ng/µL or µM; initial and final concentrations must use the same unit, and no conversion is performed.

---

## Vision & Roadmap

LabProtocol's long-term goal is to grow from a set of standalone tools into a unified platform that connects multiple laboratory methods into complete experimental workflows. The following milestones are planned for future releases and are **not yet available in the app**:

* **Expanded Connected Workflows:** Extend the existing plate-layout-to-Direct-zol link to other stages—for example, *Cell Culture → Transfection → Cell Lysis → RNA Extraction → Ribo-seq Library Preparation* or *cDNA Synthesis → qPCR*.
* **Expanded Protocol Library:** Add additional methods used in the lab, including **polysome profiling**, **ribosome profiling (Ribo-seq)**, and **qPCR** (with longer-term plans for harvesting, protein extraction, Western blot, and IP).
* **UI & Usability Refinements:** Continue streamlining the web interface, forms, visual design, and generated documents.

---

## Important Note

Always review generated calculations, reagent details, and procedures against the relevant manufacturer/source protocols and your laboratory's requirements before use. **LabProtocol does not replace scientific judgment**, and custom experiment steps are not verified by the application.

---

## Quick Start

Use the hosted application on Render: **[Open LabProtocol](https://lab-protocol.onrender.com/)**.

1. **Build a complete experiment (Experiment Builder):**
   * From the home page, select **Open experiment builder**.
   * Enter your experiment's name, background/aims, and overall method.
   * Add a **plate layout** before configuring a **transfection protocol**. Under **Start from plate layout**, choose a supported layout and format to prefill cell types and treatments, then configure the protocol. Alternatively, select **Link plate layout** on an existing transfection step. Review the selected wells; cell type, treatment and format must match the configuration. The combined Word document calculates each treatment recipe for one well per selected cell type, ignoring repeated wells for recipe size; it does not determine mix counts or well-to-mix assignments. Decide those yourself and adjust quantities for incomplete sets. Previously entered mix numbers are ignored. The standalone preview remains pooled.
   * Add **RNA isolation** linked to selected wells, or add **custom steps** in the order you need. For RNA isolation, confirm the well assignments and enter the parameters for already-lysed samples.
   * Save an **editable experiment file** to keep or move your draft, or download a **combined Word document**.
2. **Use individual protocols or standalone tools:**
   * From the home page, jump directly into a specific protocol module (such as JetPRIME, Lipofectamine 2000, or RNA isolation) or the **Nucleic Acid Dilution Calculator**.
   * Enter your experimental details, review the calculated master mixes and instructions, and download the editable `.docx` (or `.txt` for dilutions).

---

## Run Locally

### Prerequisites
* Python 3
* `pip`
* Git

### Setup & Launch

1. **Clone the repository:**
   ```bash
   git clone https://github.com/eladit6789/wis-lab-protocol.git
   cd wis-lab-protocol
   ```

2. **Create and activate a virtual environment:**
   * **Windows (PowerShell):**
     ```powershell
     python -m venv .venv
     .\.venv\Scripts\Activate.ps1
     ```
   * **macOS / Linux:**
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```

3. **Install dependencies and start the server:**
   ```bash
   python -m pip install -r requirements.txt
   python app.py
   ```

4. Open **[http://127.0.0.1:10000](http://127.0.0.1:10000)** in your browser.
   * Use the `PORT` environment variable if you need to run on a different port.
   * Press `Ctrl+C` in the terminal to stop the server.

> **Security note:** The development server listens on all network interfaces and is not configured for production deployment. Run it only on a trusted network.

---

## Running Tests

With the virtual environment active and dependencies installed, run the test suite from the project root:

```bash
python -m unittest discover
```

---

## Feedback & Issues

If something is unclear, a calculation looks off, or you encounter a bug, please [open an issue](https://github.com/eladit6789/wis-lab-protocol/issues) describing:
1. What you tried to do
2. What you expected to happen
3. What actually happened

*Please avoid sharing confidential or unpublished experimental data in public issues.*