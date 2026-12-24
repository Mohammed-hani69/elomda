document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll(".purchase-invoice-form, .sales-form").forEach((form) => {
        form.addEventListener("keydown", (event) => {
            const input = event.target;
            if (
                !(input instanceof HTMLInputElement) ||
                input.type !== "number" ||
                input.readOnly ||
                input.disabled ||
                !["ArrowUp", "ArrowDown"].includes(event.key)
            ) {
                return;
            }

            event.preventDefault();
            const currentValue = Number(input.value) || 0;
            const direction = event.key === "ArrowUp" ? 1 : -1;
            const minimum = input.min === "" ? Number.NEGATIVE_INFINITY : Number(input.min);
            const maximum = input.max === "" ? Number.POSITIVE_INFINITY : Number(input.max);
            const nextValue = Math.min(maximum, Math.max(minimum, currentValue + direction));
            input.value = String(nextValue);
            input.dispatchEvent(new Event("input", { bubbles: true }));
            input.dispatchEvent(new Event("change", { bubbles: true }));
        });
    });
});