document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("membershipForm");
    if (!form) return;

    const steps = [...form.querySelectorAll(".form-step")];
    const dots = [...document.querySelectorAll(".step-dot")];
    const backButton = document.getElementById("backButton");
    const nextButton = document.getElementById("nextButton");
    const submitButton = document.getElementById("submitButton");
    const progressBar = document.getElementById("progressBar");
    const stepLabel = document.getElementById("stepLabel");
    const stepPercent = document.getElementById("stepPercent");
    const errorBox = document.getElementById("formError");
    const otherField = document.getElementById("otherCategoryField");

    let currentStep = 0;

    function showStep(index) {
        currentStep = index;

        steps.forEach((step, i) => {
            step.classList.toggle("active", i === index);
        });

        dots.forEach((dot, i) => {
            dot.classList.toggle("active", i === index);
            dot.classList.toggle("completed", i < index);
        });

        const percent = Math.round(((index + 1) / steps.length) * 100);

        progressBar.style.width = `${percent}%`;
        stepLabel.textContent = `Step ${index + 1} of ${steps.length}`;
        stepPercent.textContent = `${percent}% complete`;

        backButton.disabled = index === 0;
        nextButton.hidden = index === steps.length - 1;
        submitButton.hidden = index !== steps.length - 1;
        errorBox.textContent = "";

        document.querySelector(".membership-progress").scrollIntoView({
            behavior: "smooth",
            block: "start"
        });
    }

    function validateCurrentStep() {
        const activeStep = steps[currentStep];
        const fields = [...activeStep.querySelectorAll("input, textarea, select")];

        for (const field of fields) {
            if (field.type === "radio" || field.type === "checkbox") continue;

            if (!field.checkValidity()) {
                field.reportValidity();
                field.focus();
                return false;
            }
        }

        if (currentStep === 1 &&
            !form.querySelector('input[name="membership_category"]:checked')) {
            errorBox.textContent = "Please select a membership category.";
            return false;
        }

        if (currentStep === 3 &&
            !form.querySelector('input[name="declaration_accepted"]:checked')) {
            errorBox.textContent = "Please accept the applicant declaration to continue.";
            return false;
        }

        return true;
    }

    nextButton.addEventListener("click", () => {
        if (!validateCurrentStep()) return;
        showStep(currentStep + 1);
    });

    backButton.addEventListener("click", () => {
        if (currentStep > 0) showStep(currentStep - 1);
    });

    form.querySelectorAll('input[name="membership_category"]').forEach(input => {
        input.addEventListener("change", () => {
            otherField.hidden = input.value !== "other" || !input.checked;
        });
    });

    const dateInput = document.getElementById("declarationDate");
    if (dateInput) {
        const today = new Date();
        const localDate = new Date(today.getTime() - today.getTimezoneOffset() * 60000)
            .toISOString().split("T")[0];
        dateInput.value = localDate;
    }


    showStep(0);
});
