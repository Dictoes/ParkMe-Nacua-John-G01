(() => {
    const closeSidebar = (sidebar, toggle) => {
        if (!sidebar) {
            return;
        }
        sidebar.classList.remove("is-open");
        if (toggle) {
            toggle.setAttribute("aria-expanded", "false");
        }
    };

    document.querySelectorAll("[data-sidebar-toggle]").forEach((toggle) => {
        const sidebar = document.getElementById(toggle.getAttribute("aria-controls"));
        if (!sidebar) {
            return;
        }

        toggle.addEventListener("click", () => {
            const isOpen = sidebar.classList.toggle("is-open");
            toggle.setAttribute("aria-expanded", String(isOpen));
        });

        sidebar.querySelectorAll("a").forEach((link) => {
            link.addEventListener("click", () => closeSidebar(sidebar, toggle));
        });

        document.querySelectorAll("[data-sidebar-backdrop]").forEach((backdrop) => {
            backdrop.addEventListener("click", () => closeSidebar(sidebar, toggle));
        });

        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape" && sidebar.classList.contains("is-open")) {
                closeSidebar(sidebar, toggle);
            }
        });
    });

    // Live image preview for photo upload inputs
    document.querySelectorAll('input[data-photo-preview], input[type="file"][name="photo"]').forEach((input) => {
        const targetSelector = input.getAttribute("data-photo-preview") || "#photoPreview";
        const preview = document.querySelector(targetSelector);
        if (!preview) {
            return;
        }
        let activeObjectUrl = null;

        input.addEventListener("change", () => {
            if (activeObjectUrl) {
                URL.revokeObjectURL(activeObjectUrl);
                activeObjectUrl = null;
            }
            const file = input.files && input.files[0];
            if (!file || !file.type.startsWith("image/")) {
                preview.removeAttribute("src");
                preview.classList.remove("is-visible");
                return;
            }
            activeObjectUrl = URL.createObjectURL(file);
            preview.src = activeObjectUrl;
            preview.classList.add("is-visible");
        });
    });

    // Quick duration preset buttons (+1h, +2h, +3h, +4h) for timer inputs
    const formatLocalDatetimeInput = (date) => {
        const pad = (n) => String(n).padStart(2, "0");
        return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
    };

    document.querySelectorAll("button[data-timer-preset]").forEach((button) => {
        button.addEventListener("click", () => {
            const hours = Number.parseFloat(button.getAttribute("data-timer-preset"));
            const startSel = button.getAttribute("data-timer-start");
            const expSel = button.getAttribute("data-timer-expiration");
            const startInput = startSel ? document.querySelector(startSel) : null;
            const expInput = expSel ? document.querySelector(expSel) : null;
            const parkedAtInput = document.getElementById("id_parked_at");
            if (!Number.isFinite(hours) || !expInput) {
                return;
            }

            let baseDate = null;
            if (startInput && startInput.value) {
                const parsed = new Date(startInput.value);
                if (!Number.isNaN(parsed.getTime())) {
                    baseDate = parsed;
                }
            }
            if (!baseDate && parkedAtInput && parkedAtInput.value) {
                const parsed = new Date(parkedAtInput.value);
                if (!Number.isNaN(parsed.getTime())) {
                    baseDate = parsed;
                }
            }
            if (!baseDate) {
                baseDate = new Date();
            }

            if (startInput && !startInput.value) {
                startInput.value = formatLocalDatetimeInput(baseDate);
            }
            const expirationDate = new Date(baseDate.getTime() + hours * 3600 * 1000);
            expInput.value = formatLocalDatetimeInput(expirationDate);
        });
    });
})();
