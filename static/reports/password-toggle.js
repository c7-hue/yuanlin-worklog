document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("input[type='password']").forEach((input) => {
        const wrapper = document.createElement("span");
        wrapper.className = "password-field";
        input.parentNode.insertBefore(wrapper, input);
        wrapper.appendChild(input);

        const button = document.createElement("button");
        button.type = "button";
        button.className = "password-toggle";
        button.setAttribute("aria-label", "显示密码");
        button.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M1 12s3.6-7 11-7 11 7 11 7-3.6 7-11 7S1 12 1 12Z"/><circle cx="12" cy="12" r="3"/></svg>';
        wrapper.appendChild(button);

        button.addEventListener("click", () => {
            const show = input.type === "password";
            input.type = show ? "text" : "password";
            button.setAttribute("aria-label", show ? "隐藏密码" : "显示密码");
            button.classList.toggle("active", show);
        });
    });
});

