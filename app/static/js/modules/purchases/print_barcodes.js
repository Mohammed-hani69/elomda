(() => {
    const stickerOptions = [...document.querySelectorAll(".barcode-size-option")];
    const selectedStickerSize = document.getElementById("selected-sticker-size");
    const pageSizeStyle = document.getElementById("sticker-page-size");
    const defaultStickerWidth = 50;
    const storageKey = "purchaseBarcodeWidth";
    let savedStickerSize = null;

    try {
        savedStickerSize = JSON.parse(localStorage.getItem(storageKey) || "null");
    } catch (error) {
        savedStickerSize = null;
    }

    const applyStickerSize = (option) => {
        const stickerWidth = Number(option.dataset.stickerWidth);
        const stickerHeight = Number(option.dataset.stickerHeight);
        const barcodeWidth = Number(option.dataset.barcodeWidth);
        const barcodeHeight = barcodeWidth * 40 / 113;
        const name = option.dataset.sizeName;
        if (![stickerWidth, stickerHeight, barcodeWidth].every(Number.isFinite)
            || stickerWidth <= 0 || stickerHeight <= 0 || barcodeWidth <= 0
            || barcodeWidth > stickerWidth) {
            throw new Error("إعداد مقاس ملصق الباركود غير صالح");
        }

        document.documentElement.style.setProperty("--sticker-width", `${stickerWidth}mm`);
        document.documentElement.style.setProperty("--sticker-height", `${stickerHeight}mm`);
        document.documentElement.style.setProperty("--barcode-width", `${barcodeWidth}mm`);
        document.documentElement.style.setProperty("--barcode-height", `${barcodeHeight}mm`);
        pageSizeStyle.textContent = `@page { size: ${stickerWidth}mm ${stickerHeight}mm; margin: 0; }`;
        if (selectedStickerSize) {
            selectedStickerSize.textContent = `المقاس المحدد: ${name} — ${stickerWidth} × ${stickerHeight} مم`;
        }
        stickerOptions.forEach((button) => {
            const active = button === option;
            button.classList.toggle("active", active);
            button.setAttribute("aria-pressed", String(active));
        });
        try {
            localStorage.setItem(storageKey, JSON.stringify({ width: stickerWidth, name }));
        } catch (error) {
            // Printing still works when browser storage is unavailable.
        }
    };

    stickerOptions.forEach((option) => {
        option.addEventListener("click", () => applyStickerSize(option));
    });

    const savedOption = savedStickerSize
        ? stickerOptions.find((option) =>
            Number(option.dataset.stickerWidth) === savedStickerSize.width
            && Number(option.dataset.stickerHeight) === 25
        )
        : null;
    const defaultOption = stickerOptions.find((option) =>
        Number(option.dataset.stickerWidth) === defaultStickerWidth
        && Number(option.dataset.stickerHeight) === 25
    );
    if (stickerOptions.length) {
        applyStickerSize(savedOption || defaultOption || stickerOptions[0]);
    }
})();
