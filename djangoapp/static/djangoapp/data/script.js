/* ==========================================
   BANGALORE TECH EVENTS - JAVASCRIPT
   ========================================== */


/* ==========================================
   1. INDEX PAGE
   Change image style and text
   ========================================== */

const changeImageBtn = document.getElementById("changeImageBtn");

if (changeImageBtn) {

    changeImageBtn.addEventListener("click", function () {

        const image = document.getElementById("heroImage");
        const caption = document.getElementById("imageCaption");
        const message = document.getElementById("welcomeMessage");

        image.style.borderRadius = "20px";
        image.style.transform = "scale(1.02)";

        caption.textContent =
            "Explore AI, Data Science and Cloud events in Bengaluru.";

        message.textContent =
            "Image style changed successfully using JavaScript!";

    });

}


/* ==========================================
   2. EVENTS PAGE
   SEARCH / FILTER EVENTS
   ========================================== */

const eventFilter = document.getElementById("eventFilter");

if (eventFilter) {

    const updateInitialCount = () => {
        const rows = document.querySelectorAll(".event-row");
        const eventCount = document.getElementById("eventCount");
        if (eventCount) {
            eventCount.textContent = "Showing " + rows.length + " event(s)";
        }
    };
    updateInitialCount();

    const chips = document.querySelectorAll(".chip-btn");
    chips.forEach(function (chip) {
        chip.addEventListener("click", function () {
            chips.forEach((c) => c.classList.remove("active"));
            chip.classList.add("active");
            const val = chip.getAttribute("data-filter") || "";
            eventFilter.value = val;
            eventFilter.dispatchEvent(new Event("input"));
        });
    });

    eventFilter.addEventListener("input", function () {

        const searchText = eventFilter.value.toLowerCase();

        const rows = document.querySelectorAll(".event-row");

        let visibleEvents = 0;

        rows.forEach(function (row) {

            const eventText = row.textContent.toLowerCase();

            if (eventText.includes(searchText)) {

                row.style.display = "";
                visibleEvents++;

            } else {

                row.style.display = "none";

            }

        });


        /* Update event counter */

        const eventCount = document.getElementById("eventCount");

        eventCount.textContent =
            "Showing " + visibleEvents + " event(s)";


        /* Show or hide no events message */

        const noEventsMessage =
            document.getElementById("noEventsMessage");

        if (visibleEvents === 0) {

            noEventsMessage.style.display = "block";

        } else {

            noEventsMessage.style.display = "none";

        }

    });

}


/* ==========================================
   3. EVENTS PAGE
   SHOW / HIDE EVENT CATEGORIES
   ========================================== */

const categoryButton =
    document.getElementById("categoryButton");

if (categoryButton) {

    categoryButton.addEventListener("click", function () {

        const status =
            document.getElementById("categoryStatus");

        if (status.textContent === "") {

            status.textContent =
                "Categories: AI, Machine Learning, Data Science, Cloud Computing and Web Development.";

            categoryButton.textContent =
                "Hide Event Categories";

        } else {

            status.textContent = "";

            categoryButton.textContent =
                "Show Event Categories";

        }

    });

}


/* ==========================================
   4. SEARCH PAGE
   FORM VALIDATION (Submits to Django Backend)
   ========================================== */

const searchForm =
    document.getElementById("searchForm");

if (searchForm && searchForm.getAttribute("method") === "GET") {

    searchForm.addEventListener("submit", function (event) {

        const category = document.getElementById("category")?.value || "all";
        const location = document.getElementById("location")?.value.trim() || "";
        const date = document.getElementById("date")?.value || "";
        const keyword = document.getElementById("keyword")?.value.trim() || "";

        if (
            location === "" &&
            date === "" &&
            keyword === "" &&
            category === "all"
        ) {
            event.preventDefault();
            alert("Please enter at least one search option.");
            return;
        }

        if (location !== "" && location.length < 2) {
            event.preventDefault();
            alert("Location must contain at least 2 characters.");
            return;
        }

        if (keyword !== "" && keyword.length < 2) {
            event.preventDefault();
            alert("Keyword must contain at least 2 characters.");
            return;
        }
        /* Valid: allow normal GET submission to Django backend */
    });

}


/* ==========================================
   5. SEARCH PAGE
   CLEAR SEARCH
   ========================================== */

const clearSearch =
    document.getElementById("clearSearch");

if (clearSearch) {

    clearSearch.addEventListener("click", function () {
        window.location.href = window.location.pathname;
    });

}