(() => {
    const stickerOptions = [...document.querySelectorAll(".barcode-size-option")];
    const selectedStickerSize = document.getElementById("selected-sticker-size");
    const defaultBarcodeWidth = 50;
    const storageKey = "purchaseBarcodeWidth";
    let savedStickerSize = null;

    try {
        savedStickerSize = JSON.parse(localStorage.getItem(storageKey) || "null");
    } catch (error) {
        localStorage.removeItem(storageKey);
    }

    const applyStickerSize = (option) => {
        const width = Number(option.dataset.barcodeWidth);
        const name = option.dataset.sizeName;

        document.documentElement.style.setProperty("--barcode-width", `${width}mm`);
        if (selectedStickerSize) {
            selectedStickerSize.textContent = `حجم الرسم المحدد: ${name} — ${width} مم`;
        }
        stickerOptions.forEach((button) => {
            const active = button === option;
            button.classList.toggle("active", active);
            button.setAttribute("aria-pressed", String(active));
        });
        localStorage.setItem(storageKey, JSON.stringify({ width, name }));
    };

    stickerOptions.forEach((option) => {
        option.addEventListener("click", () => applyStickerSize(option));
    });

    const savedOption = savedStickerSize
        ? stickerOptions.find((option) =>
            Number(option.dataset.barcodeWidth) === savedStickerSize.width
        )
        : null;
    const defaultOption = stickerOptions.find((option) =>
        Number(option.dataset.barcodeWidth) === defaultBarcodeWidth
    );
    if (stickerOptions.length) {
        applyStickerSize(savedOption || defaultOption || stickerOptions[0]);
    }
})();
