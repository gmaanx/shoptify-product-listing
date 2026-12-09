/** @type {import('next').NextConfig} */
const BACKEND_ORIGIN = process.env.BACKEND_INTERNAL_URL || "http://127.0.0.1:8005";

const nextConfig = {
  reactStrictMode: true,
  images: {
    unoptimized: true,
  },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${BACKEND_ORIGIN}/api/:path*`,
      },
      {
        source: "/media/:path*",
        destination: `${BACKEND_ORIGIN}/media/:path*`,
      },
    ];
  },
};

export default nextConfig;
