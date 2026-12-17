"""No external services or product fixtures."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import gwstack_return_files as f


class TestSources(unittest.TestCase):
    def test_sources_and_tests_have_distinct_approval_fields(self):
        app, test = "service/Invoice.cs", "service.Tests/InvoiceTests.cs"
        additions = f.classify([app, test])
        scope = {"DEMO-1": dict(paths=[app, test], **additions)}
        declared = f.fields(scope)
        self.assertEqual(declared, {"new_sources": {"DEMO-1":[app]}, "new_tests": {"DEMO-1":[test]}})
        self.assertEqual(f.version(declared), 3)
        self.assertEqual(f.version({"new_tests":declared["new_tests"]}), 2)
        self.assertEqual(f.version({}), 1)
        scope["DEMO-2"] = dict(paths=[app.upper()])
        with self.assertRaises(ValueError):
            f.fields(scope)
        with self.assertRaises(ValueError):
            f.fields({"DEMO-1": dict(paths=[app], new_tests=[app])})
        with self.assertRaises(ValueError):
            f.fields({"DEMO-1": dict(paths=[test], new_sources=[test])})

    def test_no_config_or_directory_writes_for_product_source(self):
        for path in ("src/model.ts", "web/editor-row.component.ts", "desktop/forms/Editor.tsx", "api/Price.cs"):
            f.validate_source(path)
        for path in ("src/", "Service.cs", "api", "api/Program.cs", "tools/setup.ts", "src/actions.test.ts",
                     "e2e/fixture.ts", "src/OptionsTests.cs", ".github/workflows/new.cs", "src/bin/data.cs",
                     "app/tsconfig.json", "src/index.d.ts", "web/playwright.mail.config.ts", "web/vite.config.ts",
                     "web/app.config.ts", "src/../new.ts", "src/con.cs", "src/Foo.cs:other", "src/library.dll"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                f.validate_source(path)
        git = lambda *_: b"src/model.ts\0src/symlink\0"
        f.check_absent(git, [], sources=["src/other.ts"])
        for paths in (["src/MODEL.ts"], ["src/symlink/new.ts"], ["src/missing/foo.ts"],
                      ["src/other.ts", "src/Other.ts"], ["SRC/new.ts"]):
            with self.subTest(paths=paths), self.assertRaises(ValueError):
                f.check_absent(git, [], sources=paths)

    def test_exact_scope(self):
        path = "web/e2e/forms/fix.pc.ts"
        s = {"DEMO-1": dict(paths=[path], new_tests=[path])}
        self.assertEqual(f.declarations(s), {"DEMO-1": [path]})
        s["DEMO-2"] = dict(paths=[path.upper()])
        with self.assertRaises(ValueError):
            f.declarations(s)
        with self.assertRaises(ValueError):
            f.declarations({"DEMO-1": dict(paths=["app.ts"], new_tests=[path])})

    def test_reject_non_test_and_unsafe_paths(self):
        for path in ("src/app.ts", "e2e/main.ts", "e2e/../../evil.spec.ts", ".engine/tests/new.spec.ts",
                     "tests/.git/x.spec.ts", "tests//x.spec.ts", "tests/con.spec.ts", "tests/new.spec.ts:ads",
                     "bin/tests/new.spec.ts", "tests\\x.spec.ts", "tests/x*.spec.ts", "/tests/x.spec.ts",
                     "tests/x.json", "e2e/node_modules/e2e/test_x.py", "x/.github/workflows/tests/x.spec.ts"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                f.validate_path(path)
        for path in ("Service.Tests/WorkflowTests.cs", "tests/test_client.py", "e2e/pc/screen.spec.ts"):
            f.validate_path(path)

    def test_filesystem_conflicts_and_new_directory(self):
        def git(*args):
            return b"tests/seed.spec.ts\0tests/link\0E2E/check.ts\0"
        f.check_absent(git, ["tests/one.spec.ts"])
        for path in ("tests/Seed.spec.ts", "tests/link/one.spec.ts", "e2e/one.spec.ts",
                     "tests/fresh/one.spec.ts", "tests/seed.spec.ts"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                f.check_absent(git, [path])

    def test_only_new_regular_file(self):
        tip = "a" * 40
        change = f":000000 100644 {f.ZERO} {tip} A"
        self.assertEqual(f.allow_delta(change, True), (f.ZERO, tip))
        with self.assertRaises(ValueError):
            f.allow_delta(change, False)
        for invalid in (change.replace(" A", " M"), change.replace(f.ZERO, tip),
                        change.replace("100644", "120000"), change.replace("100644", "100755")):
            with self.assertRaises(ValueError):
                f.allow_delta(invalid, True)


    def test_new_test_does_not_enter_private_oracle(self):
        calls = []
        name = "tests/new.spec.ts"
        def private(overlay, delta):
            self.assertNotIn(name, overlay)
            self.assertNotIn(name, delta)
            calls.append("private")
            return "pass"

        def synthetic(overlay, targets):
            self.assertEqual(targets, [name])
            self.assertIn(name, overlay)
            calls.append("synthetic")
            return "regression" if overlay.get("app") == b"broken" else "pass"

        additions = {"DEMO-2": [name]}
        with self.assertRaises(ValueError):
            f.separate_checks(additions, private, None)
        with self.assertRaises(ValueError):
            f.separate_checks(additions, private, private)
        check = f.separate_checks(additions, private, synthetic)
        self.assertEqual(check({}, {name: b"new"}), "pass")
        self.assertEqual(check({name: b"new"}, {"app": b"broken"}), "regression")
        self.assertEqual(check({}, {name: b"new", "app": b"ok"}), "pass")
        self.assertEqual(calls, ["synthetic", "private", "synthetic", "private", "synthetic"])
        with self.assertRaises(ValueError):
            f.separate_checks(additions, private, lambda *args: "skipped")({}, {name: b"new"})
