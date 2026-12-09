# RANCAGE OFFICIAL PALETTE — INVESTIGATION REPORT

**Repository:** `F:\Project\RANCAGE`
**Investigation scope:** Full repository search for existing color definitions and palette references.
**Result:** **OFFICIAL PALETTE — FOUND**

---

## Summary

The RANCAGE project has an established brand palette documented in `assets/brand/rancage/BRAND-GUIDELINES.md`. These colors appear in the logo SVG artwork, the VS Code extension file icons, and the extension test suite. The palette is a **logo/brand identity palette**, not a terminal color palette — no terminal rendering code currently uses these colors.

---

## Official Palette (Brand Identity)

**Source:** `assets/brand/rancage/BRAND-GUIDELINES.md` (lines 9-16)
**Cross-reference:** `tools/vscode-rancage/icons/rancage-file-light.svg` (lines 8-11), `tools/vscode-rancage/icons/rancage-file-dark.svg` (lines 8-11), `tools/vscode-rancage/test_extension.mjs` (line 107), `assets/brand/rancage/vector/RANCAGE-master.svg` (lines 8-11)

| Role | HEX | Current Usage |
|------|-----|---------------|
| **Gold** | `#DAA72A` | Logo component `id="gold"`, VS Code icon `BRAND_COLORS[0]` |
| **Emerald** | `#088A5E` | Logo component `id="emerald"`, VS Code icon `BRAND_COLORS[1]` |
| **Deep green** | `#046844` | Logo component `id="deep-green"`, VS Code icon `BRAND_COLORS[2]` |
| **Mint** | `#40B87B` | Logo component `id="mint"`, VS Code icon `BRAND_COLORS[3]` |
| **Monochrome black** | `#16181D` | Background/text variant for light themes |
| **Monochrome white** | `#FFFFFF` | Background/text variant for dark themes |

**Evidence of official status:**
- Documented in `BRAND-GUIDELINES.md` as the "Palette" table
- Applied consistently in `RANCAGE-master.svg` logo (4 colored paths with matching IDs)
- Mirrored in both light and dark VS Code file icons
- Tested in `test_extension.mjs` as `BRAND_COLORS` constant
- Referenced in `README.md` as the logo image source

---

## Findings by Source

### 1. `assets/brand/rancage/BRAND-GUIDELINES.md`

**Lines 7-16 — Palette table.** Authoritative source. Documents Gold, Emerald, Deep green, Mint, Monochrome black, Monochrome white.

### 2. `assets/brand/rancage/vector/RANCAGE-master.svg`

**Lines 8-11 — Four colored `<path>` elements.** Each path has an `id` matching the palette role (`gold`, `emerald`, `deep-green`, `mint`) and a `fill` matching the HEX value. This is the primary brand artwork.

### 3. `tools/vscode-rancage/icons/rancage-file-light.svg` / `rancage-file-dark.svg`

**Lines 8-11 — Same four paths as the master SVG.** The file-type icons reuse the exact brand palette. No additional colors introduced.

### 4. `tools/vscode-rancage/test_extension.mjs`

**Line 107:**
```javascript
const BRAND_COLORS = ['#DAA72A', '#088A5E', '#046844', '#40B87B'];
```
Test verifies the extension icon paths match the brand palette.

### 5. `src/rancage/repl.py` — Terminal REPL

**No color usage.** Prompts use `PROMPT_PRIMARY = "\u276f "` (U+276F), `PROMPT_CONTINUE = "... "`, `PROMPT_FALLBACK = "> "`. No ANSI sequences, no brand colors applied to terminal output.

### 6. `src/rancage/cli.py` — Command-Line Interface

**No color implementation.** `--no-color` flags defined on subparsers but never read. All output is plain text.

### 7. `build-windows.ps1` — Build Script

Uses PowerShell `-ForegroundColor` (Cyan, Green, Yellow, DarkGray) for build-time status. **Script-only, not RANCAGE brand colors.** These do not appear in the distributed executable.

---

## Terminal vs Brand Palette Distinction

| Aspect | Brand Palette (Found) | Terminal Palette (Needed for UX) |
|--------|----------------------|----------------------------------|
| Source | `BRAND-GUIDELINES.md` | **Does not exist yet** |
| Purpose | Logo, file icons, branding | REPL prompts, help text, errors |
| Colors | Gold, Emerald, Deep green, Mint, Mono B/W | To be derived from brand palette |
| Usage in code | SVG paths, VS Code icons | **Not yet implemented** |
| ANSI mapping | N/A (HEX only) | Needed for terminal rendering |

The brand palette is the **authoritative RANCAGE identity**. A terminal color palette for the Terminal UX task should derive from these four brand colors, mapping them to ANSI terminal roles (primary, secondary, info, success, warning, error).

---

## Mapping Brand → Terminal Roles (Proposed, Not Yet Implemented)

| Terminal Role | Brand Color | HEX | Rationale |
|---------------|-------------|-----|-----------|
| Primary (prompt) | Gold | `#DAA72A` | RANCAGE identity prompt |
| Secondary (continuation) | Mint | `#40B87B` | Dimmed continuation prompt `...` |
| Info | Emerald | `#088A5E` | General information |
| Success | Deep green | `#046844` | Successful operations |
| Warning | Gold (dim) | `#DAA72A` | Warnings (same hue, different intensity) |
| Error | **Not in brand palette** | — | Needs owner decision: use standard red or a deeper brand shade |

**Note:** The brand palette has no red. An error color must be chosen separately. Options: standard terminal red (ANSI 1), a deeper shade of emerald, or an owner-approved new color.

---

## What Currently Exists (Non-Palette)

| Component | Visual Character | Color? |
|-----------|------------------|--------|
| REPL primary prompt | `❯ ` (U+276F) or `>>> ` | No |
| REPL continuation prompt | `... ` | No |
| REPL fallback prompt | `> ` | No |
| CLI help text | Plain text | No |
| Error messages | Plain text (prefixed `Error:`, `SyntaxError:`, etc.) | No |
| Build script output | PowerShell `-ForegroundColor` | Yes (script-only) |

---

## Conclusion

**OFFICIAL PALETTE — FOUND** (brand identity, not terminal)

The RANCAGE brand palette (Gold `#DAA72A`, Emerald `#088A5E`, Deep green `#046844`, Mint `#40B87B`) is documented, applied in logo artwork, and tested. It is the authoritative source for any Terminal UX color work. A terminal palette must be derived from these colors — the brand palette alone is insufficient for error/warning roles that require a red hue absent from the logo.