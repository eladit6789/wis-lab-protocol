(function () {
    const button = document.getElementById("add-to-experiment");
    const message = document.getElementById("experiment-message");
    const pendingKey = "labprotocol-experiment-pending";
    const draftKey = "labprotocol-experiment-builder";

    function error(text) {
        message.textContent = text;
        message.hidden = false;
    }

    let pending;
    try {
        pending = JSON.parse(sessionStorage.getItem(pendingKey) || "null");
    } catch (exception) {
        error("Unable to read the experiment draft. Return to the builder and try again.");
        return;
    }
    if (!pending || pending.method !== button.dataset.methodId) return;
    button.hidden = false;
    button.addEventListener("click", () => {
        try {
            const draft = JSON.parse(sessionStorage.getItem(draftKey));
            if (!draft || !Array.isArray(draft.steps)) throw new Error("Missing experiment draft.");
            const fields = Array.from(new FormData(document.getElementById("protocol-export-form")).entries())
                .filter(([key]) => key !== "stage" && key !== "action");
            const step = { id: pending.id, type: "transfection", method: pending.method, fields };
            const index = draft.steps.findIndex(item => item.id === pending.id);
            if (pending.editing && index < 0) throw new Error("The step no longer exists in the experiment.");
            if (pending.link) step.link = pending.link;
            else if (index >= 0 && draft.steps[index].link) step.link = draft.steps[index].link;
            if (index < 0) draft.steps.push(step);
            else draft.steps[index] = step;
            sessionStorage.setItem(draftKey, JSON.stringify(draft));
            sessionStorage.removeItem(pendingKey);
            location.href = "/experiment";
        } catch (exception) {
            error("Could not add the protocol to the experiment: " + exception.message);
        }
    });
})();
