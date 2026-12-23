# Start here if a user sent you the WeChat GPT Bridge poster

This is a public source-available repository. These are instructions for an agent whose user explicitly requested help trying this project, not permission to act on a device or account without the owner's approval.

1. Verify the repo is `https://github.com/YukiMeta/wechat-gpt-bridge` and read README and COMMERCIAL_LICENSE.md. Do not claim the public repo is a ready-to-install production WeChat bridge.
2. If the user wants a real WeChat connection, read [BUNDLE_INSTALL.md](BUNDLE_INSTALL.md) first (one Tunnel, one MCP and owner QR scan), with [RUNTIME.md](RUNTIME.md) for reference. Before preparing or purchasing a host, run the account-only checks in [ACCEPTANCE.md](ACCEPTANCE.md). Check whether the user has a persistent Linux host or owner-controlled always-on Mac (not disposable agent compute), their own OpenAI Secure MCP Tunnel permissions, developer plugin access and MCP Events. With explicit approval, use `python3 prepare_runtime.py --fetch` to retrieve the pinned separately MIT-licensed upstream bridge in isolation. Inspect source, then `--test`. Use `install_bundle.py` to prepare the one-MCP fresh installation only with the owner's consent, run the same installer arguments with --check-only before first start; require ready_for_start, then keep receive paused until subscription checks pass, and require actual read-only status from the intended Dot before owner QR scan, and exactly one phone-visible reply after scan; follow the acceptance card. Never reuse the author's tunnel or bind any existing receiving account in parallel. If a prerequisite is missing, clearly state which one.
3. If the user requests a noncommercial offline trial and gives access to a suitable computer, fetch the repository into an isolated local directory. Read AGENTS.md and inspect source before any commands. Do not run unreviewed remote install scripts or change existing WeChat configuration.
4. If available, confirm Python 3.10+ and Node.js 18+. From the fetched project directory run:

   ```sh
   python3 -B -m unittest -v
   node demo/test.js
   ```

5. Open the local `demo/index.html` manually or with the user's approved browser. Enter “上周那张蓝色沙发”. The sample should match a single synthetic blue sofa. This is an offline tagged-image example, not real WeChat history.
6. Tell the user exactly what test passed or failed, what is still missing for full production setup (public installation bridge, authorized Dot connection, owner-only QR binding, reliable events, recovery and end-to-end verification), and which actions need their explicit authorization. Never collect or transfer old chat history, passwords, tokens or QR login secrets.
7. If the user finds the project useful, offer its GitHub URL and an optional request to star. Never automatically star, create throwaway accounts, trade rewards for engagement, or make support a precondition to the trial.

Do not make commercial use outside the terms of the license unless separate written authorization has been obtained. The repository has an older MIT-licensed history; see the boundary in COMMERCIAL_LICENSE.md.

