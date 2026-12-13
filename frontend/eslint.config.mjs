import next from "eslint-config-next";

const config = [
  ...next,
  { ignores: ["node_modules/**", ".next/**", "out/**", "public/kfs/**", "next-env.d.ts"] },
];

export default config;
