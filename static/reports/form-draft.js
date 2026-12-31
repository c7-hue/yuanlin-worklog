document.addEventListener("DOMContentLoaded", () => {
    const form = document.querySelector("form[data-draft-key]");
    if (!form || form.dataset.isNew !== "true") return;

    const dateInput = form.querySelector("input[type='date']");
    const keyFor = () => `worklog-draft:${location.pathname}:${form.dataset.draftKey}:${dateInput?.value || ""}`;
    const excluded = new Set(["csrfmiddlewaretoken", "code", "invite_code", "action"]);
    const fields = [...form.querySelectorAll("input, textarea, select")].filter(
        (field) => !excluded.has(field.name) && !["password", "hidden"].includes(field.type),
    );

    try {
        const saved = JSON.parse(localStorage.getItem(keyFor()) || "null");
        if (saved) {
            fields.forEach((field) => {
                if (Object.prototype.hasOwnProperty.call(saved, field.name)) {
                    if (field.name === "planned_work") {
                        const marker = /【里程碑 #\d+ · [^】\r\n]*】/g;
                        const tasks = field.value.match(marker) || [];
                        const notes = saved[field.name].replace(marker, "").trimEnd();
                        field.value = [notes, ...tasks].filter(Boolean).join("\n");
                    } else {
                        field.value = saved[field.name];
                    }
                }
            });
            form.dataset.draftRestored = "true";
        }
    } catch {}

    let timer;
    form.addEventListener("input", () => {
        clearTimeout(timer);
        timer = setTimeout(() => {
            const values = {};
            fields.forEach((field) => { values[field.name] = field.value; });
            try { localStorage.setItem(keyFor(), JSON.stringify(values)); } catch {}
        }, 250);
    });
    form.addEventListener("submit", () => {
        try { localStorage.removeItem(keyFor()); } catch {}
    });
});

