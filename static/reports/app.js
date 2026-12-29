document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll(".message button").forEach((button) => {
        button.addEventListener("click", () => button.parentElement.remove());
    });

    document.querySelectorAll("form[data-confirm]").forEach((form) => {
        form.addEventListener("submit", (event) => {
            if (!window.confirm(form.dataset.confirm)) event.preventDefault();
        });
    });
});

