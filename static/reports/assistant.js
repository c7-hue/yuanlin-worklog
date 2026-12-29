(() => {
    const root = document.getElementById("ai-assistant");
    if (!root) return;

    const launcher = document.getElementById("ai-launcher");
    const panel = document.getElementById("ai-panel");
    const closeButton = document.getElementById("ai-close");
    const form = document.getElementById("ai-form");
    const input = document.getElementById("ai-input");
    const sendButton = document.getElementById("ai-send");
    const messages = document.getElementById("ai-messages");
    const history = [];

    function toggle(open) {
        panel.hidden = !open;
        launcher.setAttribute("aria-expanded", String(open));
        if (open) input.focus();
    }

    function appendMessage(role, text, className = "") {
        const item = document.createElement("div");
        item.className = `ai-message ${role} ${className}`.trim();
        item.textContent = text;
        messages.appendChild(item);
        messages.scrollTop = messages.scrollHeight;
        return item;
    }

    launcher.addEventListener("click", () => toggle(panel.hidden));
    closeButton.addEventListener("click", () => toggle(false));
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && !panel.hidden) toggle(false);
    });

    root.querySelectorAll("[data-question]").forEach((button) => {
        button.addEventListener("click", () => {
            input.value = button.dataset.question;
            form.requestSubmit();
        });
    });

    input.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
            event.preventDefault();
            form.requestSubmit();
        }
    });

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const message = input.value.trim();
        if (!message || sendButton.disabled) return;

        appendMessage("user", message);
        const requestHistory = history.slice(-8);
        history.push({ role: "user", content: message });
        input.value = "";
        sendButton.disabled = true;
        const loading = appendMessage("assistant", "小聆正在思考…", "loading");

        try {
            const response = await fetch(root.dataset.endpoint, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value,
                },
                body: JSON.stringify({ message, history: requestHistory }),
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.message || "暂时无法回答，请稍后再试。");
            loading.remove();
            appendMessage("assistant", data.reply);
            history.push({ role: "assistant", content: data.reply });
            if (history.length > 16) history.splice(0, history.length - 16);
        } catch (error) {
            loading.remove();
            appendMessage("assistant", error.message || "连接失败，请检查网络后重试。", "error");
        } finally {
            sendButton.disabled = false;
            input.focus();
        }
    });
})();

