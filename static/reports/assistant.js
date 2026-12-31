// 远聆 AI 小助手前端逻辑。
//
// 聊天历史持久化机制：
// - 每条「正式完成」的消息（用户提问 + 助手成功回复）追加到 localStorage
//   的 `yuanling_chat_history`，格式为 [{role, text, time}]；
//   loading / 错误占位消息不入库。
// - 页面加载时读取该 key，自动恢复渲染（助手消息仍走 renderMarkdown，
//   用户消息仍走 textContent，与实时渲染路径一致），并同步回填给后端
//   做对话上下文的 history 数组，刷新后远聆仍记得之前的对话。
// - 容量保护：最多保留最近 MAX_HISTORY 条，超出丢弃最旧。
// - 聊天窗口头部的「清除历史」按钮经 confirm 确认后，清空 localStorage、
//   内存中的 history，并把消息区重置为初始欢迎语。
(() => {
    const root = document.getElementById("ai-assistant");
    if (!root) return;

    const launcher = document.getElementById("ai-launcher");
    const panel = document.getElementById("ai-panel");
    const closeButton = document.getElementById("ai-close");
    const clearButton = document.getElementById("ai-clear-history");
    const confirmOverlay = document.getElementById("ai-confirm-overlay");
    const confirmOk = document.getElementById("ai-confirm-ok");
    const confirmCancel = document.getElementById("ai-confirm-cancel");
    const form = document.getElementById("ai-form");
    const input = document.getElementById("ai-input");
    const sendButton = document.getElementById("ai-send");
    const messages = document.getElementById("ai-messages");
    const history = [];
    const STORAGE_KEY = "yuanling_chat_history";
    const MAX_HISTORY = 50;
    // 模板里的初始欢迎语，清空历史后用于重置消息区。
    const initialMessagesHtml = messages.innerHTML;
    let dragState = null;
    let suppressClick = false;

    function loadStoredHistory() {
        try {
            const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY));
            if (!Array.isArray(parsed)) return [];
            return parsed.filter(
                (item) => item
                    && (item.role === "user" || item.role === "assistant")
                    && typeof item.text === "string",
            );
        } catch {
            return [];
        }
    }

    function storeMessage(role, text) {
        const stored = loadStoredHistory();
        stored.push({ role, text, time: new Date().toISOString() });
        if (stored.length > MAX_HISTORY) {
            stored.splice(0, stored.length - MAX_HISTORY);
        }
        try {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(stored));
        } catch {}
    }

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

    function escapeHtml(text) {
        return text.replace(/[&<>"']/g, (char) => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;",
        })[char]);
    }

    // 轻量 Markdown 渲染：加粗、行内代码、代码块、标题、有序/无序列表、换行。
    // 输入先做 HTML 转义，AI 输出视为不可信内容，防止 XSS。
    function renderMarkdown(markdown) {
        const stashed = [];
        const stash = (html) => {
            stashed.push(html);
            return `\u0000${stashed.length - 1}\u0000`;
        };
        // 处理行内元素：行内代码先占位保护，再做加粗，避免互相干扰。
        const renderInline = (text) => text
            .replace(/`([^`\n]+)`/g, (_, code) => stash(`<code>${code}</code>`))
            .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
            .replace(/__([^_]+)__/g, "<strong>$1</strong>");

        const out = [];
        let paragraph = [];
        let listItems = [];
        let listType = null;
        let inCodeBlock = false;
        let codeBuffer = [];

        const flushParagraph = () => {
            if (!paragraph.length) return;
            out.push(`<p>${paragraph.map(renderInline).join("<br>")}</p>`);
            paragraph = [];
        };
        const flushList = () => {
            if (!listType) return;
            out.push(
                `<${listType}>`
                + listItems.map((item) => `<li>${renderInline(item)}</li>`).join("")
                + `</${listType}>`,
            );
            listItems = [];
            listType = null;
        };

        for (const line of escapeHtml(markdown).split(/\r?\n/)) {
            if (/^\s*```/.test(line)) {
                if (inCodeBlock) {
                    out.push(`<pre><code>${codeBuffer.join("\n")}</code></pre>`);
                    codeBuffer = [];
                    inCodeBlock = false;
                } else {
                    flushParagraph();
                    flushList();
                    inCodeBlock = true;
                }
                continue;
            }
            if (inCodeBlock) {
                codeBuffer.push(line);
                continue;
            }
            const heading = line.match(/^\s*(#{1,6})\s+(\S.*)$/);
            if (heading) {
                flushParagraph();
                flushList();
                const level = heading[1].length;
                out.push(`<h${level}>${renderInline(heading[2].trim())}</h${level}>`);
                continue;
            }
            const unordered = line.match(/^\s*[-*•]\s+(\S.*)$/);
            if (unordered) {
                flushParagraph();
                if (listType && listType !== "ul") flushList();
                listType = "ul";
                listItems.push(unordered[1]);
                continue;
            }
            const ordered = line.match(/^\s*\d{1,3}[.)]\s+(\S.*)$/);
            if (ordered) {
                flushParagraph();
                if (listType && listType !== "ol") flushList();
                listType = "ol";
                listItems.push(ordered[1]);
                continue;
            }
            if (!line.trim()) {
                flushParagraph();
                flushList();
                continue;
            }
            flushList();
            paragraph.push(line);
        }
        if (inCodeBlock && codeBuffer.length) {
            out.push(`<pre><code>${codeBuffer.join("\n")}</code></pre>`);
        }
        flushParagraph();
        flushList();

        return out.join("").replace(
            /\u0000(\d+)\u0000/g,
            (_, index) => stashed[Number(index)],
        );
    }

    function appendMessage(role, text, className = "") {
        const item = document.createElement("div");
        item.className = `ai-message ${role} ${className}`.trim();
        if (role === "assistant" && !className) {
            item.classList.add("md");
            item.innerHTML = renderMarkdown(text);
        } else {
            item.textContent = text;
        }
        messages.appendChild(item);
        messages.scrollTop = messages.scrollHeight;
        return item;
    }

    // 页面加载时恢复历史消息：有记录则替换初始欢迎语重新渲染，
    // 同时回填对话上下文，让刷新后远聆仍能接着之前的对话回答。
    const storedHistory = loadStoredHistory();
    if (storedHistory.length) {
        messages.innerHTML = "";
        for (const item of storedHistory) {
            appendMessage(item.role, item.text);
            history.push({ role: item.role, content: item.text });
        }
        if (history.length > 16) history.splice(0, history.length - 16);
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

    const closeConfirm = () => { confirmOverlay.hidden = true; };
    const doClear = () => {
        closeConfirm();
        try { localStorage.removeItem(STORAGE_KEY); } catch {}
        history.length = 0;
        messages.innerHTML = initialMessagesHtml;
    };
    // 自定义确认弹窗替代原生 confirm:点垃圾桶开弹窗,取消/遮罩/Esc 关闭,确定才清空
    clearButton.addEventListener("click", () => { confirmOverlay.hidden = false; });
    confirmOk.addEventListener("click", doClear);
    confirmCancel.addEventListener("click", closeConfirm);
    confirmOverlay.addEventListener("click", (event) => { if (event.target === confirmOverlay) closeConfirm(); });
    document.addEventListener("keydown", (event) => { if (event.key === "Escape" && !confirmOverlay.hidden) closeConfirm(); });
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
        storeMessage("user", message);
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
            storeMessage("assistant", data.reply);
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
