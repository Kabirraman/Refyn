const upstream = new URL(process.env.REFYN_API_ORIGIN || "http://127.0.0.1:8000");
const local = ["localhost", "127.0.0.1", "[::1]"].includes(upstream.hostname);
if ((upstream.protocol !== "https:" && !(local && upstream.protocol === "http:")) ||
    upstream.username || upstream.password || upstream.pathname !== "/" || upstream.search || upstream.hash) {
  throw new Error("REFYN_API_ORIGIN requires a trusted HTTPS origin or HTTP loopback origin");
}

export default {
  poweredByHeader: false,
  agentRules: false,
  experimental: { agentUpgrade: false },
  async headers() {
    return [{ source: "/:path*", headers: [
      { key: "Referrer-Policy", value: "no-referrer" },
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "Content-Security-Policy", value: "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'" }
    ] }];
  },
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: upstream.origin + "/api/v1/:path*" }];
  }
};
