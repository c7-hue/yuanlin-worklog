(() => {
    const pick = document.querySelector(".ms-pick");
    if (pick) {
        const input = pick.querySelector('input[type="file"]');
        input.addEventListener("change", () => {
            const file = input.files[0];
            pick.querySelector("[data-filename]").textContent = file ? file.name : "点击选择文件或拖放到这里";
            input.setCustomValidity(file && file.size > 8 * 1024 * 1024 ? "文件不能超过 8 MB" : "");
        });
        return;
    }
    const form = document.querySelector("#task-review");
    if (!form) return;
    const cards = [...form.querySelectorAll("[data-index]")];
    const all = form.querySelector("#all-tasks");
    const button = form.querySelector("button[type=submit]");
    const error = form.querySelector("[data-error]");
    const selected = card => card.querySelector("[data-choose]").checked;
    const people = card => [...card.querySelectorAll("[data-person]:checked")];
    function refreshCard(card) {
        const dated = card.querySelector("[data-date]").value;
        card.querySelector("[data-names]").textContent =
            people(card).map(box => box.dataset.label).join("、") || "请选择";
        card.querySelector("[data-badge]").textContent = !selected(card) ? "跳过" : dated ? "里程碑" : "待添加任务";
    }
    function refresh() {
        const chosen = cards.filter(selected);
        const dated = chosen.filter(card => card.querySelector("[data-date]").value).length;
        all.disabled = !cards.length;
        all.checked = chosen.length > 0 && chosen.length === cards.length;
        all.indeterminate = !all.checked && chosen.length > 0;
        button.disabled = !chosen.length;
        button.textContent = "确认导入 " + chosen.length + " 项";
        form.querySelector("[data-stats]").textContent = "里程碑 " + dated + "　待添加 " + (chosen.length - dated);
        error.textContent = "";
    }
    all.addEventListener("change", () => {
        cards.forEach(card => {
            card.querySelector("[data-choose]").checked = all.checked;
            refreshCard(card);
        });
        refresh();
    });
    form.addEventListener("change", event => {
        const card = event.target.closest("[data-index]");
        if (card) { refreshCard(card); refresh(); }
    });
    form.addEventListener("submit", event => {
        const rows = [];
        for (const card of cards.filter(selected)) {
            const index = Number(card.dataset.index);
            const title = card.querySelector("[data-title]").value.trim();
            const day = card.querySelector("[data-date]");
            const ids = people(card).map(box => Number(box.dataset.person));
            if (!title || !day.validity.valid || !ids.length) {
                event.preventDefault();
                card.querySelector(".ms-people").open = !ids.length;
                const field = !title ? "[data-title]" : !day.validity.valid ? "[data-date]" : "[data-person]";
                card.querySelector(field)?.focus();
                card.scrollIntoView({block:"center"});
                error.textContent = "请核对第 " + (index+1) + " 项的名称、日期和负责人。";
                return;
            }
            rows.push({index, title, date: day.value, ids, details: card.querySelector("[data-details]").value});
        }
        if (!rows.length) { event.preventDefault(); return; }
        form.elements.namedItem("rows").value = JSON.stringify(rows);
        button.disabled = true;
        button.textContent = "正在导入…";
    });
    window.addEventListener("pageshow", () => { cards.forEach(refreshCard); refresh(); });
    cards.forEach(refreshCard);
    refresh();
})();
