/** @type {import('next').NextConfig} */
export default {
  devIndicators: false,
  output: 'standalone',
  poweredByHeader: false,
  outputFileTracingIncludes: { '/*': ['./data/indicators.json'] },
};
