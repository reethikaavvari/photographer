// ==========================================
// CAPTUREMOMENTS - AWS AMPLIFY + EC2 FRONTEND
// ==========================================

const DEFAULT_AVATAR =
  "https://images.unsplash.com/photo-1554048612-b6a482bc67e5?auto=format&fit=crop&w=900&q=85";

function escapeHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[char]));
}

// 1. MOBILE NAVIGATION
const menuToggle = document.getElementById("menuToggle");
const mainNav = document.getElementById("mainNav");

if (menuToggle && mainNav) {
  menuToggle.addEventListener("click", () => {
    const isOpen = mainNav.classList.toggle("open");
    menuToggle.setAttribute("aria-expanded", String(isOpen));
  });

  mainNav.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      mainNav.classList.remove("open");
      menuToggle.setAttribute("aria-expanded", "false");
      mainNav.querySelectorAll("a").forEach((item) => item.classList.remove("active"));
      link.classList.add("active");
    });
  });
}

// 2. TOAST MESSAGES
const toast = document.getElementById("toast");
let toastTimer;

function showToast(message) {
  if (!toast) return;
  toast.textContent = message;
  toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("show"), 3500);
}

// 3. MODALS
function openModal(modalId) {
  const modal = document.getElementById(modalId);
  if (!modal) return;
  modal.classList.add("open");
  modal.setAttribute("aria-hidden", "false");
}

function closeModal(modal) {
  if (!modal) return;
  modal.classList.remove("open");
  modal.setAttribute("aria-hidden", "true");
}

document.querySelectorAll("[data-modal]").forEach((button) => {
  button.addEventListener("click", () => openModal(button.dataset.modal));
});

document.querySelectorAll(".modal").forEach((modal) => {
  const closeButton = modal.querySelector(".modal-close");
  if (closeButton) {
    closeButton.addEventListener("click", () => closeModal(modal));
  }
  modal.addEventListener("click", (event) => {
    if (event.target === modal) closeModal(modal);
  });
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    document.querySelectorAll(".modal.open").forEach(closeModal);
  }
});

// 4. AUTH HEADER STATE
function syncAuthUI() {
  const user = AuthStore.getUser();
  const token = AuthStore.getToken();
  const isLoggedIn = Boolean(user && token);

  const loginBtn = document.getElementById("loginBtn");
  const signupBtn = document.getElementById("signupBtn");
  const userBadge = document.getElementById("userBadge");
  const profileBtn = document.getElementById("profileBtn");
  const myBookingsBtn = document.getElementById("myBookingsBtn");
  const photographerDashBtn = document.getElementById("photographerDashBtn");
  const logoutBtn = document.getElementById("logoutBtn");

  if (loginBtn) loginBtn.hidden = isLoggedIn;
  if (signupBtn) signupBtn.hidden = isLoggedIn;
  if (logoutBtn) logoutBtn.hidden = !isLoggedIn;
  if (profileBtn) profileBtn.hidden = !isLoggedIn;

  if (userBadge) {
    userBadge.hidden = !isLoggedIn;
    if (isLoggedIn) {
      userBadge.textContent = `${user.username || user.name} (${user.role})`;
    }
  }

  if (myBookingsBtn) {
    myBookingsBtn.hidden = !(isLoggedIn && user.role === "customer");
  }
  if (photographerDashBtn) {
    photographerDashBtn.hidden = !(isLoggedIn && user.role === "photographer");
  }

  const customerName = document.getElementById("customerName");
  const customerEmail = document.getElementById("customerEmail");
  if (isLoggedIn && user.role === "customer") {
    if (customerName && !customerName.value) customerName.value = user.name || "";
    if (customerEmail && !customerEmail.value) customerEmail.value = user.email || "";
  }
}

const logoutBtn = document.getElementById("logoutBtn");
if (logoutBtn) {
  logoutBtn.addEventListener("click", () => {
    AuthStore.clear();
    syncAuthUI();
    showToast("You have logged out.");
  });
}

// 5. API HELPER
async function postJson(path, payload, includeAuth = false) {
  const headers = includeAuth
    ? AuthStore.headers({ "Content-Type": "application/json" })
    : { "Content-Type": "application/json" };

  const response = await fetch(apiUrl(path), {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
  });

  const result = await response.json();
  return { response, result };
}

// 6. LOGIN FORM
const loginForm = document.getElementById("loginForm");
if (loginForm) {
  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const btn = loginForm.querySelector('button[type="submit"]');
    btn.disabled = true;

    try {
      const payload = {
        email: loginForm.elements.email.value.trim(),
        password: loginForm.elements.password.value,
      };
      const { response, result } = await postJson("/api/login", payload);
      if (!response.ok || !result.success) {
        showToast(result.message || "Login failed.");
        return;
      }

      AuthStore.save(result.token, result.user);
      syncAuthUI();
      closeModal(document.getElementById("loginModal"));
      loginForm.reset();
      showToast(result.message);
    } catch (error) {
      console.error("Login error:", error);
      showToast("Unable to connect to the backend server.");
    } finally {
      btn.disabled = false;
    }
  });
}

// 7. SIGNUP FORM
const signupForm = document.getElementById("signupForm");
if (signupForm) {
  signupForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const password = signupForm.elements.password.value;
    const confirmPassword = signupForm.elements.confirm_password.value;

    if (password !== confirmPassword) {
      showToast("Passwords do not match.");
      return;
    }

    const btn = signupForm.querySelector('button[type="submit"]');
    btn.disabled = true;

    try {
      const payload = {
        name: signupForm.elements.name.value.trim(),
        email: signupForm.elements.email.value.trim(),
        password,
        confirm_password: confirmPassword,
      };
      const { response, result } = await postJson("/api/register", payload);
      if (!response.ok || !result.success) {
        showToast(result.message || "Registration failed.");
        return;
      }

      closeModal(document.getElementById("signupModal"));
      signupForm.reset();
      showToast(result.message);
      openModal("loginModal");
    } catch (error) {
      console.error("Signup error:", error);
      showToast("Unable to connect to the backend server.");
    } finally {
      btn.disabled = false;
    }
  });
}

const photographerCatalog = new Map();

// 8. LOAD PHOTOGRAPHERS FROM DYNAMODB + S3
async function loadPhotographers() {
  const grid = document.getElementById("photographerGrid");
  const select = document.getElementById("photographerSelect");

  // Populate featured options first
  if (select && grid) {
    grid.querySelectorAll(".photographer-card").forEach((card, idx) => {
      const name = card.dataset.name;
      const spec = card.dataset.specialty;
      const img = card.querySelector("img")?.src || DEFAULT_AVATAR;
      const key = `featured-${idx}`;
      card.dataset.catalogKey = key;
      photographerCatalog.set(key, {
        photographer_id: "",
        name,
        specialization: spec,
        experience: "Featured Pro",
        bio: `Specialized in ${spec}.`,
        portfolio_image_url: img,
        gallery_images: [{ url: img }],
        portfolio_url: "",
      });
      if (name) {
        const opt = document.createElement("option");
        opt.value = "";
        opt.dataset.name = name;
        opt.dataset.specialty = spec || "";
        opt.textContent = `${name} — ${spec}`;
        select.appendChild(opt);
      }
    });
  }

  try {
    const response = await fetch(apiUrl("/api/photographers"));
    if (!response.ok) return;
    const result = await response.json();
    if (!result.success || !Array.isArray(result.photographers)) return;

    result.photographers.forEach((p) => {
      const displayName = p.studio_name || p.name;
      const imageUrl = resolveAssetUrl(p.portfolio_image_url) || DEFAULT_AVATAR;
      const key = `db-${p.photographer_id}`;
      photographerCatalog.set(key, Object.assign({}, p, { name: displayName }));

      if (select) {
        const opt = document.createElement("option");
        opt.value = p.photographer_id;
        opt.dataset.name = displayName;
        opt.dataset.specialty = p.specialization || "";
        opt.textContent = `${displayName} — ${p.specialization}`;
        select.appendChild(opt);
      }

      if (grid) {
        const card = document.createElement("article");
        card.className = "photographer-card";
        card.dataset.name = displayName;
        card.dataset.photographerId = p.photographer_id;
        card.dataset.specialty = p.specialization || "";
        card.dataset.catalogKey = key;
        const galleryCount = (p.gallery_images || []).length;
        const badgeText = galleryCount > 0 ? `${galleryCount} photos` : (p.experience || "Verified Pro");
        card.innerHTML = `
          <img src="${escapeHTML(imageUrl)}" alt="${escapeHTML(displayName)} portfolio">
          <div class="card-gradient"></div>
          <div class="photographer-info">
            <h3>${escapeHTML(displayName)} <span class="verified">✓</span></h3>
            <p>${escapeHTML(p.specialization)}</p>
            <div class="rating">★ <span>New</span> <small>${escapeHTML(badgeText)}</small></div>
          </div>
          <button class="round-arrow" type="button" aria-label="View ${escapeHTML(displayName)} gallery">→</button>
        `;
        grid.appendChild(card);
      }
    });
  } catch (error) {
    console.warn("Could not fetch dynamic photographers:", error);
  } finally {
    bindCardButtons();
  }
}

function selectPhotographerForBooking(name, specialty, pid) {
  const serviceSelect = document.getElementById("service");
  if (serviceSelect && specialty) {
    for (const opt of serviceSelect.options) {
      if (opt.text.toLowerCase() === specialty.toLowerCase()) {
        serviceSelect.value = opt.value || opt.text;
        break;
      }
    }
  }

  const pSelect = document.getElementById("photographerSelect");
  if (pSelect) {
    for (const opt of pSelect.options) {
      if ((pid && opt.value === pid) || opt.dataset.name === name) {
        pSelect.selectedIndex = opt.index;
        break;
      }
    }
  }

  document.getElementById("booking").scrollIntoView({ behavior: "smooth" });
  showToast(`Selected ${name} for your session!`);
}

function openPortfolioModal(profile) {
  document.getElementById("portfolioSpecialty").textContent = (profile.specialization || "PHOTOGRAPHER").toUpperCase();
  document.getElementById("portfolioTitle").textContent = profile.name || "Photographer";
  document.getElementById("portfolioMeta").textContent = profile.experience ? `Experience: ${profile.experience}` : "";
  document.getElementById("portfolioBio").textContent = profile.bio || "Professional photographer available for sessions.";

  const galleryEl = document.getElementById("portfolioGalleryGrid");
  const urls = [];
  if (profile.portfolio_image_url) {
    urls.push(resolveAssetUrl(profile.portfolio_image_url));
  }
  (profile.gallery_images || []).forEach((g) => {
    const resolved = resolveAssetUrl(g.url);
    if (resolved && !urls.includes(resolved)) urls.push(resolved);
  });

  galleryEl.innerHTML = urls
    .map((u) => `<img class="gallery-thumb" src="${escapeHTML(u)}" alt="${escapeHTML(profile.name)} photo">`)
    .join("");

  const extLink = document.getElementById("portfolioExternalLink");
  if (profile.portfolio_url) {
    extLink.href = profile.portfolio_url;
    extLink.hidden = false;
  } else {
    extLink.hidden = true;
  }

  const bookBtn = document.getElementById("portfolioBookBtn");
  bookBtn.onclick = () => {
    closeModal(document.getElementById("portfolioModal"));
    selectPhotographerForBooking(profile.name, profile.specialization, profile.photographer_id);
  };

  openModal("portfolioModal");
}

function bindCardButtons() {
  document.querySelectorAll(".photographer-card").forEach((card) => {
    card.style.cursor = "pointer";
    card.onclick = () => {
      const profile = photographerCatalog.get(card.dataset.catalogKey);
      if (profile) {
        openPortfolioModal(profile);
      } else {
        selectPhotographerForBooking(
          card.dataset.name || "",
          card.dataset.specialty || "",
          card.dataset.photographerId || ""
        );
      }
    };
  });
}

// 9. BOOKING FORM
const bookingForm = document.getElementById("bookingForm");
if (bookingForm) {
  bookingForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const user = AuthStore.getUser();
    if (!AuthStore.getToken() || !user) {
      showToast("Please log in with a customer account to book.");
      openModal("loginModal");
      return;
    }

    if (user.role !== "customer") {
      showToast("Please log in with a customer account to submit a booking.");
      return;
    }

    const pSelect = document.getElementById("photographerSelect");
    const selectedOpt = pSelect ? pSelect.options[pSelect.selectedIndex] : null;
    const btn = bookingForm.querySelector('button[type="submit"]');
    btn.disabled = true;

    try {
      const payload = {
        service: bookingForm.elements.service.value,
        date: bookingForm.elements.date.value,
        time: bookingForm.elements.time.value,
        name: bookingForm.elements.name.value.trim(),
        email: bookingForm.elements.email.value.trim(),
        photographer_id: pSelect ? pSelect.value : "",
        photographer_name: selectedOpt && selectedOpt.dataset.name ? selectedOpt.dataset.name : "",
      };

      const { response, result } = await postJson("/api/book", payload, true);
      if (!response.ok || !result.success) {
        if (response.status === 401) {
          AuthStore.clear();
          syncAuthUI();
          openModal("loginModal");
        }
        showToast(result.message || "Booking failed.");
        return;
      }

      bookingForm.reset();
      syncAuthUI();
      showToast(result.message);
    } catch (error) {
      console.error("Booking error:", error);
      showToast("Unable to connect to the backend server.");
    } finally {
      btn.disabled = false;
    }
  });
}

// 10. PREVENT PAST DATES
const dateInput = document.getElementById("bookingDate");
if (dateInput) {
  const today = new Date();
  const localToday = new Date(today.getTime() - today.getTimezoneOffset() * 60000)
    .toISOString()
    .split("T")[0];
  dateInput.min = localToday;
}

// 11. PHOTOGRAPHER SEARCH
const searchButton = document.getElementById("searchButton");
if (searchButton) {
  searchButton.addEventListener("click", () => {
    const term = prompt("Search photographer name or specialty:");
    if (term === null) return;
    const query = term.trim().toLowerCase();
    let visibleCount = 0;

    document.querySelectorAll(".photographer-card").forEach((card) => {
      const match = !query || card.textContent.toLowerCase().includes(query);
      card.style.display = match ? "" : "none";
      if (match) visibleCount++;
    });

    const emptyMessage = document.getElementById("searchEmpty");
    if (emptyMessage) emptyMessage.hidden = visibleCount !== 0;

    document.getElementById("photographers").scrollIntoView({ behavior: "smooth" });
  });
}

syncAuthUI();
loadPhotographers();
