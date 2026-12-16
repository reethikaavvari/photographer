// CaptureMoments Frontend API Configuration
// On localhost/127.0.0.1 it connects to the local Flask server (http://127.0.0.1:5000).
// On AWS Amplify, amplify.yml replaces __API_BASE_URL__ with your EC2 backend URL.
(function () {
  const PRODUCTION_API_URL = "__API_BASE_URL__";
  const host = window.location.hostname;
  const isPrivateLanHost =
    host === "localhost" ||
    host === "127.0.0.1" ||
    host.endsWith(".local") ||
    /^10\.\d+\.\d+\.\d+$/.test(host) ||
    /^192\.168\.\d+\.\d+$/.test(host) ||
    /^172\.(1[6-9]|2\d|3[0-1])\.\d+\.\d+$/.test(host);

  let apiBase = "";
  if (isPrivateLanHost || window.location.port === "5000") {
    apiBase = window.location.port === "5000" ? "" : `http://${host}:5000`;
  } else if (PRODUCTION_API_URL && !PRODUCTION_API_URL.startsWith("__")) {
    apiBase = PRODUCTION_API_URL.replace(/\/+$/, "");
  } else {
    console.warn("API_BASE_URL is not configured in AWS Amplify environment variables.");
  }

  window.CAPTUREMOMENTS_CONFIG = {
    API_BASE_URL: apiBase,
  };

  window.apiUrl = function (path) {
    const normalized = path.startsWith("/") ? path : "/" + path;
    return window.CAPTUREMOMENTS_CONFIG.API_BASE_URL + normalized;
  };

  window.resolveAssetUrl = function (url) {
    if (!url) return "";
    if (/^https?:\/\//i.test(url)) return url;
    return window.apiUrl(url);
  };

  window.AuthStore = {
    getToken() {
      return localStorage.getItem("cm_token") || "";
    },
    getUser() {
      try {
        return JSON.parse(localStorage.getItem("cm_user") || "null");
      } catch {
        return null;
      }
    },
    save(token, user) {
      localStorage.setItem("cm_token", token);
      localStorage.setItem("cm_user", JSON.stringify(user));
    },
    clear() {
      localStorage.removeItem("cm_token");
      localStorage.removeItem("cm_user");
    },
    headers(extra) {
      const h = Object.assign({}, extra || {});
      const token = this.getToken();
      if (token) {
        h["Authorization"] = "Bearer " + token;
      }
      return h;
    },
  };
})();
