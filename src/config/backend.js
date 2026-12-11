const BACKEND_MODE = {
  AUTH: "rest",
  CATALOG: "rest",
  INVENTORY: "rest",
  ORDERS: "rest",
  PAYMENTS: "rest",
  SHIPPING: "rest",
};

// Lab 5: the frontend talks only to the API Gateway (single entry point).
// The gateway routes each path (/api/auth, /products, /api/orders...) to the right service.
// Override with VITE_GATEWAY_URL in .env.local if the gateway runs elsewhere.
const GATEWAY_URL = import.meta.env.VITE_GATEWAY_URL ?? "http://127.0.0.1:8080";

const API_URLS = {
  AUTH: GATEWAY_URL,
  CATALOG: GATEWAY_URL,
  INVENTORY: GATEWAY_URL,
  ORDERS: GATEWAY_URL,
  PAYMENTS: GATEWAY_URL,
  SHIPPING: GATEWAY_URL,
};

export { BACKEND_MODE, API_URLS, GATEWAY_URL };
