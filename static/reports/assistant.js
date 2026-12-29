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
    let dragState = null;
    let suppressClick = false;

    function positionPanel() {
        const rect = launcher.getBoundingClientRect();
        const panelWidth = Math.min(380, window.innerWidth - 30);
        const desiredLeft = Math.min(
            Math.max(8, rect.left),
            Math.max(8, window.innerWidth - panelWidth - 8),
        );
        root.classList.remove("panel-left");
        panel.style.left = `${desiredLeft - rect.left}px`;
        panel.style.right = "auto";
        root.classList.toggle("panel-below", rect.top < 360);
    }

    function setPosition(left, top) {
        const maxLeft = Math.max(8, window.innerWidth - root.offsetWidth - 8);
        const maxTop = Math.max(8, window.innerHeight - root.offsetHeight - 8);
        root.style.left = `${Math.min(maxLeft, Math.max(8, left))}px`;
        root.style.top = `${Math.min(maxTop, Math.max(8, top))}px`;
        root.style.right = "auto";
        root.style.bottom = "auto";
        positionPanel();
    }

    try {
        const saved = JSON.parse(localStorage.getItem("yuanling-assistant-position"));
        if (saved && Number.isFinite(saved.left) && Number.isFinite(saved.top)) {
            setPosition(saved.left, saved.top);
        }
    } catch {}

    launcher.addEventListener("pointerdown", (event) => {
        if (event.button !== 0) return;
        const rect = root.getBoundingClientRect();
        dragState = {
            pointerId: event.pointerId,
            startX: event.clientX,
            startY: event.clientY,
            offsetX: event.clientX - rect.left,
            offsetY: event.clientY - rect.top,
            moved: false,
        };
        try { launcher.setPointerCapture(event.pointerId); } catch {}
    });

    launcher.addEventListener("pointermove", (event) => {
        if (!dragState) return;
        const distance = Math.hypot(
            event.clientX - dragState.startX,
            event.clientY - dragState.startY,
        );
        if (!dragState.moved && distance < 6) return;
        dragState.moved = true;
        suppressClick = true;
        setPosition(
            event.clientX - dragState.offsetX,
            event.clientY - dragState.offsetY,
        );
    });

    function finishDrag() {
        if (!dragState) return;
        if (dragState.moved) {
            try {
                localStorage.setItem(
                    "yuanling-assistant-position",
                    JSON.stringify({ left: parseFloat(root.style.left), top: parseFloat(root.style.top) }),
                );
            } catch {}
        }
        dragState = null;
    }

    launcher.addEventListener("pointerup", finishDrag);
    launcher.addEventListener("pointercancel", finishDrag);
    window.addEventListener("resize", () => {
        if (root.style.left && root.style.top) {
            setPosition(parseFloat(root.style.left), parseFloat(root.style.top));
        } else {
            positionPanel();
        }
    });

    function toggle(open) {
        positionPanel();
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

    launcher.addEventListener("click", (event) => {
        if (suppressClick) {
            event.preventDefault();
            suppressClick = false;
            return;
        }
        toggle(panel.hidden);
    });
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
        const loading = appendMessage("assistant", "远聆正在思考…", "loading");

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
