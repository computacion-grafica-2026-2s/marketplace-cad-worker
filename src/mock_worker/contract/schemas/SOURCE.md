# Source of the contract schemas

`cad-job.schema.json` and `cad-result.schema.json` are copies of the files in the platform repository
(`marketplace_proj`, `docs/phase3/cad-contract/`), commit `495bf1e`.

They are byte-identical to the copies the backend ships in `app/modules/cad/contract/` (`marketplace-backend`,
`main` at commit `0f2cd80`, which is where task B6 landed). The backend owns the contract: when it changes
there, copy the files again and update this note and `tests/data/examples.json`.
