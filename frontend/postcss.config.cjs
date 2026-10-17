/**
 * PostCSS pipeline required by Mantine (https://mantine.dev/styles/postcss-preset/).
 * The breakpoint variables mirror Mantine's default theme breakpoints so that
 * `@media (max-width: $mantine-breakpoint-sm)` works inside our own CSS files.
 */
module.exports = {
  plugins: {
    'postcss-preset-mantine': {},
    'postcss-simple-vars': {
      variables: {
        'mantine-breakpoint-xs': '36em',
        'mantine-breakpoint-sm': '48em',
        'mantine-breakpoint-md': '62em',
        'mantine-breakpoint-lg': '75em',
        'mantine-breakpoint-xl': '88em',
      },
    },
  },
};
