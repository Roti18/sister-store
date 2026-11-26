# Skill terpasang (level project, `.claude/skills/`)

Tanggal: 2026-11-26. Dipasang dengan `npx skills add <sumber> --skill <nama> -a claude-code` (tanpa `-g`).
Node hanya dipakai untuk CLI (v22.23.5). Tidak ada `package.json`/`node_modules`. `skills-lock.json` dibuat oleh CLI.

| Skill | Sumber | Peran | Vetting |
|---|---|---|---|
| web-design-guidelines | vercel-labs/agent-skills | Audit UI (a11y, UX, performa) untuk `UI_AUDIT.md` | Aman. Tanpa script; aturan dibundel (`references/command.md`, SHA-256 cocok dengan yang dipin), tidak fetch jaringan. Abaikan aturan React/hydration. |
| frontend-design | anthropics/skills | Arah desain distinctive, anti-slop, untuk `UI_DIRECTION.md` | Aman. Hanya SKILL.md + LICENSE. |
| accessibility | addyosmani/web-quality-skills | Detail WCAG 2.2 (opsional) | Aman. Tanpa script. Abaikan saran `npm install -g` / `npx lighthouse`. |
| python-testing-patterns | wshobson/agents | Pola pytest (backend, 1 slot) | Aman. Tanpa script. `pip install` di contoh CI hanya boleh via `.venv`. |

## Ditolak
- leonxlnx/taste-skill, uizze.sh@ui-taste, nextlevelbuilder/ui-ux-pro-max: sumber kurang dikenal, isi tidak dibaca.
- Skill Tailwind/Vue/React/Next/React Native: bertentangan dengan UI vanilla JS tanpa framework.
- mindrally/skills@flask-python, skill API design (REST/HTTP): bisa menggeser arsitektur RPC TCP buatan sendiri.
- Skill deploy Vercel: tidak relevan.

## Hapus
`npx skills remove <nama>` (dari folder project). Update hanya atas permintaan: `npx skills update`.
