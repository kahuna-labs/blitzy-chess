import tseslint from "typescript-eslint";

export default [
  {
    ignores: ["dist/**", "node_modules/**", ".vite/**"],
  },
  ...tseslint.configs.recommended,
];
