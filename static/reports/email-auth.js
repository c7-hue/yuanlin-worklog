document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("email-auth-form");
    if (!form) return;
    const button = document.getElementById("send-code");
    const email = document.getElementById("id_email");
    const code = document.getElementById("id_code");
    const status = document.getElementById("code-status");
    let timer = null;

    function countdown(seconds) {
        button.disabled = true;
        const tick = () => {
            if (seconds <= 0) {
                clearInterval(timer);
                button.disabled = false;
                button.textContent = "重新获取";
                return;
            }
            button.textContent = `${seconds}s 后重试`;
            seconds -= 1;
        };
        tick();
        timer = setInterval(tick, 1000);
    }

    button.addEventListener("click", async () => {
        if (!email.value.trim()) {
            email.focus();
            status.textContent = "请先输入邮箱地址。";
            return;
        }
        button.disabled = true;
        status.textContent = "正在发送验证码…";
        try {
            const response = await fetch(form.dataset.codeUrl, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value,
                },
                body: JSON.stringify({ email: email.value.trim(), purpose: form.dataset.purpose }),
            });
            const data = await response.json();
            status.textContent = data.message;
            if (!response.ok) throw new Error(data.message);
            if (data.dev_code) {
                code.value = data.dev_code;
                status.textContent = `开发验证码 ${data.dev_code} 已自动填入。`;
            }
            countdown(60);
        } catch (error) {
            button.disabled = false;
            button.textContent = "重新获取";
            status.textContent = error.message || "发送失败，请稍后重试。";
        }
    });
});

