/* ==========================================
   BENGALURU TECH EVENTS — APPLICATION JS
   ========================================== */

document.addEventListener("DOMContentLoaded", function () {
    /* 1. Mobile Navigation Drawer */
    const mobileToggle = document.getElementById("mobileNavToggle");
    const mobileMenu = document.getElementById("mobileMenu");
    if (mobileToggle && mobileMenu) {
        mobileToggle.addEventListener("click", function () {
            const expanded = mobileToggle.getAttribute("aria-expanded") === "true";
            mobileToggle.setAttribute("aria-expanded", String(!expanded));
            mobileMenu.classList.toggle("is-open", !expanded);
        });
    }

    /* 2. Account Dropdown Menu */
    const dropdown = document.getElementById("accountDropdown");
    const dropdownTrigger = document.getElementById("accountDropdownTrigger");
    if (dropdown && dropdownTrigger) {
        dropdownTrigger.addEventListener("click", function (e) {
            e.stopPropagation();
            const isOpen = dropdown.classList.toggle("is-open");
            dropdownTrigger.setAttribute("aria-expanded", String(isOpen));
        });

        document.addEventListener("click", function (e) {
            if (!dropdown.contains(e.target)) {
                dropdown.classList.remove("is-open");
                dropdownTrigger.setAttribute("aria-expanded", "false");
            }
        });

        document.addEventListener("keydown", function (e) {
            if (e.key === "Escape") {
                dropdown.classList.remove("is-open");
                dropdownTrigger.setAttribute("aria-expanded", "false");
            }
        });
    }

    /* 3. Password Visibility Toggles (Login & Signup) */
    document.querySelectorAll(".password-toggle").forEach(function (btn) {
        btn.addEventListener("click", function () {
            const targetId = btn.getAttribute("data-target");
            const input = document.getElementById(targetId);
            if (!input) return;

            const showing = input.type === "text";
            input.type = showing ? "password" : "text";
            btn.setAttribute("aria-label", showing ? "Show password" : "Hide password");
            btn.innerHTML = showing
                ? '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>'
                : '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"/><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"/><line x1="1" y1="1" x2="23" y2="23"/></svg>';
        });
    });

    /* 4. Accessible Delete / Destructive Confirmation Modal */
    const modal = document.getElementById("confirmModal");
    const modalTitle = document.getElementById("confirmModalTitle");
    const modalMessage = document.getElementById("confirmModalMessage");
    const modalCancel = document.getElementById("confirmModalCancel");
    const modalConfirm = document.getElementById("confirmModalConfirm");
    let pendingForm = null;

    if (modal && modalCancel && modalConfirm) {
        document.querySelectorAll("form[data-confirm]").forEach(function (form) {
            form.addEventListener("submit", function (e) {
                e.preventDefault();
                pendingForm = form;
                modalTitle.textContent = form.getAttribute("data-confirm-title") || "Confirm Action";
                modalMessage.textContent = form.getAttribute("data-confirm") || "Are you sure?";
                modal.classList.add("is-open");
                modalCancel.focus();
            });
        });

        const closeModal = function () {
            modal.classList.remove("is-open");
            pendingForm = null;
        };

        modalCancel.addEventListener("click", closeModal);
        modal.addEventListener("click", function (e) {
            if (e.target === modal) closeModal();
        });
        document.addEventListener("keydown", function (e) {
            if (e.key === "Escape" && modal.classList.contains("is-open")) {
                closeModal();
            }
        });

        modalConfirm.addEventListener("click", function () {
            if (pendingForm) {
                const formToSubmit = pendingForm;
                closeModal();
                formToSubmit.submit();
            }
        });
    }

    /* 5. Events Directory Live Filtering & Sorting */
    const eventFilter = document.getElementById("eventFilter");
    const locationFilter = document.getElementById("directoryLocationFilter");
    const dateFilter = document.getElementById("directoryDateFilter");
    const sortSelect = document.getElementById("directorySort");
    const directoryGrid = document.getElementById("directoryGrid");

    if (eventFilter || locationFilter || dateFilter || sortSelect) {
        const applyDirectoryFilters = function () {
            const keyword = (eventFilter?.value || "").trim().toLowerCase();
            const loc = (locationFilter?.value || "").trim().toLowerCase();
            const dt = (dateFilter?.value || "").trim();
            const cards = Array.from(document.querySelectorAll(".event-row"));

            if (directoryGrid && sortSelect) {
                const mode = sortSelect.value;
                cards.sort(function (a, b) {
                    if (mode === "title") {
                        return (a.dataset.title || "").localeCompare(b.dataset.title || "");
                    }
                    const da = a.dataset.date || "";
                    const db = b.dataset.date || "";
                    return mode === "latest" ? db.localeCompare(da) : da.localeCompare(db);
                });
                cards.forEach((card) => directoryGrid.appendChild(card));
            }

            let visibleCount = 0;
            cards.forEach(function (card) {
                const text = card.textContent.toLowerCase();
                const cardLoc = card.dataset.location || "";
                const cardDate = card.dataset.date || "";

                const matchKeyword = !keyword || text.includes(keyword);
                const matchLoc = !loc || cardLoc.includes(loc);
                const matchDate = !dt || cardDate === dt;

                const isMatch = matchKeyword && matchLoc && matchDate;
                card.style.display = isMatch ? "" : "none";
                if (isMatch) visibleCount++;
            });

            const counter = document.getElementById("eventCount");
            if (counter) {
                counter.textContent = visibleCount + " event" + (visibleCount === 1 ? "" : "s") + " found";
            }
            const emptyMsg = document.getElementById("noEventsMessage");
            if (emptyMsg) {
                emptyMsg.style.display = visibleCount === 0 ? "block" : "none";
            }
        };

        applyDirectoryFilters();
        [eventFilter, locationFilter].forEach((el) => el && el.addEventListener("input", applyDirectoryFilters));
        [dateFilter, sortSelect].forEach((el) => el && el.addEventListener("change", applyDirectoryFilters));

        const resetDirectoryBtn = document.getElementById("resetDirectoryFilters");
        if (resetDirectoryBtn) {
            resetDirectoryBtn.addEventListener("click", function () {
                if (eventFilter) eventFilter.value = "";
                if (locationFilter) locationFilter.value = "";
                if (dateFilter) dateFilter.value = "";
                if (sortSelect) sortSelect.value = "earliest";
                applyDirectoryFilters();
            });
        }
    }

    /* 6. Admin Events Table Instant Search */
    const adminTableFilter = document.getElementById("adminTableFilter");
    if (adminTableFilter) {
        adminTableFilter.addEventListener("input", function () {
            const q = adminTableFilter.value.trim().toLowerCase();
            document.querySelectorAll(".admin-event-row").forEach(function (row) {
                row.style.display = row.textContent.toLowerCase().includes(q) ? "" : "none";
            });
        });
    }

    /* 7. Search Page Validation & Clear */
    const searchForm = document.getElementById("searchForm");
    if (searchForm && searchForm.getAttribute("method") === "GET") {
        searchForm.addEventListener("submit", function (event) {
            const category = document.getElementById("category")?.value || "all";
            const location = document.getElementById("location")?.value.trim() || "";
            const date = document.getElementById("date")?.value || "";
            const keyword = document.getElementById("keyword")?.value.trim() || "";

            if (!location && !date && !keyword && category === "all") {
                event.preventDefault();
                const hint = document.getElementById("searchValidationHint");
                if (hint) {
                    hint.style.display = "block";
                }
            }
        });
    }

    const clearSearch = document.getElementById("clearSearch");
    if (clearSearch) {
        clearSearch.addEventListener("click", function () {
            window.location.href = window.location.pathname;
        });
    }

    /* 8. Profile Image Live Preview & Admin Profile Filter */
    const profileImageInput = document.getElementById("id_profile_image");
    const profilePreviewBox = document.getElementById("profileAvatarPreview");
    if (profileImageInput && profilePreviewBox) {
        profileImageInput.addEventListener("change", function () {
            const file = profileImageInput.files && profileImageInput.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = function (ev) {
                profilePreviewBox.innerHTML = "";
                const img = document.createElement("img");
                img.src = ev.target.result;
                img.alt = "Selected profile image preview";
                profilePreviewBox.appendChild(img);
            };
            reader.readAsDataURL(file);
        });
    }

    const adminProfileFilter = document.getElementById("adminProfileFilter");
    if (adminProfileFilter) {
        adminProfileFilter.addEventListener("input", function () {
            const q = adminProfileFilter.value.trim().toLowerCase();
            document.querySelectorAll(".admin-profile-row").forEach(function (row) {
                row.style.display = row.textContent.toLowerCase().includes(q) ? "" : "none";
            });
        });
    }
});
