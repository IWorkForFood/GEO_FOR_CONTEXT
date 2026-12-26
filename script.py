import json, os, pathlib, shutil, uuid

env = {
  "ANTHROPIC_BASE_URL": "https://ai.externcashpn.cv",
  "ANTHROPIC_AUTH_TOKEN": "sk-4d7222e902ebd040514f893b51709a77504154a15c255d62",
  "ANTHROPIC_DEFAULT_OPUS_MODEL": "gpt-6.3-astra",
  "ANTHROPIC_DEFAULT_SONNET_MODEL": "gpt-6.2-sol",
  "ANTHROPIC_DEFAULT_HAIKU_MODEL": "gpt-6-luna"
}
if "<your-" + "api-key>" in env["ANTHROPIC_AUTH_TOKEN"]:
    raise SystemExit("Replace the API key placeholder with your ExCash key.")
os.umask(0o077)
path = pathlib.Path.home() / ".claude" / "settings.json"
text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
try:
    data = json.loads(text) if text.strip() else {}
except json.JSONDecodeError as error:
    raise SystemExit(f"{path} is not valid JSON: {error}. Nothing was changed.")
if not isinstance(data, dict) or not isinstance(data.get("env") or {}, dict):
    raise SystemExit(f"{path} has an unexpected structure. Nothing was changed.")
data["env"] = {**(data.get("env") or {}), **env}
updated = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
encoded = updated.encode()
path.parent.mkdir(parents=True, exist_ok=True)
if text and text != updated:
    backup = path.with_name(path.name + ".bak-" + uuid.uuid4().hex)
    shutil.copyfile(path, backup)
    print(f"Previous config: {backup}")
path.write_bytes(encoded)
print(f"Claude Code configured: {path}")
print("Restart VS Code or open a new terminal to apply the settings.")