document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("daily-report-form");
    if (!form) return;
    const isNew = form.dataset.isNew === "true";
    const dateInput = document.getElementById("id_report_date");
    let dirty = false;

    // 日期切换:内容有改动就跳转到对应日期(新建模式)
    if (isNew) {
        form.addEventListener("input", (event) => {
            if (event.target !== dateInput) dirty = true;
        });
        dateInput.addEventListener("change", () => {
            if (dirty || form.dataset.draftRestored === "true" || !dateInput.value) return;
            const url = new URL(window.location.href);
            url.searchParams.set("date", dateInput.value);
            window.location.assign(url);
        });
    }

    // ===== 自动保存(与周计划一致:写了就存,不用点按钮) =====
    const csrf = form.querySelector("[name=csrfmiddlewaretoken]");
    let saveTimer = null;
    let saving = false;
    let pending = false;

    // 状态徽标(沿用周计划的"保存中…/已保存·团队可见"风格)
    let badge = document.getElementById("daily-save-badge");
    if (!badge) {
        badge = document.createElement("span");
        badge.id = "daily-save-badge";
        badge.style.cssText = "margin-left:12px;font-size:.8rem;color:#728491;font-weight:600;";
        const actions = form.querySelector(".form-actions");
        if (actions) actions.prepend(badge);
    }
    const setBadge = (text, color) => {
        badge.textContent = text;
        badge.style.color = color || "#728491";
    };

    async function autoSave() {
        if (!dirty) return;
        if (saving) { pending = true; return; }
        saving = true;
        setBadge("保存中…");
        try {
            const res = await fetch(form.action || window.location.href, {
                method: "POST",
                headers: { "X-CSRFToken": csrf ? csrf.value : "", "X-Autosave": "1" },
                body: new FormData(form),
            });
            const data = await res.json().catch(() => ({}));
            if (res.ok && data.ok) {
                dirty = false;
                setBadge("已保存 · 团队可见 ✓", "#087e79");
                // 新建成功后改成更新模式,后续保存走 edit 接口,不重复建记录
                if (isNew && data.id && data.editUrl) {
                    form.dataset.isNew = "false";
                    form.action = data.editUrl;
                    window.history.replaceState(null, "", data.editUrl);
                }
            } else {
                setBadge("保存失败,请检查内容", "#b74040");
            }
        } catch (e) {
            setBadge("网络异常,稍后自动重试", "#b74040");
        } finally {
            saving = false;
            if (pending) { pending = false; autoSave(); }
        }
    }

    form.addEventListener("input", (event) => {
        if (event.target === dateInput) return;
        dirty = true;
        setBadge("编辑中…");
        clearTimeout(saveTimer);
        saveTimer = setTimeout(autoSave, 1000); // 停顿 1 秒后自动保存
    });

    // 手动保存按钮保留为兜底,但提示现在自动保存
    const submitBtn = form.querySelector('[type="submit"]');
    if (submitBtn) {
        submitBtn.innerHTML = '保存并返回 <span>→</span>';
    }
});
