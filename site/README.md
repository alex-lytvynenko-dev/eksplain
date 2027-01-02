# eksplain.lakeguard.dev

The presentation site. `build.py` builds `dist/` from this folder and the repository (`python3 -I build.py <path to this repository>`, needs Pillow). The screenshots in `shots/` come from `python -m tests.sim.serve`.

Deploy (Cloudflare Worker with static assets, custom domain `eksplain.lakeguard.dev` only): `cd site && npx wrangler@4.177.0 deploy`.
