# Validation

Run `python3.11 scripts/test_setup.py` for isolated launcher, installer, and artifact helper behavior. Run `python3.11 scripts/validate.py` for source and installed-link checks. `python3.11 scripts/validate.py --live` asks the signed-in Codex app-server to discover skills and check configured model/profile values without running an inference.

The live check confirms that pinned model identifiers and efforts are accepted by the current local catalog. It does not prove a future model turn will succeed or that quota is available. `scripts/test_native.py` exercises native sandbox boundaries on disposable files when the outer environment allows it.

Review the final Git diff and status after changing the setup. The installer only changes symlinks owned by this project and does not edit the existing Codex `config.toml`.
