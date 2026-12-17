document.addEventListener("DOMContentLoaded", () => {
    const main = document.querySelector("main");
    if (main && !main.id) main.id = "main-content";
    const toggle = document.querySelector(".menu-toggle");
    const sidebar = document.querySelector(".sidebar");
    const collapseToggle = document.querySelector(".sidebar-collapse");

    if (sidebar && collapseToggle) {
        const collapsed = localStorage.getItem("elomda-sidebar-collapsed") === "true";
        document.documentElement.classList.toggle("sidebar-collapsed", collapsed);
        collapseToggle.setAttribute("aria-expanded", String(!collapsed));
        collapseToggle.setAttribute("aria-label", collapsed ? "توسيع القائمة" : "تصغير القائمة");
        collapseToggle.title = collapsed ? "توسيع القائمة" : "تصغير القائمة";
        collapseToggle.addEventListener("click", () => {
            const isCollapsed = document.documentElement.classList.toggle("sidebar-collapsed");
            localStorage.setItem("elomda-sidebar-collapsed", String(isCollapsed));
            collapseToggle.setAttribute("aria-expanded", String(!isCollapsed));
            collapseToggle.setAttribute("aria-label", isCollapsed ? "توسيع القائمة" : "تصغير القائمة");
            collapseToggle.title = isCollapsed ? "توسيع القائمة" : "تصغير القائمة";
        });
    }

    if (toggle && sidebar) {
        toggle.addEventListener("click", () => {
            const isOpen = sidebar.classList.toggle("open");
            toggle.setAttribute("aria-expanded", String(isOpen));
        });

        let backdrop = document.querySelector(".sidebar-backdrop");
        if (!backdrop) {
            backdrop = document.createElement("button");
            backdrop.type = "button";
            backdrop.className = "sidebar-backdrop";
            backdrop.setAttribute("aria-label", "إغلاق القائمة");
            sidebar.insertAdjacentElement("afterend", backdrop);
        }
        backdrop.addEventListener("click", () => {
            sidebar.classList.remove("open");
            toggle.setAttribute("aria-expanded", "false");
        });

        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape") {
                sidebar.classList.remove("open");
                toggle.setAttribute("aria-expanded", "false");
            }
        });
    }

    document.querySelectorAll(".notice").forEach((notice) => {
        notice.setAttribute("role", notice.classList.contains("error") ? "alert" : "status");
    });

    document.querySelectorAll("form").forEach((form) => {
        if (form.dataset.confirm) return;
        const submit = form.querySelector('button[type="submit"]');
        if (!submit) return;
        const label = submit.textContent.trim();
        if (/(اعتماد|إلغاء|تعطيل|تفعيل|عكس|إغلاق|إنشاء نسخة|حذف)/.test(label)) {
            form.dataset.confirm = `هل تريد تنفيذ العملية التالية: ${label}؟`;
        }
    });

    document.querySelectorAll("form[data-confirm]").forEach((form) => {
        form.addEventListener("submit", (event) => {
            if (form.dataset.confirmed === "true") return;
            event.preventDefault();

            const dialog = document.createElement("dialog");
            dialog.className = "confirm-dialog";
            dialog.innerHTML = `
                <div class="confirm-dialog-inner">
                    <h2>تأكيد العملية</h2>
                    <p>${form.dataset.confirm || "هل تريد تنفيذ هذه العملية؟"}</p>
                    <div class="confirm-dialog-actions">
                        <button type="button" class="secondary-button" data-confirm-cancel>إلغاء</button>
                        <button type="button" class="primary-button" data-confirm-accept>تأكيد</button>
                    </div>
                </div>`;
            document.body.appendChild(dialog);
            dialog.showModal();

            dialog.querySelector("[data-confirm-cancel]").addEventListener("click", () => dialog.close());
            dialog.querySelector("[data-confirm-accept]").addEventListener("click", () => {
                dialog.close();
                form.dataset.confirmed = "true";
                form.requestSubmit();
            });
            dialog.addEventListener("close", () => dialog.remove(), { once: true });
        });
    });

    document.querySelectorAll("form:not([data-no-loading])").forEach((form) => {
        form.addEventListener("submit", () => {
            const submit = form.querySelector('button[type="submit"], input[type="submit"]');
            if (submit) submit.classList.add("is-loading");
        });
    });

    document.querySelectorAll("button[data-loading-text]").forEach((button) => {
        button.addEventListener("click", () => {
            if (!button.classList.contains("is-loading")) {
                button.textContent = button.dataset.loadingText;
                button.classList.add("is-loading");
            }
        });
    });
});
