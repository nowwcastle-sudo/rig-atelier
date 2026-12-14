"""Distribution contracts. Run from a clean checkout without local project state."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugin"
SKILL = PLUGIN / "skills" / "live2d-pro-rig"
sys.path.insert(0, str(PLUGIN / "scripts"))
import crew  # noqa: E402


class Distribution(unittest.TestCase):
    def test_markets_resolve_same_plugin(self):
        versions = set()
        for client, index in [("codex", ".agents/plugins"), ("claude", ".claude-plugin")]:
            manifest = json.loads((PLUGIN / f".{client}-plugin/plugin.json").read_text("utf-8"))
            directory = json.loads((ROOT / index / "marketplace.json").read_text("utf-8"))
            [entry] = directory["plugins"]
            self.assertEqual(directory["name"], "rig-atelier-market")
            self.assertEqual(entry["name"], "rig-atelier")
            self.assertEqual(manifest["name"], entry["name"])
            versions.update([entry["version"], manifest["version"]])
            source = entry["source"] if client == "claude" else entry["source"]["path"]
            self.assertEqual((ROOT / source).resolve(), PLUGIN)
        self.assertEqual(len(versions), 1)

    def test_roles_and_read_only_tools(self):
        paths = list((PLUGIN / "agents").glob("*.md"))
        roles = {p.stem for p in paths}
        self.assertEqual(len(roles), 20)
        self.assertTrue(set(crew.ROLES) <= roles)
        registry = (PLUGIN / "ROLES.md").read_text("utf-8")
        for path in paths:
            with self.subTest(path=path.name):
                head, body = path.read_text("utf-8").split("---\n", 2)[1:]
                fields = dict(line.split(": ", 1) for line in head.strip().splitlines())
                self.assertEqual(fields["name"], path.stem)
                self.assertIn(f"(agents/{path.name})", registry)
                self.assertTrue(fields["description"].strip() and body.strip())
                if path.stem in crew.ROLES:
                    self.assertLessEqual(set(fields["tools"].split(", ")), {"Read", "Glob", "Grep"})

    def test_links_and_headings(self):
        docs = list(PLUGIN.rglob("*.md")) + list((ROOT / "docs").rglob("*.md"))
        docs.append(ROOT / ".github/README.md")
        for doc in docs:
            for link in re.findall(r"\]\(([^)\n]+)\)", doc.read_text("utf-8")):
                if link.startswith("https://"):
                    continue
                with self.subTest(doc=doc.name, link=link):
                    rel, _, anchor = link.partition("#")
                    dest = (doc.parent / rel).resolve() if rel else doc
                    self.assertTrue(dest.is_relative_to(ROOT) and dest.exists())
                    if anchor:
                        headings = re.findall(r"^#+ (.+)$", dest.read_text("utf-8"), re.M)
                        self.assertIn(anchor, [s.lower().replace(" ", "-") for s in headings])

    def test_no_private_payload(self):
        for path in PLUGIN.rglob("*"):
            self.assertFalse(path.is_symlink())
            if path.is_file() and "__pycache__" not in path.parts:
                self.assertIn(path.suffix, {".md", ".json", ".py", ".yaml"})
                self.assertNotRegex(path.read_text("utf-8"),
                                    r"(?i)(file:///|[a-z]:\\users\\|/users/[^/]+/|notebooklm\.google\.com/notebook/|-----BEGIN .*PRIVATE KEY)")
        self.assertTrue((SKILL / "SKILL.md").is_file())
