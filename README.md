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
* Link a plate layout to **transfection** and **Direct-zol RNA isolation** steps using selected wells.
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
* **Feedback:** Send private feedback or request public display after administrator approval.

---

## Vision & Roadmap

LabProtocol's long-term goal is to grow from a set of standalone tools into a unified platform that connects multiple laboratory methods into complete experimental workflows. The following milestones are planned for future releases and are **not yet available in the app**:

* **Expanded Connected Workflows:** Extend the existing plate-layout links to additional experimental stages.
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
   * Add a **plate layout** and link selected wells to a **transfection** or **RNA isolation** step.
   * Add **custom steps** in the order you need. For RNA isolation, confirm the well assignments and enter the parameters for already-lysed samples.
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

Use the **Feedback** page to report bugs, request changes or protocols, or share general feedback:

1. Select a category and write your message.
2. Choose **Private** or **Public after approval**, then select **Send feedback**.

Private submissions are emailed to the administrator and are not saved as feedback records. Public submissions are saved for moderation and appear on the site only after approval. Resend processes all submitted messages, and Neon stores submissions requested for public display. A hashed network identifier is temporarily stored to limit spam. Do not include confidential or unpublished research data, credentials, or personal information.

You can still [open an issue](https://github.com/eladit6789/wis-lab-protocol/issues) instead, describing:
1. What you tried to do
2. What you expected to happen
3. What actually happened

*Please avoid sharing confidential or unpublished experimental data in public issues.*