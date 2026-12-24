document.addEventListener("DOMContentLoaded", () => {
    const lines = document.querySelector("#purchase-lines");
    const template = document.querySelector("#purchase-line-template");
    const addButton = document.querySelector("#add-purchase-line");
    if (!lines || !template || !addButton) {
        return;
    }
    const productSearchUrl = lines.dataset.productSearchUrl;

    const setFeedback = (row, message, error = false) => {
        const feedback = row.querySelector(".purchase-product-feedback");
        feedback.textContent = message;
        feedback.className = `purchase-product-feedback${error ? " error" : ""}`;
    };

    const setProductMetadata = (row, product = null) => {
        row.querySelector('[name="sale_prices"]').value = product?.sale_price ?? "0";
        row.querySelector('[name="minimum_stocks"]').value = product?.minimum_stock ?? "0";
    };

    const updateUnitFields = (row) => {
        const select = row.querySelector(".purchase-unit-select");
        const option = select.selectedOptions[0];
        const code = option?.value || "";
        row.querySelector(".purchase-unit-code").value = code;
        row.querySelector(".purchase-unit-id").value = option?.dataset.unitId || "";
        const cartonField = row.querySelector(".carton-piece-field");
        const cartonCount = cartonField.querySelector(".carton-piece-count");
        const needsCount = code === "CTN" && !option?.dataset.unitId;
        cartonField.hidden = !needsCount;
        cartonCount.required = needsCount;
        if (!needsCount) {
            cartonCount.value = "";
        }
    };

    const setUnitOptions = (row, units = []) => {
        const select = row.querySelector(".purchase-unit-select");
        select.replaceChildren(new Option("الوحدة", ""));
        const knownCodes = new Set();
        for (const unit of units) {
            if (!["PCS", "CTN", "KILO"].includes(unit.code)) {
                continue;
            }
            const option = new Option(unit.name, unit.code);
            option.dataset.unitId = String(unit.id);
            select.add(option);
            knownCodes.add(unit.code);
        }
        if (!knownCodes.has("PCS")) {
            select.add(new Option("قطعة", "PCS"));
        }
        if (!knownCodes.has("CTN")) {
            select.add(new Option("كرتونة", "CTN"));
        }
        if (!knownCodes.has("KILO") && units.length === 0) {
            select.add(new Option("ك", "KILO"));
        }
        select.value = "";
        updateUnitFields(row);
    };

    const selectExistingProduct = (row, product) => {
        row.querySelector(".purchase-product-id").value = String(product.id);
        row.querySelector(".purchase-product-name").value = product.name;
        setProductMetadata(row, product);
        setUnitOptions(row, product.units);
        const unitSelect = row.querySelector(".purchase-unit-select");
        unitSelect.value = product.units?.[0]?.code || "PCS";
        updateUnitFields(row);
        const results = row.querySelector(".purchase-product-results");
        results.hidden = true;
        row.querySelector(".purchase-product-name").setAttribute("aria-expanded", "false");
        setFeedback(row, `تم اختيار المنتج ${product.name}`);
        row.querySelector('[name="quantities"]').focus();
    };

    const searchProducts = async (query) => {
        const url = new URL(productSearchUrl, window.location.origin);
        url.searchParams.set("q", query);
        const response = await fetch(url, { headers: { Accept: "application/json" } });
        const contentType = response.headers.get("content-type") || "";
        if (!contentType.includes("application/json")) {
            throw new Error("تعذر البحث عن المنتجات. حدّث الصفحة وحاول مرة أخرى.");
        }
        const result = await response.json();
        if (!response.ok) {
            throw new Error(result.error || "تعذر البحث عن المنتجات");
        }
        return result.products;
    };

    const renderSuggestions = (row, products, query) => {
        const results = row.querySelector(".purchase-product-results");
        const input = row.querySelector(".purchase-product-name");
        results.replaceChildren();

        for (const product of products) {
            const option = document.createElement("button");
            option.type = "button";
            option.className = "purchase-product-option";
            option.setAttribute("role", "option");
            option.textContent = `${product.name} — ${product.code}`;
            option.addEventListener("mousedown", (event) => event.preventDefault());
            option.addEventListener("click", () => selectExistingProduct(row, product));
            results.append(option);
        }

        const createOption = document.createElement("button");
        createOption.type = "button";
        createOption.className = "purchase-product-option create-new";
        createOption.setAttribute("role", "option");
        createOption.textContent = `إضافة "${query}" كمنتج جديد`;
        createOption.addEventListener("mousedown", (event) => event.preventDefault());
        createOption.addEventListener("click", () => {
            row.querySelector(".purchase-product-id").value = "";
            input.value = query;
            setProductMetadata(row);
            setUnitOptions(row);
            row.querySelector(".purchase-unit-select").value = "PCS";
            updateUnitFields(row);
            results.hidden = true;
            input.setAttribute("aria-expanded", "false");
            setFeedback(row, "سيتم إنشاء المنتج تلقائيًا عند حفظ المستند.");
            row.querySelector('[name="quantities"]').focus();
        });
        results.append(createOption);
        results.hidden = false;
        input.setAttribute("aria-expanded", "true");
    };

    const createLine = () => {
        const row = template.content.firstElementChild.cloneNode(true);
        const input = row.querySelector(".purchase-product-name");
        const results = row.querySelector(".purchase-product-results");
        const unitSelect = row.querySelector(".purchase-unit-select");
        row.searchGeneration = 0;

        setUnitOptions(row);
        input.addEventListener("input", () => {
            row.querySelector(".purchase-product-id").value = "";
            setProductMetadata(row);
            setUnitOptions(row);
            const query = input.value.trim();
            const generation = ++row.searchGeneration;
            if (query.length < 2) {
                results.hidden = true;
                input.setAttribute("aria-expanded", "false");
                setFeedback(row, "");
                return;
            }
            window.setTimeout(async () => {
                if (generation !== row.searchGeneration) {
                    return;
                }
                try {
                    const products = await searchProducts(query);
                    if (generation === row.searchGeneration) {
                        renderSuggestions(row, products, query);
                    }
                } catch (error) {
                    setFeedback(row, error.message, true);
                }
            }, 180);
        });
        input.addEventListener("keydown", (event) => {
            if (event.key === "Enter" && !results.hidden) {
                event.preventDefault();
                results.querySelector(".purchase-product-option")?.click();
            }
        });
        input.addEventListener("blur", () => {
            window.setTimeout(() => {
                results.hidden = true;
                input.setAttribute("aria-expanded", "false");
            }, 150);
        });
        unitSelect.addEventListener("change", () => updateUnitFields(row));
        row.querySelector(".remove-purchase-line").addEventListener("click", () => {
            if (lines.children.length > 1) {
                row.remove();
                return;
            }
            row.querySelectorAll("input").forEach((field) => {
                field.value = "";
            });
            setProductMetadata(row);
            row.querySelector(".purchase-product-feedback").textContent = "";
            results.hidden = true;
            setUnitOptions(row);
        });
        lines.append(row);
        return row;
    };

    addButton.addEventListener("click", () => createLine().querySelector(".purchase-product-name").focus());
    const initialLines = JSON.parse(lines.dataset.initialLines || "[]");
    if (initialLines.length) {
        for (const initialLine of initialLines) {
            const row = createLine();
            row.querySelector(".purchase-product-id").value = String(initialLine.product_id);
            row.querySelector(".purchase-product-name").value = initialLine.product_name;
            row.querySelector('[name="quantities"]').value = initialLine.quantity;
            row.querySelector('[name="unit_costs"]').value = initialLine.unit_cost;
            row.querySelector('[name="sale_prices"]').value = initialLine.sale_price;
            row.querySelector('[name="minimum_stocks"]').value = initialLine.minimum_stock;
            setUnitOptions(row, initialLine.units);
            row.querySelector(".purchase-unit-select").value = initialLine.unit_code;
            updateUnitFields(row);
            setFeedback(row, `تم اختيار المنتج ${initialLine.product_name}`);
        }
    } else {
        createLine();
    }
});
