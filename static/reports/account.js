document.addEventListener("DOMContentLoaded", () => {
    const page = document.querySelector(".personal");
    if (!page) return;

    const nav = document.querySelector(".main-nav");
    const active = nav?.querySelector(".active");
    if (active) nav.scrollLeft = active.offsetLeft - nav.offsetLeft - (nav.clientWidth - active.offsetWidth) / 2;

    // A saved position from another page must not cover an account action.
    const assistant = document.getElementById("ai-assistant");
    if (assistant?.style.left) {
        const box = assistant.getBoundingClientRect();
        for (const button of page.querySelectorAll('[aria-haspopup="dialog"]')) {
            const action = button.getBoundingClientRect();
            if (box.left < action.right && box.right > action.left && box.top < action.bottom && box.bottom > action.top) {
                assistant.removeAttribute("style");
                break;
            }
        }
    }

    for (const opener of page.querySelectorAll('button[aria-haspopup="dialog"]')) {
        const dialog = document.getElementById(opener.getAttribute("aria-controls"));
        const form = dialog.querySelector("form");
        function open() {
            dialog.showModal();
            const field = form.querySelector(".has-error input") || form.querySelector(".form-group input");
            field?.focus();
        }

        opener.addEventListener("click", open);
        for (const button of dialog.querySelectorAll("[data-dismiss]")) {
            button.addEventListener("click", () => dialog.close());
        }
        dialog.addEventListener("click", event => {
            if (event.target === dialog) dialog.close();
        });
        dialog.addEventListener("close", () => {
            form.reset();
            for (const toggle of form.querySelectorAll(".password-toggle.active")) {
                toggle.click();
            }
            opener.focus({ preventScroll: true });
        });
        if (dialog.hasAttribute("data-invalid")) open();
    }
});
