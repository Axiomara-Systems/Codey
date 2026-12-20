from cody import test_authoring as ta


def test_the_test_lands_next_to_the_package_it_covers(tmp_path):
    src = tmp_path / "app/src/main/java/com/x/di"
    src.mkdir(parents=True)
    (src / "CoreModule.kt").write_text("package com.x.di\n\nclass CoreModule\n")
    path, package, name = ta.test_target(tmp_path, "app/src/main/java/com/x/di/CoreModule.kt", "app")
    assert (path, package, name) == ("app/src/test/java/com/x/di/CoreModuleFixRegressionTest.kt", "com.x.di", "CoreModuleFixRegressionTest")


def test_a_reply_without_the_required_class_or_test_is_refused():
    assert ta.parse_test("```kotlin\nclass Other { @Test fun a() {} }\n```", "p", "Want") is None
    assert ta.parse_test("no code here", "p", "Want") is None
    assert ta.parse_test("```kotlin\nclass Want { fun a() {} }\n```", "p", "Want") is None


def test_the_package_line_is_forced_to_the_real_package():
    code = "```kotlin\npackage wrong.one\n\nclass Want { @Test fun a() {} }\n```"
    out = ta.parse_test(code, "right.one", "Want")
    assert out.startswith("package right.one") and "wrong.one" not in out
