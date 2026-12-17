document.addEventListener("DOMContentLoaded", () => {
    const search = document.querySelector("input[name='q']");
    if (search) {
        search.addEventListener("search", () => {
            if (!search.value) search.form.submit();
        });
    }
});
