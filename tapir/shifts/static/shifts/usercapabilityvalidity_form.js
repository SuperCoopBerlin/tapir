document.addEventListener("DOMContentLoaded", () => {
    const startInput = document.getElementById("id_start_date");
    const endInput = document.getElementById("id_end_date");
    const capabilitySelect = document.getElementById("id_capability");
    if (!startInput || !endInput || !capabilitySelect) return;

    const validities = JSON.parse(endInput.dataset.defaultValidities || "{}");
    let endManuallySet = endInput.value !== "";

    // Manuelle Eingabe merken, damit wir nichts überschreiben
    endInput.addEventListener("input", () => {
        endManuallySet = endInput.value !== "";
    });

    function formatDate(d) {
        const y = d.getFullYear();
        const m = String(d.getMonth() + 1).padStart(2, "0");
        const day = String(d.getDate()).padStart(2, "0");
        return `${y}-${m}-${day}`;
    }

    function updateEndDate() {
        if (endManuallySet) return;
        const months = validities[capabilitySelect.value];
        if (!months || !startInput.value) return;

        const start = new Date(startInput.value + "T00:00:00");
        start.setDate(start.getDate() + months * 30);
        endInput.value = formatDate(start);
    }

    startInput.addEventListener("change", updateEndDate);
    capabilitySelect.addEventListener("change", updateEndDate);

    updateEndDate();
});
