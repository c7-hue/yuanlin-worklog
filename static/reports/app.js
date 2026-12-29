document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll(".message button").forEach((button) => {
        button.addEventListener("click", () => button.parentElement.remove());
    });

    document.querySelectorAll("form[data-confirm]").forEach((form) => {
        form.addEventListener("submit", (event) => {
            if (!window.confirm(form.dataset.confirm)) event.preventDefault();
        });
    });

    document.querySelectorAll("[data-copy]").forEach((button) => {
        button.addEventListener("click", async () => {
            try {
                await navigator.clipboard.writeText(button.dataset.copy);
                const original = button.textContent;
                button.textContent = "已复制";
                setTimeout(() => { button.textContent = original; }, 1500);
            } catch {
                window.prompt("请复制邀请码：", button.dataset.copy);
            }
        });
    });
});

