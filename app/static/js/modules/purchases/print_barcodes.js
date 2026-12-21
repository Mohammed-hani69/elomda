(() => {
    const stickerOptions = [...document.querySelectorAll(".barcode-size-option")];
    const selectedStickerSize = document.getElementById("selected-sticker-size");
    const pageSizeStyle = document.getElementById("sticker-page-size");
    const defaultStickerSize = { width: 50, height: 25 };
    const storageKey = "purchaseBarcodeStickerSize";
    let savedStickerSize = null;

    try {
        savedStickerSize = JSON.parse(localStorage.getItem(storageKey) || "null");
    } catch (error) {
        localStorage.removeItem(storageKey);
    }

    const applyStickerSize = (option) => {
        const width = Number(option.dataset.width);
        const height = Number(option.dataset.height);
        const name = option.dataset.sizeName;

        document.documentElement.style.setProperty("--sticker-width", `${width}mm`);
        document.documentElement.style.setProperty("--sticker-height", `${height}mm`);
        pageSizeStyle.textContent = `@page { size: ${width}mm ${height}mm; margin: 0; }`;
        if (selectedStickerSize) {
            selectedStickerSize.textContent = `المقاس المحدد: ${name} — ${width} × ${height} مم`;
        }
        stickerOptions.forEach((button) => {
            const active = button === option;
            button.classList.toggle("active", active);
            button.setAttribute("aria-pressed", String(active));
        });
        localStorage.setItem(storageKey, JSON.stringify({ width, height, name }));
    };

    stickerOptions.forEach((option) => {
        option.addEventListener("click", () => applyStickerSize(option));
    });

    const savedOption = savedStickerSize
        ? stickerOptions.find((option) =>
            Number(option.dataset.width) === savedStickerSize.width &&
            Number(option.dataset.height) === savedStickerSize.height
        )
        : null;
    const defaultOption = stickerOptions.find((option) =>
        Number(option.dataset.width) === defaultStickerSize.width &&
        Number(option.dataset.height) === defaultStickerSize.height
    );
    if (stickerOptions.length) {
        applyStickerSize(savedOption || defaultOption || stickerOptions[0]);
    }
})();
