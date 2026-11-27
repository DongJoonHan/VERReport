from verreport.paths import PathNormalizer


def test_strips_workspace_prefix():
    assert PathNormalizer()("/workspace/src/ecl/a.c") == "src/ecl/a.c"


def test_converts_windows_separators():
    assert PathNormalizer()("src\\ecl\\a.c") == "src/ecl/a.c"


def test_keeps_unrelated_absolute_path():
    assert PathNormalizer()("/usr/include/stdio.h") == "/usr/include/stdio.h"


def test_longest_prefix_wins():
    n = PathNormalizer(["/workspace", "/workspace/ci/smoke"])
    assert n("/workspace/ci/smoke/src/clamp.c") == "src/clamp.c"


def test_strips_leading_dot_slash():
    assert PathNormalizer()("./src/a.c") == "src/a.c"


def test_windows_prefix():
    assert PathNormalizer(["D:\\Repo\\Proj"])("D:\\Repo\\Proj\\src\\a.c") == "src/a.c"
