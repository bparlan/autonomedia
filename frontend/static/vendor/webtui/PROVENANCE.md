# Vendored WebTUI assets

Retrieved 2026-12-14 from the npm registry. Both packages are MIT licensed; see
`LICENSE` for the upstream notice.

| Package | Version | Tarball | SHA-256 |
|---|---|---|---|
| `@webtui/css` | 0.1.10 | https://registry.npmjs.org/@webtui/css/-/css-0.1.10.tgz | `af8056cf98fdc60828877547b43b81fd2e938ed3f1546f2b5b50e8bcf697e0ea` |
| `@webtui/theme-gruvbox` | 0.0.3 | https://registry.npmjs.org/@webtui/theme-gruvbox/-/theme-gruvbox-0.0.3.tgz | `c6f04ce1017d6975caff0bcb0405f34a0018f2529ee020989c559d583bcef257` |

The files are copied verbatim from the published packages; only the subset below
is vendored. `theme-gruvbox/gruvbox.css` is the complete upstream theme build,
including the light and contrast variants; the app selects
`gruvbox-dark-medium` through `data-webtui-theme`.

- `base.css`
- `components/typography.css`
- `components/button.css`
- `components/input.css`
- `components/textarea.css`
- `components/table.css`
- `components/badge.css`
- `components/dialog.css`
- `components/checkbox.css`
- `components/radio.css`
- `components/switch.css`
- `components/separator.css`
- `utils/box.css`
- `theme-gruvbox/gruvbox.css`

`layers.css` is local and only declares the cascade order.
