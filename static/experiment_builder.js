(function () {
    const draftKey = "labprotocol-experiment-builder";
    const pendingKey = "labprotocol-experiment-pending";
    const listInputsKey = "labprotocol-experiment-list-inputs";
    const message = document.getElementById("message");
    const stepsContainer = document.getElementById("steps");
    const labels = {
        jetprime: "JetPRIME", lipofectamine: "Lipofectamine 2000",
        hbs: "HBS / CaCl2", jetpei: "jetPEI / PEI"
    };
    const fields = ["name", "background", "method"];
    const plateFormats = JSON.parse(document.getElementById("plate-formats").textContent);
    const emptyDraft = () => ({
        format: "labprotocol-experiment", version: 1,
        name: "", background: "", aim: "", method: "", steps: []
    });
    let draft;
    let listInputs = {};

    function newId() {
        let id;
        do {
            id = Date.now().toString(36) + "-" + Math.random().toString(36).slice(2);
        } while (draft.steps.some(step => step.id === id));
        return id;
    }

    function showError(text) {
        message.className = "error";
        message.setAttribute("role", "alert");
        message.textContent = text;
        message.hidden = false;
        message.scrollIntoView({ block: "nearest" });
    }

    function showStatus(text) {
        message.className = "success";
        message.setAttribute("role", "status");
        message.textContent = text;
        message.hidden = false;
        message.scrollIntoView({ block: "nearest" });
    }

    function saveDraft() {
        try {
            sessionStorage.setItem(draftKey, JSON.stringify(draft));
            sessionStorage.setItem(listInputsKey, JSON.stringify(listInputs));
            return true;
        } catch (error) {
            showError("Could not save this browser-tab draft. Save an editable file before leaving: " + error.message);
            return false;
        }
    }

    function makeButton(text, handler, disabled) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = text;
        button.disabled = disabled;
        button.addEventListener("click", handler);
        return button;
    }

    function configure(method, step) {
        if (!saveDraft()) return;
        try {
            sessionStorage.setItem(pendingKey, JSON.stringify({
                id: step ? step.id : newId(),
                method,
                editing: Boolean(step)
            }));
        } catch (error) {
            showError("Could not start the transfection step: " + error.message);
            return;
        }
        if (!step) {
            location.href = "/transfection/" + method;
            return;
        }
        const form = document.createElement("form");
        form.method = "POST";
        form.action = "/transfection/" + method;
        for (const [name, value] of [...step.fields, ["action", "edit_details"]]) {
            const input = document.createElement("input");
            input.type = "hidden";
            input.name = name;
            input.value = value;
            form.appendChild(input);
        }
        document.body.appendChild(form);
        form.submit();
    }

    function stepInput(step, key, labelText, tag) {
        const label = document.createElement("label");
        label.textContent = labelText;
        const input = document.createElement(tag);
        if (tag === "input") input.type = "text";
        input.value = step[key];
        input.addEventListener("input", () => {
            step[key] = input.value;
            saveDraft();
        });
        label.appendChild(input);
        return label;
    }

    function renderPlate(step, plate, plateIndex) {
        const container = document.createElement("div");
        container.className = "plate";
        const heading = document.createElement("h4");
        heading.textContent = `Plate ${plateIndex + 1} (${plate.format}-well)`;
        container.appendChild(heading);

        const selected = new Set();
        const count = document.createElement("p");
        count.setAttribute("role", "status");
        const grid = document.createElement("div");
        grid.className = "plate-grid";
        const table = document.createElement("table");
        table.setAttribute("aria-label", heading.textContent);
        const dimensions = plateFormats[plate.format];
        const buttons = new Map();
        let drag = null;
        let suppressClick = false;
        function refreshSelection() {
            count.textContent = selected.size + " wells selected";
            for (const [position, button] of buttons) {
                const pressed = String(selected.has(position));
                if (button.getAttribute("aria-pressed") !== pressed) {
                    button.setAttribute("aria-pressed", pressed);
                }
            }
        }
        function refresh() {
            for (const [position, button] of buttons) {
                const assignment = plate.wells[position];
                const cell = assignment && (assignment.cell || "Cell type not assigned");
                const treatment = assignment && (assignment.treatment || "Treatment not assigned");
                button.textContent = position + (assignment
                    ? "\n" + cell + "\n" + treatment : "\nEmpty");
                button.setAttribute("aria-label", position + (assignment
                    ? ": " + cell + ", " + treatment : ": empty"));
                button.classList.toggle("assigned", Boolean(assignment));
            }
            refreshSelection();
        }
        function toggleGroup(positions) {
            const remove = positions.every(position => selected.has(position));
            positions.forEach(position => remove ? selected.delete(position) : selected.add(position));
            refreshSelection();
        }

        const header = table.insertRow();
        header.appendChild(document.createElement("th"));
        for (let col = 1; col <= dimensions.columns; col++) {
            const cell = document.createElement("th");
            const button = makeButton(String(col), () => toggleGroup(
                Array.from({ length: dimensions.rows }, (_, row) => String.fromCharCode(65 + row) + col)
            ));
            button.setAttribute("aria-label", "Select column " + col);
            cell.appendChild(button);
            header.appendChild(cell);
        }
        for (let row = 0; row < dimensions.rows; row++) {
            const letter = String.fromCharCode(65 + row);
            const tr = table.insertRow();
            const rowHeader = document.createElement("th");
            const button = makeButton(letter, () => toggleGroup(
                Array.from({ length: dimensions.columns }, (_, col) => letter + (col + 1))
            ));
            button.setAttribute("aria-label", "Select row " + letter);
            rowHeader.appendChild(button);
            tr.appendChild(rowHeader);
            for (let col = 1; col <= dimensions.columns; col++) {
                const position = letter + col;
                const td = tr.insertCell();
                const well = makeButton(position, () => {
                    if (suppressClick) {
                        suppressClick = false;
                        return;
                    }
                    toggleGroup([position]);
                });
                well.className = "well";
                well.dataset.row = row;
                well.dataset.column = col;
                well.addEventListener("pointerdown", event => {
                    if (event.pointerType !== "mouse" || event.button !== 0) return;
                    drag = {
                        pointerId: event.pointerId, row, col,
                        endRow: row, endCol: col, moved: false,
                        selecting: !selected.has(position),
                        previous: new Set(selected)
                    };
                    well.setPointerCapture(event.pointerId);
                });
                well.addEventListener("pointermove", event => {
                    if (!drag || drag.pointerId !== event.pointerId) return;
                    const element = document.elementFromPoint(event.clientX, event.clientY);
                    const target = element && element.closest("button.well");
                    if (!target || !table.contains(target)) return;
                    const endRow = Number(target.dataset.row);
                    const endCol = Number(target.dataset.column);
                    if (endRow === drag.endRow && endCol === drag.endCol) return;
                    drag.endRow = endRow;
                    drag.endCol = endCol;
                    drag.moved = true;
                    selected.clear();
                    drag.previous.forEach(position => selected.add(position));
                    for (let r = Math.min(drag.row, endRow); r <= Math.max(drag.row, endRow); r++) {
                        for (let c = Math.min(drag.col, endCol); c <= Math.max(drag.col, endCol); c++) {
                            const position = String.fromCharCode(65 + r) + c;
                            if (drag.selecting) selected.add(position);
                            else selected.delete(position);
                        }
                    }
                    refreshSelection();
                });
                well.addEventListener("pointerup", event => {
                    if (!drag || drag.pointerId !== event.pointerId) return;
                    if (drag.moved) {
                        suppressClick = true;
                        setTimeout(() => { suppressClick = false; }, 0);
                    }
                    drag = null;
                });
                well.addEventListener("lostpointercapture", event => {
                    if (!drag || drag.pointerId !== event.pointerId) return;
                    selected.clear();
                    drag.previous.forEach(position => selected.add(position));
                    drag = null;
                    refreshSelection();
                });
                buttons.set(position, well);
                td.appendChild(well);
            }
        }
        grid.appendChild(table);
        container.appendChild(grid);
        container.appendChild(count);
        container.appendChild(makeButton("Select all wells", () => toggleGroup(Array.from(buttons.keys()))));
        container.appendChild(makeButton("Clear selection", () => { selected.clear(); refresh(); }));

        function assignmentInput(labelText, options) {
            const label = document.createElement("label");
            label.textContent = labelText;
            const input = document.createElement("select");
            const placeholder = document.createElement("option");
            placeholder.value = "";
            placeholder.textContent = "Select " + labelText.toLowerCase();
            input.appendChild(placeholder);
            options.forEach(value => {
                const option = document.createElement("option");
                option.value = value;
                option.textContent = value;
                input.appendChild(option);
            });
            label.appendChild(input);
            container.appendChild(label);
            return input;
        }
        function setAssignment(key, value) {
            if (!selected.size) {
                showError("Select one or more wells first.");
                return;
            }
            for (const position of selected) {
                const assignment = plate.wells[position] || { cell: "", treatment: "" };
                assignment[key] = value;
                if (assignment.cell || assignment.treatment) plate.wells[position] = assignment;
                else delete plate.wells[position];
            }
            message.hidden = true;
            saveDraft();
            refresh();
        }
        const cellInput = assignmentInput("Cell type", step.cell_types);
        container.appendChild(makeButton("Assign cell type", () => {
            if (!cellInput.value) {
                showError("Select a cell type to assign.");
                return;
            }
            setAssignment("cell", cellInput.value);
        }));
        container.appendChild(makeButton("Clear cell type", () => setAssignment("cell", "")));
        const treatmentInput = assignmentInput("Treatment", step.treatments);
        container.appendChild(makeButton("Assign treatment", () => {
            if (!treatmentInput.value) {
                showError("Select a treatment to assign.");
                return;
            }
            setAssignment("treatment", treatmentInput.value);
        }));
        container.appendChild(makeButton("Clear treatment", () => setAssignment("treatment", "")));
        container.appendChild(makeButton("Clear selected wells", () => {
            if (!selected.size) {
                showError("Select one or more wells to clear.");
                return;
            }
            for (const position of selected) delete plate.wells[position];
            selected.clear();
            message.hidden = true;
            saveDraft();
            refresh();
        }));
        container.appendChild(makeButton("Remove plate", () => {
            if (!confirm("Remove this plate and its well assignments?")) return;
            step.plates.splice(plateIndex, 1);
            saveDraft(); render();
        }));
        refresh();
        return container;
    }

    function renderPlateLayout(step, card) {
        const note = document.createElement("p");
        note.textContent = "First add cell types and treatments. Click wells or drag across them " +
            "to select or deselect a rectangular area, starting on an unselected or selected well. " +
            "You can also select rows or columns. " +
            "Assign cell types and treatments independently. " +
            "Missing values are marked as not assigned. " +
            "This layout does not change transfection calculations; check that they agree.";
        card.appendChild(note);
        function renderList(key, labelText, assignmentKey) {
            const name = labelText.toLowerCase();
            const heading = document.createElement("h4");
            heading.textContent = labelText + "s";
            card.appendChild(heading);
            if (!listInputs[step.id]) listInputs[step.id] = {};
            if (!Array.isArray(listInputs[step.id][key])) listInputs[step.id][key] = [""];
            const rows = listInputs[step.id][key];
            const inputList = document.createElement("div");
            card.appendChild(inputList);
            function renderInputs() {
                inputList.replaceChildren();
                rows.forEach((value, index) => {
                    const row = document.createElement("div");
                    row.className = "list-input-row";
                    const label = document.createElement("label");
                    label.textContent = labelText + " " + (index + 1);
                    const input = document.createElement("input");
                    input.type = "text";
                    input.value = value;
                    input.addEventListener("input", () => {
                        rows[index] = input.value;
                        saveDraft();
                    });
                    label.appendChild(input);
                    row.appendChild(label);
                    const remove = makeButton("Remove", () => {
                        rows.splice(index, 1);
                        if (!rows.length) rows.push("");
                        saveDraft();
                        renderInputs();
                    });
                    remove.setAttribute("aria-label", "Remove " + name + " field " + (index + 1));
                    row.appendChild(remove);
                    inputList.appendChild(row);
                });
            }
            renderInputs();
            card.appendChild(makeButton("+ Add " + name + " field", () => {
                rows.push("");
                saveDraft();
                renderInputs();
                inputList.querySelector("div:last-child input").focus();
            }));
            card.appendChild(makeButton("Add all " + name + "s", () => {
                const values = rows.map(value => value.trim()).filter(value => value);
                if (!values.length) {
                    showError("Enter at least one " + name + ".");
                    return;
                }
                if (new Set(values).size !== values.length ||
                        values.some(value => step[key].includes(value))) {
                    showError("Each " + name + " must be unique, including those already in the list.");
                    return;
                }
                step[key].push(...values);
                listInputs[step.id][key] = [""];
                message.hidden = true;
                saveDraft(); render();
            }));
            const hint = document.createElement("p");
            hint.textContent = "Filled fields must be added to the list before assigning wells, saving a file, or exporting.";
            card.appendChild(hint);
            const list = document.createElement("ul");
            step[key].forEach(value => {
                const item = document.createElement("li");
                item.appendChild(document.createTextNode(value + " "));
                item.appendChild(makeButton("Remove " + labelText.toLowerCase() + " " + value, () => {
                    if (step.plates.some(plate => Object.values(plate.wells)
                            .some(assignment => assignment[assignmentKey] === value))) {
                        showError("Clear or change wells using " + value + " before removing it.");
                        return;
                    }
                    step[key] = step[key].filter(entry => entry !== value);
                    message.hidden = true;
                    saveDraft(); render();
                }));
                list.appendChild(item);
            });
            card.appendChild(list);
        }
        renderList("cell_types", "Cell type", "cell");
        renderList("treatments", "Treatment", "treatment");
        step.plates.forEach((plate, index) => card.appendChild(renderPlate(step, plate, index)));
        const label = document.createElement("label");
        label.textContent = "Plate format";
        const format = document.createElement("select");
        Object.keys(plateFormats).forEach(key => {
            const option = document.createElement("option");
            option.value = key;
            option.textContent = key + "-well";
            if (key === "24") option.selected = true;
            format.appendChild(option);
        });
        label.appendChild(format);
        card.appendChild(label);
        const countLabel = document.createElement("label");
        countLabel.textContent = "Number of plates to add";
        const count = document.createElement("input");
        count.type = "number";
        count.min = "1";
        count.max = "50";
        count.value = "1";
        countLabel.appendChild(count);
        card.appendChild(countLabel);
        card.appendChild(makeButton("Add plates", () => {
            const number = Number(count.value);
            if (!Number.isInteger(number) || number < 1 || number + step.plates.length > 50) {
                showError("Add a whole number of plates; each layout can contain at most 50 plates.");
                return;
            }
            for (let i = 0; i < number; i++) step.plates.push({ format: format.value, wells: {} });
            message.hidden = true;
            saveDraft(); render();
        }));
    }

    function restorePlateLists(experiment) {
        experiment.steps.filter(step => step.type === "plate_layout").forEach(step => {
            for (const [key, assignmentKey] of [["cell_types", "cell"], ["treatments", "treatment"]]) {
                if (!Array.isArray(step[key])) {
                    step[key] = [...new Set(step.plates.flatMap(plate =>
                        Object.values(plate.wells).map(assignment => assignment[assignmentKey])
                    ).filter(value => value))];
                }
            }
        });
    }

    function combineBackgroundAndAim(experiment) {
        experiment.background = [experiment.background, experiment.aim]
            .filter(value => value.trim()).join("\n\n");
        experiment.aim = "";
    }

    function render() {
        fields.forEach(key => { document.getElementById(key).value = draft[key]; });
        stepsContainer.replaceChildren();
        if (!draft.steps.length) {
            stepsContainer.textContent = "No steps added yet.";
            return;
        }
        draft.steps.forEach((step, index) => {
            const card = document.createElement("div");
            card.className = "step";
            const heading = document.createElement("h3");
            heading.textContent = "Step " + (index + 1) + ": " +
                (step.type === "custom" ? "Custom method" :
                    step.type === "plate_layout" ? "Plate layout" : "Cell transfection - " + labels[step.method]);
            card.appendChild(heading);
            if (step.type === "custom") {
                card.appendChild(stepInput(step, "name", "Step name", "input"));
                card.appendChild(stepInput(step, "instructions", "Instructions", "textarea"));
            } else if (step.type === "plate_layout") {
                renderPlateLayout(step, card);
            } else {
                const text = document.createElement("p");
                const nameField = step.fields.find(([key]) => key === "protocol_name");
                text.textContent = "Configured protocol: " + (nameField ? nameField[1] : labels[step.method]);
                card.appendChild(text);
                card.appendChild(makeButton("Edit transfection", () => configure(step.method, step)));
            }
            card.appendChild(makeButton("Move up", () => {
                [draft.steps[index - 1], draft.steps[index]] = [draft.steps[index], draft.steps[index - 1]];
                saveDraft(); render();
            }, index === 0));
            card.appendChild(makeButton("Move down", () => {
                [draft.steps[index + 1], draft.steps[index]] = [draft.steps[index], draft.steps[index + 1]];
                saveDraft(); render();
            }, index === draft.steps.length - 1));
            card.appendChild(makeButton("Remove", () => {
                if (!confirm("Remove this step from the experiment?")) return;
                delete listInputs[step.id];
                draft.steps.splice(index, 1);
                saveDraft(); render();
            }));
            stepsContainer.appendChild(card);
        });
    }

    function download(blob, filename) {
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = filename;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

    async function post(url, data) {
        const response = await fetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(data)
        });
        if (!response.ok) {
            const result = await response.json();
            throw new Error(result.error || "The server could not process the experiment.");
        }
        return response;
    }

    try {
        draft = JSON.parse(sessionStorage.getItem(draftKey) || "null") || emptyDraft();
        if (!Array.isArray(draft.steps)) throw new Error("The stored draft is invalid.");
        listInputs = JSON.parse(sessionStorage.getItem(listInputsKey) || "null") || {};
        if (typeof listInputs !== "object" || Array.isArray(listInputs)) {
            throw new Error("The stored list inputs are invalid.");
        }
        combineBackgroundAndAim(draft);
        restorePlateLists(draft);
    } catch (error) {
        draft = emptyDraft();
        listInputs = {};
        showError("Could not restore the browser-tab draft: " + error.message + ". Open a saved experiment file.");
    }
    fields.forEach(key => {
        document.getElementById(key).addEventListener("input", event => {
            draft[key] = event.target.value;
            saveDraft();
        });
    });
    document.getElementById("add-custom").addEventListener("click", () => {
        draft.steps.push({ id: newId(), type: "custom", name: "", instructions: "" });
        saveDraft(); render();
    });
    document.getElementById("add-plate-layout").addEventListener("click", () => {
        draft.steps.push({
            id: newId(), type: "plate_layout", cell_types: [], treatments: [], plates: []
        });
        saveDraft(); render();
    });
    document.getElementById("add-transfection").addEventListener("click", () => {
        configure(document.getElementById("transfection-method").value);
    });
    document.getElementById("save-file").addEventListener("click", () => {
        if (hasPendingListInputs()) return;
        const file = new Blob([JSON.stringify(draft, null, 2)], { type: "application/json" });
        if (file.size > 2 * 1024 * 1024) {
            showError("The experiment is larger than 2 MB and cannot be saved as an editable file.");
            return;
        }
        download(file,
            (draft.name.trim().replace(/[\\/:*?"<>|]/g, "_") || "experiment") + ".json");
    });
    document.getElementById("open-file").addEventListener("change", async event => {
        const file = event.target.files[0];
        if (!file) return;
        try {
            if (file.size > 2 * 1024 * 1024) throw new Error("The file is larger than 2 MB.");
            const loaded = JSON.parse(await file.text());
            await post("/experiment/validate", loaded);
            combineBackgroundAndAim(loaded);
            restorePlateLists(loaded);
            if ((fields.some(key => draft[key].trim()) || draft.steps.length) &&
                    !confirm("Opening this file replaces the current draft. Save the current experiment first if needed. Continue?")) return;
            draft = loaded;
            listInputs = {};
            if (!saveDraft()) throw new Error("Could not save the opened file in this tab.");
            sessionStorage.removeItem(pendingKey);
            render();
            const stepCount = draft.steps.length;
            const stepLabel = stepCount === 1 ? "step" : "steps";
            showStatus(
                stepCount
                    ? `Opened "${draft.name}" with ${stepCount} ${stepLabel}. Review the steps above.`
                    : `Opened "${draft.name}", but this file contains no experiment steps.`
            );
        } catch (error) {
            showError("Could not open the experiment file: " + error.message);
        } finally {
            event.target.value = "";
        }
    });
    document.getElementById("download-word").addEventListener("click", async () => {
        if (hasPendingListInputs()) return;
        try {
            const response = await post("/experiment/download", draft);
            download(await response.blob(),
                (draft.name.trim().replace(/[\\/:*?"<>|]/g, "_") || "experiment") + ".docx");
            message.hidden = true;
        } catch (error) {
            showError("Could not generate the Word document: " + error.message);
        }
    });
    document.getElementById("new-experiment").addEventListener("click", () => {
        if (!confirm("Start a new experiment? Save your current experiment first if you want to keep it.")) return;
        draft = emptyDraft();
        listInputs = {};
        try { sessionStorage.removeItem(pendingKey); }
        catch (error) { showError("Could not clear the pending step: " + error.message); }
        saveDraft(); render();
    });
    function hasPendingListInputs() {
        const pending = draft.steps.some(step => step.type === "plate_layout" &&
            ["cell_types", "treatments"].some(key =>
                (listInputs[step.id] && listInputs[step.id][key] || [])
                    .some(value => value.trim())));
        if (pending) showError("Add all filled cell type and treatment fields to their lists, or clear them first.");
        return pending;
    }
    render();
})();
