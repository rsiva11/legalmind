# LegalMind Frontend Redesign

This redesign keeps the existing React + Vite + Tailwind stack and the current FastAPI API contracts.

## Redesigned experiences
- Authentication: split-screen sign-in and registration experience.
- Workspace shell: responsive navigation, clearer page labels, activity ID shortcut, profile and sign-out.
- Dashboard: welcome panel, contract totals and clear actions for upload, analysis and legal chat.
- Upload: central drag-and-drop area, supported file validation, backend-driven processing status and ready/failed states.
- Document analysis: document library, analyze/view/delete actions, analysis status polling, readable report tabs, downloadable Markdown report, and horizontal agent execution journey.
- Observability: readable service health, 12 plain-language measurements, recent activity and a request trace journey.
- Cost analysis: INR/USD switch and backend-reported usage/cost breakdown.
- Human review: readable queue, review rationale, evidence summary and approve/modify/reject/escalate actions.

## Important integration notes
- Existing API modules and authentication context are retained.
- Processing stages are illustrative labels driven by the document status returned by the backend. The UI does not claim individual ingestion steps have completed unless the backend reports the document as ready.
- Agent circles are based on `orchestration.steps` returned by the backend; while a job is running, the UI shows an in-progress state rather than inventing live agent completion.
- Cost values originate from backend USD estimates. INR display uses `VITE_USD_INR_RATE` (default `83.5`) as a configurable display conversion, not a live FX quote or invoice amount.

## Run locally
From the `frontend` directory:

```bash
npm install
npm run dev
```

Production build:

```bash
npm run build
```

Optional environment variable:

```env
VITE_API_BASE_URL=http://localhost:8000
VITE_USD_INR_RATE=83.5
```

The source files were syntax-parsed successfully. A production build could not be verified in this environment because the uploaded `node_modules` contained Windows-specific optional Rollup binaries; install dependencies on the target machine before building.
