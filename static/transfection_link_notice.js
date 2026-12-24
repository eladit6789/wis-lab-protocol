(function () {
    let linked = false;
    try {
        const pending = JSON.parse(sessionStorage.getItem("labprotocol-experiment-pending") || "null");
        if (!pending || pending.method !== document.body.dataset.methodId) return;
        if (pending.link) linked = true;
        else if (pending.editing) {
            const draft = JSON.parse(sessionStorage.getItem("labprotocol-experiment-builder") || "null");
            if (!draft || !Array.isArray(draft.steps)) throw new Error("Missing experiment draft.");
            const step = draft.steps.find(item => item.id === pending.id);
            if (!step) throw new Error("Missing transfection step.");
            linked = Boolean(step.link);
        }
    } catch (error) {
        const warning = document.createElement("div");
        warning.className = "warning";
        warning.setAttribute("role", "alert");
        warning.textContent = "Could not check the experiment link. Return to the builder and verify the selected wells.";
        document.querySelector("h1").after(warning);
        return;
    }
    if (!linked) return;
    const warning = document.createElement("div");
    warning.className = "warning";
    warning.setAttribute("role", "note");
    warning.textContent = "This setup and preview show pooled treatment calculations, not the linked " +
        "representative mix recipes. Group well counts here do not determine the linked recipe sizes. " +
        "Use the combined experiment Word document for per-mix quantities.";
    document.querySelector("h1").after(warning);
})();
