"""Static checks on the injected map JavaScript (no browser is run)."""

import re

import pytest

import conftest


def test_marker_labels_do_not_use_innerhtml_with_names(mod, request):
    if mod.__name__ != "cdt23":
        request.applymarker(pytest.mark.xfail(
            strict=True, reason="plan #9 / P3: waypoint names are put into the "
            "map page with innerHTML, so a crafted name runs as markup/script; "
            "fixed in the v2.3 working copy"))
    js = mod.MAPGENIE_INJECT_JS
    bad = [m.group(0) for m in re.finditer(r"innerHTML\s*=(?:(?!;[ \t]*\n).)*?wp\.name",
                                           js, re.S)]
    assert not bad


def test_v23_marker_labels_set_names_as_text():
    js = conftest.cdt23.MAPGENIE_INJECT_JS
    assert js.count("el.children[1].textContent = wp.name || ''") == 2
