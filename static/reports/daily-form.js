document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("daily-report-form");
    if (!form || form.dataset.isNew !== "true") return;
    const dateInput = document.getElementById("id_report_date");
    let dirty = false;

    form.addEventListener("input", (event) => {
        if (event.target !== dateInput) dirty = true;
    });

    dateInput.addEventListener("change", () => {
        if (dirty || form.dataset.draftRestored === "true" || !dateInput.value) return;
        const url = new URL(window.location.href);
        url.searchParams.set("date", dateInput.value);
        window.location.assign(url);
    });
});

